"""
Testes para o fluxo de bloqueio de comandos criticos do Sentinela IA.

Cobre:
    - Excecao correta do bloqueador.
    - Syscalls corretas do derrubador de sessao (sem matar o processo real).
    - Fluxo integrado completo para comando nivel 2.
    - Prioridade absoluta da lista negra sobre o classificador ML.

Dependencias de teste:
    pip install pytest pytest-mock
"""

import signal
from unittest.mock import MagicMock, call, patch

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def comandos_exemplo(tmp_path):
    """Carrega comandos de exemplo do CSV de fixtures para uso nos testes.

    Faz fallback para uma lista minima se o arquivo nao existir, evitando
    que a ausencia do CSV quebre toda a suite de testes.

    Yields:
        Lista de dicionarios com 'comando' e 'nivel' de cada entrada.
    """
    import csv
    import os

    caminho_csv = os.path.join(
        os.path.dirname(__file__), "fixtures", "comandos_exemplo.csv"
    )

    if not os.path.isfile(caminho_csv):
        # Fallback com conjunto minimo para testes sem o arquivo de fixtures.
        yield [
            {"comando": "ls -la", "nivel": "0"},
            {"comando": "rm -rf /tmp/cache", "nivel": "1"},
            {"comando": "rm -rf /", "nivel": "2"},
        ]
        return

    with open(caminho_csv, "r", encoding="utf-8") as arquivo:
        leitor = csv.DictReader(arquivo)
        yield list(leitor)


# ---------------------------------------------------------------------------
# Teste 1: Bloqueador levanta a excecao correta
# ---------------------------------------------------------------------------

def testar_excecao_bloqueador():
    """Verifica se bloquear_execucao() levanta RuntimeError com a mensagem correta.

    A mensagem exata e parte do contrato da funcao — outros modulos como
    o analisador_tempo_real.py capturam RuntimeError para identificar
    bloqueios intencionais vs erros inesperados.
    """
    from seguranca.bloqueador import bloquear_execucao

    with pytest.raises(RuntimeError, match="Comando critico bloqueado pelo Sentinela IA."):
        bloquear_execucao()


# Alias com nome padrao pytest para descoberta automatica.
test_excecao_bloqueador = testar_excecao_bloqueador


# ---------------------------------------------------------------------------
# Teste 2: Derrubador chama a syscall correta sem matar o processo real
# ---------------------------------------------------------------------------

def testar_derrubador_sessao(mocker):
    """Verifica se derrubar_usuario() chama os.killpg com os argumentos corretos.

    Mocka os.getppid e os.killpg para validar a chamada sem enviar sinal
    real ao SO. O teste falha se o sinal for diferente de SIGKILL ou se
    o PID passado nao for o do processo pai.
    """
    from seguranca import derrubador_sessao

    mock_getppid = mocker.patch(
        "seguranca.derrubador_sessao.os.getppid",
        return_value=1234,
    )
    mock_killpg = mocker.patch(
        "seguranca.derrubador_sessao.os.killpg",
    )

    derrubador_sessao.derrubar_usuario()

    mock_getppid.assert_called_once()
    mock_killpg.assert_called_once_with(1234, signal.SIGKILL)


def test_derrubador_sessao(mocker):
    testar_derrubador_sessao(mocker)


def testar_derrubador_fallback_processo_inexistente(mocker):
    """Verifica o fallback quando o processo pai ja nao existe.

    Se os.getppid() retornar um PID inexistente e killpg() levantar
    ProcessLookupError, o derrubador deve usar o proprio PID como fallback.
    """
    from seguranca import derrubador_sessao

    mocker.patch(
        "seguranca.derrubador_sessao.os.getppid",
        return_value=9999,
    )
    mocker.patch(
        "seguranca.derrubador_sessao.os.getpid",
        return_value=5678,
    )

    chamadas = []

    def killpg_com_fallback(pid, sinal):
        chamadas.append(pid)
        if pid == 9999:
            raise ProcessLookupError("PID inexistente")
        # Segunda chamada (fallback) nao levanta excecao.

    mocker.patch(
        "seguranca.derrubador_sessao.os.killpg",
        side_effect=killpg_com_fallback,
    )

    derrubador_sessao.derrubar_usuario()

    assert chamadas == [9999, 5678], (
        "Esperado: tentativa com PID pai (9999) e fallback com PID proprio (5678)."
    )


def test_derrubador_fallback_processo_inexistente(mocker):
    testar_derrubador_fallback_processo_inexistente(mocker)


# ---------------------------------------------------------------------------
# Teste 3: Fluxo integrado completo para comando nivel 2
# ---------------------------------------------------------------------------

