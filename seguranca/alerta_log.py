"""
Registro estruturado de eventos do Sentinela IA com anonimizacao de credenciais.

Aplica anonimizacao de senhas e tokens antes de qualquer escrita em disco
(Regra de Negocio 9) e mantem rotacao por tamanho com 30 arquivos de backup
(Regra de Negocio 5).

Importado por:
    - monitoramento/analisador_tempo_real.py (registrar cada evento analisado)
    - modelo/treinamento/treinador.py (registrar falhas de retreino)
"""

import logging
import logging.handlers
import re
from logging import LogRecord

from config import configuracoes

# Logger global reutilizado em todas as chamadas de registrar_evento().
# Inicializado como None; preenchido por configurar_logger().
_logger: logging.Logger | None = None

# ---------------------------------------------------------------------------
# Padroes de credenciais — compilados no import para latencia minima.
# Cobrem os casos mais comuns de vazamento acidental em comandos de terminal.
# ---------------------------------------------------------------------------
_PADROES_CREDENCIAIS: list[tuple[re.Pattern, str]] = [
    # password=valor, passwd=valor, senha=valor (com = ou :)
    (
        re.compile(r"(?i)(password|passwd|senha)\s*[=:]\s*\S+"),
        r"\1=***",
    ),
    # -p valor (flag de senha do mysql, psql, ssh etc.)
    (
        re.compile(r"(?i)(-p\s*)\S+"),
        r"\1***",
    ),
    # token=valor, api_key=valor, secret=valor
    (
        re.compile(r"(?i)(token|api_key|secret)\s*[=:]\s*\S+"),
        r"\1=***",
    ),
    # Credenciais em URLs: http://user:senha@host → http://user:***@host
    (
        re.compile(r"(?i)(https?://[^:]+:)[^@\s]+(@[^\s]+)"),
        r"\1***\2",
    ),
]


class _FiltroAnonimizacao(logging.Filter):
    """Filtro de log que anonimiza credenciais no campo 'comando' antes de gravar.

    Aplicado ao handler via addFilter() para garantir que nenhum registro
    com senha em texto puro chegue ao arquivo de log, independente de qual
    modulo chamou registrar_evento().
    """

    def filter(self, record: LogRecord) -> bool:
        """Anonimiza o campo 'comando' do registro antes da gravacao.

        Args:
            record: Registro de log a ser filtrado.

        Returns:
            True sempre — o filtro nao descarta registros, apenas modifica
            o campo 'comando' in-place.
        """
        if hasattr(record, "comando"):
            record.comando = anonimizar_credenciais(str(record.comando))
        return True


