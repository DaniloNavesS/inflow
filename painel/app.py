"""Painel Streamlit do Mandato Aberto: CEAPS e atuação parlamentar."""
import pandas as pd
import plotly.express as px
import streamlit as st

import consultas
import ui

st.set_page_config(page_title="Mandato Aberto · Painel", page_icon=ui.caminho("marca"), layout="wide",
                   initial_sidebar_state="auto")
ui.aplicar_estilos()

FORMATO_DATA = "%d/%m/%Y %H:%M"
CHAVES_FILTRO = ("f_anos", "f_partidos", "f_ufs", "f_senadores", "f_categorias")


@st.cache_data(ttl=300)
def consultar(nome, *args):
    """Cache único para as funções de consultas.py (argumentos são hasheados pelo Streamlit)."""
    return getattr(consultas, nome)(*args)


def formatar(valor):
    return "indisponível" if pd.isna(valor) else pd.Timestamp(valor).strftime(FORMATO_DATA)


def tabela(df, moeda=(), percentual=()):
    ui.tabela(df, moeda_cols=moeda, percentual_cols=percentual)


def sem_dados(df):
    if df.empty:
        ui.vazio()
        return True
    return False


def painel(chave):
    """Superfície com borda que agrupa gráfico e tabela de uma seção."""
    return st.container(border=True, key=f"ma-painel-{chave}")


def barras_horizontais(df, x, y, titulo, labels, color=None, hover_data=None):
    """Barras na ordem do DataFrame (não agrupadas por cor) e com todos os rótulos visíveis."""
    fig = px.bar(df, x=x, y=y, color=color, orientation="h", title=titulo, labels=labels,
                 hover_data=hover_data, category_orders={y: list(dict.fromkeys(df[y]))},
                 height=max(340, 26 * df[y].nunique() + 150))
    fig.update_yaxes(dtick=1, title=None)
    fig.update_xaxes(tickformat=",.0f")
    ui.grafico(ui.estilizar(fig))


# ---------------------------------------------------------------- Gastos CEAPS

def indicadores_gastos(filtros, anos_disponiveis):
    """Faixa de indicadores do recorte, calculada só a partir das consultas já existentes."""
    mensal = consultar("gasto_mensal", filtros)
    total = mensal["valor_total"].sum() if not mensal.empty else float("nan")
    lancamentos = mensal["quantidade_despesas"].sum() if not mensal.empty else float("nan")
    meses = len(mensal)
    media_mes = total / meses if meses else float("nan")

    ano_fila = max(filtros["anos"]) if filtros["anos"] else (max(anos_disponiveis) if anos_disponiveis else None)
    fila_valor, fila_nota = "—", "Sem ano disponível"
    if ano_fila is not None:
        fila = consultar("fila_verificacao", ano_fila, 50, tuple(filtros["partidos"]), tuple(filtros["ufs"]))
        if filtros["senadores"]:
            fila = fila[fila["senador_id"].isin(filtros["senadores"])]
        fila_valor = ui.inteiro(len(fila))
        fila_nota = f"Competências de {ano_fila} 50% ou mais acima dos pares de partido e UF"

    ui.kpis([
        ("Gasto no recorte", ui.moeda_curta(total), ui.moeda(total), False),
        ("Lançamentos", ui.inteiro(lancamentos), f"Em {ui.inteiro(meses)} competência(s) com gasto", False),
        ("Gasto médio por competência", ui.moeda_curta(media_mes), "Soma do recorte dividida pelos meses", False),
        ("Fila de verificação", fila_valor, fila_nota, True),
    ])


