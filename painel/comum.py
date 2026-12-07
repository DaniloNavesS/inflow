"""Peças compartilhadas pelas páginas do painel: cache das consultas, opções, navegação e tabelas.

Nada aqui muda regra de negócio: as páginas só combinam e apresentam o que consultas.py devolve.
"""
import pandas as pd
import streamlit as st

import consultas

FORMATO_DATA = "%d/%m/%Y %H:%M"
SEM_FILTRO = {"anos": [], "partidos": [], "ufs": [], "senadores": [], "categorias": []}

PAGINAS = {
    "inicio": "paginas/inicio.py",
    "partidos": "paginas/partidos.py",
    "senador": "paginas/senador.py",
    "dinheiro": "paginas/dinheiro.py",
    "fila": "paginas/fila.py",
    "atuacao": "paginas/atuacao.py",
    "assistente": "paginas/assistente.py",
    "privacidade": "paginas/privacidade.py",
}


@st.cache_data(ttl=300, show_spinner=False)
def consultar(nome, *args):
    """Cache único para as funções de consultas.py (argumentos são hasheados pelo Streamlit)."""
    return getattr(consultas, nome)(*args)


def filtros(**valores):
    """Dicionário de filtros no formato de consultas.py, com listas vazias para o que não foi escolhido."""
    f = {chave: list(v) for chave, v in SEM_FILTRO.items()}
    for chave, valor in valores.items():
        if valor in (None, "", []):
            continue
        f[chave] = [int(v) for v in valor] if chave in ("anos", "senadores") else [str(v) for v in valor]
    return f


def formatar_data(valor):
    return "indisponível" if pd.isna(valor) else pd.Timestamp(valor).strftime(FORMATO_DATA)


def datas():
    linha = consultar("ultima_atualizacao").iloc[0]
    return formatar_data(linha["coleta"]), formatar_data(linha["modelos"])


def opcoes():
    return consultar("opcoes_filtros")


def anos_disponiveis():
    return sorted(opcoes()["anos"]["ano"].astype(int).tolist(), reverse=True)


def senadores():
    """{senador_id: nome}, em ordem alfabética."""
    o = opcoes()["senadores"]
    return dict(zip(o["senador_id"].astype(int), o["nome"]))


def seletor_ano(chave, rotulo="Ano"):
    anos = anos_disponiveis()
    if not anos:
        return None
    return st.selectbox(rotulo, anos, index=0, key=chave)


def abrir_senador(senador_id):
    st.switch_page(PAGINAS["senador"], query_params={"senador": str(int(senador_id))})


def perguntar_ao_assistente(pergunta):
    st.session_state["agente_sugestao"] = pergunta
    st.switch_page(PAGINAS["assistente"])


