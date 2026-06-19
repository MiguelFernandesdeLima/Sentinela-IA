"""
Gerenciamento do historico em memoria dos eventos analisados pelo Sentinela IA.

Usa uma fila circular (deque com maxlen=1000) para reter os ultimos 1000
eventos sem sobrecarregar a memoria — conforme especificado no modulo de
monitoramento. O formato JSON para persistencia garante leitura humana e
integracao com ferramentas externas de auditoria.

Importado por:
    - monitoramento/analisador_tempo_real.py (adicionar_evento)
    - utils/gerenciador_loop.py (salvar_fila_em_disco no desligamento)
    - main.py (carregar_fila_do_disco na inicializacao)
"""

import json
import logging
import os
from collections import deque
from datetime import datetime

logger = logging.getLogger(__name__)

# Fila circular com capacidade maxima de 1000 eventos. Quando cheia,
# o elemento mais antigo e descartado automaticamente ao adicionar um novo.
_fila: deque = deque(maxlen=1000)

_CAMINHO_BACKUP_PADRAO = "fila_eventos_backup.json"


class FilaEventos:
    """Wrapper singleton para acesso a fila de eventos por outros modulos.

    Fornece interface orientada a objeto sem duplicar a logica das funcoes
    de modulo — delega todas as operacoes para as funcoes publicas deste modulo.
    Usado pelo analisador_tempo_real.py que precisa de uma instancia com estado.
    """

    _instancia: "FilaEventos | None" = None

    @classmethod
    def instancia(cls) -> "FilaEventos":
        """Retorna a instancia unica da fila (padrao Singleton).

        Returns:
            Instancia compartilhada de FilaEventos.
        """
        if cls._instancia is None:
            cls._instancia = cls()
        return cls._instancia

    def adicionar_evento(self, evento: dict) -> None:
        """Adiciona um evento pre-montado a fila.

        Args:
            evento: Dicionario com os dados do evento. Campos esperados:
                timestamp, usuario, comando_bruto, comando_normalizado, nivel.
        """
        adicionar_evento(
            comando=evento.get("comando_normalizado", evento.get("comando", "")),
            nivel=evento.get("nivel", 0),
            usuario=evento.get("usuario", "desconhecido"),
            timestamp=evento.get("timestamp"),
            acao=evento.get("acao"),
        )

    def salvar_em_disco(self, caminho: str = _CAMINHO_BACKUP_PADRAO) -> None:
        """Persiste a fila em disco no desligamento do sistema.

        Args:
            caminho: Caminho do arquivo JSON de destino.
        """
        salvar_fila_em_disco(caminho)


def adicionar_evento(
    comando: str,
    nivel: int,
    usuario: str,
    timestamp: str | None = None,
    acao: str | None = None,
) -> None:
    """Adiciona um evento analisado ao lado direito da fila circular.

    Se a fila ja contiver 1000 eventos, o mais antigo (lado esquerdo)
    e descartado automaticamente pelo deque — sem intervencao manual.

    Args:
        comando: Comando normalizado que foi analisado.
        nivel: Nivel de risco atribuido (0, 1 ou 2).
        usuario: Nome do usuario que executou o comando.
        timestamp: ISO 8601 string do momento da analise. Se None, usa now().
        acao: Descricao da acao tomada (ex: 'BLOQUEADO_SESSAO_DERRUBADA').
    """
    evento: dict = {
        "timestamp": timestamp or datetime.now().isoformat(),
        "usuario": usuario,
        "comando": comando,
        "nivel": nivel,
        "acao": acao,
    }
    _fila.append(evento)
    logger.debug(
        "Evento adicionado a fila (tamanho atual: %d/1000). Nivel: %d | Comando: '%s'",
        len(_fila),
        nivel,
        comando,
    )


def listar_eventos(ultimos_n: int | None = None) -> list[dict]:
    """Retorna eventos da fila para auditoria e consulta.

    Args:
        ultimos_n: Se fornecido, retorna os N eventos mais recentes em ordem
            decrescente (mais recente primeiro). Se None, retorna todos os
            eventos em ordem cronologica crescente (mais antigo primeiro).

    Returns:
        Lista de dicionarios de eventos. Lista vazia se a fila estiver vazia.
    """
    todos = list(_fila)

    if ultimos_n is None:
        return todos

    # Fatiamento negativo retorna os ultimos N; invertemos para mais recente primeiro.
    return list(reversed(todos[-ultimos_n:]))


def salvar_fila_em_disco(caminho_arquivo: str = _CAMINHO_BACKUP_PADRAO) -> None:
    """Persiste a fila em arquivo JSON para recuperacao pos-reinicio.

    Cria o diretorio de destino automaticamente se nao existir.
    Sobrescreve o arquivo existente — o backup e sempre o estado mais recente.

    Args:
        caminho_arquivo: Caminho do arquivo JSON de saida. Padrao na raiz.

    Raises:
        OSError: Se nao for possivel criar o arquivo no caminho informado.
    """
    diretorio = os.path.dirname(caminho_arquivo)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)

    eventos_lista = list(_fila)

    try:
        with open(caminho_arquivo, "w", encoding="utf-8") as arquivo:
            json.dump(eventos_lista, arquivo, ensure_ascii=False, indent=2)

        logger.info(
            "Fila de eventos salva em '%s' (%d eventos).",
            caminho_arquivo,
            len(eventos_lista),
        )
    except OSError as erro:
        logger.debug(
            "Falha ao salvar fila de eventos em '%s': %s",
            caminho_arquivo,
            erro,
            exc_info=True,
        )
        raise


def carregar_fila_do_disco(caminho_arquivo: str = _CAMINHO_BACKUP_PADRAO) -> None:
    """Restaura eventos do arquivo JSON para a fila em memoria.

    Chamada na inicializacao do sistema para restaurar o historico de
    auditoria do ciclo anterior. Se o arquivo nao existir ou estiver
    corrompido, a funcao ignora silenciosamente — a fila comeca vazia.

    Args:
        caminho_arquivo: Caminho do arquivo JSON de backup.
    """
    if not os.path.isfile(caminho_arquivo):
        logger.debug(
            "Arquivo de backup da fila nao encontrado: '%s'. "
            "Iniciando com fila vazia.",
            caminho_arquivo,
        )
        return

    try:
        with open(caminho_arquivo, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)

        if not isinstance(dados, list):
            logger.warning(
                "Arquivo de backup '%s' tem formato invalido (esperado lista JSON). "
                "Ignorando e iniciando com fila vazia.",
                caminho_arquivo,
            )
            return

        # extend() respeita o maxlen do deque — eventos alem de 1000 sao
        # descartados automaticamente pelos mais antigos.
        _fila.extend(dados)
        logger.info(
            "Fila de eventos restaurada de '%s': %d eventos carregados.",
            caminho_arquivo,
            len(_fila),
        )

    except (json.JSONDecodeError, OSError) as erro:
        # Arquivo corrompido ou ilegivel nao deve impedir a inicializacao.
        logger.debug(
            "Falha ao carregar fila de eventos de '%s': %s. "
            "Iniciando com fila vazia.",
            caminho_arquivo,
            erro,
            exc_info=True,
        )


def esvaziar_fila() -> None:
    """Remove todos os eventos da fila em memoria.

    Usado apenas em testes unitarios ou reset manual pelo administrador.
    Nao afeta o arquivo de backup em disco.
    """
    tamanho_anterior = len(_fila)
    _fila.clear()
    logger.info(
        "Fila de eventos esvaziada. %d eventos removidos.", tamanho_anterior
    )