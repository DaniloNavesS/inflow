"""Revisão dos gatilhos das ADRs 0001 a 0005 na E4: mede o que cada gatilho observa.

Mede:
  1. volume do OLTP e tamanho do banco (ADRs 0001, 0003 e 0004);
  2. mudanças na CEAPS: as versões guardadas no bronze e, se BAIXAR=1, a fonte de hoje
     contra a última versão carregada (ADRs 0001 e 0002);
  3. páginas lidas pelas consultas seletivas sobre os agregados, com e sem um índice
     criado e desfeito na mesma transação (ADR 0005);
  4. leitores durante a publicação, repetindo numa cópia do mart os comandos que o dbt
     executa para recriar uma tabela (ADR 0004).

Uso, na raiz do repositório, com o postgres no ar e os marts publicados:
  docker compose run --rm -e BAIXAR=1 -v ./scripts/adr:/adr:ro -v ./resultados/adr-gatilhos:/saida \
    analytics python /adr/revisao_gatilhos.py

Só lê o OLTP, os marts e o bronze. O índice de teste é desfeito com ROLLBACK, e a cópia do mart
fica num schema temporário (adr_gatilhos_tmp), removido no fim. Com BAIXAR=1, baixa a CEAPS
pública de cada ano, sem gravar nada no banco.
"""
import json
import os
import statistics
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import psycopg2

SAIDA = Path(os.getenv("SAIDA", "/saida"))
BAIXAR = os.getenv("BAIXAR", "0") == "1"
PUBLICACOES, LEITORES = int(os.getenv("PUBLICACOES", "20")), int(os.getenv("LEITORES", "4"))
REPETICOES = 7
DB = dict(host=os.getenv("DB_HOST", "postgres"), port=int(os.getenv("DB_PORT", "5432")),
          dbname=os.getenv("DB_NAME", "inflow_db"), user=os.getenv("DB_USER", "inflow_user"),
          password=os.getenv("DB_PASSWORD", "inflow_pass"))
TMP = "adr_gatilhos_tmp"
MART = "analytics_marts.gestao_comparacao_despesas_mensais"
# Os campos que a ingestão grava em oltp.despesas e oltp.fornecedores (ingestion/src/jobs/expenses.py).
CAMPOS_CEAPS = ("codSenador", "data", "cpfCnpj", "fornecedor", "tipoDespesa", "tipoDocumento", "documento",
                "detalhamento", "valorReembolsado", "ano", "mes")
AGREGADO = "analytics_marts.agg_despesas_mensais_fornecedor_categoria"
INDICE = f"CREATE INDEX adr_gatilhos_idx ON {AGREGADO} (senador_id, ano, mes)"

# As consultas do painel e do agente que filtram um agregado (painel/consultas.py).
FILA = """SELECT senador_id, ano, mes FROM analytics_marts.gestao_comparacao_despesas_mensais
          WHERE em_exercicio_no_mes AND ano = 2024
            AND status_comparacao_partido = 'COMPARAVEL' AND status_comparacao_uf = 'COMPARAVEL'
            AND desvio_percentual_partido >= 50 AND desvio_percentual_uf >= 50"""
CONSULTAS = {
    "maiores fornecedores de um senador em 2024 (painel)": f"""
        SELECT fo.fornecedor_id, count(DISTINCT d.senador_id), sum(d.valor_total)
        FROM {AGREGADO} d JOIN analytics_marts.dim_fornecedor fo USING (fornecedor_id)
        WHERE d.ano = 2024 AND d.senador_id = 581
        GROUP BY fo.fornecedor_id ORDER BY 3 DESC, 1 LIMIT 30""",
    "fornecedores da fila de 2024 (P3, agente)": f"""
        WITH fila AS ({FILA})
        SELECT d.fornecedor_id, count(DISTINCT d.senador_id), sum(d.valor_total)
        FROM {AGREGADO} d JOIN fila f USING (senador_id, ano, mes)
        WHERE d.ano = 2024 GROUP BY 1 ORDER BY 3 DESC, 1 LIMIT 10""",
    "categorias da fila de 2024 (P2, agente)": f"""
        WITH fila AS ({FILA})
        SELECT a.categoria_id, (f.senador_id IS NOT NULL), sum(a.valor_total)
        FROM analytics_marts.agg_despesas_mensais a LEFT JOIN fila f USING (senador_id, ano, mes)
        WHERE a.ano = 2024 GROUP BY 1, 2""",
}


