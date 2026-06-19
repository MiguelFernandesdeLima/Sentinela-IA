"""
Exibicao de mensagens coloridas no terminal para feedback visual do Sentinela IA.

Usa exclusivamente codigos ANSI — sem dependencias externas. Toda saida
vai para sys.stdout pois o sistema e uma CLI interativa, nao um daemon.

Importado por:
    - monitoramento/analisador_tempo_real.py (_acao_nivel_suspeito e _acao_nivel_critico)
"""

import sys
from datetime import datetime

# ---------------------------------------------------------------------------
# Codigos de cor ANSI
# ---------------------------------------------------------------------------

_RESET = "\033[0m"
_AMARELO_NEGRITO = "\033[1;33m"
_VERMELHO_NEGRITO = "\033[1;31m"
_VERDE = "\033[0;32m"


def _print_colorido(mensagem: str, cor: str) -> None:
    """Imprime uma mensagem no terminal com cor ANSI e reset automatico.

    Args:
        mensagem: Texto a ser exibido no terminal.
        cor: Codigo de escape ANSI de cor (ex: '\033[1;33m').
    """
    sys.stdout.write(f"{cor}{mensagem}{_RESET}\n")
    sys.stdout.flush()


def exibir_aviso(comando: str) -> None:
    """Exibe alerta amarelo no terminal para comandos de nivel 1 (suspeito).

    Informa o usuario que o comando foi executado mas registrado.
    Obtem usuario e hora internamente para nao exigir parametros extras
    do chamador, mantendo a interface simples.

    Args:
        comando: Comando capturado (bruto ou normalizado) para exibicao.
            Credenciais ja devem ter sido removidas pelo normalizador
            antes desta chamada.
    """
    usuario = _obter_usuario()
    hora = datetime.now().strftime("%H:%M:%S")

    linhas = [
        "",
        f"[SENTINELA IA] AVISO - Comando suspeito detectado",
        f"  Hora:     {hora}",
        f"  Usuario:  {usuario}",
        f"  Comando:  {comando}",
        f"  Acao:     Comando PERMITIDO, mas registrado para auditoria.",
        "",
    ]

    for linha in linhas:
        _print_colorido(linha, _AMARELO_NEGRITO)


def exibir_bloqueio(comando: str) -> None:
    """Exibe alerta vermelho no terminal para comandos de nivel 2 (critico).

    Informa o usuario que o comando foi bloqueado e que a sessao sera
    encerrada. Esta mensagem e exibida antes do SIGKILL, entao precisa
    ser rapida e nao depender de I/O externo.

    Args:
        comando: Comando capturado para exibicao no alerta.
            Credenciais ja devem ter sido removidas pelo normalizador.
    """
    usuario = _obter_usuario()
    hora = datetime.now().strftime("%H:%M:%S")

    linhas = [
        "",
        f"[SENTINELA IA] BLOQUEIO - Comando critico interceptado",
        f"  Hora:     {hora}",
        f"  Usuario:  {usuario}",
        f"  Comando:  {comando}",
        f"  Acao:     Comando BLOQUEADO. Sessao sendo encerrada imediatamente.",
        "",
    ]

    for linha in linhas:
        _print_colorido(linha, _VERMELHO_NEGRITO)


def exibir_inicializacao() -> None:
    """Exibe mensagem de inicializacao bem-sucedida do sistema.

    Chamada pelo main.py apos a inicializacao completa do monitoramento.
    """
    hora = datetime.now().strftime("%H:%M:%S")
    _print_colorido(
        f"[{hora}] Sentinela IA iniciado. Monitorando todos os comandos.",
        _VERDE,
    )


def _obter_usuario() -> str:
    """Retorna o nome do usuario ativo para inclusao nas mensagens do terminal.

    Importacao local evita dependencia circular no nivel de modulo.

    Returns:
        Nome do usuario ou 'desconhecido' em caso de falha.
    """
    try:
        from autenticacao.verificador_usuario import obter_usuario_atual
        return obter_usuario_atual()
    except Exception:
        return "desconhecido"