def secao_pergunta_central(filtros):
    ui.secao("Pergunta central", "Gasto mensal comparado aos pares de partido e UF", "pergunta-central")
    st.caption(
        "Para cada mês com lançamentos, o gasto do senador é comparado à média dos **outros** senadores "
        "do mesmo partido (ou UF) oficial naquele mês que também tiveram lançamentos. Diferença acima da "
        "média é um indicador aritmético, não indica irregularidade. Partido e UF são os da competência; "
        "o filtro de categoria não se aplica."
    )
    resumo = consultar("comparacao_resumo", filtros)
    if sem_dados(resumo):
        return
    mensal = consultar("comparacao_mensal", filtros)
    cores = ui.TOKENS[ui.tema()]

    with painel("central"):
        if len(filtros["senadores"]) == 1:
            serie = mensal.assign(periodo=pd.to_datetime(mensal["competencia"]))
            serie = serie.melt(
                id_vars="periodo", value_vars=["valor_total", "media_pares_partido", "media_pares_uf"],
                var_name="serie", value_name="valor",
            )
            nomes = {"valor_total": "Senador", "media_pares_partido": "Média dos pares do partido",
                     "media_pares_uf": "Média dos pares da UF"}
            serie["serie"] = serie["serie"].map(nomes)
            fig = px.line(serie, x="periodo", y="valor", color="serie", markers=True,
                          color_discrete_map={"Senador": cores["texto"], "Média dos pares do partido": cores["marca"],
                                              "Média dos pares da UF": cores["amarelo"]},
                          labels={"periodo": "Competência", "valor": "Gasto (R$)", "serie": ""},
                          title=f"{mensal['nome'].iloc[0]}: gasto mensal e médias dos pares")
            fig.update_traces(line={"width": 2.4}, marker={"size": 7})
            ui.grafico(ui.estilizar(fig, altura=420))
        else:
            topo = resumo.dropna(subset=["diferenca_acumulada_partido"]).head(20)
            barras_horizontais(
                topo, "diferenca_acumulada_partido", "nome", color="partidos_no_ano",
                titulo="Maiores diferenças acumuladas em relação aos pares do partido (até 20)",
                labels={"diferenca_acumulada_partido": "Diferença acumulada vs. pares do partido (R$)",
                        "nome": "Senador", "partidos_no_ano": "Partido"},
            )
            st.caption("Selecione um único senador no filtro para ver a série mensal contra as médias dos pares.")

    ui.secao("Resumo", "Resumo por senador e ano")
    st.caption(
        "A diferença acumulada soma, em reais, só os meses com comparação válida (`COMPARAVEL`). "
        "Percentuais não são somados."
    )
    tabela(resumo, moeda=["valor_total", "diferenca_acumulada_partido", "diferenca_acumulada_uf"])

    with st.expander(f"Detalhe mensal ({len(mensal)} competências)"):
        st.caption(
            "`SEM_PARES`: nenhum outro senador do grupo com lançamentos no mês; `MULTIPLOS`: mais de um "
            "partido no mês. Nesses casos média, diferença e percentual ficam vazios (não são desvio zero)."
        )
        tabela(
            mensal,
            moeda=["valor_total", "media_pares_partido", "diferenca_media_partido",
                   "media_pares_uf", "diferenca_media_uf"],
            percentual=["desvio_percentual_partido", "desvio_percentual_uf"],
        )


def secao_pergunta_1(filtros):
    ui.secao("Pergunta 1", "Média mensal de gasto por senador", "pergunta-1")
    st.caption("Média entre os meses com despesas. Partido e UF atuais. O filtro de categoria não se aplica.")
    df = consultar("media_mensal_senador", filtros)
    if sem_dados(df):
        return
    with painel("p1"):
        barras_horizontais(
            df.head(30), "media_mensal", "nome", color="partido_atual",
            titulo="Maiores médias mensais (até 30 senadores)",
            labels={"media_mensal": "Média mensal (R$)", "nome": "Senador", "partido_atual": "Partido"},
        )
    tabela(df, moeda=["valor_total", "media_mensal"])


