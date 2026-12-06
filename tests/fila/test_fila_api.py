"""Testes da API do destino do ETL reverso, contra o PostgreSQL de integração (make fila-test).

Pulados se o banco estiver fora do ar. Usam senadores fictícios (id >= 900000000) e limpam o que criam.
Usam também anos sem dado real (2098 e 2099): um lote retira os itens ativos do seu ano que não vieram,
e um lote de teste num ano real retiraria a fila de verdade.
"""
import os
import sys
from pathlib import Path

import psycopg2
import pytest

sys.path.insert(0, "/srv")
sys.path.insert(0, str(Path(__file__).parents[2] / "fila"))
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5433")
os.environ["FILA_TOKEN_ENVIO"] = "t-envio"
os.environ["FILA_TOKEN_ANALISTA"] = "t-analista"

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402

ENVIO = {"Authorization": "Bearer t-envio"}
ANALISTA = {"Authorization": "Bearer t-analista"}
BASE = 900_000_000
ANO = 2099
SQL = Path(__file__).parents[2] / "scripts" / "sql" / "fila" / "001_fila_verificacao.sql"


def item(n=1, **extra):
    base = {"senador_id": BASE + n, "ano": ANO, "mes": 7, "nome_senador": f"Senador Teste {n}",
            "partido_competencia": "PODE", "uf_competencia": "RN", "valor_total": "253537.81",
            "media_pares_partido": "37321.10", "desvio_percentual_partido": "579.40",
            "media_pares_uf": "24037.00", "desvio_percentual_uf": "954.70", "limiar": "50"}
    base.update(extra)
    return base


@pytest.fixture(scope="module", autouse=True)
def esquema():
    try:
        conn = db.conectar()
    except psycopg2.OperationalError as erro:
        pytest.skip(f"PostgreSQL indisponível: {erro}")
    with conn, conn.cursor() as cur:
        cur.execute(SQL.read_text())
    conn.close()


@pytest.fixture(autouse=True)
def limpar():
    yield
    conn = db.conectar()
    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM fila_verificacao.acao WHERE item_id IN "
                    "(SELECT item_id FROM fila_verificacao.item WHERE senador_id >= %s)", (BASE,))
        cur.execute("DELETE FROM fila_verificacao.item WHERE senador_id >= %s", (BASE,))
    conn.close()


@pytest.fixture
def api():
    return TestClient(app)


def enviar(api, itens, lote="lote-1", ano=ANO):
    return api.put(f"/v1/lotes/{lote}", json={"ano": ano, "itens": itens}, headers=ENVIO)


def listar(api, ano=ANO, **params):
    r = api.get("/v1/itens", params={"ano": ano, "limite": 200, **params}, headers=ANALISTA)
    assert r.status_code == 200
    return [i for i in r.json()["itens"] if i["senador_id"] >= BASE]


def contagem(r):
    return tuple(r.json()[c] for c in ("inseridos", "atualizados", "inalterados", "retirados"))


# ------------------------------------------------------------------ envio idempotente

def test_primeiro_envio_insere_e_reenvio_nao_altera(api):
    r = enviar(api, [item(1), item(2)])
    assert r.status_code == 200 and r.json() == {
        "lote_id": "lote-1", "recebidos": 2, "inseridos": 2, "atualizados": 0, "inalterados": 0, "retirados": 0}
    r = enviar(api, [item(1), item(2)], lote="lote-2")
    assert contagem(r) == (0, 0, 2, 0)
    assert len(listar(api)) == 2


def test_numero_com_outra_formatacao_nao_conta_como_mudanca(api):
    enviar(api, [item(1)])
    r = enviar(api, [item(1, valor_total="253537.810", limiar="50.00")], lote="lote-2")
    assert r.json()["inalterados"] == 1


def test_valor_novo_atualiza_sem_apagar_o_que_o_analista_registrou(api):
    enviar(api, [item(1)])
    item_id = listar(api)[0]["item_id"]
    api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA,
             json={"resultado": "JUSTIFICADO", "analista": "Ana", "observacao": "Passagens do congresso"})
    r = enviar(api, [item(1, valor_total="300000.00")], lote="lote-2")
    assert r.json()["atualizados"] == 1
    d = api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()
    assert d["valor_total"] == "300000.00" and d["status"] == "JUSTIFICADO" and len(d["acoes"]) == 1
    assert d["lote_id"] == "lote-2"


