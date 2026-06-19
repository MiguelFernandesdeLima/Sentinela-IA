"""
Testes para dados.coleta.coletor_terminal.

Cobre:
    - Substituicao do builtins.input pelo hook personalizado.
    - Loop de monitoramento com callback recebendo comandos.
    - Encerramento correto do loop via flag _estado["executando"].
    - Leitura e deduplicacao do ~/.bash_history (arquivo existente e ausente).
    - Callback nao chamado para entradas vazias.

Dependencias:
    pip install pytest pytest-mock
"""

import builtins
import threading
import time

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _restaurar_estado_coletor():
    """Reseta o estado interno do coletor entre testes para evitar vazamento."""
    import dados.coleta.coletor_terminal as coletor
    coletor._estado["executando"] = False
    coletor._estado.pop("callback", None)
    builtins.input = coletor._input_original


# ---------------------------------------------------------------------------
# Teste 1: configurar_hook substitui builtins.input
# ---------------------------------------------------------------------------

def testar_configurar_hook_substitui_input(mocker):
    """Verifica que configurar_hook() substitui builtins.input por funcao personalizada.

    Captura a referencia original antes da substituicao e confirma que
    apos a chamada builtins.input aponta para a versao interceptada.
    """
    import dados.coleta.coletor_terminal as coletor

    input_original = builtins.input
    callback_mock = mocker.Mock()

    try:
        coletor.configurar_hook(callback_mock)

        assert builtins.input is not input_original, (
            "builtins.input deve ser substituido pelo hook apos configurar_hook()."
        )
        assert builtins.input is coletor._input_interceptado, (
            "builtins.input deve apontar para _input_interceptado."
        )
    finally:
        # Restaura para nao contaminar os demais testes.
        _restaurar_estado_coletor()


def test_configurar_hook_substitui_input(mocker):
    testar_configurar_hook_substitui_input(mocker)


def testar_configurar_hook_callback_chamado_ao_usar_input(mocker):
    """Verifica que o callback e chamado quando o input interceptado e acionado.

    Simula a digitacao do usuario via mock do input original e confirma
    que o callback recebe o comando sem a quebra de linha.
    """
    import dados.coleta.coletor_terminal as coletor

    callback_mock = mocker.Mock()

    # Mocka o input original para retornar um comando simulado.
    mocker.patch.object(coletor, "_input_original", return_value="git status")

    try:
        coletor.configurar_hook(callback_mock)
        resultado = builtins.input("$ ")

        assert resultado == "git status"
        callback_mock.assert_called_once_with("git status")
    finally:
        _restaurar_estado_coletor()


def test_configurar_hook_callback_chamado_ao_usar_input(mocker):
    testar_configurar_hook_callback_chamado_ao_usar_input(mocker)


# ---------------------------------------------------------------------------
# Teste 2: Loop de monitoramento chama callback com o comando correto
# ---------------------------------------------------------------------------

def testar_iniciar_monitoramento_callback_recebe_comando(mocker):
    """Verifica que o callback recebe o comando sem quebra de linha.

    Usa mocker para simular os.read() retornando um comando e em seguida
    um valor que causa EOF para encerrar o loop naturalmente.
    """
    import dados.coleta.coletor_terminal as coletor

    callback_mock = mocker.Mock()
    comandos_simulados = [b"ls -la\n", b""]  # Segundo item = EOF

    mocker.patch(
        "dados.coleta.coletor_terminal.os.read",
        side_effect=comandos_simulados,
    )

    try:
        coletor._estado["executando"] = True
        coletor._estado["callback"] = callback_mock

        thread = threading.Thread(
            target=coletor._loop_leitura_stdin,
            args=(callback_mock,),
            daemon=True,
        )
        thread.start()
        thread.join(timeout=1.0)

        callback_mock.assert_called_once_with("ls -la")
    finally:
        _restaurar_estado_coletor()


def test_iniciar_monitoramento_callback_recebe_comando(mocker):
    testar_iniciar_monitoramento_callback_recebe_comando(mocker)


# ---------------------------------------------------------------------------
# Teste 3: Loop encerra corretamente quando flag e setada para False
# ---------------------------------------------------------------------------

def testar_iniciar_monitoramento_loop_quebra_com_flag(mocker):
    """Verifica que o loop de monitoramento para quando executando = False.

    Inicia o loop em thread separada, seta a flag para False imediatamente
    e verifica que a thread finaliza dentro de 1 segundo.
    """
    import dados.coleta.coletor_terminal as coletor

    callback_mock = mocker.Mock()

    # os.read bloqueia em stdin real — mockamos para retornar vazio apos flag setada.
    leituras = []

    def read_com_delay(fd, n):
        # Simula leitura lenta; retorna vazio apos encerramento da flag.
        time.sleep(0.05)
        if not coletor._estado.get("executando", False):
            raise OSError("stdin fechado")
        return b""

    mocker.patch(
        "dados.coleta.coletor_terminal.os.read",
        side_effect=read_com_delay,
    )

    try:
        coletor._estado["executando"] = True

        thread = threading.Thread(
            target=coletor._loop_leitura_stdin,
            args=(callback_mock,),
            daemon=True,
        )
        thread.start()

        # Seta flag para False logo apos iniciar — loop deve perceber e encerrar.
        coletor._estado["executando"] = False
        thread.join(timeout=1.0)

        assert not thread.is_alive(), (
            "A thread de monitoramento deve encerrar apos executando = False."
        )
    finally:
        _restaurar_estado_coletor()


