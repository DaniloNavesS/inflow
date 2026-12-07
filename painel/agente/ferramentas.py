"""Bases conhecidas do agente: ferramentas de consulta (lista fechada) e glossário versionado.

Cada ferramenta corresponde a uma função de consultas.py: SQL fixo, parametrizado, só sobre
analytics_marts e numa sessão somente leitura. O agente não tem outro caminho até o banco.
"""
import math
from dataclasses import dataclass, field
from datetime import date, datetime

LIMIAR_PADRAO = 50.0
LIMITE_LINHAS = 10

AVISO_INDICADOR = (
    "Estar acima da média dos pares é um indicador para priorizar a verificação, "
    "não indica irregularidade."
)


@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    pergunta: str  # pergunta de gestão a que responde (docs/negocio/perguntas.mdx)
    parametros: tuple  # nomes aceitos
    exige: tuple = ()  # parâmetros obrigatórios
    usa_contexto: bool = False  # depende do partido/UF históricos (status NAO_COLETADO bloqueia)
    fontes: tuple = ()


FERRAMENTAS = {
    f.nome: f
    for f in [
        Ferramenta(
            "fila_verificacao",
            "Competências (senador × mês) com gasto pelo menos X% acima da média dos pares do mesmo "
            "partido e da mesma UF; pode filtrar por partido ou UF.",
            "P1", ("ano", "limiar", "partido", "uf"), usa_contexto=True,
            fontes=("analytics_marts.gestao_comparacao_despesas_mensais",),
        ),
        Ferramenta(
            "categorias_da_fila",
            "Participação de cada categoria de despesa no gasto das competências da fila, comparada às demais.",
            "P2", ("ano", "limiar"), usa_contexto=True,
            fontes=("analytics_marts.gestao_comparacao_despesas_mensais", "analytics_marts.agg_despesas_mensais"),
        ),
        Ferramenta(
            "fornecedores_da_fila",
            "Fornecedores que mais receberam nas competências da fila e quantos senadores pagaram a cada um.",
            "P3", ("ano", "limiar"), usa_contexto=True,
            fontes=("analytics_marts.agg_despesas_mensais_fornecedor_categoria", "analytics_marts.dim_fornecedor"),
        ),
        Ferramenta(
            "comparacao_senador",
            "Gasto mensal de UM senador comparado à média dos pares do partido e da UF, mês a mês.",
            "Pergunta central", ("senador", "ano", "limiar"), exige=("senador",), usa_contexto=True,
            fontes=("analytics_marts.gestao_comparacao_despesas_mensais",),
        ),
        Ferramenta(
            "media_mensal_senador",
            "Média mensal de gasto de UM senador nos meses com despesas.",
            "Contexto (pergunta 1 da E1)", ("senador", "ano"), exige=("senador",),
            fontes=("analytics_marts.gestao_media_mensal",),
        ),
        Ferramenta(
            "media_por_grupo",
            "Gasto médio por senador-mês de cada partido ou de cada UF da competência.",
            "Contexto (perguntas 4 e 10 da E1)", ("grupo", "ano"), exige=("grupo",), usa_contexto=True,
            fontes=("analytics_marts.fct_despesas_mensais",),
        ),
        Ferramenta(
            "maior_categoria_senador",
            "Categoria de despesa com maior parcela do gasto anual de UM senador.",
            "Contexto (pergunta 11 da E1)", ("senador", "ano"), exige=("senador",),
            fontes=("analytics_marts.gestao_maior_categoria",),
        ),
        Ferramenta(
            "ranking_gasto_senadores",
            "Senadores que mais (ou menos) gastaram de CEAPS no ano ou num mês do ano; pode filtrar por "
            "partido ou UF. É o valor gasto, sem comparar com os pares.",
            "Contexto (ranking factual)", ("ano", "mes", "partido", "uf", "ordem"),
            fontes=("analytics_marts.agg_despesas_mensais", "analytics_marts.dim_senador"),
        ),
        Ferramenta(
            "explicar_termo_legislativo",
            "Explica um termo do Senado, do processo legislativo, do orçamento ou da política (comissão, "
            "quórum, suplente, CPI, legislatura, medida provisória...) pelo glossário oficial do Senado "
            "Federal e, na falta dele, do Congresso Nacional.",
            "Glossário oficial", ("termo",), exige=("termo",),
        ),
        Ferramenta(
            "explicar_metrica",
            "Explica uma métrica, um estado ou uma regra da plataforma a partir do glossário versionado.",
            "Glossário", ("termo",), exige=("termo",),
            fontes=("docs/negocio/perguntas.mdx", "docs/analitica/modelagem-dbt.mdx"),
        ),
    ]
}

