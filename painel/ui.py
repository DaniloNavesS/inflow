"""Design system do painel: tokens, estilos globais e componentes de apresentação.

Tudo aqui é visual. Consultas, regras e o agente ficam em consultas.py e agente/; o app.py só
monta as telas com estes componentes. Os tokens espelham docs/processo/design-system.mdx e o
tema em .streamlit/config.toml.
"""
import base64
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

ASSETS = Path(__file__).with_name("assets")

TOKENS = {
    "light": {
        "fundo": "#F5F7FB", "superficie": "#FFFFFF", "superficie-2": "#F2F5FA", "borda": "#DFE6F0",
        "borda-forte": "#C9D4E5", "texto": "#0B1426", "texto-2": "#46536B", "texto-3": "#6B7891",
        "marca": "#1846C7", "marca-forte": "#0B2A6F", "marca-suave": "#EAF0FE", "marca-texto": "#1846C7",
        "verde": "#0E9F6E", "verde-suave": "#E6F6EF", "amarelo": "#E0A800", "amarelo-suave": "#FFF6DB",
        "vermelho": "#D14343", "vermelho-suave": "#FDECEC", "sombra": "0 1px 2px rgba(11,20,38,.04), 0 8px 24px -12px rgba(11,42,111,.14)",
        "bolha-usuario": "#1846C7", "bolha-usuario-texto": "#FFFFFF",
    },
    "dark": {
        "fundo": "#070D1A", "superficie": "#0D1628", "superficie-2": "#111C33", "borda": "#1E2B45",
        "borda-forte": "#2A3A5C", "texto": "#E6ECF8", "texto-2": "#AEB9CF", "texto-3": "#8391AB",
        "marca": "#6E98FF", "marca-forte": "#C7D6FF", "marca-suave": "#13254D", "marca-texto": "#8FB0FF",
        "verde": "#34C38F", "verde-suave": "#0F2A22", "amarelo": "#F5C542", "amarelo-suave": "#2B2410",
        "vermelho": "#F06C6C", "vermelho-suave": "#2E1518", "sombra": "0 1px 2px rgba(0,0,0,.3), 0 12px 32px -16px rgba(0,0,0,.6)",
        "bolha-usuario": "#2457E0", "bolha-usuario-texto": "#FFFFFF",
    },
}


def tema():
    """'light' ou 'dark', conforme o tema ativo no navegador (Configurações do Streamlit)."""
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001 - AppTest e versões sem st.context.theme
        return "light"


def svg(nome, classe=""):
    """Imagem SVG da pasta assets como <img> com data URI (o st.html remove <svg> embutido)."""
    dados = base64.b64encode((ASSETS / f"{nome}.svg").read_bytes()).decode()
    atributo = f' class="{classe}"' if classe else ""
    return f'<img{atributo} src="data:image/svg+xml;base64,{dados}" alt="" aria-hidden="true">'


def caminho(nome):
    return str(ASSETS / f"{nome}.svg")


# ---------------------------------------------------------------- estilos globais