def test_iniciar_monitoramento_loop_quebra_com_flag(mocker):
    testar_iniciar_monitoramento_loop_quebra_com_flag(mocker)


# ---------------------------------------------------------------------------
# Teste 4: Historico bash com arquivo existente — deduplicacao correta
# ---------------------------------------------------------------------------

def testar_coletar_historico_bash_arquivo_existe(mocker):
    """Verifica leitura e deduplicacao do ~/.bash_history.

    Simula arquivo com duplicatas e verifica que a lista retornada
    contem apenas comandos unicos na ordem de primeira ocorrencia.
    """
    import dados.coleta.coletor_terminal as coletor

    conteudo_historico = "ls\necho hello\nls\nexit\n"

    mocker.patch(
        "dados.coleta.coletor_terminal.os.path.isfile",
        return_value=True,
    )
    mocker.patch(
        "builtins.open",
        mocker.mock_open(read_data=conteudo_historico),
    )

    resultado = coletor.coletar_historico_bash()

    assert resultado == ["ls", "echo hello", "exit"], (
        f"Esperado ['ls', 'echo hello', 'exit'], obtido: {resultado}"
    )


def test_coletar_historico_bash_arquivo_existe(mocker):
    testar_coletar_historico_bash_arquivo_existe(mocker)


def testar_coletar_historico_bash_filtra_comentarios(mocker):
    """Verifica que linhas de timestamp (#1234567890) sao ignoradas."""
    import dados.coleta.coletor_terminal as coletor

    conteudo = "#1234567890\nls -la\n#9876543210\ngit status\n"

    mocker.patch("dados.coleta.coletor_terminal.os.path.isfile", return_value=True)
    mocker.patch("builtins.open", mocker.mock_open(read_data=conteudo))

    resultado = coletor.coletar_historico_bash()

    assert "#1234567890" not in resultado
    assert "ls -la" in resultado
    assert "git status" in resultado


def test_coletar_historico_bash_filtra_comentarios(mocker):
    testar_coletar_historico_bash_filtra_comentarios(mocker)


# ---------------------------------------------------------------------------
# Teste 5: Historico bash com arquivo inexistente
# ---------------------------------------------------------------------------

def testar_coletar_historico_bash_arquivo_inexistente(mocker):
    """Verifica que coletar_historico_bash() retorna lista vazia se o arquivo nao existe."""
    import dados.coleta.coletor_terminal as coletor

    mocker.patch(
        "dados.coleta.coletor_terminal.os.path.isfile",
        return_value=False,
    )

    resultado = coletor.coletar_historico_bash()

    assert resultado == [], (
        f"Esperado lista vazia para arquivo inexistente, obtido: {resultado}"
    )


def test_coletar_historico_bash_arquivo_inexistente(mocker):
    testar_coletar_historico_bash_arquivo_inexistente(mocker)


# ---------------------------------------------------------------------------
# Teste 6: Callback nao chamado para entradas vazias
# ---------------------------------------------------------------------------

def testar_iniciar_monitoramento_timeout_callback_nao_chamado(mocker):
    """Verifica que o callback nao e chamado quando a entrada e vazia.

    Simula stdin retornando apenas strings vazias seguidas de EOF.
    O coletor deve ignorar entradas vazias sem acionar o callback.
    """
    import dados.coleta.coletor_terminal as coletor

    callback_mock = mocker.Mock()

    # Retorna bytes vazios (EOF) imediatamente para encerrar o loop.
    mocker.patch(
        "dados.coleta.coletor_terminal.os.read",
        return_value=b"",
    )

    try:
        coletor._estado["executando"] = True

        thread = threading.Thread(
            target=coletor._loop_leitura_stdin,
            args=(callback_mock,),
            daemon=True,
        )
        thread.start()
        thread.join(timeout=0.5)

        callback_mock.assert_not_called()
    finally:
        _restaurar_estado_coletor()


def test_iniciar_monitoramento_timeout_callback_nao_chamado(mocker):
    testar_iniciar_monitoramento_timeout_callback_nao_chamado(mocker)


def testar_iniciar_monitoramento_ignora_whitespace(mocker):
    """Verifica que linhas com apenas espacos em branco nao acionam o callback."""
    import dados.coleta.coletor_terminal as coletor

    callback_mock = mocker.Mock()

    # Retorna apenas espacos e depois EOF.
    mocker.patch(
        "dados.coleta.coletor_terminal.os.read",
        side_effect=[b"   \n", b""],
    )

    try:
        coletor._estado["executando"] = True

        thread = threading.Thread(
            target=coletor._loop_leitura_stdin,
            args=(callback_mock,),
            daemon=True,
        )
        thread.start()
        thread.join(timeout=0.5)

        callback_mock.assert_not_called()
    finally:
        _restaurar_estado_coletor()


def test_iniciar_monitoramento_ignora_whitespace(mocker):
    testar_iniciar_monitoramento_ignora_whitespace(mocker)