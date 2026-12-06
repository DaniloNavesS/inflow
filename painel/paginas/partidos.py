"""Partidos e senadores: qual grupo gasta mais e, dentro dele, quanto gastou cada senador.

Perguntas 4 e 10 (média por partido e por UF), pergunta central (diferença para os pares) e
pergunta 1 (média mensal por senador), organizadas para ir do grupo ao senador.
"""
import plotly.graph_objects as go
import streamlit as st

import comum
import ui

ui.pagina("Partidos e senadores",
          "Veja quais partidos (ou estados) gastam mais com a cota parlamentar e, dentro de cada um, "
          "quanto gastou cada senador. Clique num partido para ver os senadores; clique num senador para "
          "abrir o perfil.")

c1, c2, c3 = st.columns([1, 1.4, 2.2], vertical_alignment="bottom")
with c1:
    ano = comum.seletor_ano("partidos_ano")
agrupar = c2.segmented_control("Comparar por", ["Partido", "UF"], default="Partido", required=True,
                               key="partidos_grupo")
medida = c3.segmented_control("Medida", ["Média por senador/mês", "Gasto total"], default="Média por senador/mês",
                              required=True, key="partidos_medida")
if ano is None:
    ui.vazio()
    st.stop()

grupo = "partido" if agrupar == "Partido" else "uf"
coluna = "media_mensal" if medida.startswith("Média") else "valor_total"
grupos = comum.consultar("media_mensal_por_grupo", grupo, comum.filtros(anos=[ano]))
if grupos.empty:
    ui.vazio()
    st.stop()
grupos = grupos.sort_values(coluna, ascending=False).reset_index(drop=True)
nomes = grupos["grupo"].astype(str).tolist()

CHAVE = f"partidos_sel_{grupo}"
pedido = st.query_params.get("grupo")
if pedido in nomes and st.session_state.get("_grupo_pedido") != pedido:
    st.session_state[CHAVE] = pedido
    st.session_state["_grupo_pedido"] = pedido
if st.session_state.get(CHAVE) not in nomes:
    # Padrão: o primeiro grupo de verdade (sem partido não é um partido).
    st.session_state[CHAVE] = next((n for n in nomes if ui.grupo(n) != "Sem partido"), nomes[0])


def _clicou():
    pontos = st.session_state.get(f"grafico_{grupo}", {}).get("selection", {}).get("points", [])
    if pontos:
        st.session_state[CHAVE] = str(pontos[0]["y"])


selecionado = st.session_state[CHAVE]
rotulo_grupo = "partido" if grupo == "partido" else "estado"