def secao_grupos(filtros):
    for numero, grupo, rotulo in ((4, "partido", "partido"), (10, "uf", "UF")):
        ui.secao(f"Pergunta {numero}", f"Média mensal por {rotulo}", f"pergunta-{numero}")
        st.caption(
            f"Gasto médio por senador-mês, usando o {rotulo} oficial de cada competência "
            "(histórico de mandatos e filiações), não o atual. Entram só meses com lançamentos, "
            f"senador em exercício e {rotulo} único no mês. O filtro de categoria não se aplica."
        )
        df = consultar("media_mensal_por_grupo", grupo, filtros)
        if not sem_dados(df):
            df = df.assign(ano=df["ano"].astype(str))
            with painel(f"grupo-{grupo}"):
                fig = px.bar(df, x="grupo", y="media_mensal", color="ano", barmode="group",
                             labels={"grupo": rotulo.capitalize(), "media_mensal": "Média por senador-mês (R$)",
                                     "ano": "Ano"})
                fig.update_yaxes(tickformat=",.0f")
                ui.grafico(ui.estilizar(fig, altura=380))
            tabela(df, moeda=["valor_total", "media_mensal"])
        fora = consultar("competencias_fora_do_grupo", grupo, filtros)
        if not fora.empty:
            with st.expander(f"Competências fora do cálculo por {rotulo} ({int(fora['competencias'].sum())})"):
                st.caption(
                    "MULTIPLOS: mais de um valor no mês; SEM_EXERCICIO: sem exercício confirmado; "
                    "NAO_COLETADO: ano sem contexto histórico. Os filtros de partido e UF não se aplicam aqui."
                )
                tabela(fora, moeda=["valor_total"])


def secao_pergunta_11(filtros):
    ui.secao("Pergunta 11", "Categoria de maior gasto por senador", "pergunta-11")
    st.caption("Em caso de empate, o senador aparece em mais de uma linha. Partido e UF atuais.")
    df = consultar("maior_categoria", filtros)
    if sem_dados(df):
        return
    resumo = df.groupby("tipo_despesa", as_index=False)["senador_id"].nunique()
    resumo = resumo.rename(columns={"senador_id": "senadores"})
    with painel("p11"):
        barras_horizontais(
            resumo.sort_values("senadores", ascending=False), "senadores", "tipo_despesa",
            titulo="Quantos senadores têm cada categoria como a maior",
            labels={"senadores": "Senadores", "tipo_despesa": "Categoria"},
        )
    tabela(df, moeda=["valor_total", "valor_total_ano"], percentual=["percentual_total_ano"])


def secao_gasto_mensal(filtros):
    ui.secao("Série histórica", "Gasto mensal", "gasto-mensal")
    st.caption("Soma dos lançamentos por competência. Partido e UF atuais.")
    df = consultar("gasto_mensal", filtros)
    if sem_dados(df):
        return
    df = df.assign(periodo=pd.to_datetime(dict(year=df["ano"], month=df["mes"], day=1)))
    with painel("mensal"):
        fig = px.area(df, x="periodo", y="valor_total", markers=True,
                      labels={"periodo": "Mês", "valor_total": "Gasto (R$)"})
        fig.update_yaxes(tickformat=",.0f")
        fig.update_traces(line={"width": 2.4, "shape": "spline", "smoothing": .6}, marker={"size": 6},
                          fillcolor="rgba(24,70,199,.12)" if ui.tema() == "light" else "rgba(110,152,255,.16)")
        ui.grafico(ui.estilizar(fig, altura=360))
    tabela(df.drop(columns="periodo"), moeda=["valor_total"])


