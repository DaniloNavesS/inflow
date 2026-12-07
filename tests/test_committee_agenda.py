"""Leitura da agenda das comissões (jobs/committee_agenda.py), sem rede e sem banco.

O formato segue a resposta real de /dadosabertos/comissao/agenda/{inicio}/{fim}.json (reduzida).
"""
import datetime as dt

from jobs.committee_agenda import janelas, parse_reuniao, reunioes_do_payload, sem_versao

AUDIENCIA = {
    "codigo": "14228", "titulo": "7ª Reunião", "dataInicio": "2025-11-13T10:00:00.000",
    "tipo": {"codigo": "5", "descricao": "Reunião", "sigla": "REU"}, "situacao": "Realizada", "realizada": "true",
    "local": "Anexo II, Plenário nº 3",
    "colegiadoCriador": {"codigo": "2816", "sigla": "CTCIVIL", "nome": "Comissão Temporária do PL 4/2025"},
    "colegiados": {"codigo": "2816", "sigla": "CTCIVIL", "nome": "Comissão Temporária do PL 4/2025"},
    "urlUltimaPautaSimplesPublicada": "https://legis.senado.leg.br/sdleg-getter/documento/download/pauta",
    "urlUltimoResultadoPublicado": "https://legis.senado.leg.br/sdleg-getter/documento/download/resultado",
    "urlUltimaAtaPublicada": None,
    "linkECidadania": "https://www12.senado.leg.br/ecidadania/visualizacaoaudiencia?id=36645",
    "partes": {"sequencial": "1", "nome": "Audiência Pública Interativa", "isDeliberativa": "false",
               "evento": {"finalidade": "Discutir o Direito das Obrigações", "resultadoTexto": "Audiência pública realizada"}},
}

DELIBERATIVA_CONJUNTA = {
    "codigo": "15000", "titulo": "22ª Reunião", "dataInicio": "2025-11-12T09:00:00.000",
    "situacao": "Realizada", "realizada": "true",
    "colegiados": [{"codigo": "1956", "sigla": "CTFC", "nome": "Comissão de Transparência"},
                   {"codigo": "1306", "sigla": "CDR", "nome": "Comissão de Desenvolvimento Regional"}],
    "partes": [{"sequencial": "1", "nome": "Deliberativa", "isDeliberativa": "true", "finalidade": "Apreciação de matérias",
                "itens": [{"ordem": "1", "nome": "PL 2645/2019", "resultado": {"texto": "Aprovado o substitutivo"}},
                          {"ordem": "1", "nome": "REQ 49/2025 - CTFC", "resultado": {"texto": "Aprovado"}},
                          {"ordem": "3", "nome": "PL 6547/2019", "resultado": {}}]}],
}


def test_janelas_de_sete_dias_cobrem_o_periodo_sem_sobrepor():
    partes = list(janelas(dt.date(2025, 11, 30), 20))
    assert partes[0][0] == dt.date(2025, 11, 11) and partes[-1][1] == dt.date(2025, 11, 30)
    assert [(b - a).days + 1 for a, b in partes] == [7, 7, 6]
    assert all(partes[i][1] + dt.timedelta(days=1) == partes[i + 1][0] for i in range(len(partes) - 1))


def test_audiencia_sem_itens_vira_uma_linha_com_a_finalidade():
    reunioes, pauta = parse_reuniao(AUDIENCIA)
    assert len(reunioes) == 1
    r = reunioes[0]
    assert (r["reuniao_id"], r["comissao_id"], r["sigla_comissao"]) == (14228, 2816, "CTCIVIL")
    assert r["data_inicio"] == dt.datetime(2025, 11, 13, 10, 0) and r["realizada"] is True and r["tipo"] == "Reunião"
    assert r["url_pauta"].endswith("/pauta") and r["url_ata"] is None and "ecidadania" in r["url_ecidadania"]
    assert pauta == [{"reuniao_id": 14228, "parte_ordem": 1, "parte": "Audiência Pública Interativa",
                      "deliberativa": False, "finalidade": "Discutir o Direito das Obrigações", "item_ordem": 0,
                      "item": None, "resultado": "Audiência pública realizada"}]


def test_reuniao_conjunta_aparece_para_cada_comissao_e_ordem_repetida_nao_colide():
    reunioes, pauta = parse_reuniao(DELIBERATIVA_CONJUNTA)
    assert sorted(r["comissao_id"] for r in reunioes) == [1306, 1956]
    assert [p["item"] for p in pauta] == ["PL 2645/2019", "REQ 49/2025 - CTFC", "PL 6547/2019"]
    assert len({(p["reuniao_id"], p["parte_ordem"], p["item_ordem"]) for p in pauta}) == 3
    assert pauta[0]["resultado"] == "Aprovado o substitutivo" and pauta[2]["resultado"] is None
    assert all(p["finalidade"] == "Apreciação de matérias" and p["deliberativa"] for p in pauta)


def test_reuniao_sem_codigo_ou_data_e_ignorada():
    assert parse_reuniao({"titulo": "sem código"}) == ([], [])
    assert parse_reuniao({**AUDIENCIA, "dataInicio": ""}) == ([], [])


def test_payload_com_uma_ou_varias_reunioes_e_sem_o_carimbo_da_consulta():
    payload = {"AgendaReuniao": {"Metadados": {"Versao": "06/12/2026 20:47:48", "VersaoServico": "2"},
                                 "reunioes": {"reuniao": AUDIENCIA}}}
    assert len(reunioes_do_payload(payload)) == 1
    assert reunioes_do_payload({"AgendaReuniao": {"reunioes": None}}) == []
    limpo = sem_versao(payload)
    assert "Versao" not in limpo["AgendaReuniao"]["Metadados"] and limpo["AgendaReuniao"]["Metadados"]["VersaoServico"] == "2"
    assert payload["AgendaReuniao"]["Metadados"]["Versao"]  # o original não muda
