"""Privilégio mínimo (acesso negado) e LGPD (minimização e descarte). Roda com `make test-seguranca`.

Cada caso conecta como o papel de verdade. Tudo é feito em transação desfeita no fim, mas a suíte
só roda em banco descartável (SEGURANCA_TEST_DATABASE=1).
"""
import os
from contextlib import contextmanager

import psycopg2
import pytest

if os.getenv("SEGURANCA_TEST_DATABASE") != "1":
    pytest.skip("só em banco descartável: make test-seguranca", allow_module_level=True)

PAPEIS = ("ingestao", "lake", "transformacao", "painel", "etl_reverso", "fila", "cdc", "retencao")
NEGADO = psycopg2.errors.InsufficientPrivilege


@contextmanager
def sessao(papel=None, opcoes=""):
    """Cursor numa transação que sempre é desfeita. papel=None é o dono do banco."""
    usuario = f"inflow_{papel}" if papel else os.environ["DB_USER"]
    senha = os.environ[f"{papel.upper()}_DB_PASSWORD"] if papel else os.environ["DB_PASSWORD"]
    conn = psycopg2.connect(host=os.environ["DB_HOST"], port=os.getenv("DB_PORT", "5432"),
                            dbname=os.environ["DB_NAME"], user=usuario, password=senha, options=opcoes)
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.rollback()
        conn.close()