def conectar(**extra):
    return psycopg2.connect(**DB, connect_timeout=5, **extra)


def consultar(con, sql, parametros=None):
    with con.cursor() as cursor:
        cursor.execute(sql, parametros)
        return cursor.fetchall()


# ---------------------------------------------------------------- 1. volume

def medir_volume(con):
    por_ano = consultar(con, "SELECT ano, count(*) FROM oltp.despesas GROUP BY ano ORDER BY ano")
    return dict(
        despesas_por_ano={a: n for a, n in por_ano}, despesas=sum(n for _, n in por_ano),
        banco=consultar(con, "SELECT pg_size_pretty(pg_database_size(current_database()))")[0][0],
        despesas_bytes=consultar(con, "SELECT pg_size_pretty(pg_total_relation_size('oltp.despesas'))")[0][0],
        paginas={t: consultar(con, f"SELECT relpages FROM pg_class WHERE oid = '{t}'::regclass")[0][0]
                 for t in ("analytics_marts.fct_despesas", AGREGADO, "analytics_marts.agg_despesas_mensais",
                           "analytics_marts.fct_despesas_mensais", MART)},
    )


# ---------------------------------------------------------------- 2. mudanças na CEAPS

def indexar(payload):
    return {str(d.get("id")): d for d in payload if d.get("id")}


def comparar(antes, depois):
    """Lançamentos alterados em qualquer campo que a ingestão grava, e quantos por campo."""
    a, d = indexar(antes), indexar(depois)
    comuns = a.keys() & d.keys()
    por_campo, alteradas = {}, 0
    for k in comuns:
        campos = [c for c in CAMPOS_CEAPS if str(a[k].get(c)) != str(d[k].get(c))]
        alteradas += bool(campos)
        for c in campos:
            por_campo[c] = por_campo.get(c, 0) + 1
    return dict(antes=len(a), depois=len(d), novas=len(d.keys() - a.keys()), removidas=len(a.keys() - d.keys()),
                alteradas=alteradas, por_campo=por_campo,
                pct_alteradas=round(100 * alteradas / len(comuns), 2) if comuns else None)


def medir_mudancas(con):
    versoes = consultar(con, """
        SELECT ingestion_year, source_url, count(*), min(received_at), max(last_seen_at)
        FROM bronze.raw_payloads WHERE entity_type = 'expenses' GROUP BY 1, 2 ORDER BY 1""")
    r = {}
    for ano, url, n, primeira, ultima in versoes:
        linha = dict(versoes_no_bronze=n, primeira_carga=primeira.isoformat(timespec="minutes"),
                     ultima_vez_vista=ultima.isoformat(timespec="minutes"))
        if BAIXAR:
            antes = consultar(con, """SELECT payload FROM bronze.raw_payloads WHERE source_url = %s
                                     ORDER BY last_seen_at DESC LIMIT 1""", (url,))[0][0]
            pedido = urllib.request.Request(url, headers={"Accept": "application/json",
                                                          "User-Agent": "Mozilla/5.0 (compatible)"})
            with urllib.request.urlopen(pedido, timeout=120) as resposta:
                depois = json.load(resposta)
            linha["fonte_hoje_contra_ultima_carga"] = comparar(antes, depois)
        r[str(ano)] = linha
    return r


# ---------------------------------------------------------------- 3. páginas nos agregados

def plano(con, sql):
    with con.cursor() as cursor:
        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        raiz = cursor.fetchone()[0][0]
    nos, pilha = [], [raiz["Plan"]]
    while pilha:
        no = pilha.pop()
        nos.append(no)
        pilha.extend(no.get("Plans", []))
    agregado = [n for n in nos if n.get("Relation Name") == AGREGADO.split(".")[1]]
    paginas = sum(n.get("Shared Hit Blocks", 0) + n.get("Shared Read Blocks", 0) for n in agregado)
    return dict(acesso=", ".join(sorted({n["Node Type"] for n in agregado})) or "sem o agregado",
                paginas_no_agregado=paginas,
                paginas_total=raiz["Plan"].get("Shared Hit Blocks", 0) + raiz["Plan"].get("Shared Read Blocks", 0))


