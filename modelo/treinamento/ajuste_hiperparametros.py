"""
Ajuste de hiperparametros do classificador Random Forest para o Sentinela IA.

Prioriza o recall da classe critica (nivel 2) acima de qualquer outra
metrica — conforme Regra de Negocio 4: zero falsos negativos e a meta,
aceitando ate 5% de falsos positivos para garanti-la.

Importado por:
    - modelo/treinamento/treinador.py (pipeline completo de treino)
"""

import logging
import os
from datetime import datetime

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import make_scorer, recall_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold

logger = logging.getLogger(__name__)

_CAMINHO_VERSOES = os.path.join("modelo", "artefatos", "versoes")

# Grid fixo de hiperparametros — valores escolhidos para cobrir amplitude
# de complexidade sem explodir o tempo de busca (3x3x3x2 = 54 combinacoes
# x 5 folds = 270 fits no total).
_PARAM_GRID: dict = {
    "n_estimators": [50, 100, 200],
    "max_depth": [None, 10, 20],
    "min_samples_split": [2, 5, 10],
    # 'balanced' compensa datasets com poucas amostras criticas —
    # relevante pois comandos maliciosos sao naturalmente minoritarios.
    "class_weight": [None, "balanced"],
}


def executar_gridsearch(
    X: np.ndarray,
    y: np.ndarray,
) -> tuple[RandomForestClassifier, dict, float]:
    """Busca os melhores hiperparametros priorizando recall da classe critica.

    Usa StratifiedKFold para garantir proporcao de classes em cada fold —
    essencial quando a classe critica (nivel 2) e minoritaria no dataset.
    O scorer personalizado avalia apenas o recall da classe 2, ignorando
    as demais, conforme Regra de Negocio 4.

    Args:
        X: Matriz de caracteristicas (n_amostras x n_features). Aceita
            array numpy denso ou matriz esparsa scipy.
        y: Vetor de rotulos 1D com valores inteiros 0, 1 ou 2.

    Returns:
        Tupla contendo:
            - Melhor estimador RandomForestClassifier ja ajustado.
            - Dicionario com os melhores hiperparametros encontrados.
            - Melhor score de recall da classe critica (float entre 0.0 e 1.0).

    Raises:
        ValueError: Se X e y tiverem numero de amostras incompativel,
            ou se a classe 2 nao estiver presente em y.
    """
    _validar_entrada(X, y)

    classificador_base = RandomForestClassifier(random_state=42)

    cv_estratificado = StratifiedKFold(
        n_splits=5,
        shuffle=True,
        random_state=42,
    )

    # labels=[2] restringe o calculo do recall exclusivamente a classe critica.
    # average=None retorna array — GridSearchCV usa o valor escalar, entao
    # wrappamos com _scorer_recall_critico para extrair o elemento correto.
    scorer_personalizado = make_scorer(_scorer_recall_critico)

    grid = GridSearchCV(
        estimator=classificador_base,
        param_grid=_PARAM_GRID,
        scoring=scorer_personalizado,
        cv=cv_estratificado,
        n_jobs=-1,      # Usa todos os nucleos disponíveis.
        verbose=1,      # Exibe progresso no terminal durante o fit.
        refit=True,     # Retreina o melhor modelo no dataset completo.
        error_score=0.0,  # Em caso de falha num fold, score = 0 (nao ignora).
    )

    logger.info(
        "Iniciando GridSearchCV: %d combinacoes x 5 folds = %d fits.",
        _calcular_total_combinacoes(),
        _calcular_total_combinacoes() * 5,
    )

    grid.fit(X, y)

    melhor_score: float = float(grid.best_score_)
    logger.info(
        "GridSearch concluido. Melhor recall classe critica: %.4f | Params: %s",
        melhor_score,
        grid.best_params_,
    )

    if melhor_score < 0.95:
        logger.warning(
            "Recall da classe critica abaixo de 0.95 (%.4f). "
            "O treinador deve avaliar se o modelo sera aceito.",
            melhor_score,
        )

    return grid.best_estimator_, grid.best_params_, melhor_score


