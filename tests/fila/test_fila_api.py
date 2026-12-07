"""Testes da API do destino do ETL reverso, contra o PostgreSQL de integração (make fila-test).

Pulados se o banco estiver fora do ar. Usam senadores fictícios (id >= 900000000) e limpam o que criam.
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
SQL = Path(__file__).parents[2] / "scripts" / "sql" / "fila" / "001_fila_verificacao.sql"


def item(n=1, **extra):
    base = {"senador_id": BASE + n, "ano": 2024, "mes": 7, "nome_senador": f"Senador Teste {n}",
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
        for tabela in ("acao", "movimento"):
            cur.execute(f"DELETE FROM fila_verificacao.{tabela} WHERE item_id IN "
                        "(SELECT item_id FROM fila_verificacao.item WHERE senador_id >= %s)", (BASE,))
        cur.execute("DELETE FROM fila_verificacao.item WHERE senador_id >= %s", (BASE,))
    conn.close()


@pytest.fixture
def api():
    return TestClient(app)


def enviar(api, itens, lote="lote-1"):
    return api.put(f"/v1/lotes/{lote}", json={"itens": itens}, headers=ENVIO)


def listar(api, **params):
    r = api.get("/v1/itens", params={"ano": 2024, "limite": 200, **params}, headers=ANALISTA)
    assert r.status_code == 200
    return [i for i in r.json()["itens"] if i["senador_id"] >= BASE]


# ------------------------------------------------------------------ envio idempotente

def test_primeiro_envio_insere_e_reenvio_nao_altera(api):
    r = enviar(api, [item(1), item(2)])
    assert r.status_code == 200 and r.json() | {"lote_id": "lote-1"} == {
        "lote_id": "lote-1", "recebidos": 2, "inseridos": 2, "atualizados": 0, "inalterados": 0,
        "retirados": 0, "reativados": 0}
    r = enviar(api, [item(1), item(2)], lote="lote-2")
    assert (r.json()["inseridos"], r.json()["atualizados"], r.json()["inalterados"]) == (0, 0, 2)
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


# ------------------------------------------------------------------ acesso

def test_sem_token_ou_com_token_errado_e_negado(api):
    assert api.put("/v1/lotes/x", json={"itens": []}).status_code == 401
    assert api.get("/v1/itens").status_code == 401
    assert api.get("/v1/itens", headers=ENVIO).status_code == 401  # o ETL não lê a fila
    assert api.put("/v1/lotes/x", json={"itens": []}, headers=ANALISTA).status_code == 401  # o analista não envia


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


# ------------------------------------------------------------------ ADR 0006: retirar sem apagar e recusar lista vazia
# Ano reservado aos testes: a lista completa age sobre o ano inteiro, e 2099 não tem itens reais.
ANO = 2099


def item_ano(n, **extra):
    return item(n, ano=ANO, **extra)


def completa(api, itens, lote="lote-c"):
    return api.put(f"/v1/lotes/{lote}", json={"itens": itens, "ano": ANO, "lista_completa": True}, headers=ENVIO)


def listar_ano(api, situacao="ativos"):
    r = api.get("/v1/itens", params={"ano": ANO, "limite": 200, "situacao": situacao}, headers=ANALISTA)
    assert r.status_code == 200
    return {i["senador_id"] - BASE: i for i in r.json()["itens"] if i["senador_id"] >= BASE}


def test_competencia_que_sai_da_fila_e_retirada_sem_apagar(api):
    assert completa(api, [item_ano(1), item_ano(2)], "lote-a").status_code == 200
    item_id = listar_ano(api)[1]["item_id"]
    api.post(f"/v1/itens/{item_id}/acoes", headers=ANALISTA,
             json={"resultado": "JUSTIFICADO", "analista": "Ana", "observacao": "nota apresentada"})

    r = completa(api, [item_ano(2)], "lote-b")
    assert r.status_code == 200 and r.json()["retirados"] == 1 and r.json()["reativados"] == 0
    assert set(listar_ano(api)) == {2}
    retirado = listar_ano(api, "retirados")[1]
    assert retirado["lote_retirada"] == "lote-b" and retirado["retirado_em"] is not None
    d = api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()
    assert d["status"] == "JUSTIFICADO" and len(d["acoes"]) == 1  # o registro de quem verifica fica
    assert [m["evento"] for m in d["movimentos"]] == ["RETIRADO"]


def test_competencia_que_volta_a_fila_e_reativada(api):
    completa(api, [item_ano(1), item_ano(2)], "lote-a")
    completa(api, [item_ano(2)], "lote-b")
    r = completa(api, [item_ano(1), item_ano(2)], "lote-c")
    assert r.json()["reativados"] == 1 and r.json()["retirados"] == 0
    assert set(listar_ano(api)) == {1, 2}
    item_id = listar_ano(api)[1]["item_id"]
    eventos = [m["evento"] for m in api.get(f"/v1/itens/{item_id}", headers=ANALISTA).json()["movimentos"]]
    assert eventos == ["RETIRADO", "REATIVADO"]


def test_reenvio_da_mesma_lista_completa_nao_retira_nem_reativa(api):
    completa(api, [item_ano(1)], "lote-a")
    r = completa(api, [item_ano(1)], "lote-a")
    assert r.json() | {"lote_id": "x"} == {"lote_id": "x", "recebidos": 1, "inseridos": 0, "atualizados": 0,
                                           "inalterados": 1, "retirados": 0, "reativados": 0}


def test_lista_completa_vazia_e_recusada_com_itens_ativos(api):
    completa(api, [item_ano(1), item_ano(2)], "lote-a")
    r = completa(api, [], "lote-vazio")
    assert r.status_code == 409 and "2 item(ns) ativo(s) em 2099" in r.json()["detail"]
    assert set(listar_ano(api)) == {1, 2}  # nada foi retirado


def test_lista_completa_vazia_e_aceita_sem_itens_ativos(api):
    r = completa(api, [], "lote-vazio")
    assert r.status_code == 200 and r.json()["recebidos"] == 0 and r.json()["retirados"] == 0


def test_lote_sem_lista_completa_nao_retira_nada(api):
    completa(api, [item_ano(1), item_ano(2)], "lote-a")
    r = api.put("/v1/lotes/parcial", json={"itens": [item_ano(2)]}, headers=ENVIO)
    assert r.status_code == 200 and r.json()["retirados"] == 0
    assert set(listar_ano(api)) == {1, 2}


def test_lista_completa_so_age_no_ano_informado(api):
    enviar(api, [item(1)])  # 2024
    completa(api, [item_ano(2)], "lote-a")
    assert [i["senador_id"] - BASE for i in listar(api)] == [1]


@pytest.mark.parametrize("corpo", [
    {"itens": [], "lista_completa": True},                       # sem ano
    {"itens": [item(1)], "ano": ANO, "lista_completa": True},     # item de outro ano
])
def test_lista_completa_exige_ano_coerente(api, corpo):
    assert api.put("/v1/lotes/x", json=corpo, headers=ENVIO).status_code == 422


def test_listagem_mostra_ativos_por_padrao_e_aceita_todos(api):
    completa(api, [item_ano(1), item_ano(2)], "lote-a")
    completa(api, [item_ano(2)], "lote-b")
    assert set(listar_ano(api)) == {2}
    assert set(listar_ano(api, "retirados")) == {1}
    assert set(listar_ano(api, "todos")) == {1, 2}


def test_um_lote_por_vez(api):
    """O envio do pipeline e o reenvio de hora em hora podem chegar juntos: o segundo lote espera o
    primeiro terminar, para uma lista completa não retirar o que o outro acabou de gravar."""
    def trava_livre():
        conn = db.conectar()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('fila_verificacao.lote')) AS livre")
                return cur.fetchone()["livre"]
        finally:
            conn.rollback()
            conn.close()

    gravando = db.conectar()
    try:
        with gravando.cursor() as cur:
            db.aplicar_lote(cur, "lote-a", [item_ano(1)], ano=ANO, lista_completa=True)
            assert not trava_livre()  # outro lote espera enquanto este não termina
    finally:
        gravando.rollback()
        gravando.close()
    assert trava_livre()
