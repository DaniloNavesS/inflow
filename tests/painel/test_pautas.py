"""Resumo de pautas por IA (painel/pautas.py), com cliente falso: sem rede, sem chave e sem banco."""
import json
import sys

import pandas as pd
import pytest

sys.path.insert(0, "/app")
import pautas  # noqa: E402

REUNIOES = pd.DataFrame([
    {"reuniao_id": 15000, "data_inicio": pd.Timestamp("2025-11-12 09:00"), "situacao": "Realizada",
     "titulo": "22ª Reunião"},
    {"reuniao_id": 14228, "data_inicio": pd.Timestamp("2025-11-05 10:00"), "situacao": "Realizada",
     "titulo": "7ª Reunião"},
])
PAUTA = pd.DataFrame([
    {"reuniao_id": 15000, "parte_ordem": 1, "item_ordem": 1, "parte": "Deliberativa", "deliberativa": True,
     "finalidade": "Apreciação de matérias", "item": "PL 2645/2019", "resultado": "Aprovado o substitutivo"},
    {"reuniao_id": 15000, "parte_ordem": 1, "item_ordem": 2, "parte": "Deliberativa", "deliberativa": True,
     "finalidade": "Apreciação de matérias", "item": "PL 6547/2019", "resultado": None},
    {"reuniao_id": 14228, "parte_ordem": 1, "item_ordem": 0, "parte": "Audiência Pública", "deliberativa": False,
     "finalidade": "Discutir o Direito das Obrigações", "item": None, "resultado": "Audiência pública realizada"},
])


class Falso:
    def __init__(self, saida):
        self.saida, self.chamadas = saida, []

    def json(self, sistema, mensagem, esquema, esforco="low"):
        self.chamadas.append((sistema, mensagem, esquema))
        return self.saida


def test_contexto_leva_so_os_dados_oficiais():
    dados = json.loads(pautas.contexto("CTFC", REUNIOES, PAUTA))
    assert dados["comissao"] == "CTFC" and [r["codigo"] for r in dados["reunioes"]] == [15000, 14228]
    itens = dados["reunioes"][0]["partes"][0]["itens"]
    assert itens == [{"item": "PL 2645/2019", "resultado": "Aprovado o substitutivo"},
                     {"item": "PL 6547/2019", "resultado": "não informado"}]
    audiencia = dados["reunioes"][1]["partes"][0]
    assert audiencia["itens"] == [] and audiencia["resultado_da_parte"] == "Audiência pública realizada"
    assert dados["reunioes"][0]["data"] == "12/11/2025"


def test_contexto_respeita_o_limite_de_itens(monkeypatch):
    monkeypatch.setattr(pautas, "MAX_ITENS", 1)
    dados = json.loads(pautas.contexto("CTFC", REUNIOES, PAUTA))
    assert sum(len(p["itens"]) for r in dados["reunioes"] for p in r["partes"]) == 1


def test_resumo_usa_as_instrucoes_e_descarta_codigos_inventados():
    cliente = Falso({"resumo": "A comissão aprovou o substitutivo ao PL 2645/2019.", "temas": ["Transparência"],
                     "reunioes_citadas": [15000, 999, "x", 15000]})
    r = pautas.resumir(cliente, "CTFC", REUNIOES, PAUTA)
    assert r == {"resumo": "A comissão aprovou o substitutivo ao PL 2645/2019.", "temas": ["Transparência"],
                 "citadas": [15000]}
    sistema, mensagem, esquema = cliente.chamadas[0]
    assert "não acuse" in sistema.lower() and mensagem.startswith("<dados>") and esquema is pautas.ESQUEMA


def test_sem_citacao_valida_cita_as_reunioes_mais_recentes():
    r = pautas.resumir(Falso({"resumo": "Resumo.", "temas": [], "reunioes_citadas": [1]}), "CTFC", REUNIOES, PAUTA)
    assert r["citadas"] == [15000, 14228]


@pytest.mark.parametrize("saida", [{"resumo": "  ", "temas": [], "reunioes_citadas": []}, {}])
def test_resumo_vazio_e_erro(saida):
    with pytest.raises(ValueError):
        pautas.resumir(Falso(saida), "CTFC", REUNIOES, PAUTA)


def test_sem_reunioes_nao_chama_o_modelo():
    cliente = Falso({})
    with pytest.raises(ValueError):
        pautas.resumir(cliente, "CTFC", REUNIOES.iloc[0:0], PAUTA)
    assert cliente.chamadas == []
