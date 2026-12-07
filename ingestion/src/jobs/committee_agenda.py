"""Agenda das comissões: reuniões e itens de pauta publicados pelo Senado.

Fonte: GET https://legis.senado.leg.br/dadosabertos/comissao/agenda/{inicio}/{fim}.json, que traz
todas as comissões do período (cerca de 6 MB por semana); por isso a busca é em janelas de 7 dias
e roda como comando à parte (make agenda-comissoes), fora da carga principal.

Bronze: cada janela é guardada como veio, menos Metadados.Versao (o instante da consulta), que
mudaria o hash a cada execução e guardaria a mesma agenda de novo. OLTP: oltp.reunioes_comissao
(upsert) e oltp.pauta_reuniao_comissao (a pauta de cada reunião é regravada a cada carga: a fonte
acrescenta resultados depois da reunião; o histórico fica no Bronze).
"""
import copy
import datetime as dt
import logging

import psycopg2
import requests
from psycopg2.extras import execute_values

from bronze.raw import save_raw_payload

logger = logging.getLogger("inflow_ingestor")

URL_AGENDA = "https://legis.senado.leg.br/dadosabertos/comissao/agenda/{inicio}/{fim}.json"


def janelas(fim: dt.date, dias: int, passo: int = 7):
    """Janelas [início, fim] de até `passo` dias cobrindo os `dias` anteriores a `fim` (inclusive)."""
    inicio = fim - dt.timedelta(days=dias - 1)
    atual = inicio
    while atual <= fim:
        ate = min(atual + dt.timedelta(days=passo - 1), fim)
        yield atual, ate
        atual = ate + dt.timedelta(days=1)


def _lista(valor):
    if valor is None:
        return []
    if isinstance(valor, list):
        return [v for v in valor if isinstance(v, dict)]
    return [valor] if isinstance(valor, dict) else []


def _bool(valor):
    if isinstance(valor, bool):
        return valor
    return None if valor is None else str(valor).strip().lower() == "true"


def _int(valor, padrao=0):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return padrao


def _texto(valor, limite=None):
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    return texto[:limite] if limite else texto


def sem_versao(payload):
    """Cópia sem Metadados.Versao, o carimbo do instante da consulta."""
    copia = copy.deepcopy(payload)
    metadados = (copia.get("AgendaReuniao") or {}).get("Metadados")
    if isinstance(metadados, dict):
        metadados.pop("Versao", None)
    return copia


def reunioes_do_payload(payload):
    agenda = (payload or {}).get("AgendaReuniao") or {}
    return _lista((agenda.get("reunioes") or {}).get("reuniao"))


def parse_reuniao(reuniao):
    """Devolve (linhas de oltp.reunioes_comissao, linhas de oltp.pauta_reuniao_comissao)."""
    reuniao_id = _int(reuniao.get("codigo"), None)
    data = _texto(reuniao.get("dataInicio"))
    if reuniao_id is None or not data:
        return [], []
    data_inicio = dt.datetime.fromisoformat(data[:19])
    tipo = reuniao.get("tipo") if isinstance(reuniao.get("tipo"), dict) else {}
    colegiados = _lista(reuniao.get("colegiados")) or _lista(reuniao.get("colegiadoCriador"))
    comum = {
        "data_inicio": data_inicio,
        "titulo": _texto(reuniao.get("titulo")),
        "tipo": _texto(tipo.get("descricao"), 100),
        "situacao": _texto(reuniao.get("situacao"), 100),
        "realizada": _bool(reuniao.get("realizada")),
        "local": _texto(reuniao.get("local")),
        "url_pauta": _texto(reuniao.get("urlUltimaPautaSimplesPublicada")
                            or reuniao.get("urlUltimaPautaCheiaPublicada")),
        "url_resultado": _texto(reuniao.get("urlUltimoResultadoPublicado")),
        "url_ata": _texto(reuniao.get("urlUltimaAtaPublicada")),
        "url_ecidadania": _texto(reuniao.get("linkECidadania")),
    }
    linhas = []
    for colegiado in colegiados:
        comissao_id = _int(colegiado.get("codigo"), None)
        if comissao_id is None:
            continue
        linhas.append({"reuniao_id": reuniao_id, "comissao_id": comissao_id,
                       "sigla_comissao": _texto(colegiado.get("sigla"), 50),
                       "nome_comissao": _texto(colegiado.get("nome"), 255), **comum})

    pauta = []
    for i, parte in enumerate(_lista(reuniao.get("partes")), start=1):
        parte_ordem = _int(parte.get("sequencial"), i)
        evento = parte.get("evento") if isinstance(parte.get("evento"), dict) else {}
        base = {"reuniao_id": reuniao_id, "parte_ordem": parte_ordem, "parte": _texto(parte.get("nome")),
                "deliberativa": _bool(parte.get("isDeliberativa")),
                "finalidade": _texto(parte.get("finalidade") or evento.get("finalidade"))}
        itens = _lista(parte.get("itens"))
        if not itens:
            pauta.append({**base, "item_ordem": 0, "item": None,
                          "resultado": _texto(evento.get("resultadoTexto"))})
            continue
        vistos = set()
        for j, item in enumerate(itens, start=1):
            ordem = _int(item.get("ordem"), j)
            while ordem in vistos:  # a fonte pode repetir a ordem; a chave não pode
                ordem += 1000
            vistos.add(ordem)
            resultado = item.get("resultado") if isinstance(item.get("resultado"), dict) else {}
            pauta.append({**base, "item_ordem": ordem,
                          "item": _texto(item.get("nome") or item.get("descricao")),
                          "resultado": _texto(resultado.get("texto") or item.get("descricaoResultado"))})
    return linhas, pauta