esquerda, direita = st.columns([1, 1.35], gap="large")
with esquerda:
    ui.secao(f"{'Partidos' if grupo == 'partido' else 'Estados'} que mais gastam em {ano}",
             medida.lower(), primeira=True)
    cores = [ui.cor("barra") if n == selecionado else ui.cor("barra-apagada") for n in nomes]
    texto = [f"{ui.moeda_curta(v)}  ·  {int(n)} sen." for v, n in zip(grupos[coluna], grupos["senadores"])]
    fig = go.Figure(go.Bar(x=grupos[coluna], y=nomes, orientation="h", marker_color=cores, text=texto,
                           textposition="outside", cliponaxis=False,
                           customdata=grupos[["senadores", "valor_total", "media_mensal"]],
                           hovertemplate="<b>%{y}</b><br>Média por senador/mês: R$ %{customdata[2]:,.0f}"
                                         "<br>Gasto total: R$ %{customdata[1]:,.0f}"
                                         "<br>Senadores: %{customdata[0]}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", dtick=1, tickvals=nomes, ticktext=[ui.grupo(n) for n in nomes])
    fig.update_xaxes(visible=False, range=[0, grupos[coluna].max() * 1.42])
    ui.grafico(ui.estilizar(fig, altura=max(300, 30 * len(nomes) + 40)), key=f"grafico_{grupo}",
               on_select=_clicou, selection_mode="points")
    ui.dica("Clique numa barra para ver os senadores.")

with direita:
    st.selectbox(f"Senadores do {rotulo_grupo}", nomes, key=CHAVE, format_func=ui.grupo)
    selecionado = st.session_state[CHAVE]
    linha = grupos[grupos["grupo"].astype(str) == selecionado].iloc[0]
    ui.kpis([
        ("Média por senador/mês", ui.moeda(linha.media_mensal, 0), f"{ui.inteiro(linha.competencias)} meses-senador"),
        ("Gasto total", ui.moeda_curta(linha.valor_total), ui.moeda(linha.valor_total)),
        ("Senadores", ui.inteiro(linha.senadores), f"Posição {nomes.index(selecionado) + 1} de {len(nomes)}"),
    ])
    filtro = {"partidos": [selecionado]} if grupo == "partido" else {"ufs": [selecionado]}
    membros = comum.ranking_senadores(ano, **filtro)
    sufixo = "partido" if grupo == "partido" else "uf"
    if membros.empty:
        ui.vazio()
    else:
        membros = membros.assign(
            media_no_grupo=membros["valor_total"] / membros["competencias"],
            meses_acima=membros[f"meses_acima_{sufixo}"].astype("Int64").astype(str) + " de "
            + membros[f"meses_comparaveis_{sufixo}"].astype("Int64").astype(str),
        )
        st.write("")
        escolha = comum.tabela(membros, {
            "nome": comum.coluna_texto("Senador"),
            "valor_total": comum.coluna_barra("Gasto (R$)", membros["valor_total"].max(),
                                              f"Soma dos meses em exercício neste {rotulo_grupo} em {ano}"),
            "media_no_grupo": comum.coluna_moeda("Média/mês"),
            "meses_acima": comum.coluna_texto("Meses acima",
                                              f"Meses acima da média dos pares do {rotulo_grupo}, entre os comparáveis"),
            f"diferenca_acumulada_{sufixo}": comum.coluna_moeda(
                "Acima dos pares", "Soma, em R$, das diferenças para a média dos pares nos meses comparáveis"),
        }, chave=f"membros_{grupo}_{selecionado}", selecionavel=True)
        ui.dica("Clique num senador para abrir o perfil.")
        if escolha is not None:
            comum.abrir_senador(membros.iloc[escolha]["senador_id"])

# ---------------------------------------------------------------- ranking geral
st.divider()
ui.secao(f"Todos os senadores em {ano}", "ordenado pelo gasto no ano; clique numa linha para abrir o perfil")
todos = comum.ranking_senadores(ano)
if todos.empty:
    ui.vazio()
else:
    todos = todos.sort_values("valor_total_ano", ascending=False)
    escolha = comum.tabela(todos, {
        "nome": comum.coluna_texto("Senador"),
        "partido_atual": comum.coluna_texto("Partido"),
        "uf_atual": comum.coluna_texto("UF"),
        "valor_total_ano": comum.coluna_barra("Gasto no ano (R$)", todos["valor_total_ano"].max()),
        "media_mensal": comum.coluna_moeda("Média/mês (R$)", "Média entre os meses com despesas"),
        "meses_acima_partido": comum.coluna_numero("Meses acima do partido"),
        "diferenca_acumulada_partido": comum.coluna_moeda("Acima dos pares do partido (R$)"),
        "diferenca_acumulada_uf": comum.coluna_moeda("Acima dos pares da UF (R$)"),
    }, chave="ranking_todos", selecionavel=True, altura=460)
    if escolha is not None:
        comum.abrir_senador(todos.iloc[escolha]["senador_id"])

with st.expander("Como calculamos", icon=":material/info:"):
    st.markdown(
        "**Comparação com os pares.** Para cada mês com lançamentos, o gasto do senador é comparado à média dos "
        "**outros** senadores do mesmo partido (ou UF) oficial naquele mês que também tiveram lançamentos. "
        "Diferença acima da média é um indicador aritmético, não indica irregularidade. Partido e UF são os da "
        "competência. A diferença acumulada soma, em reais, só os meses com comparação válida (`COMPARAVEL`); "
        "percentuais não são somados.\n\n"
        "**Média por partido e por UF.** Gasto médio por senador-mês, usando o partido ou a UF oficial de cada "
        "competência (histórico de mandatos e filiações), não o atual. Entram só meses com lançamentos, senador "
        "em exercício e partido ou UF único no mês.\n\n"
        "**Média mensal por senador.** Média entre os meses com despesas; partido e UF da tabela geral são os "
        "atuais."
    )
    st.caption(
        "`SEM_PARES`: nenhum outro senador do grupo com lançamentos no mês; `MULTIPLOS`: mais de um partido no "
        "mês. Nesses casos média, diferença e percentual ficam vazios (não são desvio zero)."
    )

fora = comum.consultar("competencias_fora_do_grupo", grupo, comum.filtros(anos=[ano]))
if not fora.empty:
    with st.expander(f"Meses fora do cálculo por {rotulo_grupo} ({int(fora['competencias'].sum())})",
                     icon=":material/rule:"):
        st.caption("MULTIPLOS: mais de um valor no mês; SEM_EXERCICIO: sem exercício confirmado; "
                   "NAO_COLETADO: ano sem contexto histórico.")
        st.dataframe(fora, hide_index=True, width="stretch")
