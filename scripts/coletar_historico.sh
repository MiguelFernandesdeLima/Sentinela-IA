#!/bin/bash
# =============================================================================
# coletar_historico.sh
#
# Extrai e consolida o historico de comandos bash de todos os usuarios
# do sistema em um unico arquivo bruto para enriquecimento do dataset.
#
# Uso:
#   ./scripts/coletar_historico.sh
#
# Saida:
#   dados/datasets/brutos/historico_consolidado_YYYYMMDD_HHMMSS.txt
#
# Notas:
#   - Executar como root para acessar historicos de todos os usuarios.
#   - O arquivo gerado sera usado pelo rotulador_manual.py para rotulagem.
#   - Coletas anteriores nao sao sobrescritas (timestamp no nome do arquivo).
# =============================================================================

set -euo pipefail
# set -e: encerra em qualquer erro nao tratado.
# set -u: trata variaveis nao definidas como erro.
# set -o pipefail: propaga erro em pipes (ex: cmd1 | cmd2 falha se cmd1 falhar).

# --- Configuracao -----------------------------------------------------------

SAIDA="dados/datasets/brutos/historico_consolidado_$(date +%Y%m%d_%H%M%S).txt"
TEMP_FILE="${SAIDA}.tmp"

# --- Preparacao do ambiente -------------------------------------------------

mkdir -p dados/datasets/brutos

# Cria (ou trunca) o arquivo de saida antes de iniciar a coleta.
: > "$SAIDA"

echo "Iniciando coleta de historico bash..."
echo "Destino: $SAIDA"
echo ""

# --- Coleta do usuario atual ------------------------------------------------

if [ -f "$HOME/.bash_history" ] && [ -r "$HOME/.bash_history" ]; then
    echo "[+] Coletando historico do usuario atual: $(whoami)"
    cat "$HOME/.bash_history" >> "$SAIDA"
    echo "" >> "$SAIDA"
else
    echo "[-] Historico do usuario atual nao encontrado ou sem permissao de leitura."
fi

# --- Coleta dos usuarios com home em /home/ ---------------------------------

if [ -d "/home" ]; then
    for user_home in /home/*/; do
        # Verifica se e um diretorio valido (evita glob sem match).
        [ -d "$user_home" ] || continue

        history_path="${user_home}.bash_history"

        if [ -f "$history_path" ] && [ -r "$history_path" ]; then
            nome_usuario=$(basename "$user_home")
            echo "[+] Coletando historico de: $nome_usuario"
            cat "$history_path" >> "$SAIDA"
            echo "" >> "$SAIDA"
        fi
    done
else
    echo "[-] Diretorio /home nao encontrado. Ignorando coleta de usuarios."
fi

# --- Coleta do root (somente se acessivel) ----------------------------------

if [ -f "/root/.bash_history" ] && [ -r "/root/.bash_history" ]; then
    echo "[+] Coletando historico do root."
    cat /root/.bash_history >> "$SAIDA"
    echo "" >> "$SAIDA"
else
    echo "[-] Historico do root nao encontrado ou sem permissao. Ignorando."
fi

# --- Pos-processamento ------------------------------------------------------

# Remove linhas vazias e linhas com apenas espacos em branco.
sed -i '/^[[:space:]]*$/d' "$SAIDA"

# Remove linhas de timestamp do bash (formato: #1234567890).
# Geradas quando HISTTIMEFORMAT esta configurado — nao sao comandos reais.
sed -i '/^#[0-9]\+$/d' "$SAIDA"

# Remove duplicatas exatas mantendo a primeira ocorrencia de cada comando.
# awk '!seen[$0]++' percorre em O(n) usando hash interno — mais eficiente
# que sort | uniq pois preserva a ordem original das linhas.
awk '!seen[$0]++' "$SAIDA" > "$TEMP_FILE"
mv "$TEMP_FILE" "$SAIDA"

# --- Relatorio final --------------------------------------------------------

TOTAL=$(wc -l < "$SAIDA")

echo ""
echo "=================================================="
echo "Coleta concluida."
echo "  Comandos unicos salvos: $TOTAL"
echo "  Arquivo:                $SAIDA"
echo "=================================================="
echo ""
echo "Proximo passo: execute o rotulador manual com:"
echo "  python3 dados/coleta/rotulador_manual.py $SAIDA"