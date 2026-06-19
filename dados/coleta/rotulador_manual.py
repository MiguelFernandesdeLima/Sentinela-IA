"""
Rotulador manual de comandos para construcao do dataset de treinamento.

Ferramenta utilitaria de linha de comando — nao deve ser importada por
nenhum modulo do sistema em producao. Uso exclusivo na fase de preparacao
dos dados, executada manualmente pelo administrador.

Uso:
    python3 dados/coleta/rotulador_manual.py

Fluxo:
    1. Le comandos brutos de dados/datasets/brutos/comandos_brutos.txt
    2. Exibe cada comando e aguarda rotulo do administrador (0, 1 ou 2)
    3. Salva o dataset rotulado em dados/datasets/tratados/dataset_rotulado.csv
"""

import csv
import logging
import os
import sys

logger = logging.getLogger(__name__)

# Caminhos padrao — podem ser sobrescritos nos argumentos do bloco main.
_CAMINHO_BRUTOS_PADRAO = os.path.join(
    "dados", "datasets", "brutos", "comandos_brutos.txt"
)
_CAMINHO_TRATADOS_PADRAO = os.path.join(
    "dados", "datasets", "tratados", "dataset_rotulado.csv"
)

# Rotulos validos aceitos como entrada do administrador.
_NIVEIS_VALIDOS = {"0", "1", "2"}
_COMANDO_SAIR = "sair"


def carregar_comandos_brutos(caminho_arquivo: str) -> list[str]:
    """Le um arquivo de comandos brutos e retorna uma lista de strings.

    Aceita arquivos .txt (um comando por linha) e .csv (coluna 'comando'
    ou primeira coluna, se nao houver cabecalho). Linhas vazias e
    comentarios (iniciados com #) sao ignorados.

    Args:
        caminho_arquivo: Caminho para o arquivo de comandos brutos.
            Esperado em dados/datasets/brutos/.

    Returns:
        Lista de strings com os comandos carregados, sem duplicatas,
        preservando a ordem de aparecimento.

    Raises:
        FileNotFoundError: Se o arquivo nao existir no caminho informado.
        OSError: Se ocorrer falha de leitura no arquivo.
    """
    if not os.path.isfile(caminho_arquivo):
        raise FileNotFoundError(
            f"Arquivo de comandos brutos nao encontrado: {caminho_arquivo}"
        )

    extensao = os.path.splitext(caminho_arquivo)[1].lower()
    comandos: list[str] = []

    try:
        with open(caminho_arquivo, "r", encoding="utf-8", errors="replace") as arquivo:
            if extensao == ".csv":
                leitor = csv.DictReader(arquivo)
                # Suporta cabecalho 'comando' ou usa a primeira coluna disponivel.
                for linha in leitor:
                    chave = "comando" if "comando" in linha else next(iter(linha))
                    valor = linha[chave].strip()
                    if valor and not valor.startswith("#"):
                        comandos.append(valor)
            else:
                for linha in arquivo:
                    valor = linha.strip()
                    if valor and not valor.startswith("#"):
                        comandos.append(valor)

    except OSError as erro:
        logger.debug(
            "Falha ao ler arquivo de comandos brutos '%s': %s",
            caminho_arquivo,
            erro,
            exc_info=True,
        )
        raise

    # Remove duplicatas preservando ordem de insercao (O(n) via dict).
    sem_duplicatas = list(dict.fromkeys(comandos))
    logger.info(
        "Carregados %d comandos unicos de '%s'.", len(sem_duplicatas), caminho_arquivo
    )
    return sem_duplicatas


