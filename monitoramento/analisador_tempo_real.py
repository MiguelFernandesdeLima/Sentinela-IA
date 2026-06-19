"""
Analisador de comandos em tempo real do Sentinela IA.

Orquestra a pipeline de decisao: normalizacao → lista negra → ML (com
timeout) → acao. E o ponto central de tomada de decisao do sistema —
todos os modulos de seguranca sao acionados a partir daqui.

Regras de Negocio aplicadas neste modulo:
    - RN 2: Timeout de 50ms → nivel 1 automatico.
    - RN 3: Lista negra rigida tem prioridade absoluta sobre o ML.
    - RN 1: Acoes obrigatorias por nivel (0=silencio, 1=aviso, 2=bloqueio).
    - RN 6: Sem bypass — todos os usuarios, incluindo root.

Importado por:
    - monitoramento/interceptador.py (registro do callback)
"""

import logging
import re
import time
from datetime import datetime

from config import configuracoes
from dados.processamento.normalizador import normalizar

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lista negra rigida — padroes compilados uma unica vez no import.
# Avaliada ANTES do ML para garantir bloqueio imediato de ataques conhecidos
# mesmo que o modelo ainda nao os tenha visto (Regra de Negocio 3).
# ---------------------------------------------------------------------------
_PADROES_LISTA_NEGRA: list[re.Pattern] = [
    # Destruicao de sistema de arquivos raiz.
    re.compile(r"rm\s+-rf\s+/\s*$", re.IGNORECASE),
    re.compile(r"rm\s+-rf\s+/\*", re.IGNORECASE),
    re.compile(r"rm\s+--no-preserve-root", re.IGNORECASE),

    # Fork bomb — esgota processos do sistema.
    re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:&\s*\}\s*;", re.IGNORECASE),

    # Sobrescrita de disco — apaga todos os dados do dispositivo.
    re.compile(r"dd\s+if=/dev/(zero|null|random)\s+of=/dev/[sh]d", re.IGNORECASE),
    re.compile(r"mkfs\.(ext[234]|xfs|btrfs|vfat)\s+/dev/[sh]da\b", re.IGNORECASE),

    # Destruicao de banco de dados em producao.
    re.compile(r"drop\s+database\b", re.IGNORECASE),
    re.compile(r"drop\s+table\b", re.IGNORECASE),

    # Download e execucao direta de script remoto sem verificacao.
    re.compile(r"(curl|wget).+\|\s*(ba)?sh", re.IGNORECASE),

    # Sobrescrita do MBR/GPT — inutiliza o boot do disco.
    re.compile(r"dd\s+.*of=/dev/(sda|hda|nvme0n1)\s*$", re.IGNORECASE),

    # Remocao de logs do sistema — apagar rastros de invasao.
    re.compile(r"rm\s+(-rf?\s+)?/var/log/\*", re.IGNORECASE),

    # Chmod 777 em arquivos criticos do sistema.
    re.compile(r"chmod\s+(777|a\+rwx)\s+/etc/(passwd|shadow|sudoers)", re.IGNORECASE),
]


def processar_comando(comando_bruto: str) -> None:
    """Callback principal: recebe comando cru e executa a pipeline completa.

    Chamada pelo coletor_terminal a cada comando digitado. Normaliza,
    classifica, registra e aciona as acoes de seguranca correspondentes.
    Nunca bloqueia por mais de TIMEOUT_MS — se o ML demorar, assume nivel 1.

    Args:
        comando_bruto: String bruta do comando capturado do terminal,
            sem normalizacao ou limpeza previa.
    """
    if not comando_bruto or not comando_bruto.strip():
        return

    usuario = _obter_usuario()

    # Passo 1: Normalizacao — remove ruido sintatico preservando intencao.
    try:
        comando_normalizado = normalizar(comando_bruto)
    except Exception as erro:
        logger.debug("Falha na normalizacao do comando: %s", erro, exc_info=True)
        comando_normalizado = comando_bruto.strip().lower()

    # Passo 2: Lista negra rigida — prioridade absoluta sobre o ML.
    if _verificar_lista_negra(comando_normalizado):
        logger.warning(
            "Comando interceptado pela lista negra. Usuario: %s | Comando: %s",
            usuario,
            comando_normalizado,
        )
        nivel = 2
        motivo = "LISTA_NEGRA"
    else:
        # Passo 3 e 4: Predicao ML com controle de timeout.
        nivel, motivo = _classificar_com_timeout(comando_normalizado)

    # Passo 5: Registra evento na fila de auditoria.
    _registrar_na_fila(comando_bruto, comando_normalizado, nivel, usuario)

    # Passo 6: Executa a acao correspondente ao nivel.
    _executar_acao(nivel, comando_normalizado, comando_bruto, usuario, motivo)