def configurar_logger() -> None:
    """Configura o logger de eventos do Sentinela IA com rotacao por tamanho.

    Deve ser chamada uma unica vez pelo main.py na inicializacao do sistema.
    Configura rotacao por tamanho (10MB por arquivo, 30 backups) e aplica
    o filtro de anonimizacao em todas as escritas.

    Raises:
        OSError: Se nao for possivel criar ou abrir o arquivo de log no
            caminho definido em LOG_PATH.
    """
    global _logger

    logger = logging.getLogger("sentinela_ia.eventos")
    logger.setLevel(logging.INFO)

    # Evita adicionar handlers duplicados em chamadas multiplas (ex: testes).
    if logger.handlers:
        _logger = logger
        return

    handler = logging.handlers.RotatingFileHandler(
        filename=configuracoes.LOG_PATH,
        maxBytes=10 * 1024 * 1024,  # 10MB por arquivo antes de rotacionar.
        backupCount=30,              # 30 arquivos = ~30 dias (Regra de Negocio 5).
        encoding="utf-8",
    )

    # Formato rigido conforme especificacao — campos extras via LogRecord.
    formato = logging.Formatter(
        fmt=(
            "%(asctime)s | USUARIO: %(usuario)s | COMANDO: %(comando)s "
            "| NIVEL: %(nivel)d | ACAO: %(acao)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formato)

    # Filtro de anonimizacao aplicado ao handler, nao ao logger, para que
    # outros handlers (ex: StreamHandler de desenvolvimento) tambem recebam
    # os registros anonimizados.
    handler.addFilter(_FiltroAnonimizacao())
    logger.addHandler(handler)

    # Evita propagacao para o logger raiz — registros de eventos nao devem
    # aparecer misturados com logs de debug do sistema no terminal.
    logger.propagate = False

    _logger = logger
    logging.getLogger(__name__).info(
        "Logger de eventos configurado. Log: '%s'.", configuracoes.LOG_PATH
    )


def anonimizar_credenciais(comando: str) -> str:
    """Substitui valores sensiveis em comandos por marcador ***.

    Aplicada antes de qualquer escrita em log (Regra de Negocio 9).
    Os padroes cobrem as formas mais comuns de credenciais em comandos
    de terminal — nao e exaustiva, mas cobre os vetores mais criticos.

    Args:
        comando: String do comando a ser sanitizada.

    Returns:
        Comando com valores de credenciais substituidos por ***.
        Retorna o proprio comando se nao houver matches.
    """
    if not comando:
        return comando

    resultado = comando
    for padrao, substituto in _PADROES_CREDENCIAIS:
        resultado = padrao.sub(substituto, resultado)

    return resultado


def registrar_evento(
    nivel: int,
    comando: str,
    acao: str,
    usuario: str | None = None,
    motivo: str | None = None,
) -> None:
    """Registra um evento analisado no arquivo de log estruturado.

    Aplica anonimizacao no comando antes de gravar e adiciona o usuario
    ativo se nao fornecido. O campo 'motivo' e concatenado ao campo 'acao'
    para preservar o formato fixo do log sem adicionar colunas extras.

    Args:
        nivel: Nivel de risco do evento (0, 1 ou 2).
        comando: Comando normalizado que foi analisado.
        acao: Descricao da acao tomada (ex: 'BLOQUEADO_SESSAO_DERRUBADA').
        usuario: Nome do usuario. Se None, obtem via verificador_usuario.
        motivo: Origem da classificacao (ex: 'LISTA_NEGRA', 'TIMEOUT').
            Concatenado ao campo acao no formato 'ACAO/MOTIVO'.
    """
    global _logger

    # Inicializa o logger sob demanda se configurar_logger() nao foi chamado.
    # Isso protege chamadas em testes unitarios e imports parciais.
    if _logger is None:
        _inicializar_logger_fallback()

    if usuario is None:
        try:
            from autenticacao.verificador_usuario import obter_usuario_atual
            usuario = obter_usuario_atual()
        except Exception:
            usuario = "desconhecido"

    acao_completa = f"{acao}/{motivo}" if motivo else acao
    comando_anonimizado = anonimizar_credenciais(comando)

    extra = {
        "usuario": usuario,
        "comando": comando_anonimizado,
        "nivel": nivel,
        "acao": acao_completa,
    }

    # Nivel 2 (critico) e registrado como ERROR para destacar nos logs.
    # Niveis 0 e 1 sao INFO — auditoria normal sem alarme.
    if nivel == 2:
        _logger.error("Evento critico registrado.", extra=extra)
    else:
        _logger.info("Evento registrado.", extra=extra)


def _inicializar_logger_fallback() -> None:
    """Inicializa um logger de fallback em memoria quando LOG_PATH nao esta disponivel.

    Usado em contextos de teste ou quando configurar_logger() nao foi chamado.
    Nao grava em disco — apenas evita que registrar_evento() falhe com AttributeError.
    """
    global _logger

    logger = logging.getLogger("sentinela_ia.eventos")

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.addFilter(_FiltroAnonimizacao())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

    _logger = logger
    logging.getLogger(__name__).debug(
        "Logger de eventos inicializado em modo fallback (sem arquivo de log)."
    )