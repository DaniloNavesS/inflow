"""Consultas do painel: somente leitura, SQL parametrizado, apenas analytics_marts e monitoring."""
import os
from decimal import Decimal

import pandas as pd
import psycopg2

# Nome de coluna não pode ser parâmetro SQL: lista fechada (coluna do grupo, coluna de status).
GRUPOS_VALIDOS = {
    "partido": ("partido_competencia", "status_partido"),
    "uf": ("uf_competencia", "status_uf"),
}

CHAVES_FILTRO = ("anos", "partidos", "ufs", "senadores", "categorias")


def conectar():
    """Local: DB_HOST, DB_PORT... do Compose. Em deploy: DATABASE_URL, a URL do Postgres gerenciado.

    DB_SSLMODE (por exemplo `require`) vale nos dois casos; Postgres na nuvem costuma exigir SSL.
    """
    extras = {"connect_timeout": 5,
              "options": "-c statement_timeout=10000 -c default_transaction_read_only=on"}
    if os.getenv("DB_SSLMODE"):
        extras["sslmode"] = os.getenv("DB_SSLMODE")
    if os.getenv("DATABASE_URL"):
        return psycopg2.connect(os.getenv("DATABASE_URL"), **extras)
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "inflow_db"),
        user=os.getenv("DB_USER", "inflow_user"),
        password=os.getenv("DB_PASSWORD", "inflow_pass"),
        **extras,
    )


def _consultar(sql, params=None):
    conn = conectar()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            colunas = [c.name for c in cur.description]
            df = pd.DataFrame(cur.fetchall(), columns=colunas)
    finally:
        conn.close()
    # NUMERIC chega como Decimal; os gráficos precisam de float.
    for coluna in df.columns:
        if df[coluna].map(lambda v: isinstance(v, Decimal)).any():
            df[coluna] = pd.to_numeric(df[coluna], errors="coerce").astype(float)
    return df


def _filtros(filtros):
    """Normaliza os filtros; lista vazia significa 'todos'."""
    filtros = filtros or {}
    return {k: list(filtros.get(k) or []) for k in CHAVES_FILTRO}


def _clausula(coluna, chave, valores, tipo):
    """Fragmento parametrizado: (cardinality(%(chave)s) = 0 OR coluna = ANY(%(chave)s))."""
    return f"(cardinality(%({chave})s::{tipo}[]) = 0 OR {coluna} = ANY(%({chave})s::{tipo}[]))"


def ultima_atualizacao():
    return _consultar(
        """
        SELECT
            (SELECT max(finished_at) FROM monitoring.pipeline_runs
              WHERE pipeline_name = 'senate_ingestion' AND status = 'success') AS coleta,
            (SELECT max(materializado_em) FROM analytics_marts.fct_despesas) AS modelos
        """
    )


def opcoes_filtros():
    anos = _consultar("SELECT DISTINCT ano FROM analytics_marts.gestao_media_mensal ORDER BY ano")
    # Atuais (perguntas 1, 11 e gasto mensal) e da competência (perguntas 4 e 10).
    partidos = _consultar(
        "SELECT partido_atual AS partido FROM analytics_marts.dim_senador WHERE partido_atual IS NOT NULL "
        "UNION SELECT partido_competencia FROM analytics_marts.fct_despesas_mensais "
        "WHERE partido_competencia IS NOT NULL ORDER BY 1"
    )
    ufs = _consultar(
        "SELECT uf_atual AS uf FROM analytics_marts.dim_senador WHERE uf_atual IS NOT NULL "
        "UNION SELECT uf_competencia FROM analytics_marts.fct_despesas_mensais "
        "WHERE uf_competencia IS NOT NULL ORDER BY 1"
    )
    senadores = _consultar(
        "SELECT senador_id, nome FROM analytics_marts.dim_senador ORDER BY nome"
    )
    categorias = _consultar(
        "SELECT categoria_id, tipo_despesa FROM analytics_marts.dim_categoria_despesa ORDER BY tipo_despesa"
    )
    return {
        "anos": anos,
        "partidos": partidos,
        "ufs": ufs,
        "senadores": senadores,
        "categorias": categorias,
    }