def test_lote_com_competencia_repetida_e_rejeitado_inteiro(api):
    r = enviar(api, [item(1), item(1)])
    assert r.status_code == 422 and listar(api) == []


@pytest.mark.parametrize("campo,valor", [("mes", 13), ("ano", 1999), ("valor_total", "-1"),
                                         ("limiar", "0"), ("uf_competencia", "RNN"), ("extra", 1)])
def test_item_invalido_e_rejeitado(api, campo, valor):
    assert enviar(api, [item(1, **{campo: valor})]).status_code == 422


def test_lote_id_invalido(api):
    assert enviar(api, [item(1)], lote="com espaço").status_code == 422


def test_lote_sem_ano_ou_com_item_de_outro_ano_e_rejeitado(api):
    assert api.put("/v1/lotes/x", json={"itens": [item(1)]}, headers=ENVIO).status_code == 422
    assert enviar(api, [item(1), item(2, ano=ANO - 1)]).status_code == 422
    assert listar(api) == [] and listar(api, ano=ANO - 1) == []


# ------------------------------------------------------------------ retirada (ADR 0006)

def test_item_que_sai_da_fila_e_retirado_sem_perder_status_nem_acoes(api):
    enviar(api, [item(1), item(2)])
    item_id = next(i["item_id"] for i in listar(api) if i["senador_id"] == BASE + 2)
    api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA,
             json={"resultado": "EM_ESCLARECIMENTO", "analista": "Ana"})
    r = enviar(api, [item(1)], lote="lote-2")
    assert contagem(r) == (0, 0, 1, 1)
    assert [i["senador_id"] for i in listar(api)] == [BASE + 1]  # a listagem padrão traz só a fila atual
    d = api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()
    assert d["retirado_em"] is not None and d["status"] == "EM_ESCLARECIMENTO" and len(d["acoes"]) == 1
    assert d["lote_id"] == "lote-2"
    assert len(listar(api, incluir_retirados=True)) == 2


def test_reenvio_depois_da_retirada_nao_retira_de_novo(api):
    enviar(api, [item(1), item(2)])
    enviar(api, [item(1)], lote="lote-2")
    retirado = next(i for i in listar(api, incluir_retirados=True) if i["senador_id"] == BASE + 2)
    r = enviar(api, [item(1)], lote="lote-3")
    assert contagem(r) == (0, 0, 1, 0)
    depois = next(i for i in listar(api, incluir_retirados=True) if i["senador_id"] == BASE + 2)
    assert depois == retirado


def test_item_retirado_que_volta_fica_ativo_com_o_mesmo_historico(api):
    enviar(api, [item(1), item(2)])
    item_id = next(i["item_id"] for i in listar(api) if i["senador_id"] == BASE + 2)
    api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA, json={"resultado": "JUSTIFICADO", "analista": "Ana"})
    enviar(api, [item(1)], lote="lote-2")
    r = enviar(api, [item(1), item(2)], lote="lote-3")
    assert contagem(r) == (0, 1, 1, 0)  # voltar conta como atualizado, mesmo sem mudar valor
    d = api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()
    assert d["retirado_em"] is None and d["status"] == "JUSTIFICADO" and len(d["acoes"]) == 1


def test_retirada_atinge_so_o_ano_do_lote(api):
    enviar(api, [item(1, ano=ANO - 1)], ano=ANO - 1)
    r = enviar(api, [item(2)])
    assert contagem(r) == (1, 0, 0, 0)
    assert len(listar(api, ano=ANO - 1)) == 1


def test_lote_vazio_e_recusado_quando_o_ano_tem_itens_ativos(api):
    enviar(api, [item(1), item(2)])
    r = enviar(api, [], lote="lote-2")
    assert r.status_code == 409
    assert len(listar(api)) == 2  # nada foi retirado


def test_lote_vazio_e_aceito_quando_o_ano_nao_tem_itens_ativos(api):
    r = enviar(api, [])
    assert r.status_code == 200 and contagem(r) == (0, 0, 0, 0)
    enviar(api, [item(1)], lote="lote-2")
    enviar(api, [item(2)], lote="lote-3")  # retira o item 1; o item 2 continua ativo
    assert enviar(api, [], lote="lote-4").status_code == 409