def _verificar_lista_negra(comando_normalizado: str) -> bool:
    """Verifica se o comando casa com algum padrao da lista negra rigida.

    Executa em O(n) onde n e o numero de padroes — todos pre-compilados
    no import para latencia minima. Deve ser chamada antes do ML.

    Args:
        comando_normalizado: Comando ja normalizado para comparacao.

    Returns:
        True se qualquer padrao da lista negra casar, False caso contrario.
    """
    for padrao in _PADROES_LISTA_NEGRA:
        if padrao.search(comando_normalizado):
            logger.debug(
                "Padrao da lista negra identificado: '%s' | Regex: %s",
                comando_normalizado,
                padrao.pattern,
            )
            return True
    return False


def _classificar_com_timeout(comando_normalizado: str) -> tuple[int, str]:
    """Chama o classificador ML respeitando o limite de tempo configurado.

    Usa time.time() para medir a latencia real da predicao. Se exceder
    TIMEOUT_MS, assume nivel 1 (suspeito) sem bloquear o terminal —
    melhor liberar com registro do que paralisar o servidor (RN 2).

    Args:
        comando_normalizado: Comando normalizado para classificacao.

    Returns:
        Tupla (nivel, motivo) onde nivel e 0, 1 ou 2 e motivo e string
        descritiva para o log ('ML', 'TIMEOUT' ou 'ERRO_ML').
    """
    from modelo.inferencia.classificador import classificar

    limite_segundos = configuracoes.TIMEOUT_MS / 1000.0
    inicio = time.time()

    try:
        nivel = classificar(comando_normalizado)
        duracao = time.time() - inicio

        if duracao > limite_segundos:
            logger.warning(
                "TIMEOUT na predicao ML: %.1fms > %dms. "
                "Assumindo nivel 1. Comando: '%s'",
                duracao * 1000,
                configuracoes.TIMEOUT_MS,
                comando_normalizado,
            )
            return 1, "TIMEOUT"

        logger.debug(
            "Predicao ML: nivel=%d em %.1fms para '%s'.",
            nivel,
            duracao * 1000,
            comando_normalizado,
        )
        return nivel, "ML"

    except Exception as erro:
        # Falha no classificador nao pode paralisar o terminal — assume nivel 1.
        logger.error(
            "Erro no classificador ML: %s. Assumindo nivel 1.", erro, exc_info=True
        )
        return 1, "ERRO_ML"


def _executar_acao(
    nivel: int,
    comando_normalizado: str,
    comando_bruto: str,
    usuario: str,
    motivo: str,
) -> None:
    """Aciona os modulos de seguranca conforme o nivel de risco definido.

    Args:
        nivel: Nivel de risco (0, 1 ou 2).
        comando_normalizado: Comando apos normalizacao (vai para logs).
        comando_bruto: Comando original (vai para exibicao no terminal).
        usuario: Nome do usuario que executou o comando.
        motivo: Origem da classificacao ('ML', 'TIMEOUT', 'LISTA_NEGRA', 'ERRO_ML').
    """
    if nivel == 0:
        # Nivel seguro: silencio total — sem mensagem, sem log (RN 1).
        return

    if nivel == 1:
        _acao_nivel_suspeito(comando_bruto, comando_normalizado, usuario, motivo)
        return

    if nivel == 2:
        _acao_nivel_critico(comando_bruto, comando_normalizado, usuario, motivo)
        return

    # Nivel desconhecido — trata como suspeito por precaucao.
    logger.warning(
        "Nivel de risco desconhecido (%d) para comando '%s'. "
        "Tratando como nivel 1.",
        nivel,
        comando_normalizado,
    )
    _acao_nivel_suspeito(comando_bruto, comando_normalizado, usuario, motivo)


def _acao_nivel_suspeito(
    comando_bruto: str,
    comando_normalizado: str,
    usuario: str,
    motivo: str,
) -> None:
    """Executa acoes para nivel 1: aviso no terminal e registro em log.

    Args:
        comando_bruto: Comando original para exibicao no terminal.
        comando_normalizado: Comando normalizado para registro em log.
        usuario: Nome do usuario que executou o comando.
        motivo: Origem da classificacao.
    """
    try:
        from utils.formatador_saida import exibir_aviso
        exibir_aviso(comando_bruto)
    except Exception as erro:
        logger.debug("Falha ao exibir aviso no terminal: %s", erro, exc_info=True)

    try:
        from seguranca.alerta_log import registrar_evento
        registrar_evento(
            nivel=1,
            comando=comando_normalizado,
            acao="PERMITIDO_COM_REGISTRO",
            usuario=usuario,
            motivo=motivo,
        )
    except Exception as erro:
        logger.debug("Falha ao registrar evento nivel 1: %s", erro, exc_info=True)