_CSS = """
:root { %(vars)s }

/* Base */
.stApp { background: var(--ma-fundo); }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1240px; padding-top: 2.25rem; padding-bottom: 5rem; }
[data-testid="stToolbar"] { right: .75rem; }
h1, h2, h3 { letter-spacing: -0.022em; }
[data-testid="stCaptionContainer"] { color: var(--ma-texto-2); line-height: 1.6; max-width: 880px; }
[data-testid="stCaptionContainer"] code { font-size: .8em; padding: .05em .35em; border-radius: 5px;
  background: var(--ma-superficie-2); color: var(--ma-texto-2); }

/* Sidebar */
[data-testid="stSidebar"] > div:first-child { padding-top: .25rem; }
[data-testid="stSidebarHeader"] { height: 1.5rem; min-height: 0; padding: .5rem 1rem 0; }
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { font-size: .78rem; font-weight: 560;
  letter-spacing: .04em; text-transform: uppercase; opacity: .72; }
[data-testid="stSidebar"] .stButton button { width: 100%%; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color: rgba(228,235,248,.62); }

/* Abas como navegação principal */
.stTabs [role="tablist"] { gap: .25rem; padding: .3rem; border-radius: 14px; width: fit-content; max-width: 100%%;
  background: var(--ma-superficie); border: 1px solid var(--ma-borda); box-shadow: var(--ma-sombra);
  overflow-x: auto; scrollbar-width: none; }
.stTabs [role="tablist"]::-webkit-scrollbar { display: none; }
.stTabs [data-testid="stTab"] { height: 2.5rem; padding: 0 1rem; border-radius: 10px; white-space: nowrap;
  color: var(--ma-texto-2); transition: background .18s ease, color .18s ease; }
.stTabs [data-testid="stTab"] p { font-size: .9rem; font-weight: 560; }
.stTabs [data-testid="stTab"]:hover { background: var(--ma-superficie-2); color: var(--ma-texto); }
.stTabs [data-testid="stTab"][aria-selected="true"] { background: var(--ma-marca-suave); color: var(--ma-marca-texto); }
.stTabs [data-testid="stTab"][aria-selected="true"] p { color: var(--ma-marca-texto); }
.stTabs [role="tabpanel"] { padding-top: 1.75rem; animation: ma-surgir .28s ease both; }

/* Painéis (containers com borda) */
[class*="st-key-ma-painel-"] {
  background: var(--ma-superficie); border-color: var(--ma-borda) !important; border-radius: 16px;
  box-shadow: var(--ma-sombra); }

.ma-grafico-titulo { margin: .15rem 0 -.25rem; font-size: .95rem; font-weight: 600; line-height: 1.4;
  color: var(--ma-texto); }

/* Expanders */
[data-testid="stExpander"] details { border-radius: 12px; border-color: var(--ma-borda);
  background: var(--ma-superficie); }
[data-testid="stExpander"] summary { padding-top: .7rem; padding-bottom: .7rem; }
[data-testid="stExpander"] summary p { font-weight: 560; font-size: .9rem; }
[data-testid="stExpander"] summary:hover { color: var(--ma-marca-texto); }

/* Tabelas */
[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }

/* Botões */
.stButton button, .stFormSubmitButton button { font-weight: 560; transition: transform .15s ease,
  box-shadow .15s ease, background .15s ease, border-color .15s ease; }
.stButton button:hover { transform: translateY(-1px); }
.stButton button:active { transform: translateY(0); }
.stButton button[kind="primary"] { box-shadow: 0 6px 16px -8px rgba(24,70,199,.65); }

/* Alertas */
[data-testid="stAlert"] { border-radius: 12px; }

/* ----- Componentes do Mandato Aberto ----- */
.ma-marca { display: flex; align-items: center; gap: .7rem; padding: .25rem 0 1.25rem; }
.ma-marca img { width: 38px; height: 38px; flex-shrink: 0; }
.ma-marca strong { display: block; color: #FFFFFF; font-size: 1.02rem; font-weight: 650; letter-spacing: -.01em; }
.ma-marca span { display: block; color: rgba(228,235,248,.6); font-size: .76rem; margin-top: 1px; }
.ma-rotulo-sidebar { display: flex; justify-content: space-between; align-items: center;
  margin: .25rem 0 .35rem; color: rgba(228,235,248,.92); font-size: .82rem; font-weight: 600; }
.ma-rotulo-sidebar em { font-style: normal; font-size: .72rem; font-weight: 560; padding: .12rem .5rem;
  border-radius: 99px; background: rgba(143,176,255,.18); color: #B8CCFF; }
.ma-fonte { margin-top: 1.5rem; padding-top: 1rem; border-top: 1px solid rgba(143,176,255,.16);
  font-size: .74rem; line-height: 1.55; color: rgba(228,235,248,.6); }
.ma-fonte b { color: rgba(228,235,248,.88); font-weight: 560; }

.ma-topo { display: flex; justify-content: space-between; align-items: flex-end; gap: 1.5rem;
  flex-wrap: wrap; margin-bottom: 1.75rem; }
.ma-sobrelinha { display: inline-flex; align-items: center; gap: .5rem; font-family: "Geist Mono", ui-monospace, monospace;
  font-size: .7rem; font-weight: 500; letter-spacing: .12em; text-transform: uppercase; color: var(--ma-marca-texto); }
.ma-sobrelinha::before { content: ""; width: 6px; height: 6px; border-radius: 2px; background: var(--ma-amarelo); }
.ma-topo h1 { margin: .45rem 0 .35rem; padding: 0; font-size: clamp(1.6rem, 3vw, 2.15rem); line-height: 1.15;
  font-weight: 650; color: var(--ma-texto); }
.ma-topo p { margin: 0; max-width: 640px; color: var(--ma-texto-2); font-size: .95rem; line-height: 1.6; }
.ma-status { display: flex; gap: .5rem; flex-wrap: wrap; }
.ma-chip { display: inline-flex; align-items: center; gap: .45rem; padding: .38rem .7rem; border-radius: 99px;
  background: var(--ma-superficie); border: 1px solid var(--ma-borda); font-size: .78rem; color: var(--ma-texto-2);
  white-space: nowrap; }
.ma-chip b { font-weight: 600; color: var(--ma-texto); }
.ma-chip i { width: 7px; height: 7px; border-radius: 50%%; background: var(--ma-verde);
  box-shadow: 0 0 0 3px var(--ma-verde-suave); }
.ma-chip i.ma-cinza { background: var(--ma-texto-3); box-shadow: 0 0 0 3px var(--ma-superficie-2); }

.ma-indice { display: flex; gap: .4rem; flex-wrap: wrap; margin: -.25rem 0 1.5rem; }
.ma-indice a { font-size: .8rem; padding: .3rem .7rem; border-radius: 99px; color: var(--ma-texto-2) !important;
  text-decoration: none !important; border: 1px solid var(--ma-borda); background: var(--ma-superficie);
  transition: border-color .15s ease, color .15s ease; }
.ma-indice a:hover { border-color: var(--ma-marca); color: var(--ma-marca-texto) !important; }

.ma-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; margin-bottom: 2.25rem;
  background: var(--ma-superficie); border: 1px solid var(--ma-borda); border-radius: 16px; box-shadow: var(--ma-sombra);
  overflow: hidden; }
.ma-kpi { padding: 1.15rem 1.35rem 1.2rem; border-left: 1px solid var(--ma-borda); min-width: 0; }
.ma-kpi:first-child { border-left: 0; }
.ma-kpi span { display: block; font-size: .76rem; font-weight: 560; color: var(--ma-texto-3); letter-spacing: .01em; }
.ma-kpi strong { display: block; margin: .4rem 0 .3rem; font-size: clamp(1.25rem, 2.1vw, 1.65rem); line-height: 1.1;
  font-weight: 650; color: var(--ma-texto); letter-spacing: -.025em; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ma-kpi small { display: block; font-size: .74rem; color: var(--ma-texto-3); line-height: 1.45; }
.ma-kpi.ma-destaque { background: linear-gradient(180deg, var(--ma-marca-suave), transparent 140%%); }
.ma-kpi.ma-destaque strong { color: var(--ma-marca-texto); }

.ma-secao { margin: 2.75rem 0 1rem; scroll-margin-top: 4rem; }
.ma-secao:first-child { margin-top: .25rem; }
.ma-secao h2 { margin: .4rem 0 .3rem; padding: 0; font-size: 1.32rem; line-height: 1.3; font-weight: 620;
  color: var(--ma-texto); }
.ma-secao .ma-sobrelinha { color: var(--ma-texto-3); }
.ma-secao .ma-sobrelinha::before { background: var(--ma-marca); }

.ma-vazio { display: flex; align-items: center; gap: 1rem; padding: 1.1rem 1.25rem; border-radius: 14px;
  border: 1px dashed var(--ma-borda-forte); background: var(--ma-superficie); color: var(--ma-texto-2); }
.ma-vazio img { width: 44px; height: 44px; flex-shrink: 0; }
.ma-vazio b { display: block; color: var(--ma-texto); font-weight: 600; font-size: .92rem; }
.ma-vazio span { font-size: .84rem; }
.ma-erro { border-style: solid; border-color: color-mix(in srgb, var(--ma-vermelho) 35%%, transparent);
  background: var(--ma-vermelho-suave); }

/* ----- Assistente ----- */
.ma-ag-topo { display: flex; align-items: center; gap: 1rem; padding: 1.1rem 1.25rem; margin-bottom: 1.25rem;
  border-radius: 18px; border: 1px solid var(--ma-borda); background:
  radial-gradient(120%% 140%% at 0%% 0%%, var(--ma-marca-suave) 0%%, transparent 55%%), var(--ma-superficie);
  box-shadow: var(--ma-sombra); }
.ma-ag-topo > img { width: 56px; height: 56px; flex-shrink: 0; filter: drop-shadow(0 8px 14px rgba(11,42,111,.28)); }
.ma-ag-topo h2 { margin: 0; padding: 0; font-size: 1.15rem; font-weight: 650; color: var(--ma-texto); }
.ma-ag-topo p { margin: .2rem 0 0; color: var(--ma-texto-2); font-size: .86rem; line-height: 1.5; }
.ma-ag-topo .ma-ag-info { flex: 1; min-width: 0; }
.ma-modo { display: inline-flex; align-items: center; gap: .4rem; padding: .3rem .65rem; border-radius: 99px;
  font-size: .74rem; font-weight: 560; white-space: nowrap; background: var(--ma-superficie-2); color: var(--ma-texto-2);
  border: 1px solid var(--ma-borda); }
.ma-modo i { width: 7px; height: 7px; border-radius: 50%%; background: var(--ma-texto-3); }
.ma-modo.ma-llm i { background: var(--ma-verde); box-shadow: 0 0 0 3px var(--ma-verde-suave); }

.ma-ag-boasvindas { text-align: center; padding: 2rem 1rem 1.25rem; }
.ma-ag-boasvindas img { width: 88px; height: 88px; animation: ma-flutuar 4s ease-in-out infinite; }
.ma-ag-boasvindas h3 { margin: .9rem 0 .35rem; padding: 0; font-size: 1.2rem; font-weight: 650; color: var(--ma-texto); }
.ma-ag-boasvindas p { margin: 0 auto; max-width: 520px; color: var(--ma-texto-2); font-size: .9rem; line-height: 1.6; }
.ma-ag-sugestoes-rotulo { margin: 1.25rem 0 .5rem; font-size: .75rem; font-weight: 560; letter-spacing: .06em;
  text-transform: uppercase; color: var(--ma-texto-3); text-align: center; }
.st-key-ma-sugestoes .stButton button { width: 100%%; justify-content: flex-start; text-align: left; min-height: 3rem;
  padding: .6rem .9rem; border-radius: 12px; background: var(--ma-superficie); border-color: var(--ma-borda);
  color: var(--ma-texto-2); font-weight: 500; }
.st-key-ma-sugestoes .stButton button:hover { border-color: var(--ma-marca); color: var(--ma-marca-texto);
  background: var(--ma-marca-suave); }
.st-key-ma-sugestoes .stButton button p { font-size: .86rem; }

[data-testid="stChatMessage"] { gap: .75rem; padding: 0; margin: 0 0 1.1rem; background: transparent;
  animation: ma-surgir .3s ease both; }
[data-testid="stChatMessage"] [data-testid="stChatMessageContent"] { min-width: 0; }
[data-testid="stChatMessage"]:has(.ma-msg-assistente) [data-testid="stChatMessageContent"] {
  padding: .9rem 1.1rem; border-radius: 4px 16px 16px 16px; background: var(--ma-superficie);
  border: 1px solid var(--ma-borda); box-shadow: var(--ma-sombra); }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) { flex-direction: row-reverse; }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] {
  flex: 0 1 auto; max-width: min(78%%, 640px); margin-left: auto; padding: .7rem 1rem;
  border-radius: 16px 4px 16px 16px; background: var(--ma-bolha-usuario); }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] p {
  color: var(--ma-bolha-usuario-texto); margin: 0; }
[data-testid="stChatMessage"] img { border-radius: 10px; }
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > .ma-msg-usuario),
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > .ma-msg-assistente) { display: none; }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] p { line-height: 1.5; }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
[data-testid="stChatMessageContent"] ul, [data-testid="stChatMessageContent"] ol { padding-left: 1.2rem; }
[data-testid="stChatMessageContent"] li { margin: .2rem 0; }
[data-testid="stChatMessageContent"] [data-testid="stExpander"] details { background: var(--ma-superficie-2);
  border-color: transparent; }
.ma-msg-meta { display: flex; flex-wrap: wrap; gap: .4rem .8rem; align-items: center; margin-top: .6rem;
  padding-top: .6rem; border-top: 1px solid var(--ma-borda); font-size: .74rem; color: var(--ma-texto-3); }
.ma-msg-meta b { font-weight: 560; color: var(--ma-texto-2); }
.ma-msg-meta .ma-ok { color: var(--ma-verde); font-weight: 560; }

.ma-digitando { display: flex; align-items: center; gap: .7rem; color: var(--ma-texto-2); font-size: .86rem; }
.ma-digitando img { width: 30px; height: 30px; }
.ma-digitando img { animation: ma-pensar 1.4s ease-in-out infinite; }
.ma-pontos { display: inline-flex; gap: 4px; }
.ma-pontos i { width: 6px; height: 6px; border-radius: 50%%; background: var(--ma-marca); opacity: .35;
  animation: ma-ponto 1.2s ease-in-out infinite; }
.ma-pontos i:nth-child(2) { animation-delay: .15s; }
.ma-pontos i:nth-child(3) { animation-delay: .3s; }

.ma-fechado { display: flex; gap: 1.25rem; align-items: center; padding: 1.5rem; border-radius: 18px;
  border: 1px solid var(--ma-borda); background: var(--ma-superficie); }
.ma-fechado img { width: 72px; height: 72px; flex-shrink: 0; opacity: .9; }
.ma-fechado b { display: block; font-size: 1rem; color: var(--ma-texto); margin-bottom: .25rem; }
.ma-fechado span { color: var(--ma-texto-2); font-size: .9rem; line-height: 1.55; }

[data-testid="stChatInput"] { border-radius: 16px; box-shadow: var(--ma-sombra); }
[data-testid="stChatInput"] textarea { font-size: .95rem; }
[data-testid="stChatInputSubmitButton"] { border-radius: 11px; background: var(--ma-marca); color: #fff; }
[data-testid="stChatInputSubmitButton"]:disabled { background: var(--ma-superficie-2); color: var(--ma-texto-3); }

@keyframes ma-surgir { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }
@keyframes ma-flutuar { 0%%, 100%% { transform: translateY(0); } 50%% { transform: translateY(-5px); } }
@keyframes ma-pensar { 0%%, 100%% { transform: translateY(0) rotate(0); } 30%% { transform: translateY(-2px) rotate(-4deg); } 60%% { transform: translateY(0) rotate(3deg); } }
@keyframes ma-ponto { 0%%, 80%%, 100%% { opacity: .3; transform: translateY(0); } 40%% { opacity: 1; transform: translateY(-3px); } }

/* Responsivo */
@media (max-width: 900px) {
  .ma-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ma-kpi:nth-child(3) { border-left: 0; }
  .ma-kpi:nth-child(n+3) { border-top: 1px solid var(--ma-borda); }
}
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] { padding-left: 1rem; padding-right: 1rem; padding-top: 1.25rem; }
  .ma-topo { margin-bottom: 1.25rem; }
  .ma-kpi { padding: .95rem 1rem; }
  .ma-kpi strong { font-size: 1.3rem; }
  .ma-secao { margin-top: 2.1rem; }
  .ma-secao h2 { font-size: 1.15rem; }
  .stTabs [data-baseweb="tab"] { padding: 0 .75rem; }
  .ma-ag-topo { flex-wrap: wrap; padding: 1rem; }
  .ma-ag-topo > img { width: 44px; height: 44px; }
  .ma-fechado { flex-direction: column; text-align: center; }
  [data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] { max-width: 88%%; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
"""