# Glossário: definições conferidas contra os modelos dbt e a documentação. Chave = termo
# normalizado; sinônimos apontam para a mesma entrada.
GLOSSARIO = {
    "media dos pares": (
        "Média do gasto dos OUTROS senadores do mesmo partido (ou da mesma UF) na mesma competência, "
        "considerando só quem estava em exercício e teve lançamentos no mês. O próprio senador fica fora.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "desvio percentual": (
        "100 × (gasto do senador − média dos pares) ÷ média dos pares, calculado só em competências "
        "COMPARAVEL. Desvio de 50% significa gastar 1,5 vez a média dos pares naquele mês.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "fila de verificacao": (
        "Competências com desvio percentual igual ou acima do limiar (padrão 50%) em relação aos pares "
        "do partido E aos pares da UF. É a lista do que verificar primeiro; " + AVISO_INDICADOR,
        "docs/negocio/perguntas.mdx",
    ),
    "limiar": (
        "Percentual mínimo acima da média dos pares para uma competência entrar na fila. Começa em 50% "
        "e deve ser calibrado pela taxa de itens confirmados na verificação.",
        "docs/negocio/perguntas.mdx",
    ),
    "competencia": (
        "Um senador em um mês (ano e mês) com ao menos um lançamento de CEAPS. É o grão da comparação.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "comparavel": (
        "Estado da competência em que o senador estava em exercício, tinha partido/UF únicos no mês e havia "
        "ao menos um par com lançamentos; só esses meses entram na média e no desvio.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "sem pares": (
        "Estado em que não havia outro senador do mesmo grupo com lançamentos no mês; não há média nem desvio, "
        "e o mês nunca aparece como desvio zero.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "multiplos": (
        "Estado em que o senador teve mais de um partido (ou UF) no mesmo mês; a competência fica fora da "
        "comparação para não atribuir o gasto ao grupo errado.",
        "docs/analitica/modelagem-dbt.mdx",
    ),
    "nao coletado": (
        "Ano carregado sem o contexto histórico oficial de partido e UF; rode make models-context "
        "CONTEXT_YEAR=<ano> antes de comparar.",
        "docs/consumo/painel.mdx",
    ),
    "media por grupo": (
        "Gasto por senador-mês de um partido ou UF: soma do gasto ÷ número de competências elegíveis, "
        "INCLUINDO o próprio senador. É diferente da média dos pares, que o exclui.",
        "docs/consumo/painel.mdx",
    ),
    "ceaps": (
        "Cota para o Exercício da Atividade Parlamentar dos Senadores: reembolso de despesas como "
        "passagens, aluguel de escritório, divulgação e consultorias, publicado pelo Senado.",
        "docs/intro.mdx",
    ),
}
TITULOS = {
    "media dos pares": "Média dos pares", "desvio percentual": "Desvio percentual",
    "fila de verificacao": "Fila de verificação", "limiar": "Limiar", "competencia": "Competência",
    "comparavel": "COMPARAVEL", "sem pares": "SEM_PARES", "multiplos": "MULTIPLOS",
    "nao coletado": "NAO_COLETADO", "media por grupo": "Média por grupo (senador-mês)", "ceaps": "CEAPS",
}
SINONIMOS = {
    "media de pares": "media dos pares", "pares": "media dos pares", "desvio": "desvio percentual",
    "fila": "fila de verificacao", "verificacao": "fila de verificacao", "limite": "limiar",
    "corte": "limiar", "mes": "competencia", "comparable": "comparavel", "sem_pares": "sem pares",
    "multiplo": "multiplos", "nao_coletado": "nao coletado", "media do partido": "media por grupo",
    "media da uf": "media por grupo", "cota parlamentar": "ceaps", "cota": "ceaps",
}


