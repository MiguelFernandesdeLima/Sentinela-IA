"""
Coleta de comandos do terminal em tempo real.

Este modulo e responsavel exclusivamente por capturar a entrada do usuario
e entregar a string bruta para o callback fornecido. Nenhuma logica de
classificacao, bloqueio ou modificacao do comando ocorre aqui — separacao
de responsabilidades e a razao dessa fronteira rigida.
"""

import builtins
import logging
import os
import sys
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)

# Flag de controle do loop de monitoramento. Uso de dict para permitir
# mutacao a partir de threads externas sem necessidade de 'global'.
_estado: dict[str, bool] = {"executando": False}

# Guarda a referencia ao input() original antes da substituicao,
# permitindo restauracao limpa no encerramento.
_input_original: Callable = builtins.input


def _input_interceptado(prompt: str = "") -> str:
    """Substituto do input() nativo que encaminha o comando ao callback.

    Preserva o comportamento original (exibe prompt, retorna string) e
    adiciona apenas a chamada ao callback registrado — sem modificar
    o valor retornado ao chamador original.

    Args:
        prompt: Texto exibido antes da entrada do usuario (repassado ao
            input original para manter a experiencia do terminal).

    Returns:
        O comando digitado pelo usuario, sem alteracoes.
    """
    comando = _input_original(prompt)

    callback = _estado.get("callback")
    if callback is not None and comando.strip():
        try:
            callback(comando.strip())
        except Exception as erro:
            # Erros no callback nao podem bloquear o terminal do usuario.
            logger.debug(
                "Erro ao executar callback de interceptacao: %s", erro, exc_info=True
            )

    return comando


def configurar_hook(callback: Callable[[str], None]) -> None:
    """Substitui o input() nativo pelo interceptador personalizado.

    Registra o callback no estado interno e sobrescreve builtins.input
    globalmente. Deve ser chamada uma unica vez no inicio do monitoramento.

    Args:
        callback: Funcao que recebe a string do comando capturado.
            Fornecida pelo modulo monitoramento/analisador_tempo_real.py.
    """
    _estado["callback"] = callback
    builtins.input = _input_interceptado
    logger.info("Hook de input() configurado com sucesso.")


def iniciar_monitoramento(callback: Callable[[str], None]) -> None:
    """Inicia o loop de leitura de stdin em thread separada.

    Le continuamente de sys.stdin via readline() e encaminha cada linha
    nao vazia ao callback. O loop e encerrado quando _estado["executando"]
    for setado como False por um sinal externo.

    Executa em thread daemon para que o processo principal possa encerrar
    sem aguardar o fim do loop de leitura.

    Args:
        callback: Funcao que recebe a string bruta do comando capturado.
    """
    _estado["executando"] = True
    _estado["callback"] = callback

    configurar_hook(callback)

    thread = threading.Thread(
        target=_loop_leitura_stdin,
        args=(callback,),
        name="thread-coletor-stdin",
        daemon=True,
    )
    thread.start()
    logger.info("Loop de monitoramento iniciado na thread '%s'.", thread.name)


def _loop_leitura_stdin(callback: Callable[[str], None]) -> None:
    """Executa o loop continuo de leitura de sys.stdin.

    Usa os.read(0) como alternativa ao readline() para capturar entradas
    que bypasses o buffer do Python (ex: pipes e redirecionamentos).
    Limitado a 4096 bytes por leitura — suficiente para qualquer comando
    de terminal valido e evita alocacao excessiva de memoria.

    Args:
        callback: Funcao que recebe o comando capturado apos limpeza.
    """
    logger.debug("Loop de leitura de stdin iniciado.")

    while _estado.get("executando", False):
        try:
            dados_brutos = os.read(0, 4096)

            if not dados_brutos:
                # EOF recebido — stdin foi fechado (ex: pipe encerrado).
                logger.info("EOF em stdin. Encerrando loop de coleta.")
                break

            comando = dados_brutos.decode("utf-8", errors="replace").strip()

            if comando:
                try:
                    callback(comando)
                except Exception as erro:
                    logger.debug(
                        "Erro no callback apos leitura de stdin: %s",
                        erro,
                        exc_info=True,
                    )

        except OSError as erro:
            # OSError acontece ao fechar o fd 0 durante o shutdown.
            logger.debug("Erro de I/O na leitura de stdin: %s", erro, exc_info=True)
            break

    logger.debug("Loop de leitura de stdin encerrado.")


def encerrar_monitoramento() -> None:
    """Sinaliza o encerramento do loop de monitoramento e restaura input().

    Restaura builtins.input para a implementacao original, garantindo que
    o terminal retorne ao comportamento padrao apos o shutdown do Sentinela.
    """
    _estado["executando"] = False
    builtins.input = _input_original
    logger.info("Monitoramento encerrado e input() restaurado.")


def coletar_historico_bash() -> list[str]:
    """Le e desduplicar os comandos do arquivo ~/.bash_history.

    Usada exclusivamente para enriquecer o dataset de treinamento —
    nunca durante o monitoramento ativo. A ordem de insercao e preservada
    via dict (Python 3.7+) para manter a sequencia cronologica dos comandos
    ao remover duplicatas.

    Returns:
        Lista de comandos unicos na ordem em que apareceram pela primeira
        vez no historico. Retorna lista vazia se o arquivo nao existir
        ou nao puder ser lido.
    """
    caminho_historico = os.path.expanduser("~/.bash_history")

    if not os.path.isfile(caminho_historico):
        logger.info("Arquivo ~/.bash_history nao encontrado. Retornando lista vazia.")
        return []

    try:
        with open(caminho_historico, "r", encoding="utf-8", errors="replace") as arquivo:
            # Dict preserva insercao e elimina duplicatas em O(n).
            comandos_unicos: dict[str, None] = {}
            for linha in arquivo:
                comando = linha.strip()
                if comando and not comando.startswith("#"):
                    comandos_unicos[comando] = None

        logger.info(
            "Historico bash coletado: %d comandos unicos.", len(comandos_unicos)
        )
        return list(comandos_unicos.keys())

    except OSError as erro:
        logger.debug(
            "Falha ao ler ~/.bash_history: %s", erro, exc_info=True
        )
        return []