def aplicar_estilos():
    t = TOKENS[tema()]
    variaveis = " ".join(f"--ma-{k}: {v};" for k, v in t.items())
    st.html(f"<style>{_CSS % {'vars': variaveis}}</style>")


# ---------------------------------------------------------------- formatação (padrão brasileiro)

def _br(texto):
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def moeda(valor, casas=2):
    return "—" if pd.isna(valor) else "R$ " + _br(f"{valor:,.{casas}f}")


def moeda_curta(valor):
    if pd.isna(valor):
        return "—"
    for limite, sufixo in ((1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if abs(valor) >= limite:
            return f"R$ {_br(f'{valor / limite:,.1f}')} {sufixo}"
    return moeda(valor)


def inteiro(valor):
    return "—" if pd.isna(valor) else _br(f"{int(valor):,}")


def percentual(valor):
    return "—" if pd.isna(valor) else _br(f"{valor:.1f}") + "%"


_SIGLAS = {"uf": "UF", "id": "ID", "dsf": "DSF", "cpf": "CPF", "cnpj": "CNPJ", "pct": "%", "qtd": "Qtd."}


def rotulo_coluna(nome):
    """'media_pares_uf' -> 'Media pares UF': rótulo legível só para exibição."""
    palavras = [_SIGLAS.get(p, p) for p in str(nome).split("_")]
    texto = " ".join(palavras)
    return texto[:1].upper() + texto[1:]


def tabela(df, moeda_cols=(), percentual_cols=(), altura=None):
    """Tabela com rótulos legíveis e números no padrão brasileiro (só apresentação)."""
    exibicao = df.rename(columns=rotulo_coluna)
    formatos = {rotulo_coluna(c): moeda for c in moeda_cols if c in df}
    formatos.update({rotulo_coluna(c): percentual for c in percentual_cols if c in df})
    opcoes = {"width": "stretch", "hide_index": True}
    if altura is None and len(df) > 12:
        altura = 420
    if altura:
        opcoes["height"] = altura
    st.dataframe(exibicao.style.format(formatos, na_rep="—"), **opcoes)


# ---------------------------------------------------------------- gráficos

def estilizar(fig, altura=None):
    """Acabamento comum dos gráficos Plotly (o tema do Streamlit cuida de cores e modo escuro)."""
    t = TOKENS[tema()]
    fig.update_layout(
        separators=",.",
        font={"family": "Geist, system-ui, sans-serif", "size": 12.5},
        title={"font": {"size": 14.5, "weight": 600}, "x": 0, "xanchor": "left", "y": .98, "yanchor": "top"},
        margin={"l": 8, "r": 16, "t": 8, "b": 8, "autoexpand": True},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "xanchor": "left",
                "title": {"font": {"size": 12}}, "font": {"size": 12}},
        hoverlabel={"bgcolor": t["superficie"], "bordercolor": t["borda-forte"],
                    "font": {"family": "Geist, system-ui, sans-serif", "color": t["texto"], "size": 12.5}},
        bargap=.32, barcornerradius=5, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(gridcolor=t["borda"], zeroline=False, ticks="", title_font={"size": 12})
    fig.update_yaxes(gridcolor=t["borda"], zeroline=False, ticks="", title_font={"size": 12})
    if altura:
        fig.update_layout(height=altura)
    return fig


def grafico(fig):
    """Título fora do Plotly (em HTML, quebra linha no celular); a legenda abre espaço sozinha."""
    titulo = fig.layout.title.text
    if titulo:
        st.html(f'<div class="ma-grafico-titulo">{escape(titulo)}</div>')
        fig.update_layout(title=None)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False,
                                                  "modeBarButtonsToRemove": ["lasso2d", "select2d"]})