# ------------------------------------------------------------------ acesso

def test_sem_token_ou_com_token_errado_e_negado(api):
    lote = {"ano": ANO, "itens": []}
    assert api.put("/v1/lotes/x", json=lote).status_code == 401
    assert api.get("/v1/itens").status_code == 401
    assert api.get("/v1/itens", headers=ENVIO).status_code == 401  # o ETL não lê a fila
    assert api.put("/v1/lotes/x", json=lote, headers=ANALISTA).status_code == 401  # o analista não envia


def test_sem_token_configurado_falha_fechada(api, monkeypatch):
    monkeypatch.setenv("FILA_TOKEN_ANALISTA", "")
    assert api.get("/v1/itens", headers={"Authorization": "Bearer "}).status_code == 401


# ------------------------------------------------------------------ ação do analista

def test_registrar_acao_muda_o_status_e_fica_no_historico(api):
    enviar(api, [item(1)])
    item_id = listar(api)[0]["item_id"]
    assert listar(api)[0]["status"] == "PENDENTE"
    r = api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA,
                 json={"resultado": "EM_ESCLARECIMENTO", "analista": " Ana "})
    assert r.status_code == 201 and r.json()["analista"] == "Ana"
    api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA,
             json={"resultado": "SEM_INCONSISTENCIA", "analista": "Bia", "observacao": "Conferido"})
    d = api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()
    assert d["status"] == "SEM_INCONSISTENCIA"
    assert [a["resultado"] for a in d["acoes"]] == ["EM_ESCLARECIMENTO", "SEM_INCONSISTENCIA"]
    assert [i["item_id"] for i in listar(api, status="PENDENTE")] == []


def test_acao_repetida_com_a_mesma_chave_nao_duplica(api):
    enviar(api, [item(1)])
    item_id = listar(api)[0]["item_id"]
    corpo = {"resultado": "ENCAMINHADO", "analista": "Ana"}
    cab = {**ANALISTA, "Idempotency-Key": "k1"}
    primeira = api.post(f"/v1/itens/{item_id}/acoes", json=corpo, headers=cab)
    segunda = api.post(f"/v1/itens/{item_id}/acoes", json=corpo, headers=cab)
    assert (primeira.status_code, segunda.status_code) == (201, 200)
    assert primeira.json()["acao_id"] == segunda.json()["acao_id"]
    assert len(api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()["acoes"]) == 1


@pytest.mark.parametrize("corpo", [{"resultado": "CULPADO", "analista": "Ana"},
                                   {"resultado": "JUSTIFICADO", "analista": "  "},
                                   {"resultado": "JUSTIFICADO", "analista": "Ana", "observacao": "x" * 1001}])
def test_acao_invalida(api, corpo):
    enviar(api, [item(1)])
    item_id = listar(api)[0]["item_id"]
    assert api.post(f"/v1/itens/{item_id}/acoes", json=corpo, headers=ANALISTA).status_code == 422


def test_item_inexistente(api):
    assert api.get("/v1/itens/2147483000", headers=ANALISTA).status_code == 404
    assert api.post("/v1/itens/2147483000/acoes", headers=ANALISTA,
                    json={"resultado": "JUSTIFICADO", "analista": "Ana"}).status_code == 404


def test_listagem_ordena_pelo_maior_desvio_e_traz_o_aviso(api):
    enviar(api, [item(1, desvio_percentual_partido="100"), item(2, desvio_percentual_partido="400")])
    assert [i["senador_id"] for i in listar(api)] == [BASE + 2, BASE + 1]
    assert "não indica irregularidade" in api.get("/v1/itens", headers=ANALISTA).json()["aviso"]


# ------------------------------------------------------------------ operação

def test_saude_ok_e_banco_fora_do_ar_responde_503(api, monkeypatch):
    assert api.get("/saude").json() == {"status": "ok"}
    monkeypatch.setenv("DB_PORT", "1")
    assert api.get("/saude").status_code == 503
    assert enviar(api, [item(1)]).status_code == 503  # o ETL reverso deve tentar de novo