def um(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


# ------------------------------------------------------------------ acesso negado

NEGADOS = [
    # painel: só os marts e três colunas do monitoramento
    ("painel", "SELECT * FROM oltp.despesas"),
    ("painel", "SELECT email FROM oltp.senadores"),
    ("painel", "SELECT * FROM oltp.socios"),
    ("painel", "SELECT * FROM bronze.raw_payloads"),
    ("painel", "SELECT error_message FROM monitoring.pipeline_runs"),
    ("painel", "SELECT * FROM fila_verificacao.item"),
    ("painel", "SELECT * FROM oltp.reunioes_comissao"),
    ("painel", "SELECT * FROM analytics_history.fornecedores_historico"),
    ("painel", "CREATE TABLE analytics_marts.intrusa (i int)"),
    ("painel", "DELETE FROM analytics_marts.fct_despesas"),
    ("painel", "CREATE TEMP TABLE intrusa (i int)"),
    # lake: recorte por coluna e sem sócios
    ("lake", "SELECT email FROM oltp.senadores"),
    ("lake", "SELECT nome_completo FROM oltp.senadores"),
    ("lake", "SELECT * FROM oltp.senadores"),
    ("lake", "SELECT * FROM oltp.socios"),
    ("lake", "SELECT nome_socio FROM oltp.socios"),
    ("lake", "SELECT documento_socio FROM oltp.socios"),
    ("lake", "SELECT * FROM bronze.raw_payloads"),
    ("lake", "UPDATE oltp.despesas SET valor = 0"),
    # dbt: lê as fontes, não altera a origem nem vê o que não modela
    ("transformacao", "SELECT email FROM oltp.senadores"),
    ("transformacao", "SELECT * FROM oltp.socios"),
    ("transformacao", "SELECT * FROM bronze.raw_payloads"),
    ("transformacao", "UPDATE oltp.despesas SET valor = 0"),
    ("transformacao", "CREATE SCHEMA intruso"),
    # ingestão: grava a origem, mas não apaga o histórico nem toca no consumo
    ("ingestao", "DELETE FROM bronze.raw_payloads"),
    ("ingestao", "DELETE FROM oltp.despesas"),
    ("ingestao", "TRUNCATE oltp.fornecedores"),
    ("ingestao", "SELECT * FROM analytics_marts.fct_despesas"),
    ("ingestao", "SELECT * FROM fila_verificacao.item"),
    ("ingestao", "DROP TABLE oltp.despesas"),
    ("ingestao", "ALTER TABLE oltp.fornecedores DISABLE TRIGGER trg_fornecedores_omitir_cpf"),
    # ETL reverso: lê os marts; grava no destino só pela API
    ("etl_reverso", "INSERT INTO fila_verificacao.acao (item_id, resultado, analista) VALUES (1, 'JUSTIFICADO', 'x')"),
    ("etl_reverso", "SELECT * FROM fila_verificacao.item"),
    ("etl_reverso", "SELECT * FROM oltp.despesas"),
    # fila: só o próprio esquema, e o histórico de ações só cresce
    ("fila", "UPDATE fila_verificacao.acao SET observacao = 'reescrita'"),
    ("fila", "DELETE FROM fila_verificacao.acao"),
    ("fila", "DELETE FROM fila_verificacao.item"),
    ("fila", "UPDATE fila_verificacao.movimento SET lote_id = 'reescrito'"),
    ("fila", "DELETE FROM fila_verificacao.movimento"),
    ("fila", "SELECT * FROM oltp.fornecedores"),
    ("fila", "SELECT * FROM analytics_marts.fct_despesas"),
    # CDC: uma tabela
    ("cdc", "SELECT * FROM oltp.fornecedores"),
    ("cdc", "SELECT * FROM oltp.socios"),
    # descarte: só pela função
    ("retencao", "DELETE FROM bronze.raw_payloads"),
    ("retencao", "SELECT * FROM oltp.socios"),
    ("retencao", "UPDATE governanca.politica_retencao SET prazo = INTERVAL '1 second'"),
    ("retencao", "DELETE FROM governanca.registro_descarte"),
] + [(p, "SELECT * FROM governanca.aplicar_retencao(false)") for p in PAPEIS if p != "retencao"]


@pytest.mark.parametrize("papel,sql", NEGADOS)
def test_acesso_negado(papel, sql):
    # Desliga o somente leitura de sessão: a negativa tem de vir dos GRANTs.
    with sessao(papel, "-c default_transaction_read_only=off") as cur, pytest.raises(NEGADO):
        cur.execute(sql)


# ------------------------------------------------------------------ o que cada serviço precisa

PERMITIDOS = [
    ("painel", "SELECT count(*) FROM analytics_marts.fct_despesas"),
    ("painel", "SELECT pipeline_name, status, finished_at FROM monitoring.pipeline_runs"),
    ("etl_reverso", "SELECT count(*) FROM analytics_marts.gestao_comparacao_despesas_mensais"),
    ("lake", "SELECT id, nome, partido, uf FROM oltp.senadores"),
    ("lake", "SELECT count(*) FROM oltp.senadores"),
    ("lake", "SELECT * FROM oltp.despesas"),
    ("lake", "SELECT * FROM oltp.empresas"),
    ("lake", "SELECT count(*) FROM oltp.socios"),
    ("transformacao", "SELECT count(*) FROM oltp.registro_presenca"),
    ("transformacao", "SELECT count(*) FROM oltp.reunioes_comissao"),
    ("transformacao", "SELECT count(*) FROM oltp.pauta_reuniao_comissao"),
    ("ingestao", "DELETE FROM oltp.pauta_reuniao_comissao WHERE false"),
    ("fila", "SELECT count(*) FROM fila_verificacao.movimento"),
    ("ingestao", "DELETE FROM oltp.socios WHERE false"),
    ("ingestao", "DELETE FROM analytics.janela_controle WHERE false"),
    ("ingestao", "SELECT count(*) FROM oltp.socios"),
    ("fila", "SELECT to_regclass('fila_verificacao.item')"),
    ("cdc", "SELECT * FROM oltp.despesas"),
    ("retencao", "SELECT * FROM governanca.aplicar_retencao()"),
]


@pytest.mark.parametrize("papel,sql", PERMITIDOS)
def test_acesso_permitido(papel, sql):
    with sessao(papel) as cur:
        cur.execute(sql)


def test_nenhum_papel_tem_poder_administrativo_e_so_o_cdc_replica():
    with sessao() as cur:
        cur.execute("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication "
                    "FROM pg_roles WHERE starts_with(rolname, 'inflow_') AND rolname <> current_user")
        linhas = {r[0]: r[1:] for r in cur.fetchall()}
    assert {f"inflow_{p}" for p in PAPEIS} <= set(linhas)
    assert not [n for n, a in linhas.items() if any(a[:4])]
    assert [n for n, a in linhas.items() if a[4]] == ["inflow_cdc"]


def test_fila_grava_item_e_acao():
    with sessao("fila") as cur:
        item = um(cur, "INSERT INTO fila_verificacao.item (senador_id, ano, mes, nome_senador, valor_total, "
                       "limiar, hash_payload, lote_id) VALUES (900000001, 2024, 1, 'Teste', 1, 50, "
                       "repeat('0', 64), 'l') RETURNING item_id")
        cur.execute("INSERT INTO fila_verificacao.acao (item_id, resultado, analista) VALUES (%s, 'JUSTIFICADO', 'A')",
                    (item,))
        cur.execute("UPDATE fila_verificacao.item SET status = 'JUSTIFICADO' WHERE item_id = %s", (item,))
        # ADR 0006: retirada e reativação ficam no histórico de movimentos
        cur.execute("INSERT INTO fila_verificacao.movimento (item_id, evento, lote_id) VALUES (%s, 'RETIRADO', 'l2')",
                    (item,))


# ------------------------------------------------------------------ minimização
# CPFs fictícios.

@pytest.mark.parametrize("entrada,esperado", [
    ("MARIA TESTE 12345678909", "MARIA TESTE"),
    ("MARIA TESTE - 123.456.789-09", "MARIA TESTE"),
    ("12345678909", "NÃO INFORMADO"),
    ("EMPRESA 12.345.678/0001-90 LTDA", "EMPRESA 12.345.678/0001-90 LTDA"),
    ("12.345.678 JOAO TESTE", "12.345.678 JOAO TESTE"),
    ("TELEFONIA 08001234567890", "TELEFONIA 08001234567890"),
])
def test_cpf_sai_do_nome_do_fornecedor_na_gravacao(entrada, esperado):
    with sessao("ingestao") as cur:
        sql = ("INSERT INTO oltp.fornecedores (id, cnpj_cpf, razao_social) VALUES (900000001, 'TESTE-1', %s) "
               "ON CONFLICT (cnpj_cpf) DO UPDATE SET razao_social = EXCLUDED.razao_social "
               "WHERE fornecedores.razao_social IS DISTINCT FROM EXCLUDED.razao_social")
        cur.execute(sql, (entrada,))
        assert um(cur, "SELECT razao_social FROM oltp.fornecedores WHERE cnpj_cpf = 'TESTE-1'") == esperado
        cur.execute(sql, (entrada,))  # recarga idempotente: nada a atualizar
        assert cur.rowcount == 0


@pytest.mark.parametrize("entrada,esperado", [
    ("Recibo de 123.456.789-09", "Recibo de ***.***.***-**"),
    ("locador CPF: 12345678909.", "locador CPF: ***********."),
    ("RENAVAM 12345678909", "RENAVAM 12345678909"),
    (None, None),
])
def test_cpf_reconhecivel_sai_do_texto_livre(entrada, esperado):
    with sessao() as cur:
        assert um(cur, "SELECT oltp.omitir_cpf_texto(%s)", (entrada,)) == esperado


def test_gatilho_de_despesas_esta_ativo():
    with sessao() as cur:
        assert um(cur, "SELECT count(*) FROM pg_trigger WHERE tgname IN ('trg_despesas_omitir_cpf', "
                       "'trg_empresas_omitir_cpf', 'trg_fornecedores_omitir_cpf') AND tgenabled = 'O'") == 3


# ------------------------------------------------------------------ inventário e retenção

def test_inventario_so_cita_colunas_que_existem():
    with sessao() as cur:
        cur.execute("""
            SELECT d.esquema, d.tabela, d.coluna FROM governanca.dado_pessoal d
            WHERE NOT EXISTS (SELECT 1 FROM information_schema.columns c
                WHERE c.table_schema = d.esquema AND c.table_name = d.tabela
                  AND (c.column_name = d.coluna OR d.coluna = '*'))""")
        assert cur.fetchall() == []


def _semear(cur):
    """Um registro vencido e um no prazo em cada conjunto."""
    for tipo, idade in (("rfb_socios", "91 days"), ("rfb_socios", "89 days"),
                        ("expenses", "13 months"), ("expenses", "11 months")):
        cur.execute("INSERT INTO bronze.raw_payloads (entity_type, source_name, source_url, payload, batch_id, "
                    "last_seen_at) VALUES (%s, 'teste', %s, '{}', gen_random_uuid(), now() - %s::interval)",
                    (tipo, f"teste://{tipo}/{idade}", idade))
    for basico, meses in (("99999901", 30), ("99999901", 1), ("99999902", 30)):
        cur.execute("INSERT INTO oltp.empresas (cnpj_basico, data_referencia, razao_social) VALUES "
                    "(%s, date_trunc('month', current_date - make_interval(months => %s)), 'TESTE')",
                    (basico, meses))
    itens = {}
    for senador, anos, acao_recente in ((900000001, 6, False), (900000002, 6, True), (900000003, 1, False),
                                         (900000004, 6, False)):
        item = um(cur, "INSERT INTO fila_verificacao.item (senador_id, ano, mes, nome_senador, valor_total, "
                       "limiar, hash_payload, lote_id, atualizado_em) VALUES (%s, 2024, 1, 'T', 1, 50, "
                       "repeat('0', 64), 'l', now() - make_interval(years => %s)) RETURNING item_id",
                  (senador, anos))
        cur.execute("INSERT INTO fila_verificacao.acao (item_id, resultado, analista, registrada_em) VALUES "
                    "(%s, 'JUSTIFICADO', 'A', now() - make_interval(years => %s))",
                    (item, 0 if acao_recente else anos))
        itens[senador] = item
    # Movimentos (ADR 0006): o antigo cai junto com o item vencido; o recente segura o item 4.
    for senador, anos in ((900000001, 6), (900000004, 0)):
        cur.execute("INSERT INTO fila_verificacao.movimento (item_id, evento, lote_id, registrado_em) VALUES "
                    "(%s, 'RETIRADO', 'l', now() - make_interval(years => %s))", (itens[senador], anos))
    for nome, status, meses in (("teste_a", "success", 30), ("teste_a", "success", 20), ("teste_a", "failed", 1)):
        cur.execute("INSERT INTO monitoring.pipeline_runs (run_id, pipeline_name, status, started_at, finished_at) "
                    "VALUES (gen_random_uuid(), %s, %s, now() - make_interval(months => %s), "
                    "now() - make_interval(months => %s))", (nome, status, meses, meses))


def _estado(cur):
    return (
        um(cur, "SELECT count(*) FROM bronze.raw_payloads WHERE source_name = 'teste'"),
        um(cur, "SELECT count(*) FROM oltp.empresas WHERE cnpj_basico LIKE '999999%%'"),
        um(cur, "SELECT array_agg(senador_id ORDER BY senador_id) FROM fila_verificacao.item "
                "WHERE senador_id >= 900000000"),
        um(cur, "SELECT count(*) FROM monitoring.pipeline_runs WHERE pipeline_name = 'teste_a'"),
    )


def test_simulacao_conta_e_nao_apaga():
    with sessao() as cur:
        _semear(cur)
        antes = _estado(cur)
        cur.execute("SELECT * FROM governanca.aplicar_retencao()")
        assert dict(cur.fetchall()) == {"bronze_rfb": 1, "bronze_senado": 1, "retratos_rfb": 1,
                                        "fila_verificacao": 1, "monitoramento": 1}
        assert _estado(cur) == antes
        assert um(cur, "SELECT count(*) FROM governanca.registro_descarte") == 0


def test_descarte_apaga_so_o_vencido_e_registra():
    with sessao() as cur:
        _semear(cur)
        cur.execute("SELECT * FROM governanca.aplicar_retencao(false)")
        assert sum(n for _, n in cur.fetchall()) == 5
        # fica: 1 payload por origem; retrato novo e o único da outra empresa; item com ação
        # recente e item novo; o último sucesso (mesmo vencido) e a falha recente.
        assert _estado(cur) == (2, 2, [900000002, 900000003, 900000004], 2)
        assert um(cur, "SELECT count(*) FROM fila_verificacao.movimento m JOIN fila_verificacao.item i "
                       "USING (item_id) WHERE i.senador_id = 900000004") == 1
        assert um(cur, "SELECT count(*) FROM governanca.registro_descarte") == 5
        cur.execute("SELECT * FROM governanca.aplicar_retencao(false)")
        assert sum(n for _, n in cur.fetchall()) == 0