def secao_pergunta_13(filtros):
    ui.secao("Pergunta 13 · parcial", "Fornecedores que mais receberam CEAPS", "pergunta-13")
    st.caption(
        "Mostra as empresas e pessoas fornecedoras, não os donos: o quadro societário (CNPJ) ainda não foi "
        "transformado em modelos analíticos. Partido e UF atuais; todos os filtros se aplicam."
    )
    df = consultar("maiores_fornecedores", filtros)
    if sem_dados(df):
        return
    topo = df.head(15).assign(rotulo=lambda d: d["razao_social"].str.slice(0, 45))
    with painel("p13"):
        barras_horizontais(
            topo, "valor_total", "rotulo", hover_data=["documento", "senadores", "quantidade_despesas"],
            titulo="Maiores fornecedores (até 15)",
            labels={"valor_total": "Valor recebido (R$)", "rotulo": "Fornecedor"},
        )
    tabela(df, moeda=["valor_total"])


# ---------------------------------------------------------------- Comissões e gabinete

def secao_pergunta_7(filtros):
    ui.secao("Pergunta 7", "Comissões que cada senador integra", "pergunta-7")
    df = consultar("comissoes_por_senador", filtros)
    if sem_dados(df):
        return
    referencias = ", ".join(sorted({pd.Timestamp(d).strftime("%d/%m/%Y") for d in df["data_referencia"]}))
    st.caption(
        f"Comissões e subcomissões distintas com vínculo vigente em {referencias} (data de referência da última "
        "publicação dos modelos); frentes, grupos parlamentares e conselhos não entram. Vínculos sem data de "
        "início não entram na contagem e aparecem à parte: zero comissões confirmadas não prova ausência de "
        "vínculo. Partido e UF atuais; o filtro de ano e o de categoria "
        "não se aplicam."
    )
    with painel("p7"):
        barras_horizontais(
            df.head(30), "comissoes_com_vigencia_confirmada", "nome", color="partido_atual",
            titulo="Senadores com mais comissões (até 30)",
            labels={"comissoes_com_vigencia_confirmada": "Comissões com vigência confirmada",
                    "nome": "Senador", "partido_atual": "Partido"},
        )
    tabela(df)


def secao_pergunta_12(filtros):
    ui.secao("Pergunta 12", "Quantitativo de pessoal por senador", "pergunta-12")
    st.caption(
        "Quantitativos anuais publicados pelo Senado (gabinete e escritório de apoio), não cadastro de pessoas. "
        "Anos não somam pessoas distintas e ano ausente não é zero. Partido e UF atuais; o filtro de categoria "
        "não se aplica."
    )
    df = consultar("estrutura_gabinete", filtros)
    if sem_dados(df):
        return
    ultimo = df[df["ano"] == df["ano"].max()].head(30)
    barras = ultimo.melt(id_vars="nome", value_vars=["qtd_pessoal_gabinete", "qtd_pessoal_escritorio"],
                         var_name="lotacao", value_name="pessoas")
    barras["lotacao"] = barras["lotacao"].map({"qtd_pessoal_gabinete": "Gabinete",
                                               "qtd_pessoal_escritorio": "Escritório de apoio"})
    with painel("p12"):
        barras_horizontais(
            barras, "pessoas", "nome", color="lotacao",
            titulo=f"Maiores estruturas em {int(df['ano'].max())} (até 30)",
            labels={"pessoas": "Pessoas", "nome": "Senador", "lotacao": "Lotação"},
        )
    tabela(df)


# ---------------------------------------------------------------- Presença