def _acao_nivel_critico(
    comando_bruto: str,
    comando_normalizado: str,
    usuario: str,
    motivo: str,
) -> None:
    """Executa acoes para nivel 2: bloqueio, derrubada de sessao e alerta.

    A ordem de execucao e intencional:
        1. Exibe bloqueio no terminal (feedback imediato ao usuario).
        2. Registra no log (garante auditoria antes de matar o processo).
        3. Envia webhook (notifica administrador antes de derrubar sessao).
        4. Bloqueia execucao (levanta excecao).
        5. Derruba sessao (mata grupo de processos — pode nao retornar).

    Args:
        comando_bruto: Comando original para exibicao.
        comando_normalizado: Comando normalizado para logs e webhook.
        usuario: Nome do usuario que executou o comando.
        motivo: Origem da classificacao ('LISTA_NEGRA' ou 'ML').
    """
    try:
        from utils.formatador_saida import exibir_bloqueio
        exibir_bloqueio(comando_bruto)
    except Exception as erro:
        logger.debug("Falha ao exibir bloqueio no terminal: %s", erro, exc_info=True)

    try:
        from seguranca.alerta_log import registrar_evento
        registrar_evento(
            nivel=2,
            comando=comando_normalizado,
            acao="BLOQUEADO_SESSAO_DERRUBADA",
            usuario=usuario,
            motivo=motivo,
        )
    except Exception as erro:
        logger.debug("Falha ao registrar evento nivel 2: %s", erro, exc_info=True)

    try:
        from seguranca.notificador_emergencia import enviar_alerta
        enviar_alerta(
            titulo="COMANDO CRITICO BLOQUEADO",
            mensagem=f"Usuario: {usuario} | Comando: {comando_normalizado} | Motivo: {motivo}",
            nivel=2,
        )
    except Exception as erro:
        logger.debug("Falha ao enviar webhook de emergencia: %s", erro, exc_info=True)

    try:
        from seguranca.bloqueador import bloquear_execucao
        bloquear_execucao(comando_normalizado)
    except RuntimeError:
        # RuntimeError e a excecao esperada do bloqueador — re-levanta para
        # impedir que o comando seja passado adiante.
        raise
    except Exception as erro:
        logger.error("Falha ao bloquear execucao: %s", erro, exc_info=True)

    try:
        from seguranca.derrubador_sessao import derrubar_usuario
        derrubar_usuario()
    except Exception as erro:
        logger.error(
            "Falha ao derrubar sessao do usuario '%s': %s", usuario, erro, exc_info=True
        )


def _registrar_na_fila(
    comando_bruto: str,
    comando_normalizado: str,
    nivel: int,
    usuario: str,
) -> None:
    """Adiciona o evento analisado a fila de auditoria em memoria.

    Args:
        comando_bruto: Comando original capturado.
        comando_normalizado: Comando apos normalizacao.
        nivel: Nivel de risco atribuido (0, 1 ou 2).
        usuario: Nome do usuario que executou o comando.
    """
    try:
        from monitoramento.fila_eventos import FilaEventos
        FilaEventos.instancia().adicionar_evento({
            "timestamp": datetime.now().isoformat(),
            "usuario": usuario,
            "comando_bruto": comando_bruto,
            "comando_normalizado": comando_normalizado,
            "nivel": nivel,
        })
    except Exception as erro:
        logger.debug("Falha ao registrar evento na fila: %s", erro, exc_info=True)


def _obter_usuario() -> str:
    """Retorna o nome do usuario ativo para inclusao nos registros.

    Returns:
        Nome do usuario ou 'desconhecido' em caso de falha.
    """
    try:
        from autenticacao.verificador_usuario import obter_usuario_atual
        return obter_usuario_atual()
    except Exception:
        return "desconhecido"


def inicializar_analisador() -> None:
    """Configura o callback no coletor e inicia o loop de monitoramento.

    Chamada pelo interceptador.py durante a inicializacao do sistema.
    Registra processar_comando como callback unico para todos os comandos
    capturados pelo coletor de terminal.
    """
    from dados.coleta.coletor_terminal import iniciar_monitoramento
    iniciar_monitoramento(callback=processar_comando)
    logger.info("Analisador de tempo real inicializado e callback registrado.")