"""Disjuntor do agente: sem créditos na API, o agente fecha para todos até a meia-noite seguinte.

Sem rede e sem chave: os erros são as exceções reais dos pacotes `openai` e `anthropic`, e o
relógio é injetado.
"""
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import httpx2
import openai
import pytest

sys.path.insert(0, "/app")
sys.path.insert(0, str(Path(__file__).parents[2] / "painel"))
sys.path.insert(0, str(Path(__file__).parent))

from agente import Agente  # noqa: E402
from agente.disjuntor import MENSAGEM_INDISPONIVEL, Disjuntor  # noqa: E402
from agente_cli import main  # noqa: E402
from agente.llm import (ClienteClaude, ClienteOpenAI, LLMIndisponivel, SemCreditos,  # noqa: E402
                        ESQUEMA_REDACAO, sem_creditos)
from test_agente import FonteFalsa, LLMFalso, plano  # noqa: E402

SP = ZoneInfo("America/Sao_Paulo")
REQ_OPENAI = httpx2.Request("POST", "https://api.openai.com/v1/responses")
REQ_ANTHROPIC = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


class Relogio:
    def __init__(self, inicio):
        self.agora = inicio

    def __call__(self):
        return self.agora


def disjuntor(tmp_path, relogio):
    return Disjuntor(arquivo=tmp_path / "estado" / "disjuntor.json", fuso="America/Sao_Paulo", agora=relogio)


# ------------------------------------------------------------------ o que é "sem créditos"

def erro_openai(classe, status, corpo):
    resposta = httpx2.Response(status, request=REQ_OPENAI)
    return classe(corpo.get("message", "erro"), response=resposta, body=corpo)


def erro_anthropic(classe, status, mensagem, tipo="invalid_request_error"):
    resposta = httpx2.Response(status, request=REQ_ANTHROPIC)
    return classe(mensagem, response=resposta, body={"type": "error", "error": {"type": tipo, "message": mensagem}})


SEM_CREDITO = [
    erro_openai(openai.RateLimitError, 429, {"message": "You exceeded your current quota, please check your "
                                             "plan and billing details.", "type": "insufficient_quota",
                                             "code": "insufficient_quota"}),
    erro_anthropic(anthropic.BadRequestError, 400, "Your credit balance is too low to access the Anthropic API. "
                   "Please go to Plans & Billing to upgrade or purchase credits."),
    erro_anthropic(anthropic.PaymentRequiredError, 402, "Payment required", tipo="billing_error"),
    erro_anthropic(anthropic.EnforcedSpendLimitReachedError, 429, "monthly usage threshold", tipo="rate_limit_error"),
]
COM_CREDITO = [
    erro_openai(openai.RateLimitError, 429, {"message": "Rate limit reached for requests", "type": "requests",
                                             "code": "rate_limit_exceeded"}),
    erro_openai(openai.AuthenticationError, 401, {"message": "Incorrect API key provided", "code": "invalid_api_key"}),
    erro_anthropic(anthropic.RateLimitError, 429, "Number of request tokens has exceeded your per-minute rate limit",
                   tipo="rate_limit_error"),
    erro_anthropic(anthropic.InternalServerError, 500, "Internal server error", tipo="api_error"),
]


@pytest.mark.parametrize("erro", SEM_CREDITO, ids=lambda e: type(e).__name__)
def test_reconhece_falta_de_credito(erro):
    assert sem_creditos(erro)


@pytest.mark.parametrize("erro", COM_CREDITO, ids=lambda e: type(e).__name__)
def test_limite_de_requisicoes_e_outros_erros_nao_sao_falta_de_credito(erro):
    assert not sem_creditos(erro)


class SDKOpenAI:
    def __init__(self, erro):
        self.responses = type("R", (), {"create": staticmethod(lambda **_: (_ for _ in ()).throw(erro))})()


class SDKAnthropic:
    def __init__(self, erro):
        criar = staticmethod(lambda **_: (_ for _ in ()).throw(erro))
        self.beta = type("B", (), {"messages": type("M", (), {"create": criar})()})()


def test_clientes_levantam_sem_creditos():
    with pytest.raises(SemCreditos, match="sem créditos na API"):
        ClienteOpenAI(cliente=SDKOpenAI(SEM_CREDITO[0])).json("s", "m", ESQUEMA_REDACAO)
    with pytest.raises(SemCreditos, match="sem créditos na API"):
        ClienteClaude(cliente=SDKAnthropic(SEM_CREDITO[1])).json("s", "m", ESQUEMA_REDACAO)


def test_clientes_mantem_limite_de_requisicoes_como_falha_comum():
    with pytest.raises(LLMIndisponivel, match="limite de requisições da API") as erro:
        ClienteOpenAI(cliente=SDKOpenAI(COM_CREDITO[0])).json("s", "m", ESQUEMA_REDACAO)
    assert not isinstance(erro.value, SemCreditos)


# ------------------------------------------------------------------ disjuntor

