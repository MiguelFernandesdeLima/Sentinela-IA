"""
Fachada (facade) para o ciclo de vida do monitoramento de comandos.

Centraliza o start/stop da captura sem conter logica de leitura — toda
a captura bruta fica em dados/coleta/coletor_terminal.py. Este modulo
apenas gerencia a thread e delega ao coletor.

Nota: O nome do arquivo (intercptador.py) preserva a grafia original
da estrutura do projeto.

Importado por:
    - main.py (iniciar_interceptacao / parar_interceptacao)
    - utils/gerenciador_loop.py (parar_interceptacao no shutdown)
"""

import logging
import threading
from collections.abc import Callable

import dados.coleta.coletor_terminal as coletor

logger = logging.getLogger(__name__)

# Referencia da thread de monitoramento ativa. None enquanto o sistema
# nao tiver sido iniciado ou apos encerramento.
_thread_monitoramento: threading.Thread | None = None


def iniciar_interceptacao(
    callback: Callable[[str], None] | None = None,
) -> threading.Thread:
    """Configura o hook e inicia o loop de captura em thread separada.

    Registra o callback no coletor e delega a criacao da thread ao
    proprio coletor — o interceptador nao cria threads diretamente,
    apenas armazena a referencia retornada para controle futuro.

    Args:
        callback: Funcao que recebe cada comando capturado como string.
            Se None, usa a funcao padrao do analisador de tempo real.

    Returns:
        Thread de monitoramento iniciada. Pode ser ignorada pelo chamador
        se o controle for feito exclusivamente via parar_interceptacao().
    """
    global _thread_monitoramento

    if callback is None:
        from monitoramento.analisador_tempo_real import processar_comando
        callback = processar_comando

    logger.info("Configurando hook de interceptacao no coletor.")
    coletor.configurar_hook(callback)

    # A thread e criada aqui como daemon para que o processo principal
    # possa encerrar sem aguardar o loop de leitura (shutdown via sinal).
    thread = threading.Thread(
        target=coletor.iniciar_monitoramento,
        args=(callback,),
        name="thread-interceptador",
        daemon=True,
    )
    thread.start()
    _thread_monitoramento = thread

    logger.info(
        "Interceptacao iniciada na thread '%s' (daemon=%s).",
        thread.name,
        thread.daemon,
    )
    return thread


def parar_interceptacao() -> bool:
    """Sinaliza o encerramento do loop de captura e aguarda a thread finalizar.

    Sequencia de parada:
        1. Chama coletor.encerrar_monitoramento() para setar a flag e
           restaurar builtins.input().
        2. Aguarda a thread finalizar com timeout de 2 segundos.
        3. Se a thread nao finalizar, registra aviso — thread daemon sera
           encerrada pelo SO quando o processo principal terminar.

    Returns:
        True se a thread finalizou dentro do timeout, False caso contrario.
    """
    global _thread_monitoramento

    if _thread_monitoramento is None:
        logger.debug("parar_interceptacao() chamada sem thread ativa. Nada a fazer.")
        return True

    logger.info("Sinalizando encerramento do loop de interceptacao.")
    coletor.encerrar_monitoramento()

    _thread_monitoramento.join(timeout=2.0)

    if _thread_monitoramento.is_alive():
        # Thread nao encerrou dentro do timeout. Como e daemon, sera
        # finalizada pelo SO ao terminar o processo principal.
        # thread._stop() foi removido no Python 3.9+ — nao e seguro usar.
        logger.warning(
            "Thread '%s' nao finalizou dentro do timeout de 2s. "
            "Sera encerrada pelo SO com o processo principal.",
            _thread_monitoramento.name,
        )
        _thread_monitoramento = None
        return False

    logger.info("Thread '%s' encerrada com sucesso.", _thread_monitoramento.name)
    _thread_monitoramento = None
    return True