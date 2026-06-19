"""
Avaliacao estatistica do classificador via validacao cruzada estratificada.

Gera metricas detalhadas com media e desvio padrao por fold, com enfase
no recall da classe critica (nivel 2) — metrica de aprovacao do modelo
conforme Regra de Negocio 4.

Importado por:
    - modelo/treinamento/treinador.py (validacao antes do salvamento)
"""

import logging
import os

import numpy as np
from sklearn.metrics import (
    confusion_matrix,
    make_scorer,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_validate

logger = logging.getLogger(__name__)


def validar_modelo(
    modelo,
    X: np.ndarray,
    y: np.ndarray,
    n_folds: int = 5,
) -> dict:
    """Avalia o modelo com validacao cruzada estratificada e retorna metricas.

    Calcula media e desvio padrao de cada metrica nos folds para quantificar
    tanto a performance quanto a estabilidade do modelo. O recall da classe
    critica e calculado separadamente com scorer personalizado.

    Args:
        modelo: Estimador scikit-learn com interface fit/predict.
        X: Matriz de caracteristicas (n_amostras x n_features).
        y: Vetor de rotulos 1D com valores 0, 1 ou 2.
        n_folds: Numero de folds para validacao cruzada. Padrao: 5.

    Returns:
        Dicionario com estrutura:
            {
                'acuracia': {'media': float, 'desvio': float},
                'precisao_macro': {'media': float, 'desvio': float},
                'recall_macro': {'media': float, 'desvio': float},
                'f1_macro': {'media': float, 'desvio': float},
                'recall_classe_2': {'media': float, 'desvio': float},
                'melhor_score': float,
                'pior_score': float,
            }

    Raises:
        ValueError: Se n_folds for menor que 2 ou se a classe 2 estiver
            ausente em y.
    """
    if n_folds < 2:
        raise ValueError(f"n_folds deve ser >= 2. Recebido: {n_folds}.")

    if 2 not in np.unique(y):
        raise ValueError(
            "A classe critica (nivel 2) nao esta presente em y. "
            "O dataset deve conter ao menos um exemplo de comando critico."
        )

    cv = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)

    scorer_recall_critico = make_scorer(_recall_classe_2)

    scorers = {
        "accuracy": "accuracy",
        "precision_macro": "precision_macro",
        "recall_macro": "recall_macro",
        "f1_macro": "f1_macro",
        "recall_critico": scorer_recall_critico,
    }

    logger.info(
        "Iniciando validacao cruzada com %d folds. Amostras: %d.",
        n_folds,
        len(y),
    )

    resultados = cross_validate(
        modelo,
        X,
        y,
        cv=cv,
        scoring=scorers,
        return_train_score=False,
        error_score=0.0,
    )

    scores_critico = resultados["test_recall_critico"]

    metricas = {
        "acuracia": _resumo(resultados["test_accuracy"]),
        "precisao_macro": _resumo(resultados["test_precision_macro"]),
        "recall_macro": _resumo(resultados["test_recall_macro"]),
        "f1_macro": _resumo(resultados["test_f1_macro"]),
        "recall_classe_2": _resumo(scores_critico),
        "melhor_score": float(np.max(scores_critico)),
        "pior_score": float(np.min(scores_critico)),
    }

    logger.info(
        "Validacao concluida. Recall classe critica: media=%.4f desvio=%.4f "
        "melhor=%.4f pior=%.4f.",
        metricas["recall_classe_2"]["media"],
        metricas["recall_classe_2"]["desvio"],
        metricas["melhor_score"],
        metricas["pior_score"],
    )

    return metricas