def test_abre_ate_a_meia_noite_local_seguinte(tmp_path):
    relogio = Relogio(dt.datetime(2026, 12, 6, 23, 30, tzinfo=SP))
    d = disjuntor(tmp_path, relogio)
    assert not d.aberto()
    reabre = d.abrir("GPT: sem créditos na API")
    assert reabre == dt.datetime(2026, 12, 7, 0, 0, tzinfo=SP)
    assert d.aberto() and d.estado()["motivo"] == "GPT: sem créditos na API"
    relogio.agora = dt.datetime(2026, 12, 6, 23, 59, 59, tzinfo=SP)
    assert d.aberto()
    relogio.agora = dt.datetime(2026, 12, 7, 0, 0, tzinfo=SP)
    assert not d.aberto()


def test_usa_o_fuso_configurado_mesmo_com_relogio_em_utc(tmp_path):
    # 02:30 UTC de 07/12 ainda é 23:30 de 06/12 em São Paulo: reabre à meia-noite de 07/12 local.
    relogio = Relogio(dt.datetime(2026, 12, 7, 2, 30, tzinfo=dt.timezone.utc))
    reabre = disjuntor(tmp_path, relogio).abrir("x")
    assert reabre == dt.datetime(2026, 12, 7, 0, 0, tzinfo=SP)


def test_vale_para_outra_instancia_do_mesmo_arquivo(tmp_path):
    relogio = Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP))
    disjuntor(tmp_path, relogio).abrir("x")
    assert disjuntor(tmp_path, relogio).aberto()


@pytest.mark.parametrize("conteudo", ["", "{", "[]", '{"reabre_em": "amanhã"}', '{"reabre_em": "2026-12-07T00:00:00"}'])
def test_arquivo_invalido_nao_fecha_o_agente(tmp_path, conteudo):
    d = disjuntor(tmp_path, Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP)))
    d.arquivo.parent.mkdir(parents=True)
    d.arquivo.write_text(conteudo, encoding="utf-8")
    assert not d.aberto()


def test_fechar_reabre_o_agente(tmp_path):
    d = disjuntor(tmp_path, Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP)))
    d.abrir("x")
    d.fechar()
    assert not d.aberto()
    d.fechar()  # sem arquivo, não falha


def test_linha_de_comando(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTE_DISJUNTOR_ARQUIVO", str(tmp_path / "d.json"))
    assert main(["status"]) == 0 and "Agente aberto" in capsys.readouterr().out
    Disjuntor().abrir("GPT: sem créditos na API")
    assert main(["status"]) == 0 and "Agente fechado" in capsys.readouterr().out
    assert main(["reabrir"]) == 0 and not Disjuntor().aberto()
    assert main(["outro"]) == 2


# ------------------------------------------------------------------ agente

class LLMSemCredito(LLMFalso):
    modo, rotulo = "gpt", "GPT"

    def json(self, sistema, mensagem, esquema, esforco="low"):
        self.mensagens.append((sistema, mensagem))
        raise SemCreditos("sem créditos na API")


def test_sem_credito_fecha_o_agente_e_avisa(tmp_path):
    relogio = Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP))
    d = disjuntor(tmp_path, relogio)
    llm, fonte = LLMSemCredito(), FonteFalsa()
    agente = Agente(fonte=fonte, llm=llm, usar_llm=True, disjuntor=d)
    r = agente.responder("Quais competências ficaram acima da média dos pares em 2024?")
    assert r.status == "indisponivel" and r.texto == MENSAGEM_INDISPONIVEL
    assert d.aberto() and agente.fechado and fonte.chamadas == []
    assert d.estado()["motivo"] == "GPT: sem créditos na API"


def test_fechado_nao_chama_api_nem_regras(tmp_path):
    relogio = Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP))
    d = disjuntor(tmp_path, relogio)
    d.abrir("x")
    llm, fonte = LLMFalso(plano("fila_verificacao", ano=2024)), FonteFalsa()
    r = Agente(fonte=fonte, llm=llm, usar_llm=True, disjuntor=d).responder("quem passou dos pares em 2024?")
    assert r.status == "indisponivel" and llm.mensagens == [] and fonte.chamadas == []


def test_no_dia_seguinte_tenta_a_api_de_novo(tmp_path):
    relogio = Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP))
    d = disjuntor(tmp_path, relogio)
    d.abrir("x")
    relogio.agora = dt.datetime(2026, 12, 7, 8, 0, tzinfo=SP)
    llm = LLMFalso(plano("fila_verificacao", ano=2024),
                   ["Em 2024, 65 competências de 34 senadores ficaram 50% ou mais acima dos pares."])
    r = Agente(fonte=FonteFalsa(), llm=llm, usar_llm=True, disjuntor=d).responder("quem passou dos pares?")
    assert r.status == "respondida" and llm.mensagens


def test_falha_comum_da_api_nao_fecha_o_agente(tmp_path):
    d = disjuntor(tmp_path, Relogio(dt.datetime(2026, 12, 6, 10, 0, tzinfo=SP)))
    agente = Agente(fonte=FonteFalsa(), llm=LLMFalso(falhar=True), usar_llm=True, disjuntor=d)
    r = agente.responder("Quais competências ficaram acima da média dos pares em 2024?")
    assert r.status == "respondida" and r.modo == "regras" and not d.aberto()


def test_sem_llm_nao_ha_disjuntor():
    assert Agente(fonte=FonteFalsa(), usar_llm=False).disjuntor is None
