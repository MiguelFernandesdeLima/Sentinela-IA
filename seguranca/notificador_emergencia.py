"""
Notificacao de emergencia via webhook para comandos bloqueados no nivel 2.

Disparado apos o log e antes da derrubada de sessao — garante que o
administrador seja alertado mesmo que o processo seja encerrado em seguida.
Falhas no webhook nao interrompem o fluxo de bloqueio (Regra de Negocio 10).

Importado por:
    - monitoramento/analisador_tempo_real.py (_acao_nivel_critico)
    - modelo/treinamento/treinador.py (_disparar_alerta_falha_retreino)
"""

import logging
from datetime import datetime

import requests

from config import configuracoes

logger = logging.getLogger(__name__)


def enviar_alerta(
    titulo: str = "ALERTA SENTINELA IA",
    mensagem: str = "",
    nivel: int = 2,
    comando: str = "",
    usuario: str | None = None,
) -> None:
    """Dispara alerta de emergencia via webhook HTTP POST.

    Constroi o payload JSON e envia para WEBHOOK_URL com timeout de 2s.
    Falhas de rede ou timeout sao logadas mas nunca levantam excecao —
    o fluxo de bloqueio ja foi executado antes desta chamada.

    Args:
        titulo: Titulo do alerta (ex: 'COMANDO CRITICO BLOQUEADO').
        mensagem: Descricao detalhada do evento.
        nivel: Nivel de risco do evento (0, 1 ou 2). Webhooks so sao
            disparados para nivel 2 por padrao — chamadores devem
            respeitar essa convencao.
        comando: Comando bloqueado (incluido no payload para auditoria).
        usuario: Nome do usuario. Se None, obtem via verificador_usuario.
    """
    if usuario is None:
        try:
            from autenticacao.verificador_usuario import obter_usuario_atual
            usuario = obter_usuario_atual()
        except Exception:
            usuario = "desconhecido"

    # Comando usado no payload vem do argumento ou extraido da mensagem.
    comando_payload = comando or mensagem

    dados = {
        "timestamp": datetime.now().isoformat(),
        "usuario": usuario,
        "comando_bloqueado": comando_payload,
        "nivel": nivel,
        "motivo": "critico - acao maliciosa detectada",
        "sessao_derrubada": nivel == 2,
        "titulo": titulo,
        "mensagem": mensagem,
    }

    url = configuracoes.WEBHOOK_URL

    # Detecta se o endpoint espera texto puro em vez de JSON.
    if url and url.rstrip("/").endswith("/text"):
        _enviar_como_texto(url, comando_payload, usuario, dados)
    else:
        _enviar_como_json(url, dados)


def _enviar_como_json(url: str, dados: dict) -> None:
    """Envia o payload de alerta como JSON via HTTP POST.

    Args:
        url: URL do webhook configurada em WEBHOOK_URL.
        dados: Dicionario com os dados do evento a ser enviado.
    """
    try:
        payload_discord = {
            "content": (
                 f"**[SENTINELA IA] {dados.get('titulo', 'ALERTA')}**\n"
                 f"Timestamp: {dados.get('timestamp')}\n"
                 f"Usuario: {dados.get('usuario')}\n"
                f"Comando bloqueado: `{dados.get('comando_bloqueado')}`\n"
                f"Nivel: {dados.get('nivel')}\n"
                f"Mensagem: {dados.get('mensagem')}"
            )
}

        resposta = requests.post(
            url,
            json=payload_discord,
            timeout=2,
            headers={"Content-Type": "application/json"},
)

        if resposta.status_code != 200:
            logger.warning(
                "Webhook respondeu com status inesperado %d. URL: '%s'.",
                resposta.status_code,
                url,
            )
            _registrar_falha_webhook(
                dados.get("comando_bloqueado", ""),
                f"HTTP {resposta.status_code}",
            )
        else:
            logger.info("Alerta de emergencia enviado com sucesso via webhook.")

    except requests.exceptions.Timeout:
        logger.warning(
            "Timeout ao enviar webhook (2s). URL: '%s'. Alerta nao entregue.", url
        )
        _registrar_falha_webhook(dados.get("comando_bloqueado", ""), "TIMEOUT_WEBHOOK")

    except requests.exceptions.ConnectionError as erro:
        logger.warning(
            "Falha de conexao ao enviar webhook. URL: '%s'. Erro: %s", url, erro
        )
        _registrar_falha_webhook(dados.get("comando_bloqueado", ""), "ERRO_CONEXAO")

    except requests.exceptions.RequestException as erro:
        logger.debug(
            "Erro inesperado ao enviar webhook: %s", erro, exc_info=True
        )
        _registrar_falha_webhook(dados.get("comando_bloqueado", ""), "ERRO_WEBHOOK")


def _enviar_como_texto(
    url: str,
    comando: str,
    usuario: str,
    dados: dict,
) -> None:
    """Envia o alerta como texto puro para endpoints que nao aceitam JSON.

    Usado quando WEBHOOK_URL termina com '/text' — deteccao simples para
    compatibilidade com webhooks legados ou endpoints de texto (ex: SMS).

    Args:
        url: URL do webhook com sufixo '/text'.
        comando: Comando bloqueado para inclusao na mensagem.
        usuario: Nome do usuario para inclusao na mensagem.
        dados: Dicionario completo do evento (para fallback de campos).
    """
    mensagem_texto = _formatar_mensagem(comando, usuario)

    try:
        resposta = requests.post(
            url,
            data=mensagem_texto.encode("utf-8"),
            timeout=2,
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )

        if resposta.status_code != 200:
            logger.warning(
                "Webhook texto respondeu com status %d. URL: '%s'.",
                resposta.status_code,
                url,
            )
            _registrar_falha_webhook(comando, f"HTTP {resposta.status_code}")
        else:
            logger.info("Alerta de emergencia enviado como texto via webhook.")

    except requests.exceptions.RequestException as erro:
        logger.debug(
            "Erro ao enviar webhook como texto: %s", erro, exc_info=True
        )
        _registrar_falha_webhook(comando, "ERRO_WEBHOOK_TEXTO")


def _formatar_mensagem(comando: str, usuario: str) -> str:
    """Gera uma string legivel para webhooks que esperam texto puro.

    Args:
        comando: Comando bloqueado.
        usuario: Nome do usuario que executou o comando.

    Returns:
        String formatada com timestamp, usuario e comando bloqueado.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"[SENTINELA IA] ALERTA CRITICO\n"
        f"Timestamp: {timestamp}\n"
        f"Usuario: {usuario}\n"
        f"Comando bloqueado: {comando}\n"
        f"Acao: Sessao derrubada imediatamente."
    )


def _registrar_falha_webhook(comando: str, motivo: str) -> None:
    """Registra falha no envio do webhook no log de eventos.

    Importacao local evita dependencia circular no nivel de modulo
    entre seguranca/notificador_emergencia e seguranca/alerta_log.

    Args:
        comando: Comando que gerou o alerta nao entregue.
        motivo: Descricao do tipo de falha (ex: 'TIMEOUT_WEBHOOK').
    """
    try:
        from seguranca.alerta_log import registrar_evento
        registrar_evento(
            nivel=2,
            comando=comando,
            acao="FALHA_WEBHOOK",
            motivo=motivo,
        )
    except Exception as erro:
        # Falha no log de falha nao pode propagar — sistema esta em shutdown.
        logger.debug(
            "Falha ao registrar FALHA_WEBHOOK no log: %s", erro, exc_info=True
        )