def media_mensal_senador(filtros=None):
    """Pergunta 1: média mensal de gasto de cada senador (meses com despesas)."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual, g.ano,
               g.valor_total, g.meses_com_despesas, g.media_mensal
        FROM analytics_marts.gestao_media_mensal g
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('g.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('s.partido_atual', 'partidos', f['partidos'], 'text')}
          AND {_clausula('s.uf_atual', 'ufs', f['ufs'], 'text')}
          AND {_clausula('s.senador_id', 'senadores', f['senadores'], 'int')}
        ORDER BY g.media_mensal DESC, s.nome
        """,
        f,
    )


def _filtros_competencia(f):
    """Filtros sobre fct_despesas_mensais: partido e UF da competência, não os atuais."""
    return f"""
          {_clausula('m.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('m.partido_competencia', 'partidos', f['partidos'], 'text')}
          AND {_clausula('m.uf_competencia', 'ufs', f['ufs'], 'text')}
          AND {_clausula('m.senador_id', 'senadores', f['senadores'], 'int')}"""


def media_mensal_por_grupo(grupo, filtros=None):
    """Perguntas 4 e 10: gasto médio por senador-mês, por partido ou UF da competência.

    Usa o contexto histórico mensal (fct_despesas_mensais). Entram só competências com
    lançamentos, senador em exercício e classificação única; as demais aparecem em
    competencias_fora_do_grupo, sem descartar valores.
    """
    if grupo not in GRUPOS_VALIDOS:
        raise ValueError(f"grupo inválido: {grupo!r}; use um de {tuple(GRUPOS_VALIDOS)}")
    coluna, status = GRUPOS_VALIDOS[grupo]
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT m.{coluna} AS grupo, m.ano,
               count(DISTINCT m.senador_id) AS senadores,
               count(*) AS competencias,
               sum(m.valor_total) AS valor_total,
               sum(m.valor_total) / count(*) AS media_mensal
        FROM analytics_marts.fct_despesas_mensais m
        WHERE m.em_exercicio_no_mes
          AND m.{status} = 'UNICO'
          AND m.{coluna} IS NOT NULL
          AND {_filtros_competencia(f)}
        GROUP BY m.{coluna}, m.ano
        ORDER BY m.ano, media_mensal DESC
        """,
        f,
    )


def competencias_fora_do_grupo(grupo, filtros=None):
    """Competências que não entram nas perguntas 4/10, por estado do contexto."""
    if grupo not in GRUPOS_VALIDOS:
        raise ValueError(f"grupo inválido: {grupo!r}; use um de {tuple(GRUPOS_VALIDOS)}")
    coluna, status = GRUPOS_VALIDOS[grupo]
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT m.ano,
               CASE WHEN NOT m.em_exercicio_no_mes AND m.{status} = 'UNICO'
                    THEN 'SEM_EXERCICIO' ELSE m.{status} END AS estado,
               count(*) AS competencias,
               sum(m.valor_total) AS valor_total
        FROM analytics_marts.fct_despesas_mensais m
        WHERE NOT (m.em_exercicio_no_mes AND m.{status} = 'UNICO' AND m.{coluna} IS NOT NULL)
          AND {_clausula('m.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('m.senador_id', 'senadores', f['senadores'], 'int')}
        GROUP BY 1, 2
        ORDER BY 1, 2
        """,
        f,
    )


def maior_categoria(filtros=None):
    """Pergunta 11: categoria de maior gasto de cada senador (pode haver empates)."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual, m.ano, m.tipo_despesa,
               m.valor_total, m.valor_total_ano, m.percentual_total_ano
        FROM analytics_marts.gestao_maior_categoria m
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('m.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('s.partido_atual', 'partidos', f['partidos'], 'text')}
          AND {_clausula('s.uf_atual', 'ufs', f['ufs'], 'text')}
          AND {_clausula('s.senador_id', 'senadores', f['senadores'], 'int')}
          AND (cardinality(%(categorias)s::text[]) = 0 OR m.tipo_despesa IN (
                SELECT tipo_despesa FROM analytics_marts.dim_categoria_despesa
                WHERE categoria_id = ANY(%(categorias)s::text[])))
        ORDER BY m.ano, s.nome
        """,
        f,
    )


