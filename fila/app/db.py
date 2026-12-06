"""Acesso ao PostgreSQL: SQL parametrizado, uma transação por operação."""
import hashlib
import json
import os
from contextlib import contextmanager
from decimal import Decimal

import psycopg2
import psycopg2.extras

CAMPOS_ITEM = (
    "senador_id", "ano", "mes", "nome_senador", "partido_competencia", "uf_competencia", "valor_total",
    "media_pares_partido", "desvio_percentual_partido", "media_pares_uf", "desvio_percentual_uf", "limiar",
)
COLUNAS_SAIDA = ("item_id, " + ", ".join(CAMPOS_ITEM)
                 + ", status, lote_id, recebido_em, atualizado_em, retirado_em")


class LoteVazio(Exception):
    """Lote sem itens para um ano que ainda tem itens ativos: retiraria a fila inteira."""


def conectar():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "inflow_db"),
        user=os.getenv("DB_USER", "inflow_user"),
        password=os.getenv("DB_PASSWORD", "inflow_pass"),
        connect_timeout=5,
        options="-c statement_timeout=10000",
        cursor_factory=psycopg2.extras.RealDictCursor,
    )


@contextmanager
def transacao():
    conn = conectar()
    try:
        with conn:  # commit no fim, rollback se der erro
            with conn.cursor() as cur:
                yield cur
    finally:
        conn.close()


def _normalizar(valor):
    return None if valor is None else f"{Decimal(valor):.2f}"


def hash_item(item: dict) -> str:
    """Mesmo conteúdo, mesmo hash: 1.0 e 1.00 não contam como mudança."""
    canonico = {c: (_normalizar(item[c]) if c in _NUMERICOS else item[c]) for c in CAMPOS_ITEM}
    return hashlib.sha256(json.dumps(canonico, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


_NUMERICOS = {"valor_total", "media_pares_partido", "desvio_percentual_partido", "media_pares_uf",
              "desvio_percentual_uf", "limiar"}


def aplicar_lote(cur, lote_id: str, ano: int, itens: list[dict]) -> dict:
    """Concilia a fila de um ano pela chave (senador, ano, mês), como decidido na ADR 0006.

    O item novo entra, o que mudou é atualizado e o item ativo do ano que não veio é retirado, sem
    ser apagado. O status e as ações do analista nunca são tocados pelo envio, e reenviar o mesmo
    lote não muda nada.
    """
    # Um lote por vez: dois envios simultâneos poderiam retirar o que o outro acabou de gravar.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('fila_verificacao.lote'))")
    if not itens:
        cur.execute("SELECT EXISTS (SELECT 1 FROM fila_verificacao.item WHERE ano = %s AND retirado_em IS NULL)"
                    " AS tem_ativos", (ano,))
        if cur.fetchone()["tem_ativos"]:
            raise LoteVazio(ano)
    inseridos = atualizados = 0
    for item in itens:
        valores = [item[c] for c in CAMPOS_ITEM]
        cur.execute(
            f"""
            INSERT INTO fila_verificacao.item ({', '.join(CAMPOS_ITEM)}, hash_payload, lote_id)
            VALUES ({', '.join(['%s'] * len(CAMPOS_ITEM))}, %s, %s)
            ON CONFLICT (senador_id, ano, mes) DO UPDATE SET
                {', '.join(f'{c} = EXCLUDED.{c}' for c in CAMPOS_ITEM[3:])},
                hash_payload = EXCLUDED.hash_payload, lote_id = EXCLUDED.lote_id,
                atualizado_em = CURRENT_TIMESTAMP, retirado_em = NULL
            WHERE fila_verificacao.item.hash_payload IS DISTINCT FROM EXCLUDED.hash_payload
               OR fila_verificacao.item.retirado_em IS NOT NULL
            RETURNING (xmax = 0) AS inserido
            """,
            valores + [hash_item(item), lote_id],
        )
        linha = cur.fetchone()
        if linha is not None:
            inseridos += linha["inserido"]
            atualizados += not linha["inserido"]
    cur.execute(
        """
        UPDATE fila_verificacao.item i
        SET retirado_em = CURRENT_TIMESTAMP, lote_id = %s, atualizado_em = CURRENT_TIMESTAMP
        WHERE i.ano = %s AND i.retirado_em IS NULL
          AND NOT EXISTS (SELECT 1 FROM unnest(%s::int[], %s::int[]) AS l(senador_id, mes)
                          WHERE l.senador_id = i.senador_id AND l.mes = i.mes)
        """,
        (lote_id, ano, [i["senador_id"] for i in itens], [i["mes"] for i in itens]),
    )
    return {"lote_id": lote_id, "recebidos": len(itens), "inseridos": inseridos, "atualizados": atualizados,
            "inalterados": len(itens) - inseridos - atualizados, "retirados": cur.rowcount}


def listar_itens(cur, status=None, ano=None, limite=50, deslocamento=0, incluir_retirados=False):
    onde, params = ([] if incluir_retirados else ["retirado_em IS NULL"]), []
    if status:
        onde.append("status = %s")
        params.append(status)
    if ano:
        onde.append("ano = %s")
        params.append(ano)
    filtro = ("WHERE " + " AND ".join(onde)) if onde else ""
    cur.execute(f"SELECT count(*) AS total FROM fila_verificacao.item {filtro}", params)
    total = cur.fetchone()["total"]
    cur.execute(
        f"""SELECT {COLUNAS_SAIDA} FROM fila_verificacao.item {filtro}
            ORDER BY desvio_percentual_partido DESC NULLS LAST, item_id LIMIT %s OFFSET %s""",
        params + [limite, deslocamento],
    )
    return total, cur.fetchall()


def obter_item(cur, item_id, travar=False):
    cur.execute(f"SELECT {COLUNAS_SAIDA} FROM fila_verificacao.item WHERE item_id = %s"
                + (" FOR UPDATE" if travar else ""), (item_id,))
    return cur.fetchone()


def listar_acoes(cur, item_id):
    cur.execute("""SELECT acao_id, item_id, resultado, analista, observacao, registrada_em
                   FROM fila_verificacao.acao WHERE item_id = %s ORDER BY registrada_em, acao_id""", (item_id,))
    return cur.fetchall()


def registrar_acao(cur, item_id, resultado, analista, observacao, chave):
    """Devolve (ação, criada). Com a mesma chave de idempotência, devolve a ação já registrada."""
    if chave:
        cur.execute("""SELECT acao_id, item_id, resultado, analista, observacao, registrada_em
                       FROM fila_verificacao.acao WHERE item_id = %s AND chave_idempotencia = %s""",
                    (item_id, chave))
        existente = cur.fetchone()
        if existente:
            return existente, False
    cur.execute(
        """INSERT INTO fila_verificacao.acao (item_id, resultado, analista, observacao, chave_idempotencia)
           VALUES (%s, %s, %s, %s, %s)
           RETURNING acao_id, item_id, resultado, analista, observacao, registrada_em""",
        (item_id, resultado, analista, observacao, chave),
    )
    acao = cur.fetchone()
    cur.execute("UPDATE fila_verificacao.item SET status = %s, atualizado_em = CURRENT_TIMESTAMP WHERE item_id = %s",
                (resultado, item_id))
    return acao, True
