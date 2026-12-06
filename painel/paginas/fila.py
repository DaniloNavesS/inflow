"""Fila de verificação: os meses que mais se afastaram dos pares, para conferir primeiro.

Perguntas de gestão P1 (fila), P2 (categorias da fila) e P3 (fornecedores da fila). O limiar padrão
é o da regra (50%); o controle só muda a visualização.
"""
import plotly.graph_objects as go
import streamlit as st

import comum
import ui

LIMIAR_PADRAO = 50

ui.pagina("Fila de verificação",
          "Os meses em que o gasto de um senador ficou bem acima da média dos colegas do mesmo partido e do "
          "mesmo estado. É uma lista para priorizar a conferência das notas, não uma acusação.")

o = comum.opcoes()
c1, c2, c3, c4 = st.columns([1, 1.6, 1, 1])
with c1:
    ano = comum.seletor_ano("fila_ano")
limiar = c2.slider("Acima da média dos pares em pelo menos", 10, 200, LIMIAR_PADRAO, step=10, format="%d%%",
                   key="fila_limiar", help=f"A regra da plataforma usa {LIMIAR_PADRAO}%.")
partidos = c3.multiselect("Partido", o["partidos"]["partido"].tolist(), placeholder="Todos", key="fila_partidos")
ufs = c4.multiselect("UF", o["ufs"]["uf"].tolist(), placeholder="Todas", key="fila_ufs")
if ano is None:
    ui.vazio()
    st.stop()

fila = comum.consultar("fila_verificacao", ano, limiar, tuple(partidos), tuple(ufs))
ui.kpis([
    ("Meses na fila", ui.inteiro(len(fila)), f"Acima de {limiar}% dos pares de partido e de UF"),
    ("Senadores", ui.inteiro(fila["senador_id"].nunique()) if not fila.empty else "0", "Com ao menos um mês na fila"),
    ("Gasto nesses meses", ui.moeda_curta(fila["valor_total"].sum()) if not fila.empty else "—",
     ui.moeda(fila["valor_total"].sum()) if not fila.empty else ""),
])

ui.secao("Meses para verificar", "clique numa linha para abrir o perfil do senador")
if fila.empty:
    ui.vazio("Nenhum mês na fila", "Nenhuma competência passou do limite escolhido. Tente um limite menor.")
else:
    escolha = comum.tabela(fila, {
        "nome": comum.coluna_texto("Senador"),
        "competencia": st.column_config.DateColumn("Mês", format="MM/YYYY"),
        "partido_competencia": comum.coluna_texto("Partido"),
        "uf_competencia": comum.coluna_texto("UF"),
        "valor_total": comum.coluna_moeda("Gasto (R$)"),
        "media_pares_partido": comum.coluna_moeda("Média do partido (R$)"),
        "desvio_percentual_partido": comum.coluna_pct("Acima do partido"),
        "media_pares_uf": comum.coluna_moeda("Média da UF (R$)"),
        "desvio_percentual_uf": comum.coluna_pct("Acima da UF"),
    }, chave="fila_tabela", selecionavel=True, altura=420)
    if escolha is not None:
        comum.abrir_senador(fila.iloc[escolha]["senador_id"])

esquerda, direita = st.columns([1.2, 1], gap="large")
with esquerda:
    ui.secao("Em que se gasta nesses meses", "participação de cada categoria")
    cat = comum.consultar("categorias_fila", ano, limiar)
    if cat.empty or cat["valor_fila"].sum() == 0:
        ui.vazio()
    else:
        cat = cat.sort_values("pct_fila")
        fig = go.Figure()
        fig.add_bar(y=cat["tipo_despesa"], x=cat["pct_demais"], name="Demais meses", orientation="h",
                    marker_color=ui.cor("barra-apagada"), hovertemplate="%{y}<br>Demais meses: %{x:.1f}%<extra></extra>")
        fig.add_bar(y=cat["tipo_despesa"], x=cat["pct_fila"], name="Meses na fila", orientation="h",
                    marker_color=ui.cor("barra"), hovertemplate="%{y}<br>Na fila: %{x:.1f}%<extra></extra>")
        fig.update_layout(barmode="group", bargap=.25, bargroupgap=.08)
        fig.update_xaxes(ticksuffix="%")
        fig.update_yaxes(tickfont={"size": 11})
        ui.grafico(ui.estilizar(fig, altura=max(320, 46 * len(cat) + 60)))
with direita:
    ui.secao("Quem recebeu nesses meses", "fornecedores")
    forn = comum.consultar("fornecedores_fila", ano, limiar, 10)
    if forn.empty:
        ui.vazio()
    else:
        maximo = forn["valor_total"].max()
        ui.ranking([{"nome": l.fornecedor,
                     "detalhe": f"{ui.inteiro(l.senadores)} senador(es) · {ui.inteiro(l.competencias)} mês(es)",
                     "valor": ui.moeda_curta(l.valor_total), "proporcao": l.valor_total / maximo}
                    for l in forn.itertuples()])
        st.caption("Fornecedor pessoa física aparece sem nome: o dado pessoal não é necessário para priorizar "
                   "a verificação.")

with st.expander("Como a fila é montada", icon=":material/info:"):
    st.markdown(
        f"Entram os meses em que o senador estava em exercício e o gasto ficou pelo menos {limiar}% acima da "
        "média dos **outros** senadores do mesmo partido **e** da mesma UF naquele mês (comparação válida nos "
        "dois grupos). A fila é enviada a uma API onde quem verifica registra o que encontrou. Estar na fila "
        "não indica irregularidade."
    )