def tempo_ms(con, sql):
    consultar(con, sql)
    amostras = []
    for _ in range(REPETICOES):
        inicio = time.perf_counter()
        consultar(con, sql)
        amostras.append((time.perf_counter() - inicio) * 1000)
    return round(statistics.median(amostras), 2)


def medir_agregados(con):
    r = {}
    for rotulo, indice in (("sem índice", None), ("com índice transitório", INDICE)):
        try:
            if indice:
                consultar_sem_retorno(con, indice)
                consultar_sem_retorno(con, f"ANALYZE {AGREGADO}")
            for nome, sql in CONSULTAS.items():
                r.setdefault(nome, {})[rotulo] = dict(**plano(con, sql), mediana_ms=tempo_ms(con, sql))
        finally:
            con.rollback()  # desfaz o índice; a sessão é só leitura no resto
    tamanho = None
    try:
        consultar_sem_retorno(con, INDICE)
        tamanho = consultar(con, "SELECT pg_size_pretty(pg_relation_size('analytics_marts.adr_gatilhos_idx'))")[0][0]
    finally:
        con.rollback()
    return dict(consultas=r, indice=INDICE, tamanho_indice=tamanho)


def consultar_sem_retorno(con, sql):
    with con.cursor() as cursor:
        cursor.execute(sql)


# ---------------------------------------------------------------- 4. leitores durante a publicação

def medir_publicacao(dono):
    """Os comandos do dbt-postgres para uma tabela, lidos em analytics/dbt/logs/dbt.log."""
    alvo = f"{TMP}.comparacao"
    with dono.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA {TMP}")
        cursor.execute(f"CREATE TABLE {alvo} AS SELECT * FROM {MART}")
    dono.commit()
    esperado = consultar(dono, f"SELECT count(*), sum(valor_total) FROM {alvo}")[0]
    parar, erros, latencias, leituras, divergentes = threading.Event(), [], [], [0], [0]

    def ler():
        con = conectar()
        con.autocommit = True
        while not parar.is_set():
            inicio = time.perf_counter()
            try:
                obtido = consultar(con, f"SELECT count(*), sum(valor_total) FROM {alvo}")[0]
                latencias.append((time.perf_counter() - inicio) * 1000)
                leituras[0] += 1
                divergentes[0] += obtido != esperado
            except psycopg2.Error as erro:
                erros.append(str(erro).strip().splitlines()[0][:120])
                con.close()
                con = conectar()
                con.autocommit = True
        con.close()

    linhas = [threading.Thread(target=ler) for _ in range(LEITORES)]
    for t in linhas:
        t.start()
    duracoes = []
    try:
        for _ in range(PUBLICACOES):
            inicio = time.perf_counter()
            with dono.cursor() as cursor:
                cursor.execute(f"CREATE TABLE {alvo}__dbt_tmp AS SELECT * FROM {MART}")
                cursor.execute(f"ALTER TABLE {alvo} RENAME TO comparacao__dbt_backup")
                cursor.execute(f"ALTER TABLE {alvo}__dbt_tmp RENAME TO comparacao")
            dono.commit()
            with dono.cursor() as cursor:
                cursor.execute(f"DROP TABLE IF EXISTS {alvo}__dbt_backup CASCADE")
            dono.commit()
            duracoes.append((time.perf_counter() - inicio) * 1000)
            time.sleep(0.2)
    finally:
        parar.set()
        for t in linhas:
            t.join()
    latencias.sort()
    return dict(publicacoes=PUBLICACOES, leitores=LEITORES, leituras=leituras[0], erros=len(erros),
                exemplos_de_erro=sorted(set(erros))[:3], respostas_diferentes=divergentes[0],
                latencia_mediana_ms=round(statistics.median(latencias), 2),
                latencia_maxima_ms=round(latencias[-1], 2),
                publicacao_mediana_ms=round(statistics.median(duracoes), 1))


