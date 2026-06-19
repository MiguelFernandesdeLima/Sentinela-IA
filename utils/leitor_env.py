"""
Fachada para carregamento e validacao das variaveis de ambiente.

Serve como ponto de entrada unico para o main.py validar configuracoes
antes de iniciar qualquer outro modulo. A carga real do .env e feita
pelo proprio configuracoes.py no momento do import — este modulo apenas
coordena a chamada e trata a excecao de forma adequada para o contexto
de inicializacao (Regra de Negocio 7 — Fail-Fast).

Importado por:
    - main.py (carregar_variaveis na inicializacao)
"""

import logging
import sys

logger = logging.getLogger(__name__)


def carregar_variaveis() -> bool:
    """Carrega e valida todas as variaveis de ambiente obrigatorias.

    Importa config.configuracoes (que executa load_dotenv() no import)
    e chama validar_configuracoes() para verificar se todas as variaveis
    obrigatorias foram definidas. Aborta o processo com sys.exit(1) se
    qualquer variavel obrigatoria estiver ausente ou vazia.

    Returns:
        True se todas as variaveis obrigatorias estiverem presentes e validas.

    Raises:
        SystemExit: Com codigo 1 se a validacao falhar — o processo nao
            deve continuar sem configuracao completa.
    """
    try:
        from config import configuracoes
        configuracoes.validar_configuracoes()
        logger.info("Variaveis de ambiente carregadas e validadas com sucesso.")
        return True

    except ValueError as erro:
        # ValueError indica variavel obrigatoria ausente ou vazia.
        # Mensagem direta no terminal pois o logger de arquivo pode ainda
        # nao estar configurado neste ponto da inicializacao.
        print(f"ERRO DE CONFIGURACAO: {erro}")
        print("Verifique o arquivo .env e certifique-se de que todas as variaveis obrigatorias estao definidas.")
        print("Consulte .env.exemplo para referencia.")
        logger.error(
            "Inicializacao abortada por configuracao invalida: %s", erro
        )
        sys.exit(1)

    except Exception as erro:
        # Captura falhas inesperadas no import do configuracoes.py
        # (ex: syntax error no .env, permissao negada).
        print(f"ERRO INESPERADO ao carregar configuracoes: {erro}")
        logger.error(
            "Falha inesperada ao carregar variaveis de ambiente: %s",
            erro,
            exc_info=True,
        )
        sys.exit(1)