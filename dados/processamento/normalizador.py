"""
Normalizacao e padronizacao de comandos brutos do terminal.

Aplica transformacoes deterministicas para reduzir variacao irrelevante
antes da extracao de caracteristicas TF-IDF. A regra central e:
preservar a intencao do comando, remover apenas o ruido sintatico.

Este modulo e usado em dois contextos:
    - Pre-processamento do dataset de treino (fase offline)
    - Normalizacao em tempo real antes do classificador (fase online)
"""

import logging
import re

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Dicionario de aliases — expansao para forma canonica antes da analise.
# Aliases sao substituidos apenas quando aparecem como token isolado no
# inicio do comando, evitando falsos matches em argumentos (ex: 'g' em '--flag').
# ---------------------------------------------------------------------------
ALIASES: dict[str, str] = {
    "ll": "ls -la",
    "la": "ls -a",
    "l": "ls -CF",
    "cls": "clear",
    "g": "git",
    "py": "python3",
    "py3": "python3",
    "pip3": "pip",
    "mk": "mkdir",
    "md": "mkdir",
    "rd": "rmdir",
    "c": "cd",
    "q": "exit",
    "x": "exit",
    "h": "history",
    "j": "jobs",
    "k": "kill",
    "..": "cd ..",
    "...": "cd ../..",
}

# ---------------------------------------------------------------------------
# Padroes de substituicao — compilados uma unica vez no nivel de modulo
# para nao recompilar a cada chamada de normalizar() (eficiencia em O(1)).
# ---------------------------------------------------------------------------

# IPs IPv4: 192.168.1.1, 10.0.0.1 etc.
_RE_IP = re.compile(
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b"
)

# Hashes hexadecimais: sequencias de 8+ chars hex puros (ex: ab3f9c12).
# Minimo de 8 para nao substituir argumentos curtos como '777' ou 'a1'.
_RE_HASH = re.compile(
    r"\b[0-9a-fA-F]{8,}\b"
)

# Caminhos com componentes numericos aleatorios: /tmp/file12345 → /tmp/file.
# Substitui apenas os digitos que sucedem letras dentro de segmentos de caminho.
_RE_NUMEROS_EM_CAMINHO = re.compile(
    r"(?<=[a-zA-Z_])\d{3,}"
)

# Senhas explicitas em flags comuns: -p senha123, --password=abc, senha=xyz.
# Substitui o valor apos o indicador de credencial por SENHA.
_RE_SENHA = re.compile(
    r"(?i)(?:(?<=-p\s)\S+"
    r"|(?<=--password[=\s])\S+"
    r"|(?<=--passwd[=\s])\S+"
    r"|\bpassword=\S+"
    r"|\bsenha=\S+"
    r"|\btoken=\S+"
    r"|\bsecret=\S+)",
)

# Multiplos espacos internos → espaco unico (aplicado apos as demais substituicoes).
_RE_ESPACOS_MULTIPLOS = re.compile(r" {2,}")


def normalizar(texto_comando: str) -> str:
    """Limpa e padroniza um comando bruto para uso no pipeline de ML.

    Transformacoes aplicadas em ordem fixa (a ordem importa):
        1. Strip e colapso de espacos multiplos.
        2. Conversao para minusculas.
        3. Expansao de aliases conhecidos.
        4. Substituicao de IPs por marcador 'IP'.
        5. Substituicao de hashes hexadecimais por marcador 'HASH'.
        6. Remocao de sufixos numericos aleatorios em caminhos.
        7. Anonimizacao de senhas/tokens explicitos por marcador 'SENHA'.
        8. Colapso final de espacos gerados pelas substituicoes.

    Args:
        texto_comando: String bruta do comando capturado do terminal.

    Returns:
        Comando normalizado em lowercase com marcadores no lugar de
        valores variaveis. String vazia retorna string vazia.
    """
    if not texto_comando:
        return ""

    # Passo 1: Remove espacos nas bordas e normaliza espacos internos.
    comando = texto_comando.strip()
    comando = _RE_ESPACOS_MULTIPLOS.sub(" ", comando)

    # Passo 2: Minusculas — 'RM -RF' e 'rm -rf' sao o mesmo comando.
    comando = comando.lower()

    # Passo 3: Expansao de aliases — apenas o primeiro token do comando
    # e considerado alias para evitar substituicoes em argumentos.
    comando = _expandir_alias(comando)

    # Passo 4: IPs — /connect 192.168.1.1 → /connect IP
    comando = _RE_IP.sub("IP", comando)

    # Passo 5: Hashes — rm abcdef12 → rm HASH
    comando = _RE_HASH.sub("HASH", comando)

    # Passo 6: Sufixos numericos em caminhos — /tmp/file12345 → /tmp/file
    comando = _RE_NUMEROS_EM_CAMINHO.sub("", comando)

    # Passo 7: Credenciais explicitas — -p minhasenha → -p SENHA
    comando = _RE_SENHA.sub("SENHA", comando)

    # Passo 8: Colapso final de espacos que podem ter surgido das substituicoes.
    comando = _RE_ESPACOS_MULTIPLOS.sub(" ", comando).strip()

    logger.debug("Normalizado: '%s' → '%s'", texto_comando, comando)
    return comando


def _expandir_alias(comando: str) -> str:
    """Substitui o primeiro token do comando se for um alias conhecido.

    Verifica apenas o token inicial (separado por espaco) para evitar
    que argumentos como '-g' ou 'flag' sejam erroneamente expandidos.

    Args:
        comando: Comando em lowercase com espacos ja normalizados.

    Returns:
        Comando com o alias expandido, ou o mesmo comando se nao houver
        correspondencia no dicionario ALIASES.
    """
    partes = comando.split(" ", maxsplit=1)
    primeiro_token = partes[0]

    if primeiro_token not in ALIASES:
        return comando

    expansao = ALIASES[primeiro_token]
    resto = partes[1] if len(partes) > 1 else ""
    resultado = f"{expansao} {resto}".strip() if resto else expansao

    logger.debug("Alias expandido: '%s' → '%s'", primeiro_token, resultado)
    return resultado


def normalizar_lista(lista_comandos: list[str]) -> list[str]:
    """Aplica normalizar() a cada elemento de uma lista de comandos.

    Preserva a ordem original da lista — essencial para manter o
    alinhamento com os rotulos durante o pre-processamento do dataset.

    Args:
        lista_comandos: Lista de strings com comandos brutos.

    Returns:
        Nova lista com cada comando normalizado, na mesma ordem.
        Strings vazias ou None na entrada resultam em strings vazias
        na saida, sem interrupcao do processamento.
    """
    return [normalizar(cmd) for cmd in lista_comandos]