def secao_presenca(filtros):
    ui.secao("Perguntas 5 e 6 · parcial", "Presenças documentadas no Diário do Senado", "presenca")
    cobertura = consultar("cobertura_dsf")
    sessoes = cobertura["sessao_id"].nunique()
    st.warning(
        f"Não é taxa de comparecimento: só {sessoes} sessão(ões) plenária(s) foram coletadas e não há o total "
        "de sessões deliberativas a que cada senador estava obrigado. Ausência de registro não significa falta.",
        icon=":material/info:",
    )
    st.caption(
        "Conta sessões distintas com presença aceita (identidade exata, situação PRESENTE e documento com parser "
        "SUCESSO). Registros de documentos parciais ficam fora da contagem e aparecem à parte. Partido e UF "
        "atuais; o filtro de categoria não se aplica."
    )
    df = consultar("presencas_documentadas", filtros)
    if not sem_dados(df):
        por_partido = (df.groupby("partido_atual", as_index=False)
                       .agg(senadores=("senador_id", "nunique"),
                            sessoes_com_presenca=("sessoes_com_presenca_documentada", "sum"))
                       .sort_values("sessoes_com_presenca", ascending=False))
        with painel("presenca"):
            fig = px.bar(por_partido, x="partido_atual", y="sessoes_com_presenca", hover_data=["senadores"],
                         labels={"partido_atual": "Partido (atual)",
                                 "sessoes_com_presenca": "Presenças documentadas (senador × sessão)"},
                         title="Presenças documentadas por partido")
            ui.grafico(ui.estilizar(fig, altura=380))
        tabela(df)
    with st.expander("Sessões e documentos coletados"):
        tabela(cobertura)


# ---------------------------------------------------------------- Agente de perguntas

PERGUNTAS_POR_SESSAO = 30
PERGUNTAS_GLOBAIS = 120  # por janela, somando todas as sessões: recarregar a página não zera
JANELA_GLOBAL_S = 3600
ROTULOS_LLM = {"claude": "Claude (API)", "gpt": "GPT (API da OpenAI)"}


@st.cache_resource
def _limite_global():
    return {"instantes": []}


def _dentro_do_limite_global():
    """Limite no servidor (compartilhado entre sessões); o da sessão sozinho some ao recarregar."""
    import time  # noqa: PLC0415

    agora = time.monotonic()
    estado = _limite_global()
    estado["instantes"] = [t for t in estado["instantes"] if agora - t < JANELA_GLOBAL_S]
    if len(estado["instantes"]) >= PERGUNTAS_GLOBAIS:
        return False
    estado["instantes"].append(agora)
    return True


@st.cache_resource
def obter_agente():
    from agente import Agente  # noqa: PLC0415 - carregado só quando a aba é usada

    return Agente()


def _texto_seguro(texto):
    """Markdown do Streamlit lê '$...$' como fórmula: escapa o cifrão de 'R$'."""
    return texto.replace("$", "\\$")


def _modo_do_agente(agente):
    nome = type(agente.llm).__name__ if agente.llm is not None else ""
    if nome == "ClienteOpenAI":
        return "GPT · OpenAI", True
    if nome == "ClienteClaude":
        return "Claude · Anthropic", True
    return "Regras determinísticas", False


def _mostrar_resposta(resposta):
    from agente.disjuntor import MENSAGEM_INDISPONIVEL  # noqa: PLC0415

    if resposta.status == "indisponivel":
        st.warning(MENSAGEM_INDISPONIVEL)
        return
    if resposta.status == "respondida":
        st.markdown(_texto_seguro(resposta.texto))
    elif resposta.status in ("esclarecer", "nao_respondivel"):
        st.info(_texto_seguro(resposta.texto), icon=":material/lightbulb:")
    else:
        st.warning(_texto_seguro(resposta.texto))
    modo = (f"{ROTULOS_LLM[resposta.modo]} com verificação automática" if resposta.modo in ROTULOS_LLM
            else "regras determinísticas")
    verificada = all(ok for ok, _ in resposta.verificacao.values()) if resposta.verificacao else None
    ui.meta_resposta(modo, verificada, resposta.aviso)

    if resposta.resultado is not None and resposta.resultado.linhas:
        with st.expander("Dados usados na resposta", icon=":material/table_chart:"):
            ui.tabela(pd.DataFrame(resposta.resultado.linhas))
            st.caption("Fontes: " + ", ".join(resposta.resultado.fontes))
    with st.expander("Como cheguei aqui", icon=":material/route:"):
        for etapa, situacao, detalhe in resposta.etapas:
            st.markdown(f"**{etapa}**: {situacao}")
            st.text(detalhe)
        if resposta.verificacao:
            st.markdown("**Checagens da resposta**")
            st.dataframe(
                pd.DataFrame([{"checagem": k, "passou": ok, "detalhe": d}
                              for k, (ok, d) in resposta.verificacao.items()]),
                width="stretch", hide_index=True,
            )