# ---------------------------------------------------------------- componentes

def marca_sidebar():
    st.html(
        f'<div class="ma-marca">{svg("marca")}<div><strong>Mandato Aberto</strong>'
        '<span>Transparência dos gastos do Senado</span></div></div>'
    )


def rotulo_sidebar(texto, ativos=0):
    selo = f"<em>{ativos} ativo{'s' if ativos != 1 else ''}</em>" if ativos else ""
    st.html(f'<div class="ma-rotulo-sidebar"><span>{escape(texto)}</span>{selo}</div>')


def fonte_sidebar(coleta, modelos):
    st.html(
        '<div class="ma-fonte"><b>Fonte</b><br>Dados abertos do Senado Federal (CEAPS, comissões, '
        'gabinetes e Diário do Senado).<br><br>'
        f'<b>Coleta</b> {escape(coleta)}<br><b>Modelos</b> {escape(modelos)}</div>'
    )


def topo(coleta, modelos, coleta_ok=True):
    ponto = "" if coleta_ok else ' class="ma-cinza"'
    st.html(
        '<div class="ma-topo"><div>'
        '<span class="ma-sobrelinha">Painel · Senado Federal</span>'
        '<h1>Gastos e atuação parlamentar</h1>'
        '<p>Cada gasto da cota parlamentar (CEAPS) comparado aos pares de partido e UF, com o contexto '
        'de comissões, gabinete e presença. Um indicador para priorizar a verificação, não uma acusação.</p>'
        '</div><div class="ma-status">'
        f'<span class="ma-chip"><i{ponto}></i>Coleta <b>{escape(coleta)}</b></span>'
        f'<span class="ma-chip"><i></i>Modelos <b>{escape(modelos)}</b></span>'
        '</div></div>'
    )


