"""Painel do Mandato Aberto: ponto de entrada, navegação e balão do assistente.

Cada página fica em paginas/. As consultas são as de consultas.py; os componentes visuais, ui.py;
a conversa com o agente, chat.py.
"""
import streamlit as st

import chat
import comum
import ui

st.set_page_config(page_title="Mandato Aberto", page_icon=ui.caminho("marca"), layout="wide",
                   initial_sidebar_state="collapsed")
ui.aplicar_estilos()
_logo = ui.caminho("marca-nome-escuro" if ui.tema() == "dark" else "marca-nome-claro")
st.logo(_logo, icon_image=_logo, size="large")

PAGINAS = [
    st.Page(comum.PAGINAS["inicio"], title="Início", icon=":material/home:", default=True),
    st.Page(comum.PAGINAS["partidos"], title="Partidos", icon=":material/groups:", url_path="partidos"),
    st.Page(comum.PAGINAS["senador"], title="Senadores", icon=":material/person_search:", url_path="senador"),
    st.Page(comum.PAGINAS["dinheiro"], title="Gastos", icon=":material/payments:", url_path="gastos"),
    st.Page(comum.PAGINAS["fila"], title="Fila de verificação", icon=":material/fact_check:", url_path="fila"),
    st.Page(comum.PAGINAS["atuacao"], title="Atuação", icon=":material/account_balance:", url_path="atuacao"),
    st.Page(comum.PAGINAS["assistente"], title="Assistente", icon=":material/smart_toy:", url_path="assistente"),
    st.Page(comum.PAGINAS["privacidade"], title="Privacidade e LGPD", icon=":material/shield:",
            url_path="privacidade", visibility="hidden"),
]
atual = st.navigation(PAGINAS, position="top")
ui.botao_tema(["", *(p.url_path for p in PAGINAS if p.url_path)])

try:
    comum.datas()
    comum.opcoes()
except Exception as erro:  # noqa: BLE001
    ui.erro("Não foi possível ler os dados",
            "Verifique se o PostgreSQL está no ar (make start) e se os modelos foram publicados (make models).")
    st.caption(f"Detalhe técnico: {type(erro).__name__}")
    st.stop()

# st.stop e st.switch_page usam exceções que não herdam de Exception: passam direto por aqui.
try:
    atual.run()
except Exception as erro:  # noqa: BLE001 - uma página com falha não derruba a navegação
    st.session_state["ma_erro"] = type(erro).__name__
    ui.erro("Falha ao consultar o banco", "Verifique o PostgreSQL (make start) e os modelos (make models).")
    st.caption(f"Detalhe técnico: {type(erro).__name__}")

if atual.url_path != "privacidade":
    with st.container(key="ma-rodape-global"):
        st.page_link(comum.PAGINAS["privacidade"], label="Privacidade e LGPD", icon=":material/shield:")

if atual.url_path != "assistente":
    chat.balao()
