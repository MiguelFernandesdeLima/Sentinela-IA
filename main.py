"""
Orquestrador principal do Sentinela IA.

Responsabilidades:
    - Carregar e validar variáveis de ambiente via leitor_env.
    - Verificar existência dos artefatos de modelo antes de iniciar.
    - Iniciar o interceptador de comandos em modo bloqueante.
    - Capturar sinais de encerramento (SIGINT/SIGTERM) para shutdown limpo.
    - Tratar falhas fatais com log e saída controlada.
"""

import logging
import os
import signal
import sys
import threading

# Flag compartilhada entre a thread principal e o handler de sinal.
# Uso de lista para permitir mutação dentro do closure do handler.
_estado = {"executando": True}
_evento_encerramento = threading.Event()

# Caminhos dos artefatos — centralizados aqui para facilitar manutenção.
_CAMINHO_MODELO = os.path.join("modelo", "artefatos", "modelo_final.pkl")
_CAMINHO_VETORIZADOR = os.path.join("modelo", "artefatos", "vetorizador.pkl")


def _configurar_logging() -> None:
    """Configura o logger raiz antes de qualquer operação do sistema.

    Usa nível DEBUG para garantir que stacktraces de erros fatais sejam
    capturados mesmo antes do .env ser carregado.
    """
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _validar_artefatos() -> bool:
    """Verifica se os arquivos de modelo e vetorizador existem no disco.

    Returns:
        True se ambos os artefatos existirem, False caso contrário.
    """
    modelo_existe = os.path.isfile(_CAMINHO_MODELO)
    vetorizador_existe = os.path.isfile(_CAMINHO_VETORIZADOR)

    if not modelo_existe:
        logging.error("Artefato ausente: %s", _CAMINHO_MODELO)

    if not vetorizador_existe:
        logging.error("Artefato ausente: %s", _CAMINHO_VETORIZADOR)

    return modelo_existe and vetorizador_existe


def _handler_sinal(numero_sinal: int, _frame) -> None:
    """Captura SIGINT e SIGTERM para encerramento seguro do sistema.

    Seta a flag de controle e aciona o evento de encerramento para
    desbloquear a thread principal que aguarda em _evento_encerramento.wait().

    Args:
        numero_sinal: Número do sinal recebido pelo processo.
        _frame: Frame de execução atual (não utilizado).
    """
    logging.info("Sinal %d recebido. Iniciando encerramento seguro.", numero_sinal)
    _estado["executando"] = False
    _evento_encerramento.set()


def _encerrar_sistema() -> None:
    """Executa a sequência de shutdown: para o interceptador e salva a fila.

    Importações locais evitam dependências circulares durante a inicialização
    e garantem que o módulo só seja carregado após validação dos artefatos.
    """
    logger = logging.getLogger(__name__)

    try:
        from monitoramento import interceptador
        interceptador.parar_interceptacao()
        logger.info("Interceptador encerrado com sucesso.")
    except Exception as erro:
        logger.debug("Falha ao encerrar interceptador: %s", erro, exc_info=True)

    try:
        from monitoramento.fila_eventos import FilaEventos
        FilaEventos.instancia().salvar_em_disco()
        logger.info("Fila de eventos salva em disco.")
    except Exception as erro:
        logger.debug("Falha ao salvar fila de eventos: %s", erro, exc_info=True)

    print("Sentinela IA encerrado com segurança.")


def main() -> None:
    """Ponto de entrada principal do Sentinela IA.

    Sequencia obrigatoria (Regra de Negocio 7 — Fail-Fast):
        1. Carrega variaveis de ambiente.
        2. Valida artefatos do modelo.
        3. Registra handlers de sinal.
        4. Inicia interceptacao bloqueante.
        5. Aguarda sinal de encerramento.
    """
    logger = logging.getLogger(__name__)

    # Passo 1: Carrega e valida o .env — falha aqui encerra o sistema.
    try:
        from utils.leitor_env import carregar_variaveis
        carregar_variaveis()
        logger.info("Variaveis de ambiente carregadas com sucesso.")
    except Exception as erro:
        logger.error("Falha ao carregar variaveis de ambiente: %s", erro, exc_info=True)
        print(f"ERRO: Nao foi possivel carregar o .env — {erro}")
        sys.exit(1)

    # Passo 2: Valida artefatos de modelo antes de qualquer operacao de ML.
    if not _validar_artefatos():
        print("Modelo nao encontrado. Execute o treinamento primeiro.")
        sys.exit(1)

    # Passo 3: Registra handlers para encerramento limpo via Ctrl+C ou kill.
    signal.signal(signal.SIGINT, _handler_sinal)
    signal.signal(signal.SIGTERM, _handler_sinal)
    logger.info("Handlers de sinal SIGINT/SIGTERM registrados.")

    # Passo 4: Inicia o interceptador — bloqueante ate que o evento seja setado.
    try:
        from monitoramento import interceptador
        logger.info("Iniciando interceptacao de comandos.")

        # O interceptador roda em thread separada para que o sinal de
        # encerramento consiga interromper a espera em _evento_encerramento.
        thread_monitor = threading.Thread(
            target=interceptador.iniciar_interceptacao,
            name="thread-interceptador",
            daemon=True,
        )
        thread_monitor.start()
        logger.info("Interceptador iniciado na thread '%s'.", thread_monitor.name)
    except Exception as erro:
        logger.error("Falha ao iniciar interceptador: %s", erro, exc_info=True)
        print(f"ERRO: Nao foi possivel iniciar o monitoramento — {erro}")
        sys.exit(1)

    # Passo 5: Bloqueia a thread principal ate receber sinal de encerramento.
    # O timeout de 1s permite que SIGINT seja processado mesmo no Windows.
    while _estado["executando"]:
        _evento_encerramento.wait(timeout=1.0)

    _encerrar_sistema()


if __name__ == "__main__":
    _configurar_logging()

    try:
        main()
    except SystemExit:
        # SystemExit e esperado em fluxos de saida controlada (sys.exit).
        raise
    except Exception as erro_fatal:
        logging.getLogger(__name__).error(
            "Erro fatal nao capturado: %s", erro_fatal, exc_info=True
        )
        print(f"ERRO FATAL: {erro_fatal}")
        sys.exit(1)