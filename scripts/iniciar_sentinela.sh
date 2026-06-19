#!/bin/bash
# =============================================================================
# iniciar_sentinela.sh
#
# Valida o ambiente e inicia o monitoramento do Sentinela IA.
#
# Uso:
#   ./scripts/iniciar_sentinela.sh
#
# Pode ser chamado diretamente pelo administrador ou configurado como
# ExecStart em uma unit systemd para inicializacao automatica no boot.
# =============================================================================

set -euo pipefail

# --- Cores para saida no terminal -------------------------------------------

VERDE="\033[0;32m"
VERMELHO="\033[0;31m"
AMARELO="\033[1;33m"
RESET="\033[0m"

# --- Posiciona no diretorio raiz do projeto ---------------------------------
# BASH_SOURCE[0] resolve o caminho real do script mesmo quando chamado via
# symlink ou de outro diretorio, evitando caminhos relativos quebrados.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR" || exit 1

echo -e "${AMARELO}=== Sentinela IA - Inicializando... ===${RESET}"
echo -e "${AMARELO}Diretorio do projeto: $PROJECT_DIR${RESET}"
echo ""

# --- 1. Verifica Python 3 ---------------------------------------------------

if ! command -v python3 &> /dev/null; then
    echo -e "${VERMELHO}ERRO: Python 3 nao encontrado. Instale Python 3.10+.${RESET}"
    exit 1
fi

# Valida versao minima (3.10) — union types e match/case requerem 3.10+.
PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d'.' -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d'.' -f2)

if [ "$PYTHON_MAJOR" -lt 3 ] || { [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 10 ]; }; then
    echo -e "${VERMELHO}ERRO: Python $PYTHON_VERSION encontrado, mas e necessario 3.10+.${RESET}"
    exit 1
fi

echo -e "${VERDE}[OK] Python $PYTHON_VERSION encontrado.${RESET}"

# --- 2. Verifica arquivo .env -----------------------------------------------

if [ ! -f ".env" ]; then
    echo -e "${VERMELHO}ERRO: Arquivo .env nao encontrado.${RESET}"
    echo -e "${AMARELO}Copie .env.exemplo para .env e configure as variaveis obrigatorias:${RESET}"
    echo -e "${AMARELO}  cp .env.exemplo .env${RESET}"
    exit 1
fi

echo -e "${VERDE}[OK] Arquivo .env encontrado.${RESET}"

# --- 3. Verifica e instala dependencias -------------------------------------

echo -e "${AMARELO}Verificando dependencias Python...${RESET}"

if ! python3 -c "import joblib, pandas, sklearn, dotenv, requests, schedule" 2>/dev/null; then
    echo -e "${AMARELO}Dependencias faltando. Instalando via requirements.txt...${RESET}"

    if [ ! -f "requirements.txt" ]; then
        echo -e "${VERMELHO}ERRO: requirements.txt nao encontrado em $PROJECT_DIR.${RESET}"
        exit 1
    fi

    if ! pip3 install -r requirements.txt; then
        echo -e "${VERMELHO}ERRO: Falha ao instalar dependencias. Verifique pip e requirements.txt.${RESET}"
        exit 1
    fi

    echo -e "${VERDE}[OK] Dependencias instaladas com sucesso.${RESET}"
else
    echo -e "${VERDE}[OK] Dependencias satisfeitas.${RESET}"
fi

# --- 4. Verifica artefatos do modelo (Regra de Negocio 7 — Fail-Fast) -------

MODELO_PATH="modelo/artefatos/modelo_final.pkl"
VETORIZADOR_PATH="modelo/artefatos/vetorizador.pkl"

if [ ! -f "$MODELO_PATH" ] || [ ! -f "$VETORIZADOR_PATH" ]; then
    echo -e "${VERMELHO}ERRO: Modelo ou vetorizador nao encontrados em modelo/artefatos/.${RESET}"

    [ ! -f "$MODELO_PATH" ] && echo -e "${VERMELHO}  Faltando: $MODELO_PATH${RESET}"
    [ ! -f "$VETORIZADOR_PATH" ] && echo -e "${VERMELHO}  Faltando: $VETORIZADOR_PATH${RESET}"

    echo -e "${AMARELO}Execute o treinamento primeiro:${RESET}"
    echo -e "${AMARELO}  python3 modelo/treinamento/treinador.py${RESET}"
    exit 1
fi

echo -e "${VERDE}[OK] Artefatos do modelo encontrados.${RESET}"

# --- 5. Verifica permissao de escrita no diretorio de log -------------------

# Extrai LOG_PATH do .env sem executar o arquivo (evita injecao de codigo).
# cut -d'=' -f2- captura tudo apos o primeiro '=', suportando valores com '='.
LOG_PATH=$(grep -E "^LOG_PATH=" .env | cut -d'=' -f2- | tr -d '"' | tr -d "'")

if [ -n "$LOG_PATH" ]; then
    LOG_DIR=$(dirname "$LOG_PATH")

    # Cria o diretorio de log se nao existir (ex: /var/log/).
    if ! mkdir -p "$LOG_DIR" 2>/dev/null; then
        echo -e "${VERMELHO}ERRO: Sem permissao para criar o diretorio de log: $LOG_DIR${RESET}"
        echo -e "${AMARELO}Execute como root ou ajuste as permissoes:${RESET}"
        echo -e "${AMARELO}  sudo mkdir -p $LOG_DIR && sudo chown $(whoami) $LOG_DIR${RESET}"
        exit 1
    fi

    if [ ! -w "$LOG_DIR" ]; then
        echo -e "${VERMELHO}ERRO: Sem permissao de escrita no diretorio de log: $LOG_DIR${RESET}"
        exit 1
    fi

    echo -e "${VERDE}[OK] Diretorio de log acessivel: $LOG_DIR${RESET}"
else
    echo -e "${AMARELO}[AVISO] LOG_PATH nao definido no .env. Logs irao para o terminal.${RESET}"
fi

# --- 6. Inicia o Sentinela IA -----------------------------------------------

echo ""
echo -e "${VERDE}============================================${RESET}"
echo -e "${VERDE}  Sentinela IA iniciando...${RESET}"
echo -e "${VERDE}============================================${RESET}"
echo -e "${AMARELO}Pressione Ctrl+C para encerrar com seguranca.${RESET}"
echo ""

# Executa em foreground — compativel com systemd (Type=simple) e
# terminais interativos. O main.py captura SIGINT/SIGTERM internamente.
python3 main.py

# Chegamos aqui apenas se main.py encerrar normalmente (ex: via sinal tratado).
echo ""
echo -e "${AMARELO}Sentinela IA finalizado.${RESET}"