# ---------------------------------------------------------------- execução

def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    leitura = conectar(options="-c default_transaction_read_only=on")
    dono = conectar()
    try:
        with dono.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {TMP} CASCADE")
        dono.commit()
        relatorio = dict(
            executado_em=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
            postgres=consultar(leitura, "SHOW server_version")[0][0],
            volume=medir_volume(leitura), mudancas=medir_mudancas(leitura),
        )
        leitura.close()
        # O índice transitório precisa de escrita; o ROLLBACK o desfaz.
        relatorio["agregados"] = medir_agregados(dono)
        relatorio["publicacao"] = medir_publicacao(dono)
    finally:
        dono.rollback()
        with dono.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {TMP} CASCADE")
        dono.commit()
        dono.close()
    (SAIDA / "gatilhos.json").write_text(json.dumps(relatorio, ensure_ascii=False, indent=2, default=str),
                                          encoding="utf-8")
    texto = formatar(relatorio)
    (SAIDA / "gatilhos.txt").write_text(texto, encoding="utf-8")
    sys.stdout.buffer.write(texto.encode("utf-8"))


def formatar(r):
    v = r["volume"]
    s = [f"Revisão dos gatilhos das ADRs 0001 a 0005 ({r['executado_em']}), PostgreSQL {r['postgres']}", "",
         "== Volume (ADRs 0001, 0003 e 0004)",
         f"despesas no OLTP: {v['despesas']} ({', '.join(f'{a}: {n}' for a, n in v['despesas_por_ano'].items())})",
         f"banco: {v['banco']}; oltp.despesas com índices: {v['despesas_bytes']}",
         "páginas: " + "; ".join(f"{t.split('.')[1]} {p}" for t, p in v["paginas"].items()), "",
         "== Mudanças na CEAPS (ADRs 0001 e 0002)"]
    for ano, m in r["mudancas"].items():
        linha = f"{ano}: {m['versoes_no_bronze']} versão(ões) no bronze, carregada em {m['primeira_carga']}"
        if m["ultima_vez_vista"] != m["primeira_carga"]:
            linha += f", vista de novo em {m['ultima_vez_vista']} com o mesmo conteúdo"
        s.append(linha)
        if "fonte_hoje_contra_ultima_carga" in m:
            c = m["fonte_hoje_contra_ultima_carga"]
            campos = ", ".join(f"{k} {n}" for k, n in sorted(c["por_campo"].items(), key=lambda x: -x[1]))
            s.append(f"      fonte hoje x última carga: {c['depois']} lançamentos; {c['alteradas']} alterados "
                     f"({c['pct_alteradas']}%), {c['novas']} novos, {c['removidas']} removidos"
                     + (f"; por campo: {campos}" if campos else ""))
    a = r["agregados"]
    s += ["", "== Consultas seletivas sobre agregados (ADR 0005, limite de 300 páginas)",
          f"índice testado e desfeito: {a['indice']} ({a['tamanho_indice']})"]
    for nome, rotulos in a["consultas"].items():
        s.append(nome)
        s += [f"      {rotulo:<24} {x['acesso']:<28} agregado {x['paginas_no_agregado']:>5} páginas  "
              f"total {x['paginas_total']:>5}  mediana {x['mediana_ms']:>7} ms" for rotulo, x in rotulos.items()]
    p = r["publicacao"]
    s += ["", "== Leitores durante a publicação (ADR 0004), comandos do dbt numa cópia do mart",
          f"{p['publicacoes']} publicações com {p['leitores']} leitores contínuos: {p['leituras']} leituras, "
          f"{p['erros']} erros, {p['respostas_diferentes']} respostas diferentes",
          f"latência da leitura: mediana {p['latencia_mediana_ms']} ms, máxima {p['latencia_maxima_ms']} ms; "
          f"publicação: mediana {p['publicacao_mediana_ms']} ms"]
    s += [f"erro: {e}" for e in p["exemplos_de_erro"]]
    return "\n".join(s) + "\n"


if __name__ == "__main__":
    main()