def gasto_mensal(filtros=None):
    """Série mensal de gasto (agg_despesas_mensais), com filtro de categoria."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT a.ano, a.mes, a.competencia,
               sum(a.valor_total) AS valor_total,
               sum(a.quantidade_despesas) AS quantidade_despesas
        FROM analytics_marts.agg_despesas_mensais a
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('a.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('s.partido_atual', 'partidos', f['partidos'], 'text')}
          AND {_clausula('s.uf_atual', 'ufs', f['ufs'], 'text')}
          AND {_clausula('s.senador_id', 'senadores', f['senadores'], 'int')}
          AND {_clausula('a.categoria_id', 'categorias', f['categorias'], 'text')}
        GROUP BY a.ano, a.mes, a.competencia
        ORDER BY a.ano, a.mes
        """,
        f,
    )


def _filtros_comparacao(f):
    return f"""
          {_clausula('c.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('c.partido_competencia', 'partidos', f['partidos'], 'text')}
          AND {_clausula('c.uf_competencia', 'ufs', f['ufs'], 'text')}
          AND {_clausula('c.senador_id', 'senadores', f['senadores'], 'int')}"""


def comparacao_resumo(filtros=None):
    """Pergunta central: por senador e ano, quanto gastou acima/abaixo da média dos pares.

    Soma só diferenças em reais de competências COMPARAVEL; percentuais não são somados.
    """
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, c.ano,
               string_agg(DISTINCT c.partido_competencia, ', ') AS partidos_no_ano,
               string_agg(DISTINCT c.uf_competencia, ', ') AS ufs_no_ano,
               count(*) AS competencias,
               sum(c.valor_total) AS valor_total,
               count(*) FILTER (WHERE c.status_comparacao_partido = 'COMPARAVEL') AS meses_comparaveis_partido,
               count(*) FILTER (WHERE c.status_comparacao_partido = 'COMPARAVEL' AND c.acima_media_partido)
                   AS meses_acima_partido,
               sum(c.diferenca_media_partido) FILTER (WHERE c.status_comparacao_partido = 'COMPARAVEL')
                   AS diferenca_acumulada_partido,
               count(*) FILTER (WHERE c.status_comparacao_uf = 'COMPARAVEL') AS meses_comparaveis_uf,
               count(*) FILTER (WHERE c.status_comparacao_uf = 'COMPARAVEL' AND c.acima_media_uf)
                   AS meses_acima_uf,
               sum(c.diferenca_media_uf) FILTER (WHERE c.status_comparacao_uf = 'COMPARAVEL')
                   AS diferenca_acumulada_uf
        FROM analytics_marts.gestao_comparacao_despesas_mensais c
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE c.em_exercicio_no_mes
          AND {_filtros_comparacao(f)}
        GROUP BY s.senador_id, s.nome, c.ano
        ORDER BY c.ano, diferenca_acumulada_partido DESC NULLS LAST, s.nome
        """,
        f,
    )


def comparacao_mensal(filtros=None):
    """Pergunta central: uma linha por senador e competência, com estados e pares visíveis."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, c.ano, c.mes, c.competencia, c.valor_total, c.dias_exercicio,
               c.partido_competencia, c.status_comparacao_partido, c.quantidade_pares_partido,
               c.media_pares_partido, c.diferenca_media_partido, c.desvio_percentual_partido,
               c.uf_competencia, c.status_comparacao_uf, c.quantidade_pares_uf,
               c.media_pares_uf, c.diferenca_media_uf, c.desvio_percentual_uf
        FROM analytics_marts.gestao_comparacao_despesas_mensais c
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE c.em_exercicio_no_mes
          AND {_filtros_comparacao(f)}
        ORDER BY c.ano, c.mes, c.valor_total DESC, s.senador_id
        """,
        f,
    )


def maiores_fornecedores(filtros=None, limite=30):
    """Pergunta 13 (parcial): fornecedores que mais receberam CEAPS. Donos não estão nos marts."""
    f = _filtros(filtros)
    f["limite"] = int(limite)
    return _consultar(
        f"""
        SELECT fo.fornecedor_id, fo.razao_social, fo.documento,
               count(DISTINCT d.senador_id) AS senadores,
               sum(d.quantidade_despesas) AS quantidade_despesas,
               sum(d.valor_total) AS valor_total
        FROM analytics_marts.agg_despesas_mensais_fornecedor_categoria d
        JOIN analytics_marts.dim_fornecedor fo USING (fornecedor_id)
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('d.ano', 'anos', f['anos'], 'int')}
          AND {_clausula('s.partido_atual', 'partidos', f['partidos'], 'text')}
          AND {_clausula('s.uf_atual', 'ufs', f['ufs'], 'text')}
          AND {_clausula('d.senador_id', 'senadores', f['senadores'], 'int')}
          AND {_clausula('d.categoria_id', 'categorias', f['categorias'], 'text')}
        GROUP BY fo.fornecedor_id, fo.razao_social, fo.documento
        ORDER BY valor_total DESC, fo.fornecedor_id
        LIMIT %(limite)s
        """,
        f,
    )


def _filtros_senador_atual(f):
    return f"""
          {_clausula('s.partido_atual', 'partidos', f['partidos'], 'text')}
          AND {_clausula('s.uf_atual', 'ufs', f['ufs'], 'text')}
          AND {_clausula('s.senador_id', 'senadores', f['senadores'], 'int')}"""


def comissoes_por_senador(filtros=None):
    """Pergunta 7: comissões com vigência confirmada na data de referência do build dbt."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual, g.data_referencia,
               g.comissoes_com_vigencia_confirmada, g.vinculos_sem_inicio_conhecido
        FROM analytics_marts.gestao_comissoes_senador g
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_filtros_senador_atual(f)}
        ORDER BY g.comissoes_com_vigencia_confirmada DESC, s.nome
        """,
        f,
    )


def comissoes_do_senador(senador_id):
    """Pergunta 7, detalhe: quais comissões o senador integra na data de referência do mart.

    Mesma regra de gestao_comissoes_senador: só colegiados cujo nome começa por "Comissão" ou
    "Subcomissão", vínculo sem fim ou com fim depois da data de referência. Vínculos sem data de
    início saem com vigencia_confirmada = false (no mart, ficam fora da contagem e aparecem à parte).
    """
    return _consultar(
        """
        WITH referencia AS (
            SELECT max(data_referencia) AS data_referencia FROM analytics_marts.gestao_comissoes_senador
        )
        SELECT c.comissao_id, c.sigla, c.nome, p.cargo, p.data_inicio, p.data_fim,
               p.data_inicio IS NOT NULL AS vigencia_confirmada, r.data_referencia
        FROM analytics_marts.fct_participacoes_comissao p
        JOIN analytics_marts.dim_comissao c USING (comissao_id)
        CROSS JOIN referencia r
        WHERE p.senador_id = %(senador)s
          AND (c.nome ILIKE 'comiss%%' OR c.nome ILIKE 'subcomiss%%')
          AND (p.data_inicio IS NULL OR p.data_inicio <= r.data_referencia)
          AND (p.data_fim IS NULL OR p.data_fim >= r.data_referencia)
        ORDER BY vigencia_confirmada DESC, c.nome, p.cargo
        """,
        {"senador": int(senador_id)},
    )


def reunioes_da_comissao(comissao_id, limite=8):
    """Últimas reuniões de uma comissão na agenda oficial do Senado (fct_reunioes_comissao)."""
    return _consultar(
        """
        SELECT reuniao_id, sigla_comissao, nome_comissao, data_inicio, titulo, tipo, situacao, realizada,
               local, url_pauta, url_resultado, url_ata, url_ecidadania
        FROM analytics_marts.fct_reunioes_comissao
        WHERE comissao_id = %(comissao)s
        ORDER BY data_inicio DESC, reuniao_id DESC
        LIMIT %(limite)s
        """,
        {"comissao": int(comissao_id), "limite": int(limite)},
    )


def pauta_das_reunioes(reuniao_ids):
    """Itens de pauta (matéria e resultado) e finalidade das audiências das reuniões informadas."""
    return _consultar(
        """
        SELECT reuniao_id, parte_ordem, item_ordem, parte, deliberativa, finalidade, item, resultado
        FROM analytics_marts.fct_pauta_reuniao_comissao
        WHERE reuniao_id = ANY(%(ids)s)
        ORDER BY reuniao_id, parte_ordem, item_ordem
        """,
        {"ids": [int(i) for i in reuniao_ids]},
    )


def estrutura_gabinete(filtros=None):
    """Pergunta 12: quantitativos anuais de pessoal publicados pelo Senado."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual, g.ano,
               g.qtd_pessoal_gabinete, g.qtd_pessoal_escritorio, g.qtd_total_servidores,
               g.auxilio_moradia, g.imovel_funcional
        FROM analytics_marts.fct_estrutura_gabinete g
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('g.ano', 'anos', f['anos'], 'int')}
          AND {_filtros_senador_atual(f)}
        ORDER BY g.ano, g.qtd_total_servidores DESC NULLS LAST, s.nome
        """,
        f,
    )


def presencas_documentadas(filtros=None):
    """Perguntas 5 e 6 (parcial): sessões com presença documentada no DSF; não é taxa."""
    f = _filtros(filtros)
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual, p.ano,
               p.sessoes_com_presenca_documentada, p.registros_documentais, p.registros_fora_contagem
        FROM analytics_marts.gestao_presencas_documentadas p
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('p.ano', 'anos', f['anos'], 'int')}
          AND {_filtros_senador_atual(f)}
        ORDER BY p.ano, p.sessoes_com_presenca_documentada DESC, s.nome
        """,
        f,
    )