def _mensagem(papel, conteudo):
    avatar = ui.caminho("usuario" if papel == "usuario" else "mascote")
    with st.chat_message("user" if papel == "usuario" else "assistant", avatar=avatar):
        ui.marcador(papel)
        if papel == "usuario":
            st.markdown(_texto_seguro(conteudo))
        else:
            _mostrar_resposta(conteudo)


def _sugerir(texto):
    st.session_state["agente_sugestao"] = texto


def _nova_conversa():
    st.session_state["agente_historico"] = []


def _limite_atingido():
    """Mesmos limites de antes: por sessão e global por hora. Devolve a mensagem, se houver."""
    feitas = st.session_state.get("agente_perguntas", 0)
    if feitas >= PERGUNTAS_POR_SESSAO:
        return f"Limite de {PERGUNTAS_POR_SESSAO} perguntas por sessão atingido. Recarregue a página mais tarde."
    if not _dentro_do_limite_global():
        return "O agente atingiu o limite de perguntas desta hora. Tente novamente mais tarde."
    st.session_state["agente_perguntas"] = feitas + 1
    return None


def secao_agente(_filtros):
    from agente.agente import EXEMPLOS  # noqa: PLC0415
    from agente.disjuntor import MENSAGEM_INDISPONIVEL  # noqa: PLC0415

    agente = obter_agente()
    modo, llm_ativo = _modo_do_agente(agente)
    ui.topo_agente(modo, llm_ativo)

    # Sem créditos na API do LLM, o agente fecha para todos até o dia seguinte (agente/disjuntor.py).
    if agente.fechado:
        ui.agente_fechado(MENSAGEM_INDISPONIVEL)
        return

    historico = st.session_state.setdefault("agente_historico", [])
    conversa = st.container(key="ma-conversa")
    pergunta = st.chat_input("Pergunte sobre os gastos da CEAPS…", max_chars=400, key="agente_entrada")
    pergunta = (pergunta or st.session_state.pop("agente_sugestao", None) or "").strip()

    with conversa:
        if historico:
            _, direita = st.columns([5, 1.4])
            direita.button("Nova conversa", icon=":material/add_comment:", on_click=_nova_conversa,
                           width="stretch", key="agente_nova")
        elif not pergunta:
            ui.boas_vindas()
            with st.container(key="ma-sugestoes"):
                colunas = st.columns(2)
                for i, exemplo in enumerate(EXEMPLOS):
                    colunas[i % 2].button(exemplo, key=f"agente_sugestao_{i}", on_click=_sugerir,
                                          args=(exemplo,), icon=":material/north_east:")

        for papel, conteudo in historico:
            _mensagem(papel, conteudo)

        if not pergunta:
            return
        aviso = _limite_atingido()
        if aviso:
            st.warning(aviso)
            return

        _mensagem("usuario", pergunta)
        with st.chat_message("assistant", avatar=ui.caminho("mascote")):
            ui.marcador("assistente")
            espera = st.empty()
            espera.html(ui.digitando())
            resposta = agente.responder(pergunta)
            espera.empty()
            _mostrar_resposta(resposta)
        historico.extend([("usuario", pergunta), ("assistente", resposta)])


# ---------------------------------------------------------------- Página

try:
    datas = consultar("ultima_atualizacao").iloc[0]
    opcoes = consultar("opcoes_filtros")
except Exception as erro:
    ui.erro(
        "Não foi possível ler os dados",
        "Verifique se o PostgreSQL está no ar (make start) e se os modelos foram publicados "
        "(make models; o schema analytics_marts precisa existir).",
    )
    st.caption(f"Detalhe técnico: {type(erro).__name__}")
    st.stop()