@dataclass
class Resultado:
    linhas: list
    resumo: dict = field(default_factory=dict)
    fontes: tuple = ()
    notas: list = field(default_factory=list)


def _valor(v):
    """Converte para tipos simples (JSON) e descarta NaN."""
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat()[:10]
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, float):
        return round(v, 2)
    return v


def _linhas(df, colunas, limite=LIMITE_LINHAS):
    if df is None or df.empty:
        return []
    return [{c: _valor(r[c]) for c in colunas} for _, r in df.head(limite).iterrows()]


class FonteMarts:
    """Acesso aos marts via consultas.py (sessão somente leitura, tempo limite de 10 s)."""

    def __init__(self, consultas_mod=None):
        if consultas_mod is None:
            import consultas as consultas_mod  # noqa: PLC0415 - módulo do painel
        self.c = consultas_mod

    def catalogo(self):
        cat = self.c.catalogo_agente()
        return {
            "senadores": cat["senadores"].to_dict("records"),
            "anos": {int(r["ano"]): bool(r["com_contexto"]) for _, r in cat["anos"].iterrows()},
            "partidos": list(cat["partidos"]["partido"]),
            "ufs": list(cat["ufs"]["uf"]),
        }

    def executar(self, nome, p):
        ferramenta = FERRAMENTAS[nome]
        metodo = getattr(self, "_" + nome)
        resultado = metodo(p)
        resultado.fontes = ferramenta.fontes or resultado.fontes
        return resultado

    def _fila_verificacao(self, p):
        df = self.c.fila_verificacao(p["ano"], p["limiar"], [p["partido"]] if p.get("partido") else (),
                                     [p["uf"]] if p.get("uf") else ())
        resumo = {
            "ano": p["ano"], "limiar": p["limiar"], "competencias": int(len(df)),
            "senadores": int(df["senador_id"].nunique()) if not df.empty else 0,
            "diferenca_total_partido": _valor(float(df["diferenca_media_partido"].sum())) if not df.empty else 0,
        }
        cols = ["nome", "competencia", "partido_competencia", "uf_competencia", "valor_total",
                "media_pares_partido", "desvio_percentual_partido", "media_pares_uf", "desvio_percentual_uf"]
        return Resultado(_linhas(df, cols), resumo)

    def _categorias_da_fila(self, p):
        df = self.c.categorias_fila(p["ano"], p["limiar"])
        return Resultado(_linhas(df, ["tipo_despesa", "valor_fila", "pct_fila", "pct_demais"], 20),
                         {"ano": p["ano"], "limiar": p["limiar"]})

    def _fornecedores_da_fila(self, p):
        df = self.c.fornecedores_fila(p["ano"], p["limiar"], LIMITE_LINHAS)
        notas = []
        if not df.empty and (df["fornecedor"] == "Pessoa física (nome omitido)").any():
            notas.append("Fornecedores pessoa física aparecem sem nome nem documento (dado pessoal).")
        return Resultado(_linhas(df, ["fornecedor", "senadores", "competencias", "valor_total"]),
                         {"ano": p["ano"], "limiar": p["limiar"]}, notas=notas)

    def _comparacao_senador(self, p):
        df = self.c.comparacao_mensal({"anos": [p["ano"]], "senadores": [p["senador_id"]]})
        cols = ["competencia", "valor_total", "partido_competencia", "status_comparacao_partido",
                "media_pares_partido", "desvio_percentual_partido", "uf_competencia",
                "status_comparacao_uf", "media_pares_uf", "desvio_percentual_uf"]
        resumo = {"senador": p["senador_nome"], "ano": p["ano"], "limiar": p["limiar"], "meses": int(len(df))}
        if not df.empty:
            comp = df[df["status_comparacao_partido"] == "COMPARAVEL"]
            na_fila = df[(df["desvio_percentual_partido"] >= p["limiar"]) & (df["desvio_percentual_uf"] >= p["limiar"])]
            resumo.update({
                "gasto_total": _valor(float(df["valor_total"].sum())),
                "meses_comparaveis_partido": int(len(comp)),
                "meses_acima_partido": int((comp["diferenca_media_partido"] > 0).sum()),
                "diferenca_acumulada_partido": _valor(float(comp["diferenca_media_partido"].sum())),
                "meses_na_fila": int(len(na_fila)),
            })
        return Resultado(_linhas(df, cols, 12), resumo)

    def _media_mensal_senador(self, p):
        df = self.c.media_mensal_senador({"anos": [p["ano"]], "senadores": [p["senador_id"]]})
        return Resultado(_linhas(df, ["nome", "ano", "valor_total", "meses_com_despesas", "media_mensal"]),
                         {"senador": p["senador_nome"], "ano": p["ano"]})

    def _media_por_grupo(self, p):
        df = self.c.media_mensal_por_grupo(p["grupo"], {"anos": [p["ano"]]})
        return Resultado(_linhas(df, ["grupo", "senadores", "competencias", "valor_total", "media_mensal"], 30),
                         {"grupo": p["grupo"], "ano": p["ano"]})

    def _maior_categoria_senador(self, p):
        df = self.c.maior_categoria({"anos": [p["ano"]], "senadores": [p["senador_id"]]})
        return Resultado(_linhas(df, ["nome", "ano", "tipo_despesa", "valor_total", "percentual_total_ano"]),
                         {"senador": p["senador_nome"], "ano": p["ano"]})

    def _ranking_gasto_senadores(self, p):
        df = self.c.ranking_gasto(p["ano"], p.get("mes"), [p["partido"]] if p.get("partido") else (),
                                  [p["uf"]] if p.get("uf") else (), p.get("ordem", "maior"), LIMITE_LINHAS)
        resumo = {"ano": p["ano"], "mes": p.get("mes"), "ordem": p.get("ordem", "maior"),
                  "partido": p.get("partido"), "uf": p.get("uf"), "senadores_listados": int(len(df))}
        notas = ["O total depende do tempo de exercício no período; para comparar com quem tem o mesmo "
                 "partido e UF, pergunte pela comparação com os pares."]
        return Resultado(_linhas(df, ["nome", "partido_atual", "uf_atual", "meses_com_despesas", "valor_total"]),
                         resumo, notas=notas)

    def _explicar_termo_legislativo(self, p):
        return resultado_termo(p["termo"])

    def _explicar_metrica(self, p):
        definicao, pagina = GLOSSARIO[p["termo"]]
        return Resultado([{"termo": p["termo"], "titulo": TITULOS[p["termo"]], "definicao": definicao,
                          "pagina": pagina}], {"termo": p["termo"]})