_COLUNAS_REUNIAO = ("reuniao_id", "comissao_id", "sigla_comissao", "nome_comissao", "data_inicio", "titulo",
                    "tipo", "situacao", "realizada", "local", "url_pauta", "url_resultado", "url_ata",
                    "url_ecidadania")
_COLUNAS_PAUTA = ("reuniao_id", "parte_ordem", "item_ordem", "parte", "deliberativa", "finalidade", "item",
                  "resultado")


def gravar(cur, reunioes, pauta):
    if reunioes:
        execute_values(
            cur,
            f"""INSERT INTO oltp.reunioes_comissao ({', '.join(_COLUNAS_REUNIAO)}) VALUES %s
                ON CONFLICT (reuniao_id, comissao_id) DO UPDATE SET
                {', '.join(f'{c} = EXCLUDED.{c}' for c in _COLUNAS_REUNIAO[2:])},
                atualizado_em = CURRENT_TIMESTAMP""",
            [tuple(r[c] for c in _COLUNAS_REUNIAO) for r in reunioes],
        )
    ids = sorted({r["reuniao_id"] for r in reunioes})
    if ids:
        cur.execute("DELETE FROM oltp.pauta_reuniao_comissao WHERE reuniao_id = ANY(%s)", (ids,))
    if pauta:
        execute_values(
            cur,
            f"INSERT INTO oltp.pauta_reuniao_comissao ({', '.join(_COLUNAS_PAUTA)}) VALUES %s",
            [tuple(p[c] for c in _COLUNAS_PAUTA) for p in pauta],
        )


def ingest_agenda_comissoes(session: requests.Session, conn: psycopg2.extensions.connection, run_id,
                            dias: int = 90, hoje: dt.date | None = None):
    """Carrega a agenda das comissões dos `dias` anteriores a `hoje`."""
    hoje = hoje or dt.date.today()
    total_reunioes = total_itens = 0
    for inicio, fim in janelas(hoje, dias):
        url = URL_AGENDA.format(inicio=inicio.strftime("%Y%m%d"), fim=fim.strftime("%Y%m%d"))
        resp = session.get(url, timeout=120, headers={"Accept": "application/json"})
        resp.raise_for_status()
        payload = resp.json()
        save_raw_payload(conn, entity_type="committee_agenda", source_name="senado_legislativo", source_url=url,
                         payload_json=sem_versao(payload), media_type="application/json", run_id=run_id,
                         http_status=resp.status_code, commit=False)
        reunioes, pauta = [], []
        for reuniao in reunioes_do_payload(payload):
            linhas, itens = parse_reuniao(reuniao)
            reunioes.extend(linhas)
            pauta.extend(itens)
        with conn.cursor() as cur:
            gravar(cur, reunioes, pauta)
        conn.commit()
        total_reunioes += len({r["reuniao_id"] for r in reunioes})
        total_itens += len(pauta)
        logger.info("Agenda %s a %s: %d reuniões, %d itens de pauta.", inicio, fim,
                    len({r["reuniao_id"] for r in reunioes}), len(pauta))
    return {"records_read": total_reunioes, "records_written": total_itens}
