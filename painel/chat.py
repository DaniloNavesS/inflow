"""Conversa com o agente: usada no balão flutuante (todas as páginas) e na página do assistente.

Só apresentação. As regras do agente, os limites por sessão e por hora e o disjuntor são os mesmos
de antes; o histórico fica na sessão e é compartilhado entre o balão e a página.
"""
import time

import pandas as pd
import streamlit as st

import ui

PERGUNTAS_POR_SESSAO = 30
PERGUNTAS_GLOBAIS = 120  # por janela, somando todas as sessões: recarregar a página não zera
JANELA_GLOBAL_S = 3600
ROTULOS_LLM = {"claude": "Claude (API)", "gpt": "GPT (API da OpenAI)"}


@st.cache_resource
def _limite_global():
    return {"instantes": []}


def _dentro_do_limite_global():
    """Limite no servidor (compartilhado entre sessões); o da sessão sozinho some ao recarregar."""
    agora = time.monotonic()
    estado = _limite_global()
    estado["instantes"] = [t for t in estado["instantes"] if agora - t < JANELA_GLOBAL_S]
    if len(estado["instantes"]) >= PERGUNTAS_GLOBAIS:
        return False
    estado["instantes"].append(agora)
    return True


@st.cache_resource
def obter_agente():
    from agente import Agente  # noqa: PLC0415 - carregado só quando o chat aparece

    return Agente()


def _texto_seguro(texto):
    """Markdown do Streamlit lê '$...$' como fórmula: escapa o cifrão de 'R$'."""
    return texto.replace("$", "\\$")


def modo_do_agente(agente):
    nome = type(agente.llm).__name__ if agente.llm is not None else ""
    if nome == "ClienteOpenAI":
        return "GPT · OpenAI", True
    if nome == "ClienteClaude":
        return "Claude · Anthropic", True
    return "Regras determinísticas", False


def _mostrar_resposta(resposta, compacto):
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
            st.dataframe(pd.DataFrame(resposta.resultado.linhas), width="stretch", hide_index=True)
            st.caption("Fontes: " + ", ".join(resposta.resultado.fontes))
    if compacto:
        return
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


def _mensagem(papel, conteudo, compacto):
    avatar = ui.caminho("usuario" if papel == "usuario" else "mascote")
    with st.chat_message("user" if papel == "usuario" else "assistant", avatar=avatar):
        ui.marcador(papel)
        if papel == "usuario":
            st.markdown(_texto_seguro(conteudo))
        else:
            _mostrar_resposta(conteudo, compacto)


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


def conversa(onde):
    """Desenha a conversa. `onde`: "balao" (painel flutuante) ou "pagina" (tela cheia)."""
    from agente.agente import EXEMPLOS  # noqa: PLC0415
    from agente.disjuntor import MENSAGEM_INDISPONIVEL  # noqa: PLC0415

    compacto = onde == "balao"
    agente = obter_agente()
    modo, llm_ativo = modo_do_agente(agente)
    ui.topo_agente(modo, llm_ativo, compacto)

    # Sem créditos na API do LLM, o agente fecha para todos até o dia seguinte (agente/disjuntor.py).
    if agente.fechado:
        ui.agente_fechado(MENSAGEM_INDISPONIVEL)
        return

    historico = st.session_state.setdefault("agente_historico", [])
    area = st.container(height=400 if compacto else "content", key=f"ma-conversa-{onde}", border=False)
    pergunta = st.chat_input("Pergunte sobre os gastos da CEAPS…", max_chars=400, key=f"agente_entrada_{onde}")
    pergunta = (pergunta or st.session_state.pop("agente_sugestao", None) or "").strip()

    with area:
        if not historico and not pergunta:
            ui.boas_vindas(compacto)
            with st.container(key=f"ma-sugestoes-{onde}"):
                for i, exemplo in enumerate(EXEMPLOS[:3] if compacto else EXEMPLOS):
                    st.button(exemplo, key=f"agente_sugestao_{onde}_{i}", on_click=_sugerir, args=(exemplo,),
                              icon=":material/north_east:", width="stretch")

        for papel, conteudo in historico:
            _mensagem(papel, conteudo, compacto)

        if pergunta:
            aviso = _limite_atingido()
            if aviso:
                st.warning(aviso)
            else:
                _mensagem("usuario", pergunta, compacto)
                with st.chat_message("assistant", avatar=ui.caminho("mascote")):
                    ui.marcador("assistente")
                    espera = st.empty()
                    espera.html(ui.digitando())
                    resposta = agente.responder(pergunta)
                    espera.empty()
                    _mostrar_resposta(resposta, compacto)
                historico.extend([("usuario", pergunta), ("assistente", resposta)])

    if historico:
        st.button("Nova conversa", icon=":material/add_comment:", on_click=_nova_conversa,
                  key=f"agente_nova_{onde}", type="tertiary")


def balao():
    """Botão flutuante com o mascote; abre a conversa num painel suspenso."""
    with st.container(key="ma-balao"):
        with st.popover("Assistente"):
            conversa("balao")
