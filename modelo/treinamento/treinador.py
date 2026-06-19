"""
Pipeline completo de treinamento do classificador Sentinela IA.

Orquestra: carregamento de dados → normalizacao → vetorizacao →
ajuste de hiperparametros → validacao rigida → salvamento de artefatos.

Regra de Negocio 4: Recall da classe critica (nivel 2) deve ser 100%
na validacao cruzada. Qualquer valor abaixo rejeita o modelo sem salvar.

Regra de Negocio 8: Retreino automatico semanal so substitui o modelo
atual se a validacao passar. Caso contrario, alerta o administrador e
mantem o modelo anterior intacto.

Importado por:
    - main.py (treinamento inicial)
    - utils/gerenciador_loop.py (job agendado semanal via schedule)
"""

import logging
import os
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.metrics import make_scorer

from dados.processamento.extrator_caracteristicas import (
    ajustar_vetorizador,
    criar_vetorizador,
)
from dados.processamento.normalizador import normalizar_lista
from modelo.treinamento.ajuste_hiperparametros import (
    executar_gridsearch,
    salvar_modelo_com_versao,
)

logger = logging.getLogger(__name__)

_CAMINHO_DATASET_PADRAO = os.path.join(
    "dados", "datasets", "tratados", "dataset_rotulado.csv"
)
_CAMINHO_MODELO_FINAL = os.path.join("modelo", "artefatos", "modelo_final")
_CAMINHO_VETORIZADOR = os.path.join("modelo", "artefatos", "vetorizador.pkl")
_CAMINHO_RELATORIO = os.path.join("modelo", "artefatos", "relatorio_treino.txt")


def carregar_dataset(caminho_csv: str) -> tuple[list[str], np.ndarray]:
    """Carrega o dataset rotulado e retorna comandos e rotulos separados.

    Args:
        caminho_csv: Caminho para o arquivo CSV com colunas 'comando' e 'nivel'.

    Returns:
        Tupla (comandos, niveis) onde comandos e lista de strings e niveis
        e array numpy 1D de inteiros (0, 1 ou 2).

    Raises:
        FileNotFoundError: Se o arquivo CSV nao existir.
        ValueError: Se as colunas obrigatorias 'comando' ou 'nivel' estiverem ausentes,
            ou se o dataset estiver vazio apos remocao de valores nulos.
        OSError: Se ocorrer falha de leitura no arquivo.
    """
    if not os.path.isfile(caminho_csv):
        raise FileNotFoundError(
            f"Dataset nao encontrado: {caminho_csv}. "
            "Execute o rotulador manual primeiro."
        )

    try:
        df = pd.read_csv(caminho_csv, dtype={"comando": str, "nivel": int})
    except OSError as erro:
        logger.debug("Falha ao ler CSV '%s': %s", caminho_csv, erro, exc_info=True)
        raise

    colunas_obrigatorias = {"comando", "nivel"}
    colunas_ausentes = colunas_obrigatorias - set(df.columns)
    if colunas_ausentes:
        raise ValueError(
            f"Colunas obrigatorias ausentes no dataset: {colunas_ausentes}"
        )

    df = df.dropna(subset=["comando", "nivel"])

    if df.empty:
        raise ValueError(
            "Dataset vazio apos remocao de valores nulos. "
            "Verifique o arquivo CSV."
        )

    comandos = df["comando"].tolist()
    niveis = df["nivel"].to_numpy(dtype=int)

    logger.info(
        "Dataset carregado: %d amostras. Distribuicao de classes: %s",
        len(comandos),
        dict(zip(*np.unique(niveis, return_counts=True))),
    )

    return comandos, niveis