def indice(itens):
    links = "".join(f'<a href="#{ancora}" target="_self">{escape(texto)}</a>' for ancora, texto in itens)
    st.html(f'<nav class="ma-indice" aria-label="Seções desta aba">{links}</nav>')


def kpis(itens):
    """itens: (rótulo, valor, nota, destaque)."""
    celulas = "".join(
        f'<div class="ma-kpi{" ma-destaque" if destaque else ""}"><span>{escape(rotulo)}</span>'
        f'<strong>{escape(valor)}</strong><small>{escape(nota)}</small></div>'
        for rotulo, valor, nota, destaque in itens
    )
    st.html(f'<section class="ma-kpis" aria-label="Indicadores do recorte">{celulas}</section>')


def secao(sobrelinha, titulo, ancora=None):
    ident = f' id="{ancora}"' if ancora else ""
    st.html(
        f'<div class="ma-secao"{ident}><span class="ma-sobrelinha">{escape(sobrelinha)}</span>'
        f'<h2>{escape(titulo)}</h2></div>'
    )


def vazio(titulo="Nada para mostrar neste recorte",
          texto="Nenhum lançamento atende aos filtros escolhidos. Amplie o recorte na barra lateral."):
    st.html(f'<div class="ma-vazio">{svg("mascote-pensando")}<div><b>{escape(titulo)}</b>'
            f'<span>{escape(texto)}</span></div></div>')