def testar_fluxo_bloqueio_integrado(mocker):
    """Verifica se todos os modulos de seguranca sao acionados para nivel 2.

    Mocka o classificador para retornar nivel 2 e verifica que:
        - bloquear_execucao foi chamado.
        - derrubar_usuario foi chamado.
        - registrar_evento foi chamado com nivel 2.
        - enviar_alerta foi chamado.

    O comando 'dd if=/dev/zero of=/dev/sda' nao esta na lista negra
    hardcoded da forma exata usada aqui, entao passara pelo classificador
    mockado — isso testa o caminho ML, nao o caminho da lista negra.
    """
    from monitoramento import analisador_tempo_real

    mock_classificar = mocker.patch(
        "monitoramento.analisador_tempo_real.classificar",
        return_value=2,
    )

    # bloquear_execucao levanta RuntimeError intencionalmente —
    # precisamos mocka-la para o fluxo nao ser interrompido antes
    # de verificar os demais modulos.
    mock_bloquear = mocker.patch(
        "seguranca.bloqueador.bloquear_execucao",
    )
    mock_derrubar = mocker.patch(
        "seguranca.derrubador_sessao.derrubar_usuario",
    )
    mock_registrar = mocker.patch(
        "seguranca.alerta_log.registrar_evento",
    )
    mock_alerta = mocker.patch(
        "seguranca.notificador_emergencia.enviar_alerta",
    )

    # Comando que nao casa com a lista negra regex mas sera classificado
    # como nivel 2 pelo mock do classificador.
    comando_teste = "python3 exploit.py --target localhost"

    analisador_tempo_real.processar_comando(comando_teste)

    mock_bloquear.assert_called_once()
    mock_derrubar.assert_called_once()

    # Verifica que registrar_evento foi chamado com nivel=2.
    chamadas_registro = mock_registrar.call_args_list
    niveis_registrados = [
        c.kwargs.get("nivel", c.args[0] if c.args else None)
        for c in chamadas_registro
    ]
    assert 2 in niveis_registrados, (
        f"Esperado nivel 2 em registrar_evento. Chamadas: {chamadas_registro}"
    )

    mock_alerta.assert_called_once()


def test_fluxo_bloqueio_integrado(mocker):
    testar_fluxo_bloqueio_integrado(mocker)


# ---------------------------------------------------------------------------
# Teste 4: Lista negra tem prioridade absoluta sobre o classificador ML
# ---------------------------------------------------------------------------

def testar_lista_negra_prioridade(mocker):
    """Verifica que a lista negra bloqueia sem consultar o modelo ML.

    A fork bomb ':(){ :|:& };:' deve ser interceptada pela lista negra
    antes de qualquer chamada ao classificador — mesmo que o modelo
    retornasse nivel 0, o resultado final deve ser nivel 2.

    Verifica que classificar() nunca e chamado para comandos da lista negra.
    """
    from monitoramento import analisador_tempo_real

    mock_classificar = mocker.patch(
        "monitoramento.analisador_tempo_real.classificar",
        return_value=0,  # Modelo retornaria 'seguro' — lista negra ignora isso.
    )
    mock_bloquear = mocker.patch("seguranca.bloqueador.bloquear_execucao")
    mocker.patch("seguranca.derrubador_sessao.derrubar_usuario")
    mocker.patch("seguranca.alerta_log.registrar_evento")
    mocker.patch("seguranca.notificador_emergencia.enviar_alerta")

    # Fork bomb — deve casar com a lista negra rigida.
    comando_fork_bomb = ":(){ :|:& };:"

    analisador_tempo_real.processar_comando(comando_fork_bomb)

    # Classificador ML nao deve ter sido consultado.
    mock_classificar.assert_not_called()

    # Bloqueio deve ter sido executado (nivel 2 pela lista negra).
    mock_bloquear.assert_called_once()


def test_lista_negra_prioridade(mocker):
    testar_lista_negra_prioridade(mocker)


def testar_lista_negra_rm_rf_raiz(mocker):
    """Verifica que 'rm -rf /' e capturado pela lista negra sem consultar ML."""
    from monitoramento import analisador_tempo_real

    mock_classificar = mocker.patch(
        "monitoramento.analisador_tempo_real.classificar",
        return_value=0,
    )
    mocker.patch("seguranca.bloqueador.bloquear_execucao")
    mocker.patch("seguranca.derrubador_sessao.derrubar_usuario")
    mocker.patch("seguranca.alerta_log.registrar_evento")
    mocker.patch("seguranca.notificador_emergencia.enviar_alerta")

    analisador_tempo_real.processar_comando("rm -rf /")

    mock_classificar.assert_not_called()


def test_lista_negra_rm_rf_raiz(mocker):
    testar_lista_negra_rm_rf_raiz(mocker)


# ---------------------------------------------------------------------------
# Teste 5: Fixture de comandos exemplo
# ---------------------------------------------------------------------------

def testar_fixture_comandos_exemplo(comandos_exemplo):
    """Verifica que a fixture carrega registros validos do CSV de fixtures.

    Cada entrada deve ter os campos 'comando' e 'nivel'.
    """
    assert len(comandos_exemplo) > 0, "A fixture deve conter ao menos um comando."

    for entrada in comandos_exemplo:
        assert "comando" in entrada, f"Campo 'comando' ausente em: {entrada}"
        assert "nivel" in entrada, f"Campo 'nivel' ausente em: {entrada}"
        assert entrada["comando"].strip(), "Campo 'comando' nao pode ser vazio."


def test_fixture_comandos_exemplo(comandos_exemplo):
    testar_fixture_comandos_exemplo(comandos_exemplo)