def ranking_senadores(ano, partidos=(), ufs=()):
    """Uma linha por senador no ano: gasto, média mensal e a comparação com os pares.

    Junta duas consultas existentes (gestao_media_mensal e a comparação mensal) pelo senador e ano.
    """
    f = filtros(anos=[ano], partidos=partidos, ufs=ufs)
    comp = consultar("comparacao_resumo", f)
    if comp.empty:
        return comp
    media = consultar("media_mensal_senador", filtros(anos=[ano]))[
        ["senador_id", "ano", "partido_atual", "uf_atual", "valor_total", "media_mensal", "meses_com_despesas"]]
    media = media.rename(columns={"valor_total": "valor_total_ano"})
    tabela = comp.merge(media, on=["senador_id", "ano"], how="left")
    # valor_total: meses em exercício no recorte (partido/UF da competência); valor_total_ano: o ano todo (P1).
    return tabela.sort_values("valor_total", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------- tabelas

def coluna_moeda(rotulo, ajuda=None):
    return st.column_config.NumberColumn(rotulo, format="localized", help=ajuda)


def coluna_barra(rotulo, maximo, ajuda=None):
    return st.column_config.ProgressColumn(rotulo, format="localized", min_value=0,
                                           max_value=float(maximo or 1), help=ajuda)


def coluna_numero(rotulo, ajuda=None):
    return st.column_config.NumberColumn(rotulo, format="localized", help=ajuda)


def coluna_pct(rotulo, ajuda=None):
    return st.column_config.NumberColumn(rotulo, format="%.1f%%", help=ajuda)


def coluna_texto(rotulo, ajuda=None):
    return st.column_config.TextColumn(rotulo, help=ajuda)


def _para_exibir(df, colunas):
    """Só apresentação: reais sem centavos e 'Sem partido' no lugar da sigla técnica."""
    import ui  # noqa: PLC0415

    df = df.copy()
    for nome, cfg in colunas.items():
        if nome not in df:
            continue
        tipo = (cfg or {}).get("type_config", {})
        if tipo.get("format") == "localized" and pd.api.types.is_float_dtype(df[nome]):
            df[nome] = df[nome].round(0)
        if nome.startswith("partido"):
            df[nome] = df[nome].map(lambda v: v if pd.isna(v) else ui.grupo(v))
    return df


def tabela(df, colunas, chave=None, selecionavel=False, altura="auto"):
    """st.dataframe só com as colunas de `colunas` ({nome: column_config}), na ordem dada.

    Com `selecionavel`, devolve o índice da linha clicada (ou None).
    """
    df = _para_exibir(df, colunas)
    opcoes_df = {"hide_index": True, "column_order": list(colunas), "column_config": colunas,
                 "width": "stretch", "height": altura}
    if selecionavel:
        evento = st.dataframe(df, key=chave, on_select="rerun", selection_mode="single-row", **opcoes_df)
        linhas = evento.selection.rows if evento else []
        return linhas[0] if linhas else None
    st.dataframe(df, key=chave, **opcoes_df)
    return None


def lista_comissoes(senador_id):
    """Comissões que o senador integra na data de referência (mesma regra da contagem da P7)."""
    import ui  # noqa: PLC0415

    df = consultar("comissoes_do_senador", int(senador_id))
    if df.empty:
        ui.vazio("Nenhuma comissão com vínculo vigente",
                 "Zero comissões confirmadas não prova ausência de vínculo: a origem pode não trazer a data.")
        return df
    confirmada = df["vigencia_confirmada"].astype(bool)
    confirmadas, sem_inicio = df.loc[confirmada], df.loc[~confirmada]
    referencia = pd.Timestamp(df["data_referencia"].iloc[0]).strftime("%d/%m/%Y")
    ui.dica(f"{confirmadas['comissao_id'].nunique()} comissão(ões) com vínculo vigente em {referencia}.")
    colunas = {
        "nome": coluna_texto("Comissão"),
        "sigla": coluna_texto("Sigla"),
        "cargo": coluna_texto("Cargo"),
        "data_inicio": st.column_config.DateColumn("Desde", format="DD/MM/YYYY"),
    }
    if not confirmadas.empty:
        tabela(confirmadas, colunas)
        pautas_da_comissao(confirmadas, f"pautas_{int(senador_id)}")
    if not sem_inicio.empty:
        with st.expander(f"Vínculos sem data de início ({len(sem_inicio)})", icon=":material/help:"):
            st.caption("A origem não informa quando começaram; por isso ficam fora da contagem.")
            tabela(sem_inicio, {k: v for k, v in colunas.items() if k != "data_inicio"})
    return df


def _md(texto):
    """Texto da fonte em markdown sem virar fórmula ou formatação acidental."""
    return str(texto).replace("\\", "\\\\").replace("$", "\\$").replace("*", "\\*").replace("_", "\\_")


def _links(r):
    links = [(rotulo, getattr(r, campo)) for rotulo, campo in (
        ("Pauta", "url_pauta"), ("Resultado", "url_resultado"), ("Ata", "url_ata"), ("e-Cidadania", "url_ecidadania"))]
    return " · ".join(f"[{rotulo}]({url})" for rotulo, url in links if isinstance(url, str) and url.startswith("https://"))


def objetivo_da_comissao(comissao_id, chave):
    """Para que serve a comissão: texto oficial (Regimento ou Dados Abertos) e explicação pelo assistente."""
    import chat  # noqa: PLC0415
    import pautas  # noqa: PLC0415
    import ui  # noqa: PLC0415
    from agente.comissoes_oficiais import por_codigo  # noqa: PLC0415

    comissao = por_codigo(comissao_id)
    st.markdown("**Para que serve a comissão**")
    if comissao is None:
        ui.dica("O Senado não publica a finalidade deste colegiado nos Dados Abertos nem no Regimento Interno.")
        return
    fonte = (f'<a href="{ui.escape(comissao["url"])}" target="_blank" rel="noopener">{ui.escape(comissao["fonte"])}</a>'
             f' · <a href="{ui.escape(comissao["pagina"])}" target="_blank" rel="noopener">página da comissão</a>')
    agente = chat.obter_agente()
    chave_objetivo = f"{chave}_objetivo_{int(comissao_id)}"
    if agente.llm is not None and not agente.fechado:
        if chave_objetivo not in st.session_state and st.button(
                "Pedir ao assistente o objetivo da comissão", icon=":material/auto_awesome:",
                key=f"{chave}_botao_objetivo_{int(comissao_id)}"):
            aviso = chat._limite_atingido()  # mesmos limites do assistente
            if aviso:
                st.warning(aviso)
            else:
                with st.spinner("O assistente está lendo o texto oficial da comissão..."):
                    try:
                        st.session_state[chave_objetivo] = pautas.explicar_objetivo(agente.llm, comissao)
                    except Exception as erro:  # noqa: BLE001
                        if type(erro).__name__ == "SemCreditos" and agente.disjuntor is not None:
                            agente.disjuntor.abrir(f"objetivo da comissão: {erro}")
                        st.warning("Não consegui gerar a explicação agora. O texto oficial continua abaixo.")
                    else:
                        st.rerun()  # redesenha sem o botão, já com a explicação
        explicacao = st.session_state.get(chave_objetivo)
        if explicacao:
            itens = "".join(f"<li>{ui.escape(a)}</li>" for a in explicacao["atribuicoes"])
            st.html(
                f'<div class="ma-resumo-ia">{ui.svg("mascote-respondeu")}<div>'
                f'<p class="ma-aviso-ia">⚠ {ui.escape(pautas.AVISO_IA_OBJETIVO)}</p>'
                f'<p>{ui.escape(explicacao["objetivo"])}</p>'
                + (f"<ul>{itens}</ul>" if itens else "")
                + f"<b>Fonte oficial</b><p>{fonte}</p></div></div>"
            )
    else:
        ui.dica("A explicação pelo assistente precisa de uma chave de API configurada; o texto oficial está abaixo.")
    with st.expander(f"Texto oficial: {comissao['fonte']}", icon=":material/gavel:"):
        st.markdown(_md(comissao["finalidade"]).replace("\n", "  \n"))
        st.html(f"<small>{fonte}</small>")


def pautas_da_comissao(comissoes, chave):
    """Reuniões recentes de uma comissão (agenda oficial) e o resumo pelo assistente, com links."""
    import chat  # noqa: PLC0415
    import pautas  # noqa: PLC0415
    import ui  # noqa: PLC0415

    unicas = comissoes.drop_duplicates("comissao_id")
    nomes = dict(zip(unicas["comissao_id"].astype(int), unicas["nome"]))
    ui.secao("O que a comissão discutiu", "agenda oficial do Senado")
    comissao_id = st.selectbox("Comissão", list(nomes), format_func=nomes.get, key=f"{chave}_comissao")
    objetivo_da_comissao(comissao_id, chave)
    try:
        reunioes = consultar("reunioes_da_comissao", comissao_id, 8)
    except Exception:  # noqa: BLE001 - mart ainda não publicado
        ui.vazio("Agenda das comissões ainda não carregada",
                 "Rode make agenda-comissoes e make models para trazer as reuniões e pautas oficiais.")
        return
    if reunioes.empty:
        ui.vazio("Nenhuma reunião recente na base",
                 "A agenda carregada não tem reuniões desta comissão no período (padrão: últimos 90 dias).")
        return
    pauta = consultar("pauta_das_reunioes", tuple(int(i) for i in reunioes["reuniao_id"]))
    reunioes, pauta = pautas.sem_nulos(reunioes), pautas.sem_nulos(pauta)

    agente = chat.obter_agente()
    chave_resumo = f"{chave}_resumo_{comissao_id}_{'-'.join(str(int(i)) for i in reunioes['reuniao_id'])}"
    if agente.llm is not None and not agente.fechado:
        if chave_resumo not in st.session_state:
            if st.button("Pedir ao assistente um resumo", icon=":material/auto_awesome:", type="primary",
                         key=f"{chave}_botao_{comissao_id}"):
                aviso = chat._limite_atingido()  # mesmos limites do assistente
                if aviso:
                    st.warning(aviso)
                else:
                    with st.spinner("O assistente está lendo a agenda oficial..."):
                        try:
                            st.session_state[chave_resumo] = pautas.resumir(agente.llm, nomes[comissao_id],
                                                                             reunioes, pauta)
                        except Exception as erro:  # noqa: BLE001
                            if type(erro).__name__ == "SemCreditos" and agente.disjuntor is not None:
                                agente.disjuntor.abrir(f"resumo de pautas: {erro}")
                            st.warning("Não consegui gerar o resumo agora. As reuniões e os links oficiais "
                                       "continuam abaixo.")
        resumo = st.session_state.get(chave_resumo)
        if resumo:
            por_id = {int(r.reuniao_id): r for r in reunioes.itertuples()}
            fontes = "".join(
                f"<li>{pd.Timestamp(por_id[c].data_inicio).strftime('%d/%m/%Y')} · {ui.escape(por_id[c].titulo or 'Reunião')}"
                f"{' · ' + ui.escape(por_id[c].situacao) if por_id[c].situacao else ''}"
                + "".join(f' · <a href="{ui.escape(url)}" target="_blank" rel="noopener">{rotulo}</a>'
                          for rotulo, url in (("Pauta", por_id[c].url_pauta), ("Resultado", por_id[c].url_resultado),
                                              ("Ata", por_id[c].url_ata), ("e-Cidadania", por_id[c].url_ecidadania))
                          if isinstance(url, str) and url.startswith("https://"))
                + "</li>" for c in resumo["citadas"])
            temas = "".join(f"<span>{ui.escape(t)}</span>" for t in resumo["temas"])
            st.html(
                f'<div class="ma-resumo-ia">{ui.svg("mascote-respondeu")}<div>'
                f'<p class="ma-aviso-ia">⚠ {ui.escape(pautas.AVISO_IA)}</p>'
                f'<p>{ui.escape(resumo["resumo"])}</p>'
                + (f'<div class="ma-temas">{temas}</div>' if temas else "")
                + f'<b>Fontes oficiais</b><ul>{fontes}</ul></div></div>'
            )
    else:
        ui.dica("O resumo pelo assistente precisa de uma chave de API configurada; as reuniões e os links "
                "oficiais estão abaixo.")

    for i, r in enumerate(reunioes.itertuples()):
        data = pd.Timestamp(r.data_inicio).strftime("%d/%m/%Y %H:%M")
        with st.expander(f"{data} · {r.titulo or 'Reunião'} · {r.situacao or '—'}", expanded=i == 0):
            itens = pauta[pauta["reuniao_id"] == r.reuniao_id]
            for _, grupo in itens.groupby("parte_ordem", sort=True):
                primeira = grupo.iloc[0]
                cabecalho = f"**{_md(primeira['parte'] or 'Parte')}**"
                if primeira["finalidade"]:
                    cabecalho += f": {_md(primeira['finalidade'])}"
                linhas = [cabecalho]
                for item in grupo.itertuples():
                    if item.item:
                        linhas.append(f"- {_md(item.item)}: {_md(item.resultado) if item.resultado else 'resultado não informado'}")
                    elif item.resultado:
                        linhas.append(f"- {_md(item.resultado)}")
                st.markdown("\n".join(linhas))
            links = _links(r)
            if links:
                st.markdown(f"Documentos oficiais: {links}")
            if r.local:
                st.caption(f"Local: {r.local}")
