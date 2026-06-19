"""
Extracao de caracteristicas para o pipeline de ML do Sentinela IA.

Transforma comandos em texto em vetores numericos usando TF-IDF com
n-gramas de caracteres. A escolha de analyzer='char' e intencional:
n-gramas de caracteres capturam padroes de ofuscacao (ex: 'r''m' no
lugar de 'rm') que n-gramas de palavras ignorariam.

Este modulo e importado por:
    - modelo/treinamento/treinador.py (fase de ajuste e treino)
    - modelo/inferencia/classificador.py (fase de predicao)
"""

import logging
import os

import joblib
import numpy as np
from scipy.sparse import spmatrix
from sklearn.feature_extraction.text import TfidfVectorizer

logger = logging.getLogger(__name__)

# Caminho padrao do artefato — centralizado aqui para consistencia entre
# ajuste e carregamento. Pode ser sobrescrito via argumento nas funcoes.
_CAMINHO_VETORIZADOR_PADRAO = os.path.join(
    "modelo", "artefatos", "vetorizador.pkl"
)

# Instancia em modulo para reaproveitamento entre chamadas de
# transformar_comando() sem recarregar o arquivo a cada predicao.
_vetorizador_em_memoria: TfidfVectorizer | None = None


def criar_vetorizador() -> TfidfVectorizer:
    """Instancia um TfidfVectorizer com os parametros fixos do projeto.

    Parametros escolhidos com base na Regra de Negocio 4 (prioridade ao
    recall da classe critica): n-gramas de caracteres (2-4) capturam
    ofuscacoes e variantes sintaticas que n-gramas de palavras ignoram,
    reduzindo falsos negativos em comandos maliciosos camuflados.

    Returns:
        TfidfVectorizer configurado, ainda nao ajustado aos dados.
    """
    return TfidfVectorizer(
        lowercase=True,       # Normaliza 'RM' e 'rm' como o mesmo token.
        analyzer="char",      # N-gramas de caracteres — captura ofuscacoes.
        ngram_range=(2, 4),   # De bigramas a 4-gramas de caracteres.
        max_features=5000,    # Limita dimensionalidade para controlar memoria.
    )


def ajustar_vetorizador(
    lista_comandos: list[str],
    caminho_salvar: str | None = None,
) -> spmatrix:
    """Ajusta o vetorizador aos dados e retorna a matriz esparsa resultante.

    Chama fit_transform() nos comandos fornecidos e, opcionalmente, persiste
    o vetorizador ajustado em disco. O vetorizador ajustado e armazenado em
    _vetorizador_em_memoria para reaproveitamento imediato em predicoes.

    Args:
        lista_comandos: Comandos do dataset tratado para ajuste do vocabulario.
        caminho_salvar: Caminho para salvar o vetorizador ajustado via joblib.
            Se None, o vetorizador nao e persistido — util em testes.

    Returns:
        Matriz esparsa (n_amostras x max_features) com os valores TF-IDF.

    Raises:
        ValueError: Se lista_comandos estiver vazia.
    """
    global _vetorizador_em_memoria

    if not lista_comandos:
        raise ValueError(
            "lista_comandos nao pode ser vazia para ajuste do vetorizador."
        )

    vetorizador = criar_vetorizador()
    matriz = vetorizador.fit_transform(lista_comandos)
    _vetorizador_em_memoria = vetorizador

    logger.info(
        "Vetorizador ajustado: %d amostras, %d caracteristicas.",
        matriz.shape[0],
        matriz.shape[1],
    )

    if caminho_salvar:
        salvar_vetorizador(vetorizador, caminho_salvar)

    return matriz


def transformar_comando(comando_texto: str) -> np.ndarray:
    """Transforma um unico comando em vetor numerico para predicao.

    Usa o vetorizador em memoria (carregado via ajustar_vetorizador ou
    carregar_vetorizador). Retorna array 1D denso para compatibilidade
    com o classificador scikit-learn, que espera shape (1, n_features).

    Args:
        comando_texto: Comando bruto em string a ser vetorizado.

    Returns:
        Array numpy 2D de shape (1, n_features) com valores TF-IDF.

    Raises:
        RuntimeError: Se o vetorizador nao estiver carregado em memoria.
        ValueError: Se comando_texto for uma string vazia.
    """
    global _vetorizador_em_memoria

    if not comando_texto or not comando_texto.strip():
        raise ValueError("comando_texto nao pode ser uma string vazia.")

    if _vetorizador_em_memoria is None:
        # Tenta carregar automaticamente antes de falhar — facilita uso
        # no classificador sem exigir chamada explicita de carregamento.
        logger.debug(
            "Vetorizador nao em memoria. Tentando carregar do disco."
        )
        _vetorizador_em_memoria = carregar_vetorizador()

    vetor_esparso = _vetorizador_em_memoria.transform([comando_texto])
    return vetor_esparso.toarray()


def carregar_vetorizador(
    caminho: str = _CAMINHO_VETORIZADOR_PADRAO,
) -> TfidfVectorizer:
    """Carrega o vetorizador ajustado a partir do arquivo .pkl.

    Atualiza _vetorizador_em_memoria para que transformar_comando()
    possa ser chamada diretamente apos o carregamento.

    Args:
        caminho: Caminho do arquivo .pkl. Padrao: modelo/artefatos/vetorizador.pkl.

    Returns:
        TfidfVectorizer previamente ajustado e serializado.

    Raises:
        FileNotFoundError: Se o arquivo nao existir no caminho informado.
        OSError: Se ocorrer falha de leitura no arquivo.
    """
    global _vetorizador_em_memoria

    if not os.path.isfile(caminho):
        raise FileNotFoundError(
            f"Vetorizador nao encontrado: {caminho}. "
            "Execute o treinamento primeiro."
        )

    try:
        vetorizador: TfidfVectorizer = joblib.load(caminho)
        _vetorizador_em_memoria = vetorizador
        logger.info("Vetorizador carregado de '%s'.", caminho)
        return vetorizador
    except OSError as erro:
        logger.debug(
            "Falha ao carregar vetorizador de '%s': %s",
            caminho,
            erro,
            exc_info=True,
        )
        raise


def salvar_vetorizador(
    vetorizador: TfidfVectorizer,
    caminho: str = _CAMINHO_VETORIZADOR_PADRAO,
) -> None:
    """Persiste o vetorizador ajustado em disco via joblib.

    Cria o diretorio de destino automaticamente se nao existir.
    joblib e preferido ao pickle para arrays numpy densos/esparsos
    por ser mais eficiente em objetos com grandes estruturas numpy.

    Args:
        vetorizador: Instancia de TfidfVectorizer ja ajustada aos dados.
        caminho: Caminho de destino do arquivo .pkl.

    Raises:
        OSError: Se nao for possivel criar o diretorio ou escrever o arquivo.
    """
    diretorio = os.path.dirname(caminho)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)

    try:
        joblib.dump(vetorizador, caminho)
        logger.info("Vetorizador salvo em '%s'.", caminho)
    except OSError as erro:
        logger.debug(
            "Falha ao salvar vetorizador em '%s': %s",
            caminho,
            erro,
            exc_info=True,
        )
        raise