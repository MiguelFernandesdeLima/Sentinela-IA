"""
Configuracoes globais do Sentinela IA.

Todas as variaveis de ambiente sao carregadas aqui e expostas como
constantes de modulo. Nenhum outro modulo deve chamar os.getenv()
diretamente — centralizar evita divergencias de valor entre modulos
e facilita auditoria de configuracao em um unico ponto.

Ordem de prioridade para resolucao de conflito:
    Seguranca > Tratamento de erros > Manutenibilidade.
"""

import os

from dotenv import load_dotenv

# Carrega o .env da raiz do projeto. override=False garante que variaveis
# ja presentes no ambiente do SO nao sejam sobrescritas pelo arquivo.
load_dotenv(override=False)


# ---------------------------------------------------------------------------
# Variaveis obrigatórias — sem fallback intencional.
# Se alguma estiver ausente, int(None) ou a atribuicao direta levantarao
# excecao aqui; validar_configuracoes() detecta isso de forma mais clara.
# ---------------------------------------------------------------------------

NIVEL_CRITICO: int | None = (
    int(os.getenv("NIVEL_CRITICO"))  # type: ignore[arg-type]
    if os.getenv("NIVEL_CRITICO") is not None
    else None
)

LOG_PATH: str | None = os.getenv("LOG_PATH")

WEBHOOK_URL: str | None = os.getenv("WEBHOOK_URL")


# ---------------------------------------------------------------------------
# Variaveis com fallback — o sistema funciona com valores padrao seguros.
# ---------------------------------------------------------------------------

# 50ms e o limite maximo de inferencia (Regra de Negocio 2).
TIMEOUT_MS: int = int(os.getenv("TIMEOUT_MS", "50"))

# Retencao de logs em dias ativos antes de compressao (Regra de Negocio 5).
RETENCAO_DIAS: int = int(os.getenv("RETENCAO_DIAS", "30"))

# Caminhos dos artefatos de modelo — podem ser sobrescritos no .env para
# apontar para versoes alternativas sem alterar o codigo.
CAMINHO_MODELO: str = os.getenv(
    "CAMINHO_MODELO", "modelo/artefatos/modelo_final.pkl"
)
CAMINHO_VETORIZADOR: str = os.getenv(
    "CAMINHO_VETORIZADOR", "modelo/artefatos/vetorizador.pkl"
)


# ---------------------------------------------------------------------------
# Constantes fixas — nao vem do .env, fazem parte da logica de negocio.
# ---------------------------------------------------------------------------

# Mapeamento canonico de nivel numerico para rotulo textual.
# Usado em logs, alertas e formatacao de saida no terminal.
NIVEIS: dict[int, str] = {
    0: "SEGURO",
    1: "SUSPEITO",
    2: "CRITICO",
}

# Variaveis obrigatórias agrupadas para iteracao na validacao.
# Adicionadas aqui como constante para nao duplicar a lista em outros modulos.
_VARIAVEIS_OBRIGATORIAS: dict[str, object] = {
    "NIVEL_CRITICO": NIVEL_CRITICO,
    "LOG_PATH": LOG_PATH,
    "WEBHOOK_URL": WEBHOOK_URL,
}


def validar_configuracoes() -> None:
    """Verifica se todas as variaveis obrigatorias foram carregadas.

    Deve ser chamada pelo main.py antes de qualquer outra operacao do
    sistema (Regra de Negocio 7 — Fail-Fast). Nao tenta corrigir
    configuracoes ausentes — apenas reporta e interrompe.

    Raises:
        ValueError: Se qualquer variavel obrigatoria estiver ausente (None)
            ou for uma string vazia apos strip.
    """
    for nome, valor in _VARIAVEIS_OBRIGATORIAS.items():
        if valor is None:
            raise ValueError(f"Configuracao faltando: {nome}")

        # Strings vazias ("") sao tecnicamente diferentes de None mas
        # igualmente invalidas como configuracao — rejeitamos aqui.
        if isinstance(valor, str) and not valor.strip():
            raise ValueError(f"Configuracao faltando: {nome}")