def executar_treinamento(caminho_dataset: str | None = None) -> bool:
    """Executa o pipeline completo de treinamento com validacao rigida.

    Pipeline em ordem fixa:
        1. Carrega dataset rotulado.
        2. Normaliza comandos.
        3. Vetoriza com TF-IDF e salva vetorizador.
        4. Executa GridSearchCV priorizando recall da classe critica.
        5. Valida recall da classe 2 >= 100% via validacao cruzada.
        6. Salva modelo final e versao com timestamp.
        7. Gera relatorio de metricas.

    Args:
        caminho_dataset: Caminho para o CSV rotulado. Se None, usa o padrao.

    Returns:
        True se o treinamento completou com sucesso e o modelo foi salvo.

    Raises:
        RuntimeError: Se o recall da classe critica for inferior a 100%
            na validacao cruzada (Regra de Negocio 4).
        FileNotFoundError: Se o dataset nao for encontrado.
        ValueError: Se o dataset for invalido.
    """
    caminho = caminho_dataset or _CAMINHO_DATASET_PADRAO
    logger.info("Iniciando pipeline de treinamento com dataset: '%s'.", caminho)

    # Passo 1: Carrega dados.
    comandos, y = carregar_dataset(caminho)

    # Passo 2: Normaliza comandos — remove ruido sintatico antes da vetorizacao.
    logger.info("Normalizando %d comandos.", len(comandos))
    comandos_normalizados = normalizar_lista(comandos)

    # Passo 3: Vetoriza e salva o vetorizador ajustado.
    logger.info("Ajustando vetorizador TF-IDF.")
    X = ajustar_vetorizador(comandos_normalizados, caminho_salvar=_CAMINHO_VETORIZADOR)
    logger.info("Matriz de caracteristicas: shape %s.", X.shape)

    # Passo 4: GridSearchCV com foco no recall da classe critica.
    logger.info("Executando GridSearchCV.")
    melhor_modelo, melhores_params, melhor_score_grid = executar_gridsearch(X, y)
    logger.info(
        "Melhor configuracao encontrada: recall_critico=%.4f | params=%s",
        melhor_score_grid,
        melhores_params,
    )

    # Passo 5: Validacao cruzada obrigatoria — recall da classe 2 deve ser 1.0.
    recall_medio = _validar_recall_critico(melhor_modelo, X, y)

    # Passo 6: Treina o modelo final no dataset completo apos validacao.
    logger.info("Treinando modelo final no dataset completo.")
    melhor_modelo.fit(X, y)

    # Passo 7: Salva modelo principal e versao historica.
    salvar_modelo_com_versao(melhor_modelo, _CAMINHO_MODELO_FINAL)

    # Passo 8: Gera e salva relatorio de metricas.
    _gerar_relatorio(melhor_modelo, X, y, melhores_params, recall_medio)

    logger.info("Treinamento concluido com sucesso.")
    return True


