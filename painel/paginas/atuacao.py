"""Atuação parlamentar: comissões (P7), estrutura de gabinete (P12) e presença documentada (P5 e P6).

Partido e UF aqui são os atuais (cadastro do senador).
"""
import pandas as pd
import streamlit as st

import comum
import ui

ui.pagina("Atuação parlamentar",
          "Além dos gastos: as comissões que cada senador integra, o tamanho do gabinete e as presenças "
          "registradas no Diário do Senado. Partido e UF são os atuais.")

o = comum.opcoes()
c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
tema = c1.segmented_control("Ver", ["Comissões", "Gabinete", "Presença"], default="Comissões", required=True,
                            key="atuacao_tema")
partidos = c2.multiselect("Partido", o["partidos"]["partido"].tolist(), placeholder="Todos", key="atuacao_partidos")
ufs = c3.multiselect("UF", o["ufs"]["uf"].tolist(), placeholder="Todas", key="atuacao_ufs")
f = comum.filtros(partidos=partidos, ufs=ufs)


def _abrir(df, escolha):
    if escolha is not None:
        comum.abrir_senador(df.iloc[escolha]["senador_id"])


if tema == "Comissões":
    df = comum.consultar("comissoes_por_senador", f)
    if df.empty:
        ui.vazio()
        st.stop()
    referencias = ", ".join(sorted({pd.Timestamp(d).strftime("%d/%m/%Y") for d in df["data_referencia"]}))
    ui.secao("Comissões que cada senador integra", f"vínculos vigentes em {referencias}", primeira=True)
    escolha = comum.tabela(df, {
        "nome": comum.coluna_texto("Senador"),
        "partido_atual": comum.coluna_texto("Partido"),
        "uf_atual": comum.coluna_texto("UF"),
        "comissoes_com_vigencia_confirmada": comum.coluna_barra(
            "Comissões", df["comissoes_com_vigencia_confirmada"].max(), "Com vigência confirmada"),
        "vinculos_sem_inicio_conhecido": comum.coluna_numero("Sem data de início",
                                                             "Vínculos que não entram na contagem"),
    }, chave="atuacao_comissoes", selecionavel=True, altura=520)
    if escolha is None:
        ui.dica("Clique num senador para ver as comissões que ele integra.")
    else:
        linha = df.iloc[escolha]
        ui.secao(f"Comissões de {linha['nome']}", f"{ui.grupo(linha['partido_atual'] or '—')} · {linha['uf_atual'] or '—'}")
        comum.lista_comissoes(linha["senador_id"])
        st.page_link(comum.PAGINAS["senador"], label="Abrir o perfil completo", icon=":material/arrow_forward:",
                     query_params={"senador": str(int(linha["senador_id"]))})
    st.caption(
        f"Comissões e subcomissões distintas com vínculo vigente em {referencias} (data de referência da última "
        "publicação dos modelos); frentes, grupos parlamentares e conselhos não entram. Vínculos sem data de "
        "início não entram na contagem e aparecem à parte: zero comissões confirmadas não prova ausência de vínculo."
    )

elif tema == "Gabinete":
    df = comum.consultar("estrutura_gabinete", f)
    if df.empty:
        ui.vazio()
        st.stop()
    ano = int(df["ano"].max())
    ultimo = df[df["ano"] == ano].sort_values("qtd_total_servidores", ascending=False)
    ui.secao("Quantas pessoas trabalham em cada gabinete", f"quantitativo publicado de {ano}", primeira=True)
    escolha = comum.tabela(ultimo, {
        "nome": comum.coluna_texto("Senador"),
        "partido_atual": comum.coluna_texto("Partido"),
        "uf_atual": comum.coluna_texto("UF"),
        "qtd_total_servidores": comum.coluna_barra("Total", ultimo["qtd_total_servidores"].max()),
        "qtd_pessoal_gabinete": comum.coluna_numero("Gabinete"),
        "qtd_pessoal_escritorio": comum.coluna_numero("Escritório de apoio"),
        "auxilio_moradia": st.column_config.CheckboxColumn("Auxílio-moradia"),
        "imovel_funcional": st.column_config.CheckboxColumn("Imóvel funcional"),
    }, chave="atuacao_gabinete", selecionavel=True, altura=520)
    _abrir(ultimo, escolha)
    st.caption(
        "Quantitativos anuais publicados pelo Senado (gabinete e escritório de apoio), não cadastro de pessoas. "
        "Anos não somam pessoas distintas e ano ausente não é zero."
    )
    with st.expander("Todos os anos publicados", icon=":material/table_rows:"):
        st.dataframe(df, hide_index=True, width="stretch")

else:
    cobertura = comum.consultar("cobertura_dsf")
    sessoes = cobertura["sessao_id"].nunique()
    st.warning(
        f"Não é taxa de comparecimento: só {sessoes} sessão(ões) plenária(s) foram coletadas e não há o total "
        "de sessões deliberativas a que cada senador estava obrigado. Ausência de registro não significa falta.",
        icon=":material/info:",
    )
    df = comum.consultar("presencas_documentadas", f)
    if df.empty:
        ui.vazio()
    else:
        ui.secao("Presenças documentadas no Diário do Senado", "perguntas 5 e 6, parcial")
        escolha = comum.tabela(df, {
            "nome": comum.coluna_texto("Senador"),
            "partido_atual": comum.coluna_texto("Partido"),
            "uf_atual": comum.coluna_texto("UF"),
            "sessoes_com_presenca_documentada": comum.coluna_barra(
                "Sessões com presença", df["sessoes_com_presenca_documentada"].max()),
            "registros_documentais": comum.coluna_numero("Registros"),
            "registros_fora_contagem": comum.coluna_numero("Fora da contagem",
                                                           "Registros de documentos parciais"),
        }, chave="atuacao_presenca", selecionavel=True, altura=460)
        _abrir(df, escolha)
        st.caption(
            "Conta sessões distintas com presença aceita (identidade exata, situação PRESENTE e documento com parser "
            "SUCESSO). Registros de documentos parciais ficam fora da contagem e aparecem à parte."
        )
    with st.expander("Sessões e documentos coletados", icon=":material/description:"):
        st.dataframe(cobertura, hide_index=True, width="stretch")