def rotular_comandos(lista_comandos: list[str]) -> list[dict]:
    """Exibe cada comando e coleta o nivel de risco digitado pelo administrador.

    Exibe o progresso no formato [atual/total] e aguarda entrada de 0, 1 ou 2.
    Digitar 'sair' interrompe o processo e retorna os rotulos coletados ate
    o momento — rotulos parciais sao validos e podem ser salvos normalmente.

    Args:
        lista_comandos: Lista de strings com os comandos a serem rotulados.

    Returns:
        Lista de dicionarios no formato {"comando": str, "nivel": int},
        contendo apenas os comandos efetivamente rotulados antes de 'sair'.
    """
    total = len(lista_comandos)
    rotulados: list[dict] = []

    print("\n--- Rotulador Manual de Comandos ---")
    print("Niveis: 0=Seguro | 1=Suspeito | 2=Critico")
    print("Digite 'sair' a qualquer momento para encerrar e salvar o progresso.\n")

    for indice, comando in enumerate(lista_comandos, start=1):
        print(f"Comando [{indice}/{total}]: {comando}")

        nivel_str = _coletar_nivel_valido()

        if nivel_str == _COMANDO_SAIR:
            print(f"\nRotulacao interrompida pelo administrador em [{indice}/{total}].")
            break

        rotulados.append({"comando": comando, "nivel": int(nivel_str)})

    logger.info("%d comandos rotulados de %d disponíveis.", len(rotulados), total)
    return rotulados


def _coletar_nivel_valido() -> str:
    """Solicita o nivel de risco em loop ate receber entrada valida.

    Aceita apenas '0', '1', '2' ou 'sair'. Entradas invalidas exibem
    mensagem de aviso e repetem a solicitacao sem interromper o fluxo.

    Returns:
        String '0', '1', '2' ou 'sair'.
    """
    while True:
        try:
            entrada = input("Nivel (0=Seguro, 1=Suspeito, 2=Critico): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            # EOF ou Ctrl+C durante a coleta tratado como 'sair'.
            print()
            return _COMANDO_SAIR

        if entrada == _COMANDO_SAIR:
            return _COMANDO_SAIR

        if entrada in _NIVEIS_VALIDOS:
            return entrada

        print(f"Entrada invalida '{entrada}'. Digite 0, 1, 2 ou 'sair'.")


def salvar_dataset_rotulado(lista_rotulada: list[dict], caminho_saida: str) -> None:
    """Salva o dataset rotulado em CSV com cabecalho 'comando,nivel'.

    Cria o diretorio de destino automaticamente se nao existir. O arquivo
    e sobrescrito se ja existir — intencional para permitir rerotulagem.

    Args:
        lista_rotulada: Lista de dicionarios {"comando": str, "nivel": int}.
        caminho_saida: Caminho completo do arquivo CSV de saida.
            Esperado em dados/datasets/tratados/.

    Raises:
        ValueError: Se lista_rotulada estiver vazia.
        OSError: Se nao for possivel criar o arquivo no caminho informado.
    """
    if not lista_rotulada:
        raise ValueError(
            "Nao ha comandos rotulados para salvar. Execute a rotulagem primeiro."
        )

    diretorio = os.path.dirname(caminho_saida)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)

    try:
        with open(caminho_saida, "w", encoding="utf-8", newline="") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=["comando", "nivel"])
            escritor.writeheader()
            escritor.writerows(lista_rotulada)

    except OSError as erro:
        logger.debug(
            "Falha ao salvar dataset rotulado em '%s': %s",
            caminho_saida,
            erro,
            exc_info=True,
        )
        raise

    logger.info(
        "Dataset salvo com %d entradas em '%s'.", len(lista_rotulada), caminho_saida
    )
    print(f"\nDataset salvo em '{caminho_saida}' com {len(lista_rotulada)} entradas.")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    caminho_entrada = (
        sys.argv[1] if len(sys.argv) > 1 else _CAMINHO_BRUTOS_PADRAO
    )
    caminho_saida = (
        sys.argv[2] if len(sys.argv) > 2 else _CAMINHO_TRATADOS_PADRAO
    )

    try:
        comandos = carregar_comandos_brutos(caminho_entrada)
    except FileNotFoundError as erro:
        print(f"ERRO: {erro}")
        sys.exit(1)
    except OSError as erro:
        print(f"ERRO ao ler arquivo: {erro}")
        sys.exit(1)

    if not comandos:
        print("Nenhum comando encontrado no arquivo. Encerrando.")
        sys.exit(0)

    rotulados = rotular_comandos(comandos)

    if not rotulados:
        print("Nenhum comando rotulado. Nada sera salvo.")
        sys.exit(0)

    try:
        salvar_dataset_rotulado(rotulados, caminho_saida)
    except (ValueError, OSError) as erro:
        print(f"ERRO ao salvar dataset: {erro}")
        sys.exit(1)