"""Gastos: para onde vai o dinheiro da cota (gasto mensal, categorias e fornecedores).

Pergunta 11 (categoria de maior gasto), gasto mensal e pergunta 13 (fornecedores).
Partido e UF aqui são os atuais (cadastro do senador).
"""
import pandas as pd
import plotly.express as px
import streamlit as st

import comum
import ui

ui.pagina("Para onde vai o dinheiro",
          "O gasto da cota parlamentar mês a mês, as categorias que mais pesam e os fornecedores que mais "
          "receberam. Partido e UF são os atuais de cada senador.")

o = comum.opcoes()
c1, c2, c3, c4 = st.columns([1, 1, 1, 2])
with c1:
    ano = comum.seletor_ano("gastos_ano")
partidos = c2.multiselect("Partido", o["partidos"]["partido"].tolist(), placeholder="Todos", key="gastos_partidos")
ufs = c3.multiselect("UF", o["ufs"]["uf"].tolist(), placeholder="Todas", key="gastos_ufs")
nomes_cat = dict(zip(o["categorias"]["categoria_id"].astype(str), o["categorias"]["tipo_despesa"]))
categorias = c4.multiselect("Categoria", list(nomes_cat), format_func=nomes_cat.get, placeholder="Todas",
                            key="gastos_categorias")
if ano is None:
    ui.vazio()
    st.stop()
f = comum.filtros(anos=[ano], partidos=partidos, ufs=ufs, categorias=categorias)

mensal = comum.consultar("gasto_mensal", f)
if mensal.empty:
    ui.vazio()
    st.stop()
total = mensal["valor_total"].sum()
ui.kpis([
    ("Gasto no recorte", ui.moeda_curta(total), ui.moeda(total)),
    ("Lançamentos", ui.inteiro(mensal["quantidade_despesas"].sum()), f"Em {len(mensal)} meses"),
    ("Média por mês", ui.moeda_curta(total / len(mensal)), "Soma do recorte dividida pelos meses"),
])

# ---------------------------------------------------------------- gasto mensal
ui.secao("Gasto mês a mês", "soma dos lançamentos por competência")
serie = mensal.assign(periodo=pd.to_datetime(dict(year=mensal["ano"], month=mensal["mes"], day=1)))
fig = px.bar(serie, x="periodo", y="valor_total", labels={"periodo": "", "valor_total": "R$"},
             color_discrete_sequence=[ui.cor("barra")])
fig.update_traces(hovertemplate="%{x|%m/%Y}<br>R$ %{y:,.2f}<extra></extra>")
fig.update_yaxes(tickformat=",.0f")
fig.update_xaxes(dtick="M1", tickformat="%b")
ui.grafico(ui.estilizar(fig, altura=320))

# ---------------------------------------------------------------- categorias
ui.secao("Categoria em que cada senador mais gasta", "pergunta 11")
cat = comum.consultar("maior_categoria", f)
if cat.empty:
    ui.vazio()
else:
    contagem = (cat.groupby("tipo_despesa", as_index=False)["senador_id"].nunique()
                .rename(columns={"senador_id": "senadores"}).sort_values("senadores", ascending=False))
    maximo = contagem["senadores"].max()
    ui.ranking([{"nome": l.tipo_despesa, "detalhe": "é a maior categoria de gasto destes senadores",
                 "valor": f"{ui.inteiro(l.senadores)} senadores", "proporcao": l.senadores / maximo}
                for l in contagem.itertuples()])
    with st.expander("Ver senador por senador", icon=":material/table_rows:"):
        st.caption("Em caso de empate, o senador aparece em mais de uma linha.")
        comum.tabela(cat.sort_values("valor_total", ascending=False), {
            "nome": comum.coluna_texto("Senador"),
            "partido_atual": comum.coluna_texto("Partido"),
            "uf_atual": comum.coluna_texto("UF"),
            "tipo_despesa": comum.coluna_texto("Maior categoria"),
            "valor_total": comum.coluna_moeda("Na categoria (R$)"),
            "percentual_total_ano": comum.coluna_pct("Do gasto do ano"),
        }, altura=420)

# ---------------------------------------------------------------- fornecedores
ui.secao("Fornecedores que mais receberam", "pergunta 13, parcial")
forn = comum.consultar("maiores_fornecedores", f)
if forn.empty:
    ui.vazio()
else:
    comum.tabela(forn, {
        "razao_social": comum.coluna_texto("Fornecedor"),
        "documento": comum.coluna_texto("CNPJ/CPF"),
        "valor_total": comum.coluna_barra("Recebido (R$)", forn["valor_total"].max()),
        "senadores": comum.coluna_numero("Senadores"),
        "quantidade_despesas": comum.coluna_numero("Lançamentos"),
    }, altura=460)
    st.caption("Mostra as empresas e pessoas fornecedoras, não os donos: o quadro societário (CNPJ) ainda não foi "
               "transformado em modelos analíticos.")
