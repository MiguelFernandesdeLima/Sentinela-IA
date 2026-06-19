"""
Inferencia em tempo real para classificacao de comandos por nivel de risco.

Carrega os artefatos treinados (modelo + vetorizador) uma unica vez no
import e os mantém em cache de modulo para garantir latencia minima nas
predicoes — requisito da Regra de Negocio 2 (timeout de 50ms).

Importado por:
    - monitoramento/analisador_tempo_real.py (predicao por comando)
    - utils/gerenciador_loop.py (recarregamento apos retreino automatico)
"""

import logging
import os

import joblib
import numpy as np
from sklearn.base import ClassifierMixin
from sklearn.feature_extraction.text import TfidfVectorizer

logger = logging.getLogger(__name__)

_CAMINHO_MODELO = os.path.join("modelo", "artefatos", "modelo_final.pkl")
_CAMINHO_VETORIZADOR = os.path.join("modelo", "artefatos", "vetorizador.pkl")

# Cache de modulo — carregados no import para eliminar I/O por predicao.
# Inicializados como None; preenchidos por _inicializar_cache() abaixo.
_modelo: ClassifierMixin | None = None
_vetorizador: TfidfVectorizer | None = None


def carregar_modelo(caminho: str = _CAMINHO_MODELO) -> ClassifierMixin:
    """Carrega o modelo treinado a partir do arquivo .pkl.

    Args:
        caminho: Caminho do artefato serializado. Padrao: modelo/artefatos/modelo_final.pkl.

    Returns:
        Objeto classificador scikit-learn previamente treinado.

    Raises:
        FileNotFoundError: Se o arquivo nao existir no caminho informado.
        OSError: Se ocorrer falha de leitura no arquivo.
    """
    if not os.path.isfile(caminho):
        raise FileNotFoundError(
            "Modelo nao encontrado. Execute o treinamento primeiro."
        )

    try:
        modelo = joblib.load(caminho)
        logger.info("Modelo carregado de '%s'.", caminho)
        return modelo
    except OSError as erro:
        logger.debug(
            "Falha ao carregar modelo de '%s': %s", caminho, erro, exc_info=True
        )
        raise


def carregar_vetorizador(caminho: str = _CAMINHO_VETORIZADOR) -> TfidfVectorizer:
    """Carrega o vetorizador ajustado a partir do arquivo .pkl.

    Args:
        caminho: Caminho do artefato serializado. Padrao: modelo/artefatos/vetorizador.pkl.

    Returns:
        TfidfVectorizer previamente ajustado ao dataset de treino.

    Raises:
        FileNotFoundError: Se o arquivo nao existir no caminho informado.
        OSError: Se ocorrer falha de leitura no arquivo.
    """
    if not os.path.isfile(caminho):
        raise FileNotFoundError(
            "Vetorizador nao encontrado. Execute o treinamento primeiro."
        )

    try:
        vetorizador = joblib.load(caminho)
        logger.info("Vetorizador carregado de '%s'.", caminho)
        return vetorizador
    except OSError as erro:
        logger.debug(
            "Falha ao carregar vetorizador de '%s': %s", caminho, erro, exc_info=True
        )
        raise


def classificar(comando_texto: str) -> int:
    """Prediz o nivel de risco de um comando normalizado.

    Aplica a transformacao TF-IDF e passa o vetor resultante para o
    modelo. Assume que o comando ja foi normalizado pelo normalizador.py
    antes de chegar aqui — nao aplica normalizacao internamente para
    manter separacao de responsabilidades.

    Args:
        comando_texto: Comando normalizado em string, pronto para vetorizacao.

    Returns:
        Nivel de risco predito como inteiro: 0 (Seguro), 1 (Suspeito) ou 2 (Critico).

    Raises:
        RuntimeError: Se modelo ou vetorizador nao estiverem carregados em cache.
        ValueError: Se comando_texto for uma string vazia.
    """
    if not comando_texto or not comando_texto.strip():
        raise ValueError("comando_texto nao pode ser uma string vazia.")

    if _modelo is None or _vetorizador is None:
        raise RuntimeError(
            "Modelo ou vetorizador nao carregados. "
            "Verifique se os artefatos existem e se _inicializar_cache() foi executado."
        )

    vetor = _vetorizador.transform([comando_texto])
    predicao = _modelo.predict(vetor)

    # predict() retorna array — extraimos o primeiro (e unico) elemento.
    nivel: int = int(predicao[0])
    logger.debug("Comando classificado como nivel %d: '%s'", nivel, comando_texto)
    return nivel


def recarregar_modelo() -> None:
    """Recarrega ambos os artefatos do disco e atualiza o cache de modulo.

    Chamada pelo job de retreino automatico (Regra de Negocio 8) para
    substituir o modelo em execucao sem reiniciar o processo. A atualizacao
    do cache e atomica — em caso de falha no carregamento de qualquer
    artefato, o cache anterior e preservado.

    Raises:
        FileNotFoundError: Se qualquer artefato nao for encontrado.
        OSError: Se ocorrer falha de leitura em qualquer arquivo.
    """
    global _modelo, _vetorizador

    # Carrega os dois antes de atualizar o cache para garantir que o
    # sistema nao fique com modelo novo + vetorizador antigo em caso de
    # falha parcial — inconsistencia entre os dois artefatos causa predicoes erradas.
    novo_modelo = carregar_modelo()
    novo_vetorizador = carregar_vetorizador()

    _modelo = novo_modelo
    _vetorizador = novo_vetorizador
    logger.info("Cache de modelo e vetorizador atualizado com sucesso.")


def _inicializar_cache() -> None:
    """Carrega modelo e vetorizador no cache de modulo durante o import.

    Falhas aqui sao logadas mas nao levantam excecao — o main.py valida
    a existencia dos artefatos antes de importar este modulo (Regra de
    Negocio 7 — Fail-Fast), entao uma falha aqui indica corrupcao do
    arquivo, nao ausencia. O sistema reportara RuntimeError na primeira
    chamada a classificar() se o cache estiver vazio.
    """
    global _modelo, _vetorizador

    try:
        _modelo = carregar_modelo()
        _vetorizador = carregar_vetorizador()
    except FileNotFoundError as erro:
        # Esperado em ambiente de desenvolvimento antes do primeiro treino.
        logger.warning(
            "Artefatos nao encontrados no import do classificador: %s", erro
        )
    except OSError as erro:
        logger.error(
            "Falha ao inicializar cache do classificador: %s", erro, exc_info=True
        )


# Inicializa o cache automaticamente no import do modulo.
_inicializar_cache()