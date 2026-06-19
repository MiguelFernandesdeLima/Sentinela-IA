"""
Testes unitarios para modelo.inferencia.classificador.

Cobre:
    - Carregamento de modelo e vetorizador (sucesso e falha).
    - Predicao com comando valido e com string nao normalizada.
    - Cache global preenchido automaticamente no import.
    - Recarregamento dos artefatos em tempo de execucao.

Dependencias:
    pip install pytest pytest-mock numpy
"""

import importlib
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_vetorizador(mocker_or_none=None):
    """Cria um mock de TfidfVectorizer com transform() retornando array 2D."""
    mock = MagicMock()
    mock.transform.return_value = np.array([[0.1, 0.2, 0.3]])
    return mock


def _mock_modelo(predicao=0):
    """Cria um mock de classificador com predict() retornando o nivel informado."""
    mock = MagicMock()
    mock.predict.return_value = np.array([predicao])
    return mock


# ---------------------------------------------------------------------------
# Testes de carregamento do modelo
# ---------------------------------------------------------------------------

def testar_carregar_modelo_sucesso(mocker):
    """Verifica que carregar_modelo() retorna o objeto carregado pelo joblib.

    Mocka os.path.isfile para simular arquivo existente e joblib.load
    para retornar um mock — sem depender de artefatos reais em disco.
    """
    import modelo.inferencia.classificador as classificador

    mock_obj = MagicMock()
    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=True)
    mocker.patch("modelo.inferencia.classificador.joblib.load", return_value=mock_obj)

    resultado = classificador.carregar_modelo()

    assert resultado is not None
    assert resultado is mock_obj


def test_carregar_modelo_sucesso(mocker):
    testar_carregar_modelo_sucesso(mocker)


def testar_carregar_modelo_arquivo_nao_encontrado(mocker):
    """Verifica que carregar_modelo() levanta FileNotFoundError quando o .pkl nao existe.

    Mocka os.path.isfile para retornar False — simula ausencia do artefato
    sem depender do sistema de arquivos real.
    """
    import modelo.inferencia.classificador as classificador

    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=False)

    with pytest.raises(FileNotFoundError, match="Modelo nao encontrado"):
        classificador.carregar_modelo()


def test_carregar_modelo_arquivo_nao_encontrado(mocker):
    testar_carregar_modelo_arquivo_nao_encontrado(mocker)


# ---------------------------------------------------------------------------
# Testes de carregamento do vetorizador
# ---------------------------------------------------------------------------

def testar_carregar_vetorizador_sucesso(mocker):
    """Verifica que carregar_vetorizador() retorna o objeto carregado pelo joblib."""
    import modelo.inferencia.classificador as classificador

    mock_obj = MagicMock()
    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=True)
    mocker.patch("modelo.inferencia.classificador.joblib.load", return_value=mock_obj)

    resultado = classificador.carregar_vetorizador()

    assert resultado is not None
    assert resultado is mock_obj


def test_carregar_vetorizador_sucesso(mocker):
    testar_carregar_vetorizador_sucesso(mocker)


def testar_carregar_vetorizador_arquivo_nao_encontrado(mocker):
    """Verifica que carregar_vetorizador() levanta FileNotFoundError quando ausente."""
    import modelo.inferencia.classificador as classificador

    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=False)

    with pytest.raises(FileNotFoundError, match="Vetorizador nao encontrado"):
        classificador.carregar_vetorizador()


def test_carregar_vetorizador_arquivo_nao_encontrado(mocker):
    testar_carregar_vetorizador_arquivo_nao_encontrado(mocker)


# ---------------------------------------------------------------------------
# Testes de predicao
# ---------------------------------------------------------------------------

def testar_classificar_comando_valido(mocker):
    """Verifica que classificar() retorna o nivel predito pelo modelo mockado.

    Injeta mocks diretamente nas variaveis de cache do modulo para simular
    o estado pos-carregamento sem carregar artefatos reais.
    """
    import modelo.inferencia.classificador as classificador

    mock_vet = _mock_vetorizador()
    mock_mod = _mock_modelo(predicao=2)

    # Patch nas variaveis de modulo — simula cache ja preenchido.
    mocker.patch.object(classificador, "_vetorizador", mock_vet)
    mocker.patch.object(classificador, "_modelo", mock_mod)

    resultado = classificador.classificar("rm -rf /")

    assert resultado == 2
    mock_vet.transform.assert_called_once_with(["rm -rf /"])
    mock_mod.predict.assert_called_once()


def test_classificar_comando_valido(mocker):
    testar_classificar_comando_valido(mocker)


def testar_classificar_comando_normalizacao_integrada(mocker):
    """Verifica que classificar() repassa a string recebida ao vetorizador sem alteracoes.

    O classificador nao normaliza — essa e responsabilidade do analisador_tempo_real.
    Este teste confirma que a string e passada integralmente ao transform(),
    independente de espacos ou maiusculas.
    """
    import modelo.inferencia.classificador as classificador

    mock_vet = _mock_vetorizador()
    mock_mod = _mock_modelo(predicao=1)

    mocker.patch.object(classificador, "_vetorizador", mock_vet)
    mocker.patch.object(classificador, "_modelo", mock_mod)

    # Comando com espacos extras e maiusculas — o classificador nao deve modificar.
    comando_entrada = " RM -RF / "

    classificador.classificar(comando_entrada)

    # O transform deve receber a string exatamente como fornecida.
    mock_vet.transform.assert_called_once_with([" RM -RF / "])