def cobertura_dsf():
    """Sessões e documentos DSF coletados, com o status do parser: denominador de cobertura."""
    return _consultar(
        """
        SELECT ss.sessao_id, ss.data_sessao, ss.tipo, d.codigo_diario, d.status_parser,
               d.pagina_inicial, d.pagina_final, d.url_documento
        FROM analytics_marts.dim_sessao_plenaria ss
        LEFT JOIN analytics_marts.dim_documento_dsf d USING (sessao_id)
        ORDER BY ss.data_sessao, d.codigo_diario
        """
    )


# ------------------------------------------------- Fila de verificação (perguntas P1 a P3)
# Competência na fila: em exercício, comparável ao partido e à UF, e com desvio percentual igual ou
# acima do limiar nas duas comparações. O limiar é parâmetro da métrica (padrão 50%), não constante.

_FILA = """
    SELECT senador_id, ano, mes
    FROM analytics_marts.gestao_comparacao_despesas_mensais
    WHERE em_exercicio_no_mes AND ano = %(ano)s
      AND status_comparacao_partido = 'COMPARAVEL' AND status_comparacao_uf = 'COMPARAVEL'
      AND desvio_percentual_partido >= %(limiar)s AND desvio_percentual_uf >= %(limiar)s
"""


def fila_verificacao(ano, limiar=50, partidos=(), ufs=()):
    """P1: competências 'limiar'% ou mais acima da média dos pares do partido e da UF."""
    params = {"ano": int(ano), "limiar": float(limiar), "partidos": list(partidos), "ufs": list(ufs)}
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, c.competencia, c.partido_competencia, c.uf_competencia,
               c.valor_total, c.media_pares_partido, c.desvio_percentual_partido,
               c.diferenca_media_partido, c.quantidade_pares_partido,
               c.media_pares_uf, c.desvio_percentual_uf, c.quantidade_pares_uf
        FROM analytics_marts.gestao_comparacao_despesas_mensais c
        JOIN ({_FILA}) f USING (senador_id, ano, mes)
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE {_clausula('c.partido_competencia', 'partidos', params['partidos'], 'text')}
          AND {_clausula('c.uf_competencia', 'ufs', params['ufs'], 'text')}
        ORDER BY c.diferenca_media_partido DESC, s.nome, c.competencia
        """,
        params,
    )


def categorias_fila(ano, limiar=50):
    """P2: participação de cada categoria no gasto das competências da fila e nas demais."""
    return _consultar(
        f"""
        WITH fila AS ({_FILA}),
        base AS (
            SELECT a.categoria_id, (f.senador_id IS NOT NULL) AS na_fila, sum(a.valor_total) AS valor
            FROM analytics_marts.agg_despesas_mensais a
            LEFT JOIN fila f USING (senador_id, ano, mes)
            WHERE a.ano = %(ano)s
            GROUP BY 1, 2
        )
        SELECT c.tipo_despesa,
               coalesce(sum(valor) FILTER (WHERE na_fila), 0) AS valor_fila,
               round(100 * coalesce(sum(valor) FILTER (WHERE na_fila), 0)
                     / nullif(sum(sum(valor) FILTER (WHERE na_fila)) OVER (), 0), 1) AS pct_fila,
               round(100 * coalesce(sum(valor) FILTER (WHERE NOT na_fila), 0)
                     / nullif(sum(sum(valor) FILTER (WHERE NOT na_fila)) OVER (), 0), 1) AS pct_demais
        FROM base JOIN analytics_marts.dim_categoria_despesa c USING (categoria_id)
        GROUP BY c.tipo_despesa
        ORDER BY pct_fila DESC NULLS LAST, c.tipo_despesa
        """,
        {"ano": int(ano), "limiar": float(limiar)},
    )


def fornecedores_fila(ano, limiar=50, limite=10):
    """P3: fornecedores que mais receberam nas competências da fila.

    Fornecedor pessoa física (CPF, mascarado ou não) sai sem nome nem documento: o dado pessoal
    não é necessário para priorizar a verificação (minimização, LGPD art. 6º, III).
    """
    return _consultar(
        f"""
        WITH fila AS ({_FILA})
        SELECT d.fornecedor_id,
               CASE WHEN fo.documento LIKE '%%*%%'
                         OR length(regexp_replace(fo.documento, '[^0-9]', '', 'g')) = 11
                    THEN 'Pessoa física (nome omitido)' ELSE fo.razao_social END AS fornecedor,
               count(DISTINCT d.senador_id) AS senadores,
               count(DISTINCT (d.senador_id, d.mes)) AS competencias,
               sum(d.valor_total) AS valor_total
        FROM analytics_marts.agg_despesas_mensais_fornecedor_categoria d
        JOIN fila f USING (senador_id, ano, mes)
        JOIN analytics_marts.dim_fornecedor fo USING (fornecedor_id)
        WHERE d.ano = %(ano)s
        GROUP BY 1, 2
        ORDER BY valor_total DESC, d.fornecedor_id
        LIMIT %(limite)s
        """,
        {"ano": int(ano), "limiar": float(limiar), "limite": int(limite)},
    )


def ranking_gasto(ano, mes=None, partidos=(), ufs=(), ordem="maior", limite=10):
    """Senadores por gasto de CEAPS no ano ou num mês do ano, com partido e UF atuais.

    É um retrato do valor gasto, sem comparação com os pares: o tempo de exercício e o tamanho da
    UF mudam o total. Quem não teve lançamento no período não aparece.
    """
    direcao = "ASC" if ordem == "menor" else "DESC"  # lista fechada: nunca texto do usuário
    return _consultar(
        f"""
        SELECT s.senador_id, s.nome, s.partido_atual, s.uf_atual,
               count(DISTINCT a.mes) AS meses_com_despesas,
               sum(a.valor_total) AS valor_total
        FROM analytics_marts.agg_despesas_mensais a
        JOIN analytics_marts.dim_senador s USING (senador_id)
        WHERE a.ano = %(ano)s
          AND (%(mes)s::int IS NULL OR a.mes = %(mes)s::int)
          AND {_clausula('s.partido_atual', 'partidos', list(partidos), 'text')}
          AND {_clausula('s.uf_atual', 'ufs', list(ufs), 'text')}
        GROUP BY s.senador_id, s.nome, s.partido_atual, s.uf_atual
        ORDER BY valor_total {direcao}, s.nome
        LIMIT %(limite)s
        """,
        {"ano": int(ano), "mes": int(mes) if mes else None, "partidos": list(partidos),
         "ufs": list(ufs), "limite": int(limite)},
    )


def catalogo_agente():
    """Valores válidos para o agente resolver parâmetros (lista fechada, lida dos marts)."""
    return {
        "senadores": _consultar(
            "SELECT senador_id, nome, partido_atual, uf_atual FROM analytics_marts.dim_senador ORDER BY nome"
        ),
        "anos": _consultar(
            """
            SELECT ano,
                   bool_or(status_contexto_partido <> 'NAO_COLETADO') AS com_contexto
            FROM analytics_marts.gestao_comparacao_despesas_mensais
            GROUP BY ano ORDER BY ano
            """
        ),
        "partidos": _consultar(
            "SELECT DISTINCT partido_competencia AS partido FROM analytics_marts.fct_despesas_mensais "
            "WHERE partido_competencia IS NOT NULL ORDER BY 1"
        ),
        "ufs": _consultar(
            "SELECT DISTINCT uf_competencia AS uf FROM analytics_marts.fct_despesas_mensais "
            "WHERE uf_competencia IS NOT NULL ORDER BY 1"
        ),
    }
