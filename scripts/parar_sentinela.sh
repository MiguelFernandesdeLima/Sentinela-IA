#!/bin/bash
# =============================================================================
# parar_sentinela.sh
#
# Encerra o processo do Sentinela IA de forma segura, priorizando o
# desligamento limpo via SIGINT antes de recorrer ao SIGKILL.
#
# Uso:
#   ./scripts/parar_sentinela.sh
#
# Fluxo:
#   1. Localiza o PID do processo main.py.
#   2. Envia SIGINT para acionar o handler de desligamento limpo do main.py
#      (salva fila de eventos, encerra thread de monitoramento).
#   3. Aguarda ate 5 segundos para finalizacao voluntaria.
#   4. Se nao finalizar, envia SIGKILL e confirma encerramento.
# =============================================================================

set -uo pipefail
# Nota: set -e nao e usado aqui intencionalmente — pgrep retorna codigo 1
# quando nenhum processo e encontrado, o que encerraria o script prematuramente.

# --- Cores para saida no terminal -------------------------------------------

VERDE="\033[0;32m"
VERMELHO="\033[0;31m"
AMARELO="\033[1;33m"
RESET="\033[0m"

# --- Constantes -------------------------------------------------------------

TIMEOUT_SEGUNDOS=5
PADRAO_PROCESSO="python3 main.py"
PADRAO_ALTERNATIVO="python main.py"

# --- Inicio -----------------------------------------------------------------

echo -e "${AMARELO}=== Sentinela IA - Encerrando... ===${RESET}"
echo ""

# --- 1. Localiza processos do Sentinela IA ----------------------------------

# pgrep retorna codigo 1 se nenhum processo for encontrado — ignoramos
# o erro com || true para nao abortar o script com set -uo pipefail.
PIDS=$(pgrep -f "$PADRAO_PROCESSO" 2>/dev/null || pgrep -f "$PADRAO_ALTERNATIVO" 2>/dev/null || true)

if [ -z "$PIDS" ]; then
    echo -e "${AMARELO}Nenhum processo do Sentinela IA em execucao.${RESET}"
    exit 0
fi

echo -e "${AMARELO}Processos encontrados: $PIDS${RESET}"

# --- 2. Envia SIGINT para desligamento limpo --------------------------------
# SIGINT aciona o handler de sinal no main.py, que salva a fila de eventos
# e encerra o interceptador antes de finalizar o processo.

echo -e "${AMARELO}Enviando SIGINT para desligamento limpo...${RESET}"

for pid in $PIDS; do
    if kill -SIGINT "$pid" 2>/dev/null; then
        echo -e "  [->] SIGINT enviado para PID $pid."
    else
        echo -e "${AMARELO}  [!] PID $pid nao acessivel (pode ja ter encerrado).${RESET}"
    fi
done

# --- 3. Aguarda finalizacao voluntaria (ate TIMEOUT_SEGUNDOS) ---------------

echo -e "${AMARELO}Aguardando finalizacao limpa (ate ${TIMEOUT_SEGUNDOS} segundos)...${RESET}"

tempo_restante=$TIMEOUT_SEGUNDOS

while [ "$tempo_restante" -gt 0 ]; do
    PIDS_ATIVOS=$(pgrep -f "$PADRAO_PROCESSO" 2>/dev/null || pgrep -f "$PADRAO_ALTERNATIVO" 2>/dev/null || true)

    if [ -z "$PIDS_ATIVOS" ]; then
        echo ""
        echo -e "${VERDE}Sentinela IA encerrado com sucesso (desligamento limpo).${RESET}"
        exit 0
    fi

    echo -ne "\r${AMARELO}  Aguardando... ${tempo_restante}s restantes.  ${RESET}"
    sleep 1
    tempo_restante=$((tempo_restante - 1))
done

echo ""

# --- 4. Forcando encerramento via SIGKILL -----------------------------------
# Chegamos aqui apenas se o processo nao respondeu ao SIGINT dentro do timeout.
# SIGKILL nao pode ser ignorado ou capturado — encerramento imediato garantido.

echo -e "${VERMELHO}Processo nao finalizou voluntariamente. Forcando encerramento (SIGKILL)...${RESET}"

for pid in $PIDS; do
    if kill -SIGKILL "$pid" 2>/dev/null; then
        echo -e "  [->] SIGKILL enviado para PID $pid."
    fi
done

# Aguarda brevemente para o SO processar o SIGKILL antes de verificar.
sleep 1

# --- 5. Confirmacao final ---------------------------------------------------

PIDS_REMANESCENTES=$(pgrep -f "$PADRAO_PROCESSO" 2>/dev/null || pgrep -f "$PADRAO_ALTERNATIVO" 2>/dev/null || true)

if [ -z "$PIDS_REMANESCENTES" ]; then
    echo -e "${VERDE}Sentinela IA forcado a encerrar (SIGKILL aplicado).${RESET}"
    echo -e "${AMARELO}Aviso: o desligamento foi forcado — a fila de eventos pode nao ter sido salva.${RESET}"
    exit 0
else
    echo -e "${VERMELHO}ERRO: Nao foi possivel encerrar o Sentinela IA.${RESET}"
    echo -e "${VERMELHO}PIDs remanescentes: $PIDS_REMANESCENTES${RESET}"
    echo -e "${AMARELO}Tente manualmente: kill -9 $PIDS_REMANESCENTES${RESET}"
    exit 1
fi