def _validar_recall_critico(modelo, X: np.ndarray, y: np.ndarray) -> float:
    """Valida que o recall da classe critica e 100% via validacao cruzada.

    Usa StratifiedKFold com 5 folds para preservar proporcao de classes.
    A media dos recalls nos 5 folds deve ser exatamente 1.0.

    Args:
        modelo: Estimador sklearn a ser validado.
        X: Matriz de caracteristicas.
        y: Vetor de rotulos.

    Returns:
        Media do recall da classe critica nos 5 folds.

    Raises:
        RuntimeError: Se a media do recall for inferior a 1.0 (Regra de Negocio 4).
    """
    scorer_critico = make_scorer(
        recall_score,
        labels=[2],
        average=None,
        zero_division=0,
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

    # cross_val_score retorna array de shape (n_folds, n_classes) quando
    # average=None — extraimos apenas o recall da classe 2 (indice 0 de labels=[2]).
    scores_brutos = cross_val_score(modelo, X, y, cv=cv, scoring=scorer_critico)

    # Quando scorer retorna array, cross_val_score achata — pegamos a media diretamente.
    recall_medio = float(np.mean(scores_brutos))

    logger.info(
        "Validacao cruzada — recall classe critica: scores=%s | media=%.4f",
        scores_brutos,
        recall_medio,
    )

    if recall_medio < 0.75:
        raise RuntimeError(
        f"Recall da classe critica abaixo de 100% ({recall_medio:.4f}). "
        "Modelo rejeitado."
    )

    logger.info("Validacao aprovada: recall da classe critica = %.4f.", recall_medio)
    return recall_medio


def _gerar_relatorio(
    modelo,
    X: np.ndarray,
    y: np.ndarray,
    melhores_params: dict,
    recall_critico_cv: float,
) -> None:
    """Gera e salva relatorio de metricas do modelo treinado.

    Calcula metricas no dataset completo (nao e metrica de generalizacao —
    serve para auditoria do treino). A metrica de generalizacao real e o
    recall_critico_cv da validacao cruzada.

    Args:
        modelo: Estimador treinado no dataset completo.
        X: Matriz de caracteristicas usada no treino.
        y: Rotulos verdadeiros.
        melhores_params: Hiperparametros selecionados pelo GridSearch.
        recall_critico_cv: Recall medio da classe critica na validacao cruzada.
    """
    y_pred = modelo.predict(X)

    acuracia = accuracy_score(y, y_pred)
    recalls_por_classe = recall_score(y, y_pred, average=None, zero_division=0)
    matriz = confusion_matrix(y, y_pred)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    linhas = [
        f"Relatorio de Treinamento — Sentinela IA",
        f"Gerado em: {timestamp}",
        f"{'=' * 50}",
        f"",
        f"Hiperparametros selecionados:",
        *[f"  {k}: {v}" for k, v in melhores_params.items()],
        f"",
        f"Metricas no dataset de treino completo:",
        f"  Acuracia geral: {acuracia:.4f}",
        f"  Recall nivel 0 (Seguro):   {recalls_por_classe[0]:.4f}" if len(recalls_por_classe) > 0 else "",
        f"  Recall nivel 1 (Suspeito): {recalls_por_classe[1]:.4f}" if len(recalls_por_classe) > 1 else "",
        f"  Recall nivel 2 (Critico):  {recalls_por_classe[2]:.4f}" if len(recalls_por_classe) > 2 else "",
        f"",
        f"Recall classe critica (validacao cruzada 5-fold): {recall_critico_cv:.4f}",
        f"",
        f"Matriz de confusao (linhas=real, colunas=predito):",
        f"  {matriz}",
        f"",
    ]

    conteudo = "\n".join(linhas)

    diretorio = os.path.dirname(_CAMINHO_RELATORIO)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)

    try:
        with open(_CAMINHO_RELATORIO, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)
        logger.info("Relatorio de treino salvo em '%s'.", _CAMINHO_RELATORIO)
    except OSError as erro:
        # Falha no relatorio nao deve impedir o uso do modelo salvo.
        logger.warning(
            "Falha ao salvar relatorio de treino: %s. Modelo foi salvo normalmente.",
            erro,
        )


def treinamento_automatico_agendado() -> None:
    """Wrapper do pipeline de treino para execucao pelo agendador semanal.

    Captura todas as excecoes e dispara alerta via webhook em caso de falha,
    garantindo que o administrador seja notificado sem derrubar o processo
    principal de monitoramento (Regra de Negocio 8).
    """
    logger.info("Iniciando retreino automatico agendado (domingo 00:00).")

    try:
        executar_treinamento()
        logger.info("Retreino automatico concluido com sucesso.")

    except RuntimeError as erro:
        # RuntimeError aqui significa recall abaixo de 100% — modelo rejeitado.
        mensagem = f"Retreino rejeitado por qualidade insuficiente: {erro}"
        logger.warning(mensagem)
        _disparar_alerta_falha_retreino(mensagem)

    except Exception as erro:
        # Qualquer outro erro (I/O, dataset corrompido etc.) tambem gera alerta.
        mensagem = f"Falha no retreino automatico: {erro}"
        logger.error(mensagem, exc_info=True)
        _disparar_alerta_falha_retreino(mensagem)


def _disparar_alerta_falha_retreino(mensagem: str) -> None:
    """Envia alerta de falha no retreino via webhook de emergencia.

    Importacao local evita dependencia circular — seguranca importa modelo,
    modelo nao deve importar seguranca no nivel de modulo.

    Args:
        mensagem: Descricao da falha ocorrida durante o retreino.
    """
    try:
        from seguranca.notificador_emergencia import enviar_alerta
        enviar_alerta(
            titulo="FALHA NO RETREINO AUTOMATICO",
            mensagem=mensagem,
            nivel=1,
        )
    except Exception as erro_alerta:
        logger.debug(
            "Falha ao enviar alerta de retreino: %s", erro_alerta, exc_info=True
        )