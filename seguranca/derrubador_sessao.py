"""
Derrubada forçada da sessao do usuario via SIGKILL no grupo de processos.

Mata o grupo inteiro de processos do shell pai para garantir que nenhum
subprocesso ja iniciado em background sobreviva ao bloqueio de nivel 2
(Regra de Negocio 10: isolamento total na derrubada de sessao).

Importado por:
    - monitoramento/analisador_tempo_real.py (_acao_nivel_critico)
"""

import os
import signal


def derrubar_usuario() -> None:
    """Mata todo o grupo de processos do shell pai, forcando o logout imediato.

    Usa os.killpg() em vez de os.kill() para garantir que subprocessos
    em background (ex: comandos com &) tambem sejam encerrados — evita
    que um comando critico parcialmente executado deixe resquicios ativos
    (Regra de Negocio 10).

    O SIGKILL nao pode ser capturado, bloqueado ou ignorado pelo processo
    alvo — encerramento imediato e garantido pelo kernel.

    Raises:
        OSError: Se os.killpg() falhar por razao diferente de processo
            inexistente (ex: permissao negada em ambiente restrito).
    """
    pid_pai = os.getppid()

    try:
        # Mata todo o grupo de processos do shell pai — inclui o shell,
        # subprocessos filhos e qualquer processo em background do mesmo grupo.
        os.killpg(pid_pai, signal.SIGKILL)
    except ProcessLookupError:
        # Processo pai ja encerrou (ex: shell ja morreu antes desta chamada).
        # Fallback: mata o grupo do proprio processo Python do Sentinela.
        os.killpg(os.getpid(), signal.SIGKILL)