coleta, modelos = formatar(datas["coleta"]), formatar(datas["modelos"])


def _limpar_filtros():
    for chave in CHAVES_FILTRO:
        st.session_state[chave] = []


with st.sidebar:
    ui.marca_sidebar()
    ativos = sum(bool(st.session_state.get(c)) for c in CHAVES_FILTRO)
    ui.rotulo_sidebar("Filtros", ativos)
    anos = st.multiselect("Ano", opcoes["anos"]["ano"].tolist(), placeholder="Todos", key="f_anos")
    partidos = st.multiselect("Partido", opcoes["partidos"]["partido"].tolist(), placeholder="Todos",
                              key="f_partidos")
    ufs = st.multiselect("UF", opcoes["ufs"]["uf"].tolist(), placeholder="Todos", key="f_ufs")
    nomes_sen = dict(zip(opcoes["senadores"]["senador_id"], opcoes["senadores"]["nome"]))
    senadores = st.multiselect("Senador", list(nomes_sen), format_func=nomes_sen.get, placeholder="Todos",
                               key="f_senadores")
    nomes_cat = dict(zip(opcoes["categorias"]["categoria_id"], opcoes["categorias"]["tipo_despesa"]))
    categorias = st.multiselect("Categoria", list(nomes_cat), format_func=nomes_cat.get, placeholder="Todos",
                                key="f_categorias")
    if ativos:
        st.button("Limpar filtros", icon=":material/filter_alt_off:", on_click=_limpar_filtros,
                  key="limpar_filtros")
    st.caption(
        "Sem seleção, o filtro considera todos os valores. Cada seção informa se usa partido/UF "
        "da competência (histórico oficial) ou atuais (cadastro do senador)."
    )
    ui.fonte_sidebar(coleta, modelos)

ui.topo(coleta, modelos, coleta_ok=not pd.isna(datas["coleta"]))

filtros = {
    "anos": [int(a) for a in anos],
    "partidos": partidos,
    "ufs": ufs,
    "senadores": [int(s) for s in senadores],
    "categorias": [str(c) for c in categorias],
}


def aba_gastos(filtros):
    ui.indice([("pergunta-central", "Pergunta central"), ("pergunta-1", "Média por senador"),
               ("pergunta-4", "Por partido"), ("pergunta-10", "Por UF"), ("pergunta-11", "Categorias"),
               ("gasto-mensal", "Gasto mensal"), ("pergunta-13", "Fornecedores")])
    indicadores_gastos(filtros, opcoes["anos"]["ano"].astype(int).tolist())


ABAS = {
    "Gastos (CEAPS)": (aba_gastos, secao_pergunta_central, secao_pergunta_1, secao_grupos,
                       secao_pergunta_11, secao_gasto_mensal, secao_pergunta_13),
    "Comissões e gabinete": (secao_pergunta_7, secao_pergunta_12),
    "Presença": (secao_presenca,),
    "Pergunte ao agente": (secao_agente,),
}

# Links da homepage abrem direto numa aba: ?aba=assistente, ?aba=comissoes, ?aba=presenca.
ABA_POR_PARAMETRO = {"gastos": "Gastos (CEAPS)", "comissoes": "Comissões e gabinete", "presenca": "Presença",
                     "assistente": "Pergunte ao agente"}
aba_inicial = ABA_POR_PARAMETRO.get(str(st.query_params.get("aba", "")).lower())

for aba, secoes in zip(st.tabs(list(ABAS), default=aba_inicial), ABAS.values()):
    with aba:
        for secao in secoes:
            try:
                secao(filtros)
            except Exception as erro:
                ui.erro("Falha ao consultar o banco",
                        "Verifique o PostgreSQL (make start) e os modelos (make models).")
                st.caption(f"Detalhe técnico: {type(erro).__name__}")