def _scorer_recall_critico(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Scorer customizado que retorna o recall exclusivo da classe critica (nivel 2).

    make_scorer nao suporta diretamente average=None com labels=[2] em
    configuracoes de scoring do GridSearchCV. Esta funcao wrapper extrai
    o valor escalar correto para que o GridSearch possa comparar os folds.

    Args:
        y_true: Rotulos verdadeiros do fold.
        y_pred: Predicoes do modelo no fold.

    Returns:
        Recall da classe 2 como float escalar. Retorna 0.0 se a classe 2
        nao estiver presente em y_true (fold sem amostras criticas).
    """
    # labels=[2] e zero_division=0 evitam excecao quando o fold nao
    # contem amostras da classe critica (pode ocorrer com datasets pequenos).
    scores = recall_score(
        y_true,
        y_pred,
        labels=[2],
        average=None,
        zero_division=0,
    )
    # scores e array com um elemento (recall da classe 2).
    return float(scores[0]) if len(scores) > 0 else 0.0


def _validar_entrada(X: np.ndarray, y: np.ndarray) -> None:
    """Valida compatibilidade de X e y e presenca da classe critica.

    Args:
        X: Matriz de caracteristicas.
        y: Vetor de rotulos.

    Raises:
        ValueError: Se numero de amostras for incompativel ou classe 2 ausente.
    """
    n_amostras_X = X.shape[0]
    n_amostras_y = len(y)

    if n_amostras_X != n_amostras_y:
        raise ValueError(
            f"X tem {n_amostras_X} amostras mas y tem {n_amostras_y}. "
            "Os tamanhos devem ser identicos."
        )

    classes_presentes = set(np.unique(y))
    if 2 not in classes_presentes:
        raise ValueError(
            "A classe critica (nivel 2) nao esta presente em y. "
            "O dataset deve conter ao menos um exemplo de comando critico."
        )


def _calcular_total_combinacoes() -> int:
    """Calcula o numero total de combinacoes do grid para log informativo.

    Returns:
        Produto do numero de valores de cada hiperparametro no grid.
    """
    total = 1
    for valores in _PARAM_GRID.values():
        total *= len(valores)
    return total


def salvar_modelo_com_versao(
    modelo: RandomForestClassifier,
    caminho_base: str,
) -> tuple[str, str]:
    """Salva o modelo no caminho principal e em versao com timestamp.

    Mantém dois artefatos:
        1. caminho_base.pkl — versao atual, sobrescrita a cada retreino.
        2. versoes/modelo_final_YYYYMMDD_HHMM.pkl — historico de versoes.

    Args:
        modelo: Estimador RandomForestClassifier ja treinado.
        caminho_base: Caminho sem extensao (ex: 'modelo/artefatos/modelo_final').

    Returns:
        Tupla (caminho_principal, caminho_versionado) com os caminhos salvos.

    Raises:
        OSError: Se nao for possivel criar os diretorios ou escrever os arquivos.
    """
    caminho_principal = f"{caminho_base}.pkl"
    diretorio_principal = os.path.dirname(caminho_principal)

    if diretorio_principal:
        os.makedirs(diretorio_principal, exist_ok=True)

    os.makedirs(_CAMINHO_VERSOES, exist_ok=True)

    try:
        joblib.dump(modelo, caminho_principal)
        logger.info("Modelo salvo em '%s'.", caminho_principal)
    except OSError as erro:
        logger.debug(
            "Falha ao salvar modelo em '%s': %s",
            caminho_principal,
            erro,
            exc_info=True,
        )
        raise

    # Versao com timestamp — garante que nenhum retreino sobrescreva o historico.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    nome_base = os.path.basename(caminho_base)
    nome_versionado = f"{nome_base}_{timestamp}.pkl"
    caminho_versionado = os.path.join(_CAMINHO_VERSOES, nome_versionado)

    try:
        joblib.dump(modelo, caminho_versionado)
        logger.info("Versao do modelo salva em '%s'.", caminho_versionado)
    except OSError as erro:
        # Falha no versionamento nao deve impedir o uso do modelo principal.
        logger.warning(
            "Falha ao salvar versao historica do modelo: %s. "
            "O modelo principal foi salvo normalmente.",
            erro,
        )

    return caminho_principal, caminho_versionado


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Exemplo de uso para testes manuais durante desenvolvimento.
    # Em producao, este bloco nunca e executado — o treinador.py orquestra o fluxo.
    try:
        import pandas as pd
        from dados.processamento.extrator_caracteristicas import ajustar_vetorizador
        from dados.processamento.normalizador import normalizar_lista

        caminho_dataset = os.path.join(
            "dados", "datasets", "tratados", "dataset_rotulado.csv"
        )

        if not os.path.isfile(caminho_dataset):
            print(f"Dataset nao encontrado: {caminho_dataset}")
            sys.exit(1)

        df = pd.read_csv(caminho_dataset)
        comandos_normalizados = normalizar_lista(df["comando"].tolist())
        X = ajustar_vetorizador(comandos_normalizados)
        y = df["nivel"].to_numpy()

        melhor_modelo, melhores_params, melhor_score = executar_gridsearch(X, y)

        print("\n--- Resultado do GridSearch ---")
        print(f"Melhor recall classe critica: {melhor_score:.4f}")
        print(f"Melhores parametros: {melhores_params}")

    except ImportError as erro:
        print(f"Dependencia nao instalada: {erro}")
        sys.exit(1)
    except Exception as erro:
        logger.error("Erro no teste manual: %s", erro, exc_info=True)
        sys.exit(1)