def test_classificar_comando_normalizacao_integrada(mocker):
    testar_classificar_comando_normalizacao_integrada(mocker)


def testar_classificar_comando_vazio_levanta_erro(mocker):
    """Verifica que classificar() levanta ValueError para string vazia."""
    import modelo.inferencia.classificador as classificador

    mocker.patch.object(classificador, "_vetorizador", _mock_vetorizador())
    mocker.patch.object(classificador, "_modelo", _mock_modelo())

    with pytest.raises(ValueError, match="nao pode ser uma string vazia"):
        classificador.classificar("")

    with pytest.raises(ValueError, match="nao pode ser uma string vazia"):
        classificador.classificar("   ")


def test_classificar_comando_vazio_levanta_erro(mocker):
    testar_classificar_comando_vazio_levanta_erro(mocker)


# ---------------------------------------------------------------------------
# Teste de cache global no import
# ---------------------------------------------------------------------------

def testar_cache_global_carregado_no_import(mocker):
    """Verifica que _modelo e _vetorizador sao preenchidos automaticamente no import.

    Mocka joblib.load e os.path.isfile antes de recarregar o modulo via
    importlib.reload() para simular o comportamento de primeiro import em
    ambiente com artefatos disponiveis.
    """
    import modelo.inferencia.classificador as classificador

    mock_modelo_obj = _mock_modelo()
    mock_vet_obj = _mock_vetorizador()

    # joblib.load sera chamado duas vezes no reload: uma para o modelo,
    # outra para o vetorizador. side_effect com lista retorna um valor por chamada.
    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=True)
    mocker.patch(
        "modelo.inferencia.classificador.joblib.load",
        side_effect=[mock_modelo_obj, mock_vet_obj],
    )

    # Reload forca a re-execucao do _inicializar_cache() no nivel de modulo.
    importlib.reload(classificador)

    assert classificador._modelo is not None, "_modelo deve ser preenchido no import."
    assert classificador._vetorizador is not None, "_vetorizador deve ser preenchido no import."


def test_cache_global_carregado_no_import(mocker):
    testar_cache_global_carregado_no_import(mocker)


# ---------------------------------------------------------------------------
# Teste de recarregamento dos artefatos
# ---------------------------------------------------------------------------

def testar_recarregar_modelo(mocker):
    """Verifica que recarregar_modelo() substitui o cache por novos artefatos.

    Simula o cenario de retreino automatico (Regra de Negocio 8) onde o
    modelo em execucao deve ser substituido sem reiniciar o processo.
    """
    import modelo.inferencia.classificador as classificador

    novo_modelo = _mock_modelo(predicao=1)
    novo_vetorizador = _mock_vetorizador()

    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=True)
    mocker.patch(
        "modelo.inferencia.classificador.joblib.load",
        side_effect=[novo_modelo, novo_vetorizador],
    )

    classificador.recarregar_modelo()

    assert classificador._modelo is novo_modelo, (
        "_modelo deve apontar para o novo objeto apos recarregar_modelo()."
    )
    assert classificador._vetorizador is novo_vetorizador, (
        "_vetorizador deve apontar para o novo objeto apos recarregar_modelo()."
    )


def test_recarregar_modelo(mocker):
    testar_recarregar_modelo(mocker)


def testar_recarregar_modelo_preserva_cache_em_falha(mocker):
    """Verifica que o cache antigo e preservado se o recarregamento falhar.

    Se joblib.load falhar ao carregar o novo modelo, _modelo e _vetorizador
    devem continuar apontando para os objetos anteriores — sem estado
    inconsistente (modelo novo + vetorizador antigo).
    """
    import modelo.inferencia.classificador as classificador

    modelo_antigo = _mock_modelo(predicao=0)
    vetorizador_antigo = _mock_vetorizador()

    # Estado inicial do cache.
    mocker.patch.object(classificador, "_modelo", modelo_antigo)
    mocker.patch.object(classificador, "_vetorizador", vetorizador_antigo)

    # Simula falha no carregamento do novo modelo.
    mocker.patch("modelo.inferencia.classificador.os.path.isfile", return_value=False)

    with pytest.raises(FileNotFoundError):
        classificador.recarregar_modelo()

    # Cache deve permanecer com os objetos anteriores.
    assert classificador._modelo is modelo_antigo, (
        "_modelo nao deve ser alterado se o recarregamento falhar."
    )
    assert classificador._vetorizador is vetorizador_antigo, (
        "_vetorizador nao deve ser alterado se o recarregamento falhar."
    )


def test_recarregar_modelo_preserva_cache_em_falha(mocker):
    testar_recarregar_modelo_preserva_cache_em_falha(mocker)