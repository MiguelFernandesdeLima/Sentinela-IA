"""
Gerenciamento do ciclo de vida do monitoramento em background.

Coordena o start/stop da thread de interceptacao, o tratamento de sinais
do SO e o salvamento da fila de eventos no desligamento limpo.

O salvamento so ocorre em shutdown gracioso (SIGINT/SIGTERM). Se o processo
for encerrado via SIGKILL, a fila em memoria e perdida — comportamento
aceitavel e documentado (Regra de Negocio 10).

Importado por:
    - main.py (iniciar, parar, esta_executando)
"""

import logging
import signal
import sys
import threading
import time

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Estado global do loop principal
# ---------------------------------------------------------------------------

# Flag de controle: True enquanto o monitoramento estiver ativo.
_executando: bool = False

# Referencia da thread de interceptacao iniciada por iniciar().
_thread: threading.Thread | None = None


# ---------------------------------------------------------------------------
# Funcoes publicas
# ---------------------------------------------------------------------------

def iniciar() -> None:
    """Inicia o monitoramento em background e entra no loop de controle.

    Sequencia de inicializacao:
        1. Seta _executando = True.
        2. Registra handlers de sinal para shutdown gracioso.
        3. Inicia a thread de interceptacao via interceptador.
        4. Entra no loop de espera ate receber sinal de parada.

    Esta funcao e bloqueante — retorna apenas quando parar() e chamado
    via sinal ou diretamente.
    """
    global _executando, _thread

    _executando = True

    signal.signal(signal.SIGINT, _handler_sinal)
    signal.signal(signal.SIGTERM, _handler_sinal)
    logger.info("Handlers de sinal SIGINT/SIGTERM registrados.")

    # Importacoes locais evitam dependencias circulares no nivel de modulo.
    from monitoramento import analisador_tempo_real
    from monitoramento import intercptador as interceptador

    _thread = interceptador.iniciar_interceptacao(
        analisador_tempo_real.processar_comando
    )
    logger.info("Thread de interceptacao iniciada: '%s'.", _thread.name if _thread else "N/A")

    logger.info("Sentinela IA em execucao. Aguardando sinais de controle.")

    # Loop de espera — mantém o processo vivo enquanto o monitoramento esta ativo.
    # Intervalo de 0.5s e suficiente para reagir a sinais sem consumir CPU.
    while _executando:
        time.sleep(0.5)

    logger.debug("Loop principal encerrado.")


def parar() -> None:
    """Executa o shutdown gracioso do sistema de monitoramento.

    Sequencia de desligamento (ordem importa):
        1. Seta _executando = False para encerrar o loop principal.
        2. Para a interceptacao de comandos.
        3. Salva a fila de eventos em disco.
        4. Aguarda a thread de monitoramento finalizar.
        5. Registra evento de desligamento no log de auditoria.
        6. Exibe mensagem de encerramento no terminal.
    """
    global _executando, _thread

    if not _executando and _thread is None:
        # parar() ja foi chamada — evita duplo shutdown.
        logger.debug("parar() chamada mas o sistema ja esta inativo.")
        return

    logger.info("Iniciando shutdown gracioso do Sentinela IA.")
    _executando = False

    # Passo 2: Para a interceptacao — desregistra o hook e sinaliza o coletor.
    try:
        from monitoramento import intercptador as interceptador
        interceptador.parar_interceptacao()
        logger.info("Interceptacao de comandos encerrada.")
    except Exception as erro:
        logger.debug("Falha ao parar interceptacao: %s", erro, exc_info=True)

    # Passo 3: Salva a fila de eventos antes de encerrar o processo.
    try:
        from monitoramento.fila_eventos import salvar_fila_em_disco
        salvar_fila_em_disco()
        logger.info("Fila de eventos salva em disco.")
    except Exception as erro:
        logger.debug("Falha ao salvar fila de eventos: %s", erro, exc_info=True)

    # Passo 4: Aguarda a thread de monitoramento finalizar.
    if _thread is not None and _thread.is_alive():
        _thread.join(timeout=2.0)
        if _thread.is_alive():
            logger.warning(
                "Thread '%s' nao finalizou dentro de 2s. "
                "Sera encerrada com o processo.",
                _thread.name,
            )
        _thread = None

    # Passo 5: Registra desligamento no log de auditoria.
    try:
        from seguranca.alerta_log import registrar_evento
        registrar_evento(
            nivel=0,
            comando="",
            acao="DESLIGAMENTO",
            usuario="sistema",
        )
        logger.info("Evento de desligamento registrado no log.")
    except Exception as erro:
        logger.debug("Falha ao registrar desligamento: %s", erro, exc_info=True)

    # Passo 6: Mensagem verde de encerramento no terminal.
    try:
        from utils.formatador_saida import _print_colorido
        _print_colorido("Sentinela IA encerrado com seguranca.", "\033[1;32m")
    except Exception as erro:
        # Fallback para print simples se o formatador falhar.
        print("Sentinela IA encerrado com seguranca.")
        logger.debug("Falha ao exibir mensagem de encerramento: %s", erro, exc_info=True)


def esta_executando() -> bool:
    """Retorna o estado atual do loop de monitoramento.

    Usado pelo main.py para verificar status e por testes para
    checar o efeito de parar() sem acessar a variavel global diretamente.

    Returns:
        True se o monitoramento esta ativo, False caso contrario.
    """
    return _executando


# ---------------------------------------------------------------------------
# Handler de sinal (privado)
# ---------------------------------------------------------------------------

def _handler_sinal(signum: int, frame) -> None:
    """Captura SIGINT e SIGTERM e executa o shutdown gracioso.

    Chamado pelo SO ao receber Ctrl+C (SIGINT) ou kill (SIGTERM).
    Apos parar(), encerra o processo com codigo 0 (saida normal).

    Args:
        signum: Numero do sinal recebido.
        frame: Frame de execucao atual (nao utilizado).
    """
    logger.info(
        "Sinal %d recebido. Executando shutdown gracioso.", signum
    )
    parar()
    sys.exit(0)