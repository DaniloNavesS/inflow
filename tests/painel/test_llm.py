"""Clientes de LLM do agente: escolha do provedor e cliente da OpenAI.

Sem rede e sem chave real: o SDK é substituído por um dublê que devolve objetos com a mesma
forma da Responses API. As exceções são as do pacote `openai`, para conferir o mapeamento.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx2  # cliente HTTP do SDK openai 3.x (dependência dele)
import openai
import pytest

sys.path.insert(0, "/app")
sys.path.insert(0, str(Path(__file__).parents[2] / "painel"))

from agente import Agente  # noqa: E402
from agente.llm import (ESQUEMA_AVALIACAO, ESQUEMA_REDACAO, MODELO_PADRAO_OPENAI,  # noqa: E402
                        ClienteClaude, ClienteOpenAI, LLMIndisponivel, criar_cliente, provedor)
from agente.planejador import ESQUEMA_PLANO  # noqa: E402

VARIAVEIS = ("AGENTE_PROVEDOR", "AGENTE_LLM", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
             "AGENTE_MODELO_OPENAI")


@pytest.fixture(autouse=True)
def ambiente_limpo(monkeypatch):
    for nome in VARIAVEIS:
        monkeypatch.delenv(nome, raising=False)


# ------------------------------------------------------------------ escolha do provedor

@pytest.mark.parametrize("variaveis, esperado", [
    ({}, None),
    ({"ANTHROPIC_API_KEY": "a"}, "anthropic"),
    ({"OPENAI_API_KEY": "o"}, "openai"),
    ({"ANTHROPIC_API_KEY": "a", "OPENAI_API_KEY": "o"}, "anthropic"),
    ({"ANTHROPIC_API_KEY": "a", "OPENAI_API_KEY": "o", "AGENTE_PROVEDOR": "openai"}, "openai"),
    ({"ANTHROPIC_API_KEY": "a", "AGENTE_PROVEDOR": "openai"}, None),
    ({"OPENAI_API_KEY": "o", "AGENTE_PROVEDOR": "anthropic"}, None),
    ({"OPENAI_API_KEY": "o", "AGENTE_PROVEDOR": " OpenAI "}, "openai"),
    ({"OPENAI_API_KEY": "o", "AGENTE_LLM": "desligado"}, None),
])
def test_provedor(monkeypatch, variaveis, esperado):
    for nome, valor in variaveis.items():
        monkeypatch.setenv(nome, valor)
    assert provedor() == esperado


def test_criar_cliente_sem_provedor_falha_fechado():
    with pytest.raises(LLMIndisponivel):
        criar_cliente()


def test_criar_cliente_openai_usa_modelo_mais_barato(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "o")
    cliente = criar_cliente()
    assert isinstance(cliente, ClienteOpenAI)
    assert cliente.modelo == MODELO_PADRAO_OPENAI == "gpt-6-luna"


def test_modelo_openai_configuravel(monkeypatch):
    monkeypatch.setenv("AGENTE_MODELO_OPENAI", "gpt-6.1-terra")
    assert ClienteOpenAI(cliente=object()).modelo == "gpt-6.1-terra"


def test_agente_sem_chave_fica_nas_regras():
    agente = Agente(fonte=object())
    assert agente.llm is None and agente._modo == "regras"


def test_agente_com_chave_openai_usa_gpt(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "o")
    agente = Agente(fonte=object())
    assert isinstance(agente.llm, ClienteOpenAI)
    assert agente._modo == "gpt" and agente._rotulo == "GPT"


def test_rotulos_dos_clientes():
    assert (ClienteClaude.modo, ClienteClaude.rotulo) == ("claude", "Claude")
    assert (ClienteOpenAI.modo, ClienteOpenAI.rotulo) == ("gpt", "GPT")


# ------------------------------------------------------------------ esquemas no modo strict

def _strict(esquema):
    """Regras do Structured Outputs `strict` da OpenAI que os esquemas precisam cumprir."""
    if esquema.get("type") == "object":
        assert esquema.get("additionalProperties") is False
        assert set(esquema["required"]) == set(esquema["properties"])
        for filho in esquema["properties"].values():
            _strict(filho)
    for opcao in esquema.get("anyOf", []):
        _strict(opcao)
    if "items" in esquema:
        _strict(esquema["items"])


@pytest.mark.parametrize("esquema", [ESQUEMA_PLANO, ESQUEMA_REDACAO, ESQUEMA_AVALIACAO])
def test_esquemas_aceitos_no_modo_strict(esquema):
    _strict(esquema)


# ------------------------------------------------------------------ cliente OpenAI

def resposta(texto='{"resposta": "ok"}', status="completed", motivo=None, recusa=False):
    conteudo = [SimpleNamespace(type="refusal", refusal="não")] if recusa else \
        [SimpleNamespace(type="output_text", text=texto)]
    return SimpleNamespace(
        status=status,
        incomplete_details=SimpleNamespace(reason=motivo) if motivo else None,
        output=[SimpleNamespace(type="reasoning"), SimpleNamespace(type="message", content=conteudo)],
        output_text="" if recusa else texto,
    )


class SDKFalso:
    def __init__(self, devolver=None, erro=None):
        self.devolver, self.erro, self.chamadas = devolver, erro, []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.chamadas.append(kwargs)
        if self.erro:
            raise self.erro
        return self.devolver


def test_json_monta_chamada_com_esquema_strict_e_sem_guardar():
    sdk = SDKFalso(resposta())
    assert ClienteOpenAI(cliente=sdk).json("instruções", "<pergunta>x</pergunta>",
                                           ESQUEMA_REDACAO, esforco="medium") == {"resposta": "ok"}
    chamada = sdk.chamadas[0]
    assert chamada["model"] == "gpt-6-luna"
    assert chamada["instructions"] == "instruções" and chamada["input"] == "<pergunta>x</pergunta>"
    assert chamada["reasoning"] == {"effort": "medium"} and chamada["store"] is False
    formato = chamada["text"]["format"]
    assert formato["type"] == "json_schema" and formato["strict"] is True
    assert formato["schema"] is ESQUEMA_REDACAO


@pytest.mark.parametrize("devolver, mensagem", [
    (resposta(status="incomplete", motivo="max_output_tokens"), "resposta truncada"),
    (resposta(status="incomplete", motivo="content_filter"), "resposta incompleta (content_filter)"),
    (resposta(recusa=True), "o modelo recusou a solicitação"),
    (resposta(texto=""), "resposta sem texto"),
    (resposta(texto="{não é json"), "JSON inválido"),
])
def test_json_respostas_ruins_viram_indisponivel(devolver, mensagem):
    with pytest.raises(LLMIndisponivel, match=mensagem.replace("(", r"\(").replace(")", r"\)")):
        ClienteOpenAI(cliente=SDKFalso(devolver)).json("s", "m", ESQUEMA_REDACAO)


REQ = httpx2.Request("POST", "https://api.openai.com/v1/responses")


@pytest.mark.parametrize("erro, mensagem", [
    (openai.APIConnectionError(request=REQ), "sem conexão com a API"),
    (openai.APITimeoutError(request=REQ), "sem conexão com a API"),
    (openai.RateLimitError("limite", response=httpx2.Response(429, request=REQ), body=None),
     "limite de requisições da API"),
    (openai.AuthenticationError("chave", response=httpx2.Response(401, request=REQ), body=None),
     "API respondeu 401"),
    (openai.NotFoundError("modelo", response=httpx2.Response(404, request=REQ), body=None),
     "API respondeu 404"),
])
def test_json_erros_da_api_viram_indisponivel(erro, mensagem):
    with pytest.raises(LLMIndisponivel, match=mensagem):
        ClienteOpenAI(cliente=SDKFalso(erro=erro)).json("s", "m", ESQUEMA_REDACAO)
