"""
Identificacao do usuario ativo no sistema.

Este modulo nao realiza autenticacao — apenas expoe quem esta executando
os comandos para que os modulos de log e alerta possam anexar essa
informacao a cada evento registrado.
"""

import getpass
import logging

logger = logging.getLogger(__name__)


def obter_usuario_atual() -> str:
    """Retorna o nome do usuario logado no sistema operacional.

    Usa getpass.getuser(), que consulta as variaveis de ambiente USER/LOGNAME
    e, como fallback, o banco de dados de senhas do SO (pwd.getpwuid).

    Returns:
        Nome do usuario ativo, ou "desconhecido" se nao for possivel
        determinar (ex: ambiente containerizado sem usuario mapeado).
    """
    try:
        usuario = getpass.getuser()
        return usuario
    except Exception as erro:
        # Registra em DEBUG para auditoria sem expor stacktrace no terminal.
        # A string "desconhecido" e intencional: permite que o sistema
        # continue operando mesmo em ambientes com pwd corrompido.
        logger.debug(
            "Nao foi possivel obter o usuario atual: %s", erro, exc_info=True
        )
        return "desconhecido"


def usuario_eh_root() -> bool:
    """Verifica se o usuario ativo e o root do sistema.

    Usado pelos modulos de log e alerta para sinalizar eventos com
    privilegio elevado — root e o maior alvo em contas comprometidas
    (Regra de Negocio 6: sem bypass por usuario, incluindo root).

    Returns:
        True se o usuario atual for "root", False caso contrario.
    """
    return obter_usuario_atual() == "root"