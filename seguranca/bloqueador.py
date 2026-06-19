"""
Bloqueio imediato de execucao de comandos classificados como criticos.

Este modulo tem responsabilidade unica e intencional: levantar uma excecao
para interromper o fluxo antes que o comando seja passado ao subprocess ou
eval. Logging e derrubada de sessao sao responsabilidade de outros modulos.

Importado por:
    - monitoramento/analisador_tempo_real.py (_acao_nivel_critico)
"""


def bloquear_execucao(comando: str = "") -> None:
    """Interrompe imediatamente o fluxo de execucao de um comando critico.

    Levanta RuntimeError para impedir que a string do comando seja passada
    adiante para subprocess, eval ou qualquer outro executor. Deve ser
    chamada apos o log e o webhook, mas antes de derrubar_sessao().

    Args:
        comando: Comando que foi bloqueado. Incluido na mensagem da excecao
            para facilitar o rastreamento em stacktraces. Opcional.

    Raises:
        RuntimeError: Sempre. Esta funcao nunca retorna normalmente.
    """
    raise RuntimeError("Comando critico bloqueado pelo Sentinela IA.")