def resultado_termo(termo):
    """Verbete dos glossários oficiais (sem banco e sem rede). `fontes` traz o glossário e o link."""
    from .comissoes_oficiais import buscar as buscar_comissao  # noqa: PLC0415 - evita import circular
    from .glossario_oficial import URL_SENADO, buscar  # noqa: PLC0415

    comissao = buscar_comissao(termo)
    if comissao is not None:  # "CCJ", "Comissão de Meio Ambiente": finalidade oficial da comissão
        nome = f"{comissao['nome']} ({comissao['sigla']})" if comissao.get("sigla") else comissao["nome"]
        return Resultado([{"termo": nome, "definicao": comissao["finalidade"]}],
                         {"termo": termo, "encontrado": True, "verbete": nome, "fonte": comissao["fonte"]},
                         fontes=(f"{comissao['fonte']}: {comissao['url']}",
                                 f"Página da comissão: {comissao['pagina']}"))
    verbete = buscar(termo)
    if verbete is None:
        return Resultado([], {"termo": termo, "encontrado": False},
                         fontes=(f"Glossário Legislativo do Senado Federal: {URL_SENADO}",))
    return Resultado([{"termo": verbete["termo"], "definicao": verbete["definicao"]}],
                     {"termo": termo, "encontrado": True, "verbete": verbete["termo"], "fonte": verbete["fonte"]},
                     fontes=(f"{verbete['fonte']}: {verbete['url']}",))