def erro(titulo, texto):
    st.html(f'<div class="ma-vazio ma-erro">{svg("mascote-indisponivel")}<div><b>{escape(titulo)}</b>'
            f'<span>{escape(texto)}</span></div></div>')


# ---------------------------------------------------------------- assistente

def topo_agente(modo, llm_ativo):
    classe = "ma-modo ma-llm" if llm_ativo else "ma-modo"
    st.html(
        f'<div class="ma-ag-topo">{svg("mascote")}<div class="ma-ag-info"><h2>Assistente do Mandato Aberto</h2>'
        '<p>Responde em linguagem natural sobre os gastos da CEAPS, usando só as consultas da plataforma, e '
        'confere cada resposta antes de mostrar. Não acusa ninguém, não opina sobre política e não fornece '
        'dados pessoais. Os filtros da barra lateral não se aplicam aqui.</p></div>'
        f'<span class="{classe}"><i></i>{escape(modo)}</span></div>'
    )


def boas_vindas():
    st.html(
        f'<div class="ma-ag-boasvindas">{svg("mascote")}<h3>Pergunte sobre os gastos do Senado</h3>'
        '<p>Posso mostrar a fila de verificação, as categorias e os fornecedores que concentram o gasto, '
        'comparar um senador com os pares e explicar como cada número é calculado.</p></div>'
        '<div class="ma-ag-sugestoes-rotulo">Comece por uma destas</div>'
    )


def digitando():
    return (f'<div class="ma-digitando">{svg("mascote-pensando")}<span>Consultando os dados e conferindo a '
            'resposta</span><span class="ma-pontos"><i></i><i></i><i></i></span></div>')


def marcador(papel):
    """Marca invisível que permite estilizar o balão do usuário e o do assistente."""
    st.html(f'<span class="ma-msg-{papel}"></span>')


def meta_resposta(modo, verificada, aviso=None):
    partes = [f"<span>Modo <b>{escape(modo)}</b></span>"]
    if verificada is not None:
        partes.append('<span class="ma-ok">✓ Checagens aprovadas</span>' if verificada
                      else "<span>Checagens com ressalvas</span>")
    if aviso:
        partes.append(f"<span>{escape(aviso)}</span>")
    st.html(f'<div class="ma-msg-meta">{"".join(partes)}</div>')


def agente_fechado(mensagem):
    st.html(f'<div class="ma-fechado">{svg("mascote-indisponivel")}<div><b>Assistente em pausa</b>'
            f'<span>{escape(mensagem)}</span></div></div>')