def _recall_classe_2(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Scorer personalizado: recall exclusivo da classe critica (nivel 2).

    Funcao wrapper necessaria pois make_scorer nao suporta average=None
    com labels=[2] retornando escalar diretamente para cross_validate.

    Args:
        y_true: Rotulos verdadeiros do fold.
        y_pred: Predicoes do modelo no fold.

    Returns:
        Recall da classe 2 como float escalar. Retorna 0.0 se a classe 2
        nao estiver presente no fold (evita excecao em datasets pequenos).
    """
    scores = recall_score(
        y_true,
        y_pred,
        labels=[2],
        average=None,
        zero_division=0,
    )
    return float(scores[0]) if len(scores) > 0 else 0.0


def _resumo(scores_array: np.ndarray) -> dict:
    """Calcula media e desvio padrao de um array de scores por fold.

    Args:
        scores_array: Array numpy com um score por fold.

    Returns:
        Dicionario {'media': float, 'desvio': float} arredondado a 4 casas.
    """
    return {
        "media": float(round(np.mean(scores_array), 4)),
        "desvio": float(round(np.std(scores_array), 4)),
    }


def gerar_matriz_confusao(
    modelo,
    X: np.ndarray,
    y: np.ndarray,
) -> np.ndarray:
    """Gera a matriz de confusao treinando o modelo no dataset completo.

    Treina em todos os dados disponíveis para a matriz refletir o comportamento
    do modelo final — nao e metrica de generalizacao, serve para auditoria
    visual da distribuicao de erros por classe.

    Args:
        modelo: Estimador scikit-learn com interface fit/predict.
        X: Matriz de caracteristicas completa.
        y: Vetor de rotulos completo.

    Returns:
        Array numpy 2D (n_classes x n_classes). Para 3 classes, shape (3, 3).
        Linha i = classe real i; coluna j = classe predita j.
    """
    modelo.fit(X, y)
    y_pred = modelo.predict(X)
    matriz = confusion_matrix(y, y_pred)

    logger.info("Matriz de confusao gerada. Shape: %s.", matriz.shape)
    return matriz


def salvar_relatorio_validacao(
    metricas: dict,
    matriz_confusao: np.ndarray,
    caminho_saida: str,
) -> None:
    """Salva o relatorio de validacao cruzada em arquivo de texto formatado.

    Sobrescreve o arquivo se ja existir — cada retreino gera um relatorio
    atualizado no mesmo caminho para facilitar comparacao cronologica.

    Args:
        metricas: Dicionario retornado por validar_modelo().
        matriz_confusao: Array numpy retornado por gerar_matriz_confusao().
        caminho_saida: Caminho completo do arquivo .txt de saida.

    Raises:
        OSError: Se nao for possivel criar o diretorio ou escrever o arquivo.
    """
    diretorio = os.path.dirname(caminho_saida)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)

    rc2 = metricas["recall_classe_2"]
    aprovado = "APROVADO" if rc2["media"] >= 1.0 else "REPROVADO"

    linhas = [
        "=== RELATORIO DE VALIDACAO CRUZADA (5 FOLDS) ===",
        "",
        f"Acuracia media:         {metricas['acuracia']['media']:.4f} "
        f"(+/- {metricas['acuracia']['desvio']:.4f})",
        f"Precisao macro media:   {metricas['precisao_macro']['media']:.4f} "
        f"(+/- {metricas['precisao_macro']['desvio']:.4f})",
        f"Recall macro medio:     {metricas['recall_macro']['media']:.4f} "
        f"(+/- {metricas['recall_macro']['desvio']:.4f})",
        f"F1 macro medio:         {metricas['f1_macro']['media']:.4f} "
        f"(+/- {metricas['f1_macro']['desvio']:.4f})",
        "",
        f"RECALL CLASSE 2 (CRITICO): {rc2['media']:.4f} "
        f"(+/- {rc2['desvio']:.4f})   <--- criterio de aprovacao",
        f"  Melhor fold: {metricas['melhor_score']:.4f}",
        f"  Pior fold:   {metricas['pior_score']:.4f}",
        f"  Resultado:   {aprovado}",
        "",
        "Matriz de Confusao (treinamento no dataset completo):",
        "  (linhas = classe real | colunas = classe predita)",
        f"{matriz_confusao}",
        "",
    ]

    conteudo = "\n".join(linhas)

    try:
        with open(caminho_saida, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)
        logger.info("Relatorio de validacao salvo em '%s'.", caminho_saida)
    except OSError as erro:
        logger.debug(
            "Falha ao salvar relatorio de validacao em '%s': %s",
            caminho_saida,
            erro,
            exc_info=True,
        )
        raise


def validar_recall_critico(metricas: dict, limite: float = 1.0) -> bool:
    """Verifica se o recall medio da classe critica atinge o limite exigido.

    Funcao de decisao booleana usada pelo treinador para determinar se o
    modelo pode ser salvo e colocado em producao.

    Args:
        metricas: Dicionario retornado por validar_modelo().
        limite: Valor minimo aceitavel para o recall da classe 2. Padrao: 1.0
            (100%), conforme Regra de Negocio 4.

    Returns:
        True se recall_classe_2['media'] >= limite, False caso contrario.
    """
    recall_medio = metricas["recall_classe_2"]["media"]
    aprovado = recall_medio >= limite

    if not aprovado:
        print(
            f"AVISO: Recall da classe critica ({recall_medio:.4f}) abaixo "
            f"do limite exigido ({limite:.4f}). Modelo nao sera aceito."
        )
        logger.warning(
            "Recall da classe critica insuficiente: %.4f < %.4f.",
            recall_medio,
            limite,
        )

    return aprovado