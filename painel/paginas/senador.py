"""Perfil de um senador: gasto mês a mês contra os pares, fila, fornecedores e atuação.

Reúne, para um senador, as mesmas consultas das outras páginas (filtro de senador).
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import comum
import ui

nomes = comum.senadores()
ui.pagina("Perfil do senador",
          "Escolha um senador para ver quanto gastou, como se compara aos colegas de partido e de estado, "
          "com quem gastou e como atua no Senado.")

pedido = st.query_params.get("senador")
if pedido and pedido.isdigit() and int(pedido) in nomes and st.session_state.get("_senador_pedido") != pedido:
    st.session_state["senador_sel"] = int(pedido)
    st.session_state["_senador_pedido"] = pedido

c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
# index=None só na primeira vez: com o valor já na sessão, passar index gera aviso do Streamlit.
inicial = {} if "senador_sel" in st.session_state else {"index": None}
senador = c1.selectbox("Senador", list(nomes), format_func=nomes.get, placeholder="Digite um nome…",
                       key="senador_sel", **inicial)
with c2:
    ano = comum.seletor_ano("senador_ano")

if senador is None or ano is None:
    ui.secao("Quem mais gastou", "comece por um destes", primeira=False)
    if ano is not None:
        topo = comum.consultar("media_mensal_senador", comum.filtros(anos=[ano])).sort_values(
            "valor_total", ascending=False).head(8)
        maximo = topo["valor_total"].max() if not topo.empty else 1
        ui.ranking([{"nome": l.nome, "detalhe": f"{ui.grupo(l.partido_atual or '—')} · {l.uf_atual or '—'}",
                     "valor": ui.moeda_curta(l.valor_total), "proporcao": l.valor_total / maximo,
                     "href": f"senador?senador={int(l.senador_id)}"} for l in topo.itertuples()])
    st.stop()

st.query_params["senador"] = str(senador)
f = comum.filtros(anos=[ano], senadores=[senador])
media = comum.consultar("media_mensal_senador", f)
resumo = comum.consultar("comparacao_resumo", f)
mensal = comum.consultar("comparacao_mensal", f)

partido = media["partido_atual"].iloc[0] if not media.empty else None
uf = media["uf_atual"].iloc[0] if not media.empty else None
ui.perfil(nomes[senador], f"{ui.grupo(partido) if partido else 'Sem partido'} · {uf or '—'} · dados de {ano}")

if media.empty and resumo.empty:
    ui.vazio("Sem gastos neste ano", f"Não há lançamentos da cota parlamentar de {nomes[senador]} em {ano}.")
else:
    r = resumo.iloc[0] if not resumo.empty else None
    ui.kpis([
        ("Gasto no ano", ui.moeda_curta(media["valor_total"].sum()), ui.moeda(media["valor_total"].sum())),
        ("Média mensal", ui.moeda(media["media_mensal"].iloc[0], 0) if not media.empty else "—",
         f"Em {ui.inteiro(media['meses_com_despesas'].iloc[0])} meses com despesa" if not media.empty else ""),
        ("Meses acima da média do partido",
         f"{ui.inteiro(r.meses_acima_partido)} de {ui.inteiro(r.meses_comparaveis_partido)}" if r is not None else "—",
         "Entre os meses com comparação válida"),
        ("Acima dos pares do partido", ui.moeda_curta(r.diferenca_acumulada_partido) if r is not None else "—",
         "Soma das diferenças nos meses comparáveis"),
    ])

    if not mensal.empty:
        ui.secao("Mês a mês, comparado aos colegas", "gasto do senador e média dos pares")
        serie = mensal.assign(periodo=pd.to_datetime(mensal["competencia"]))
        fig = go.Figure()
        fig.add_bar(x=serie["periodo"], y=serie["valor_total"], name=nomes[senador], marker_color=ui.cor("barra"),
                    hovertemplate="%{x|%m/%Y}<br>Gasto: R$ %{y:,.2f}<extra></extra>")
        fig.add_scatter(x=serie["periodo"], y=serie["media_pares_partido"], name="Média dos pares do partido",
                        mode="lines+markers", line={"color": ui.cor("texto"), "width": 2},
                        hovertemplate="Média do partido: R$ %{y:,.2f}<extra></extra>")
        fig.add_scatter(x=serie["periodo"], y=serie["media_pares_uf"], name="Média dos pares da UF",
                        mode="lines+markers", line={"color": ui.cor("amarelo"), "width": 2, "dash": "dot"},
                        hovertemplate="Média da UF: R$ %{y:,.2f}<extra></extra>")
        fig.update_yaxes(tickformat=",.0f", title="R$")
        fig.update_xaxes(dtick="M1", tickformat="%b")
        ui.grafico(ui.estilizar(fig, altura=380))
        with st.expander("Detalhe mês a mês", icon=":material/table_rows:"):
            st.caption("`SEM_PARES`: nenhum outro senador do grupo com lançamentos no mês; `MULTIPLOS`: mais de um "
                       "partido no mês. Nesses casos média, diferença e percentual ficam vazios.")
            comum.tabela(mensal, {
                "competencia": st.column_config.DateColumn("Mês", format="MM/YYYY"),
                "valor_total": comum.coluna_moeda("Gasto (R$)"),
                "partido_competencia": comum.coluna_texto("Partido"),
                "media_pares_partido": comum.coluna_moeda("Média do partido (R$)"),
                "desvio_percentual_partido": comum.coluna_pct("Desvio do partido"),
                "status_comparacao_partido": comum.coluna_texto("Situação"),
                "uf_competencia": comum.coluna_texto("UF"),
                "media_pares_uf": comum.coluna_moeda("Média da UF (R$)"),
                "desvio_percentual_uf": comum.coluna_pct("Desvio da UF"),
            })

    fila = comum.consultar("fila_verificacao", ano, 50, (), ())
    fila = fila[fila["senador_id"] == senador]
    ui.secao("Meses na fila de verificação", "50% ou mais acima dos pares de partido e de UF")
    if fila.empty:
        ui.dica("Nenhum mês deste senador entrou na fila de verificação no ano.")
    else:
        comum.tabela(fila, {
            "competencia": st.column_config.DateColumn("Mês", format="MM/YYYY"),
            "valor_total": comum.coluna_moeda("Gasto (R$)"),
            "media_pares_partido": comum.coluna_moeda("Média do partido (R$)"),
            "desvio_percentual_partido": comum.coluna_pct("Acima do partido"),
            "media_pares_uf": comum.coluna_moeda("Média da UF (R$)"),
            "desvio_percentual_uf": comum.coluna_pct("Acima da UF"),
        })

    esquerda, direita = st.columns([1.5, 1], gap="large")
    with esquerda:
        ui.secao("Com quem gastou", "maiores fornecedores")
        forn = comum.consultar("maiores_fornecedores", f)
        if forn.empty:
            ui.vazio()
        else:
            comum.tabela(forn.head(10), {
                "razao_social": comum.coluna_texto("Fornecedor"),
                "valor_total": comum.coluna_barra("Recebido (R$)", forn["valor_total"].max()),
                "quantidade_despesas": comum.coluna_numero("Lançamentos"),
            })
    with direita:
        ui.secao("Onde mais gastou", "categoria de maior gasto")
        cat = comum.consultar("maior_categoria", f)
        for linha in cat.itertuples():
            ui.kpis([(linha.tipo_despesa, ui.moeda_curta(linha.valor_total),
                      f"{ui.percentual(linha.percentual_total_ano)} do gasto do ano")])

ui.secao("Atuação no Senado", "comissões, gabinete e presença")
f_atual = comum.filtros(senadores=[senador])
comissoes = comum.consultar("comissoes_por_senador", f_atual)
gabinete = comum.consultar("estrutura_gabinete", f_atual)
presenca = comum.consultar("presencas_documentadas", f_atual)
ultimo = gabinete[gabinete["ano"] == gabinete["ano"].max()] if not gabinete.empty else gabinete
ui.kpis([
    ("Comissões", ui.inteiro(comissoes["comissoes_com_vigencia_confirmada"].sum()) if not comissoes.empty else "—",
     "Com vigência confirmada"),
    ("Pessoal no gabinete", ui.inteiro(ultimo["qtd_pessoal_gabinete"].sum()) if not ultimo.empty else "—",
     f"Quantitativo de {int(ultimo['ano'].max())}" if not ultimo.empty else "Sem quantitativo publicado"),
    ("Escritório de apoio", ui.inteiro(ultimo["qtd_pessoal_escritorio"].sum()) if not ultimo.empty else "—",
     "Pessoas lotadas no estado"),
    ("Presenças documentadas", ui.inteiro(presenca["sessoes_com_presenca_documentada"].sum()) if not presenca.empty else "—",
     "Nas sessões coletadas do Diário do Senado"),
])
ui.secao("Comissões que integra", "titular ou suplente")
comum.lista_comissoes(senador)
st.caption("Presença não é taxa de comparecimento: só uma amostra de sessões do Diário do Senado foi coletada. "
           "Zero comissões confirmadas não prova ausência de vínculo.")
