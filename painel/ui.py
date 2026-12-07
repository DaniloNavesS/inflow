"""Design system do painel: tokens, estilos globais e componentes de apresentação.

Tudo aqui é visual. Consultas e regras ficam em consultas.py e agente/; as páginas em paginas/
montam as telas com estes componentes. Os tokens estão documentados em
docs/processo/design-system.mdx e o tema base em .streamlit/config.toml.
"""
import base64
import json
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

ASSETS = Path(__file__).with_name("assets")

TOKENS = {
    "light": {
        "fundo": "#F6F7FA", "superficie": "#FFFFFF", "superficie-2": "#F1F4F9", "borda": "#E2E7EF",
        "borda-forte": "#CBD4E2", "texto": "#0B1426", "texto-2": "#4A566C", "texto-3": "#717D94",
        "marca": "#1846C7", "marca-forte": "#0B2A6F", "marca-suave": "#EAF0FE", "marca-texto": "#1846C7",
        "barra": "#1846C7", "barra-apagada": "#C9D6F5",
        "verde": "#0E9F6E", "verde-suave": "#E6F6EF", "amarelo": "#D99A00", "amarelo-suave": "#FFF6DB",
        "vermelho": "#D14343", "vermelho-suave": "#FDECEC",
        "sombra": "0 1px 2px rgba(11,20,38,.05)", "sombra-alta": "0 24px 60px -20px rgba(11,20,38,.35)",
        "bolha-usuario": "#1846C7", "bolha-usuario-texto": "#FFFFFF", "hero": "#0A1F52",
    },
    "dark": {
        "fundo": "#0A0F1A", "superficie": "#111827", "superficie-2": "#162033", "borda": "#1F2A3E",
        "borda-forte": "#2C3A55", "texto": "#E8EDF6", "texto-2": "#A9B4C8", "texto-3": "#7E8AA2",
        "marca": "#7EA2FF", "marca-forte": "#C7D6FF", "marca-suave": "#16264A", "marca-texto": "#9AB6FF",
        "barra": "#6E98FF", "barra-apagada": "#24365E",
        "verde": "#34C38F", "verde-suave": "#0F2A22", "amarelo": "#F5C542", "amarelo-suave": "#2B2410",
        "vermelho": "#F06C6C", "vermelho-suave": "#2E1518",
        "sombra": "0 1px 2px rgba(0,0,0,.35)", "sombra-alta": "0 24px 60px -20px rgba(0,0,0,.8)",
        "bolha-usuario": "#2D5BE3", "bolha-usuario-texto": "#FFFFFF", "hero": "#0D1A3A",
    },
}


def tema():
    """'light' ou 'dark': o tema ativo no navegador (escolhido no botão de tema ou pelo sistema)."""
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001 - AppTest e versões sem st.context.theme
        return "light"


def grupo(nome):
    """Rótulo de partido ou UF para exibição ('S/Partido' vira 'Sem partido')."""
    return "Sem partido" if str(nome).strip().upper() in ("S/PARTIDO", "S/PART") else str(nome)


def cor(nome):
    return TOKENS[tema()][nome]


def _data_uri(nome):
    return "data:image/svg+xml;base64," + base64.b64encode((ASSETS / f"{nome}.svg").read_bytes()).decode()


def svg(nome, classe=""):
    """SVG da pasta assets como <img> (o st.html remove <svg> embutido)."""
    atributo = f' class="{classe}"' if classe else ""
    return f'<img{atributo} src="{_data_uri(nome)}" alt="" aria-hidden="true">'


def caminho(nome):
    return str(ASSETS / f"{nome}.svg")


# ---------------------------------------------------------------- estilos globais

_CSS = """
:root { %(vars)s }

/* ---------- Base ---------- */
.stApp { background: var(--ma-fundo); }
[data-testid="stMainBlockContainer"] { max-width: 1200px; padding: 5.25rem 2.5rem 7rem; }
h1, h2, h3 { letter-spacing: -0.02em; }
[data-testid="stCaptionContainer"] { color: var(--ma-texto-3); line-height: 1.55; }
[data-testid="stCaptionContainer"] code { font-size: .82em; padding: .05em .35em; border-radius: 5px;
  background: var(--ma-superficie-2); color: var(--ma-texto-2); }

/* ---------- Cabeçalho do app e navegação ---------- */
[data-testid="stHeader"] { background: color-mix(in srgb, var(--ma-fundo) 86%%, transparent);
  backdrop-filter: saturate(150%%) blur(14px); border-bottom: 1px solid var(--ma-borda); }
[data-testid="stHeader"] a { text-decoration: none; }

/* Botão de tema, fixo à direita do cabeçalho */
.st-key-ma-tema { position: fixed !important; top: 11px; right: 18px; z-index: 1000001; width: 176px !important; }
.st-key-ma-tema iframe { display: block; color-scheme: normal; }

/* ---------- Página ---------- */
.ma-pagina { margin: .5rem 0 2rem; }
.ma-pagina h1 { margin: 0; padding: 0; font-size: clamp(1.65rem, 2.6vw, 2.1rem); font-weight: 650;
  line-height: 1.15; color: var(--ma-texto); }
.ma-pagina p { margin: .55rem 0 0; max-width: 720px; color: var(--ma-texto-2); font-size: 1rem; line-height: 1.6; }
.ma-meta { display: inline-flex; align-items: center; gap: .45rem; margin-top: .9rem; font-size: .8rem;
  color: var(--ma-texto-3); }
.ma-meta i { width: 7px; height: 7px; border-radius: 50%%; background: var(--ma-verde); }

.ma-secao { display: flex; justify-content: space-between; align-items: baseline; gap: 1rem; flex-wrap: wrap;
  margin: 2.75rem 0 .9rem; scroll-margin-top: 5rem; }
.ma-secao h2 { margin: 0; padding: 0; font-size: 1.2rem; font-weight: 630; color: var(--ma-texto); }
.ma-secao span { font-size: .85rem; color: var(--ma-texto-3); }
.ma-secao.ma-primeira { margin-top: .5rem; }

/* ---------- Indicadores ---------- */
.ma-kpis { display: grid; grid-template-columns: repeat(var(--n, 4), minmax(0, 1fr)); gap: 0;
  border-top: 1px solid var(--ma-borda); border-bottom: 1px solid var(--ma-borda); }
.ma-kpi { padding: 1.1rem 1.25rem 1.15rem 0; min-width: 0; }
.ma-kpi + .ma-kpi { padding-left: 1.25rem; border-left: 1px solid var(--ma-borda); }
.ma-kpi span { display: block; font-size: .8rem; color: var(--ma-texto-3); }
.ma-kpi strong { display: block; margin: .35rem 0 .2rem; font-size: clamp(1.35rem, 2.2vw, 1.75rem); line-height: 1.1;
  font-weight: 650; color: var(--ma-texto); letter-spacing: -.025em; font-variant-numeric: tabular-nums;
  white-space: nowrap; }
.ma-kpi small { display: block; font-size: .78rem; color: var(--ma-texto-3); line-height: 1.4; }

/* ---------- Ranking (lista com barra proporcional) ---------- */
.ma-ranking { list-style: none; margin: 0; padding: 0; }
.ma-ranking li { border-top: 1px solid var(--ma-borda); }
.ma-ranking li:last-child { border-bottom: 1px solid var(--ma-borda); }
.ma-ranking a, .ma-ranking .ma-linha { display: grid; grid-template-columns: 1.6rem minmax(0, 1fr) auto;
  align-items: center; gap: .3rem .75rem; padding: .7rem .4rem; color: inherit !important;
  text-decoration: none !important; border-radius: 8px; transition: background .15s ease; }
.ma-ranking a:hover { background: var(--ma-superficie-2); }
.ma-ranking .ma-pos { font-size: .8rem; color: var(--ma-texto-3); font-variant-numeric: tabular-nums; }
.ma-ranking .ma-nome { min-width: 0; }
.ma-ranking .ma-nome b { display: block; font-weight: 580; font-size: .93rem; color: var(--ma-texto);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ma-ranking .ma-nome small { display: block; font-size: .78rem; color: var(--ma-texto-3); }
.ma-ranking .ma-valor { font-weight: 600; font-size: .93rem; color: var(--ma-texto); font-variant-numeric: tabular-nums;
  text-align: right; white-space: nowrap; }
.ma-ranking .ma-trilho { grid-column: 2 / 4; height: 4px; border-radius: 4px; background: var(--ma-superficie-2);
  overflow: hidden; }
.ma-ranking .ma-trilho i { display: block; height: 100%%; border-radius: 4px; background: var(--ma-barra); }

/* ---------- Home ---------- */
.ma-hero { position: relative; overflow: hidden; margin: -.25rem 0 0; padding: 2.75rem 2.75rem 4.25rem;
  border-radius: 20px; color: #E8EDF6; background:
  radial-gradient(70%% 120%% at 100%% 0%%, rgba(46,98,234,.55), transparent 60%%), var(--ma-hero); }
.ma-hero h1 { margin: 0; padding: 0; max-width: 640px; color: #FFFFFF; font-size: clamp(1.9rem, 3.6vw, 2.75rem);
  font-weight: 650; line-height: 1.08; letter-spacing: -.035em; }
.ma-hero p { margin: .9rem 0 0; max-width: 560px; color: rgba(232,237,246,.8); font-size: 1.02rem; line-height: 1.6; }
.ma-hero img { position: absolute; right: 2.75rem; bottom: -14px; width: 168px; height: 168px;
  filter: drop-shadow(0 24px 30px rgba(0,0,0,.35)); }
.st-key-ma-acoes { margin: -2.4rem 1.5rem 0; padding: 1rem 1.25rem; position: relative; z-index: 2;
  background: var(--ma-superficie); border: 1px solid var(--ma-borda); border-radius: 16px;
  box-shadow: var(--ma-sombra-alta); }
.st-key-ma-acoes [data-testid="stWidgetLabel"] p { font-weight: 560; color: var(--ma-texto-2); font-size: .85rem; }
.ma-atalhos { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 2.5rem; }
.ma-atalhos a { display: flex; gap: .9rem; align-items: flex-start; padding: 1rem .4rem; border-top: 1px solid var(--ma-borda);
  color: inherit !important; text-decoration: none !important; border-radius: 8px; transition: background .15s ease; }
.ma-atalhos a:hover { background: var(--ma-superficie-2); }
.ma-atalhos .ma-icone { display: grid; place-items: center; width: 2.25rem; height: 2.25rem; flex-shrink: 0;
  border-radius: 10px; background: var(--ma-marca-suave); color: var(--ma-marca-texto); font-weight: 650; font-size: .8rem; }
.ma-atalhos b { display: block; font-weight: 600; font-size: .95rem; color: var(--ma-texto); }
.ma-atalhos small { display: block; margin-top: .15rem; font-size: .85rem; color: var(--ma-texto-2); line-height: 1.5; }
.ma-rodape { margin-top: 3.5rem; padding-top: 1.25rem; border-top: 1px solid var(--ma-borda); font-size: .8rem;
  color: var(--ma-texto-3); line-height: 1.6; }

/* ---------- Superfícies e controles ---------- */
[class*="st-key-ma-painel-"] { background: var(--ma-superficie); border: 1px solid var(--ma-borda) !important;
  border-radius: 14px; box-shadow: var(--ma-sombra); }
.ma-grafico-titulo { margin: .1rem 0 -.3rem; font-size: .92rem; font-weight: 600; color: var(--ma-texto); }
.ma-dica { font-size: .82rem; color: var(--ma-texto-3); margin: .1rem 0 .5rem; }
[data-testid="stExpander"] details { border-radius: 12px; border-color: var(--ma-borda); background: transparent; }
[data-testid="stExpander"] summary p { font-weight: 540; font-size: .88rem; color: var(--ma-texto-2); }
[data-testid="stExpander"] summary:hover p { color: var(--ma-marca-texto); }
[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }
.stButton button { font-weight: 560; }
[data-testid="stAlert"] { border-radius: 12px; }

.ma-vazio { display: flex; align-items: center; gap: 1rem; padding: 1.1rem 1.25rem; border-radius: 14px;
  border: 1px dashed var(--ma-borda-forte); color: var(--ma-texto-2); }
.ma-vazio img { width: 44px; height: 44px; flex-shrink: 0; }
.ma-vazio b { display: block; color: var(--ma-texto); font-weight: 600; font-size: .92rem; }
.ma-vazio span { font-size: .85rem; }
.ma-erro { border-style: solid; border-color: color-mix(in srgb, var(--ma-vermelho) 35%%, transparent);
  background: var(--ma-vermelho-suave); }

.ma-aviso-chat { margin: -.1rem 0 .75rem; padding: .4rem .65rem; border-radius: 9px; background: var(--ma-amarelo-suave);
  color: var(--ma-texto-2); font-size: .78rem; line-height: 1.45; }
.st-key-ma-rodape-global { margin-top: 2.5rem; padding-top: .75rem; border-top: 1px solid var(--ma-borda); }
.st-key-ma-rodape-global a p { font-size: .82rem; color: var(--ma-texto-3); }

/* ---------- Resumo por IA ---------- */
.ma-resumo-ia { display: flex; gap: .9rem; align-items: flex-start; margin: .25rem 0 1rem; padding: 1rem 1.1rem;
  border-radius: 14px; border: 1px solid var(--ma-borda); background: var(--ma-superficie); box-shadow: var(--ma-sombra); }
.ma-resumo-ia > img { width: 40px; height: 40px; flex-shrink: 0; }
.ma-resumo-ia p { margin: 0 0 .6rem; color: var(--ma-texto); font-size: .93rem; line-height: 1.6; }
.ma-resumo-ia .ma-aviso-ia { padding: .45rem .7rem; border-radius: 9px; background: var(--ma-amarelo-suave);
  color: var(--ma-texto-2); font-size: .8rem; line-height: 1.45; }
.ma-resumo-ia b { display: block; margin-top: .4rem; font-size: .8rem; font-weight: 600; color: var(--ma-texto-2); }
.ma-resumo-ia ul { margin: .3rem 0 0; padding-left: 1.1rem; font-size: .82rem; color: var(--ma-texto-2); }
.ma-resumo-ia a { color: var(--ma-marca-texto); }
.ma-temas { display: flex; flex-wrap: wrap; gap: .35rem; margin-bottom: .4rem; }
.ma-temas span { padding: .15rem .55rem; border-radius: 99px; background: var(--ma-marca-suave);
  color: var(--ma-marca-texto); font-size: .76rem; font-weight: 560; }

/* ---------- Perfil do senador ---------- */
.ma-perfil { display: flex; align-items: center; gap: 1rem; margin: 1.25rem 0 1.5rem; }
.ma-perfil .ma-iniciais { display: grid; place-items: center; width: 56px; height: 56px; border-radius: 16px;
  background: var(--ma-marca-suave); color: var(--ma-marca-texto); font-weight: 650; font-size: 1.15rem; flex-shrink: 0; }
.ma-perfil h2 { margin: 0; padding: 0; font-size: 1.5rem; font-weight: 650; color: var(--ma-texto); }
.ma-perfil span { font-size: .9rem; color: var(--ma-texto-2); }

/* ---------- Assistente ---------- */
.ma-ag-topo { display: flex; align-items: center; gap: .75rem; margin-bottom: .5rem; }
.ma-ag-topo img { width: 42px; height: 42px; flex-shrink: 0; }
.ma-ag-topo b { display: block; font-size: 1rem; font-weight: 640; color: var(--ma-texto); }
.ma-ag-topo small { display: inline-flex; align-items: center; gap: .35rem; font-size: .78rem; color: var(--ma-texto-3); }
.ma-ag-topo small i { width: 6px; height: 6px; border-radius: 50%%; background: var(--ma-texto-3); }
.ma-ag-topo small i.ma-llm { background: var(--ma-verde); }
.ma-ag-pagina .ma-ag-topo { margin-bottom: 1.25rem; }
.ma-ag-pagina .ma-ag-topo img { width: 56px; height: 56px; }
.ma-ag-pagina .ma-ag-topo b { font-size: 1.4rem; }
.ma-ag-boasvindas { padding: .35rem 0 .75rem; }
.ma-ag-boasvindas h3 { margin: 0 0 .3rem; padding: 0; font-size: 1rem; font-weight: 620; color: var(--ma-texto); }
.ma-ag-boasvindas p { margin: 0; color: var(--ma-texto-2); font-size: .87rem; line-height: 1.55; }
[class*="st-key-ma-sugestoes-"] .stButton button { justify-content: flex-start; text-align: left; min-height: 2.5rem;
  padding: .45rem .8rem; border-radius: 10px; background: transparent; border-color: var(--ma-borda);
  color: var(--ma-texto-2); font-weight: 480; }
[class*="st-key-ma-sugestoes-"] .stButton button:hover { border-color: var(--ma-marca); color: var(--ma-marca-texto);
  background: var(--ma-marca-suave); }
[class*="st-key-ma-sugestoes-"] .stButton button p { font-size: .85rem; text-align: left; }
[class*="st-key-ma-sugestoes-"] .stButton button > div { justify-content: flex-start; }
[class*="st-key-ma-sugestoes-"] { gap: .45rem; }

[data-testid="stChatMessage"] { gap: .6rem; padding: 0; margin: 0 0 .9rem; background: transparent;
  animation: ma-surgir .25s ease both; }
[data-testid="stChatMessage"] [data-testid="stChatMessageContent"] { min-width: 0; }
[data-testid="stChatMessage"]:has(.ma-msg-assistente) [data-testid="stChatMessageContent"] {
  padding: .75rem .95rem; border-radius: 4px 14px 14px 14px; background: var(--ma-superficie);
  border: 1px solid var(--ma-borda); }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) { flex-direction: row-reverse; }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] {
  flex: 0 1 auto; max-width: min(82%%, 620px); margin-left: auto; padding: .6rem .9rem;
  border-radius: 14px 4px 14px 14px; background: var(--ma-bolha-usuario); }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] p {
  color: var(--ma-bolha-usuario-texto); margin: 0; line-height: 1.5; }
[data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > .ma-msg-usuario),
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > .ma-msg-assistente) { display: none; }
[data-testid="stChatMessageContent"] ul, [data-testid="stChatMessageContent"] ol { padding-left: 1.1rem; }
[data-testid="stChatMessageContent"] li { margin: .15rem 0; }
[data-testid="stChatMessageContent"] p, [data-testid="stChatMessageContent"] li { font-size: .9rem; }
.ma-msg-meta { display: flex; flex-wrap: wrap; gap: .3rem .7rem; align-items: center; margin-top: .5rem;
  padding-top: .5rem; border-top: 1px solid var(--ma-borda); font-size: .74rem; color: var(--ma-texto-3); }
.ma-msg-meta b { font-weight: 560; color: var(--ma-texto-2); }
.ma-msg-meta .ma-ok { color: var(--ma-verde); font-weight: 560; }
.ma-digitando { display: flex; align-items: center; gap: .6rem; color: var(--ma-texto-2); font-size: .86rem; }
.ma-digitando img { width: 28px; height: 28px; animation: ma-pensar 1.4s ease-in-out infinite; }
.ma-pontos { display: inline-flex; gap: 4px; }
.ma-pontos i { width: 6px; height: 6px; border-radius: 50%%; background: var(--ma-marca); opacity: .35;
  animation: ma-ponto 1.2s ease-in-out infinite; }
.ma-pontos i:nth-child(2) { animation-delay: .15s; }
.ma-pontos i:nth-child(3) { animation-delay: .3s; }
.ma-fechado { display: flex; gap: 1rem; align-items: center; padding: 1rem; border-radius: 14px;
  border: 1px solid var(--ma-borda); }
.ma-fechado img { width: 56px; height: 56px; flex-shrink: 0; }
.ma-fechado b { display: block; color: var(--ma-texto); margin-bottom: .2rem; }
.ma-fechado span { color: var(--ma-texto-2); font-size: .88rem; line-height: 1.5; }
[data-testid="stChatInput"] { border-radius: 14px; }
[data-testid="stChatInputSubmitButton"] { border-radius: 10px; background: var(--ma-marca); color: #fff; }
[data-testid="stChatInputSubmitButton"]:disabled { background: var(--ma-superficie-2); color: var(--ma-texto-3); }

/* ---------- Balão flutuante do assistente ---------- */
.st-key-ma-balao { position: fixed !important; right: 28px; bottom: 28px; z-index: 999990; width: auto !important; }
.st-key-ma-balao button {
  width: 68px !important; height: 68px; min-height: 0; padding: 0; border-radius: 22px; border: 0;
  background: var(--ma-marca) url("%(mascote)s") center 58%% / 54px 54px no-repeat !important;
  box-shadow: 0 14px 32px -10px rgba(24,70,199,.65), 0 0 0 4px color-mix(in srgb, var(--ma-marca) 18%%, transparent);
  transition: transform .18s ease, box-shadow .18s ease; }
.st-key-ma-balao button:hover { transform: translateY(-3px) scale(1.03); }
.st-key-ma-balao button > * { opacity: 0; }
.st-key-ma-balao::before { content: "Pergunte ao assistente"; position: absolute; right: 80px; top: 50%%;
  transform: translateY(-50%%); padding: .45rem .75rem; border-radius: 10px; white-space: nowrap;
  background: var(--ma-superficie); border: 1px solid var(--ma-borda); box-shadow: var(--ma-sombra-alta);
  font-size: .82rem; font-weight: 560; color: var(--ma-texto); pointer-events: none;
  animation: ma-dica 7s ease 1s both; }
.st-key-ma-balao:has(button[aria-expanded="true"])::before { display: none; }
[data-testid="stPopoverBody"]:has(.st-key-ma-conversa-balao) { width: min(420px, calc(100vw - 32px)) !important;
  max-width: none !important; padding: 1rem 1rem .75rem; border-radius: 18px; box-shadow: var(--ma-sombra-alta); }

@keyframes ma-surgir { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }
@keyframes ma-pensar { 0%%, 100%% { transform: translateY(0) rotate(0); } 30%% { transform: translateY(-2px) rotate(-5deg); }
  60%% { transform: translateY(0) rotate(4deg); } }
@keyframes ma-ponto { 0%%, 80%%, 100%% { opacity: .3; transform: translateY(0); } 40%% { opacity: 1; transform: translateY(-3px); } }
@keyframes ma-dica { 0%% { opacity: 0; transform: translate(6px, -50%%); } 8%%, 80%% { opacity: 1; transform: translate(0, -50%%); }
  100%% { opacity: 0; transform: translate(0, -50%%); } }

/* ---------- Responsivo ---------- */
@media (max-width: 900px) {
  .ma-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ma-kpi:nth-child(odd) { padding-left: 0; border-left: 0; }
  .ma-kpi:nth-child(n+3) { border-top: 1px solid var(--ma-borda); }
  .ma-hero img { width: 120px; height: 120px; right: 1.25rem; opacity: .9; }
}
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] { padding: 4.5rem 1rem 7rem; }
  .ma-hero { padding: 1.75rem 1.25rem 6.5rem; border-radius: 16px; }
  .ma-hero img { width: 96px; height: 96px; right: 1rem; bottom: -8px; }
  .st-key-ma-acoes { margin: -1.5rem .5rem 0; padding: .9rem; }
  .ma-atalhos { grid-template-columns: minmax(0, 1fr); }
  .ma-kpi, .ma-kpi + .ma-kpi { padding: .9rem .75rem .9rem 0; }
  .ma-kpi:nth-child(even) { padding-left: .75rem; }
  .st-key-ma-balao { right: 16px; bottom: 16px; }
  .st-key-ma-tema { right: 10px; }
  .st-key-ma-balao::before { display: none; }
  .st-key-ma-balao button { width: 58px !important; height: 58px; border-radius: 18px; background-size: 46px 46px !important; }
  [data-testid="stChatMessage"]:has(.ma-msg-usuario) [data-testid="stChatMessageContent"] { max-width: 90%%; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
"""


def aplicar_estilos():
    variaveis = " ".join(f"--ma-{k}: {v};" for k, v in TOKENS[tema()].items())
    st.html(f"<style>{_CSS % {'vars': variaveis, 'mascote': _data_uri('mascote')}}</style>")


# ---------------------------------------------------------------- botão de tema

_SOL = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7'
        'l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')
_LUA = ('<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>')


def botao_tema(caminhos):
    """Seletor Claro | Escuro no cabeçalho.

    O Streamlit não troca o tema por Python: o botão grava a escolha onde o próprio Streamlit a guarda
    (localStorage, chave stActiveTheme-<caminho>-v2, para todas as páginas) e recarrega a página.
    """
    import streamlit.components.v1 as components  # noqa: PLC0415

    t = TOKENS[tema()]
    atual = "Dark" if tema() == "dark" else "Light"
    html = f"""<!doctype html><html><head><style>
html, body {{ margin: 0; background: transparent; font-family: Geist, system-ui, -apple-system, 'Segoe UI', sans-serif; }}
.seg {{ display: inline-flex; gap: 2px; padding: 3px; border-radius: 10px; background: {t['superficie-2']};
  border: 1px solid {t['borda']}; }}
button {{ display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 10px; border: 0;
  border-radius: 7px; background: transparent; color: {t['texto-3']}; font: 560 12.5px inherit; font-family: inherit;
  cursor: pointer; transition: background .15s ease, color .15s ease; }}
button:hover {{ color: {t['texto']}; }}
button.on {{ background: {t['superficie']}; color: {t['texto']}; box-shadow: 0 1px 2px rgba(0,0,0,.12); cursor: default; }}
button:focus-visible {{ outline: 2px solid {t['marca']}; outline-offset: 1px; }}
</style></head><body>
<div class="seg" role="group" aria-label="Tema">
  <button data-tema="Light" aria-pressed="{str(atual == 'Light').lower()}">{_SOL}Claro</button>
  <button data-tema="Dark" aria-pressed="{str(atual == 'Dark').lower()}">{_LUA}Escuro</button>
</div>
<script>
const atual = {json.dumps(atual)};
const caminhos = {json.dumps(list(caminhos))};
document.querySelectorAll("button").forEach((b) => {{
  if (b.dataset.tema === atual) b.classList.add("on");
  b.addEventListener("click", () => {{
    if (b.dataset.tema === atual) return;
    const pai = window.parent;
    const aqui = pai.location.pathname;
    const base = aqui.slice(0, aqui.lastIndexOf("/") + 1);
    const todos = new Set([aqui, ...caminhos.map((c) => base + c)]);
    todos.forEach((c) => pai.localStorage.setItem(`stActiveTheme-${{c}}-v2`, JSON.stringify(b.dataset.tema)));
    pai.location.reload();
  }});
}});
</script></body></html>"""
    with st.container(key="ma-tema"):
        components.html(html, height=38)


# ---------------------------------------------------------------- formatação (padrão brasileiro)

def _br(texto):
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def moeda(valor, casas=2):
    return "—" if valor is None or pd.isna(valor) else "R$ " + _br(f"{valor:,.{casas}f}")


def moeda_curta(valor):
    if valor is None or pd.isna(valor):
        return "—"
    for limite, sufixo in ((1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if abs(valor) >= limite:
            return f"R$ {_br(f'{valor / limite:,.1f}')} {sufixo}"
    return moeda(valor)


def inteiro(valor):
    return "—" if valor is None or pd.isna(valor) else _br(f"{int(valor):,}")


def percentual(valor):
    return "—" if valor is None or pd.isna(valor) else _br(f"{valor:.1f}") + "%"


# ---------------------------------------------------------------- gráficos

def estilizar(fig, altura=None):
    """Acabamento comum dos gráficos Plotly (o tema do Streamlit cuida do modo escuro)."""
    t = TOKENS[tema()]
    fig.update_layout(
        separators=",.",
        font={"family": "Geist, system-ui, sans-serif", "size": 12.5},
        margin={"l": 8, "r": 16, "t": 8, "b": 8, "autoexpand": True},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "xanchor": "left",
                "title": {"text": ""}, "font": {"size": 12}},
        hoverlabel={"bgcolor": t["superficie"], "bordercolor": t["borda-forte"],
                    "font": {"family": "Geist, system-ui, sans-serif", "color": t["texto"], "size": 12.5}},
        bargap=.35, barcornerradius=4, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        dragmode=False,
    )
    fig.update_xaxes(gridcolor=t["borda"], zeroline=False, ticks="", title_font={"size": 12},
                     tickfont={"color": t["texto-3"]})
    fig.update_yaxes(gridcolor=t["borda"], zeroline=False, ticks="", title_font={"size": 12},
                     tickfont={"color": t["texto-2"]})
    if altura:
        fig.update_layout(height=altura)
    return fig


def grafico(fig, titulo=None, **kwargs):
    if titulo:
        st.html(f'<div class="ma-grafico-titulo">{escape(titulo)}</div>')
    return st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, **kwargs)


# ---------------------------------------------------------------- componentes

def pagina(titulo, descricao=None, meta=None):
    partes = [f"<h1>{escape(titulo)}</h1>"]
    if descricao:
        partes.append(f"<p>{escape(descricao)}</p>")
    if meta:
        partes.append(f'<span class="ma-meta"><i></i>{escape(meta)}</span>')
    st.html(f'<header class="ma-pagina">{"".join(partes)}</header>')


def secao(titulo, apoio=None, primeira=False, ancora=None):
    classe = "ma-secao ma-primeira" if primeira else "ma-secao"
    ident = f' id="{ancora}"' if ancora else ""
    lado = f"<span>{escape(apoio)}</span>" if apoio else ""
    st.html(f'<div class="{classe}"{ident}><h2>{escape(titulo)}</h2>{lado}</div>')


def kpis(itens):
    """itens: (rótulo, valor, nota)."""
    celulas = "".join(
        f'<div class="ma-kpi"><span>{escape(rotulo)}</span><strong>{escape(valor)}</strong>'
        f'<small>{escape(nota)}</small></div>'
        for rotulo, valor, nota in itens
    )
    st.html(f'<section class="ma-kpis" style="--n:{len(itens)}" aria-label="Indicadores">{celulas}</section>')


def ranking(itens):
    """itens: dicts com nome, detalhe, valor (texto), proporcao (0..1) e href opcional."""
    linhas = []
    for i, item in enumerate(itens, 1):
        largura = max(2.0, min(100.0, 100 * float(item.get("proporcao") or 0)))
        corpo = (f'<span class="ma-pos">{i}</span><span class="ma-nome"><b>{escape(item["nome"])}</b>'
                 f'<small>{escape(item.get("detalhe") or "")}</small></span>'
                 f'<span class="ma-valor">{escape(item["valor"])}</span>'
                 f'<span class="ma-trilho"><i style="width:{largura:.1f}%"></i></span>')
        href = item.get("href")
        linhas.append(f'<li><a href="{escape(href)}" target="_self">{corpo}</a></li>' if href
                      else f'<li><div class="ma-linha">{corpo}</div></li>')
    st.html(f'<ol class="ma-ranking">{"".join(linhas)}</ol>')


def atalhos(itens):
    """itens: (sigla, titulo, texto, href)."""
    links = "".join(
        f'<a href="{escape(href)}" target="_self"><span class="ma-icone">{escape(sigla)}</span>'
        f'<span><b>{escape(titulo)}</b><small>{escape(texto)}</small></span></a>'
        for sigla, titulo, texto, href in itens
    )
    st.html(f'<nav class="ma-atalhos">{links}</nav>')


def dica(texto):
    st.html(f'<div class="ma-dica">{escape(texto)}</div>')


def vazio(titulo="Nada para mostrar neste recorte",
          texto="Nenhum lançamento atende à seleção. Tente outro ano, partido ou UF."):
    st.html(f'<div class="ma-vazio">{svg("mascote-pensando")}<div><b>{escape(titulo)}</b>'
            f'<span>{escape(texto)}</span></div></div>')


def erro(titulo, texto):
    st.html(f'<div class="ma-vazio ma-erro">{svg("mascote-indisponivel")}<div><b>{escape(titulo)}</b>'
            f'<span>{escape(texto)}</span></div></div>')


def perfil(nome, detalhe):
    iniciais = "".join(p[0] for p in nome.split()[:2]).upper()
    st.html(f'<div class="ma-perfil"><span class="ma-iniciais">{escape(iniciais)}</span><div>'
            f'<h2>{escape(nome)}</h2><span>{escape(detalhe)}</span></div></div>')


def rodape(coleta, modelos):
    st.html(f'<footer class="ma-rodape">Fonte: dados abertos do Senado Federal (cota parlamentar, comissões, '
            f'gabinetes e Diário do Senado). Coleta em {escape(coleta)}; modelos atualizados em '
            f'{escape(modelos)}. Estar acima da média dos pares é um indicador para priorizar a verificação, '
            'não indica irregularidade.</footer>')


# ---------------------------------------------------------------- assistente

def topo_agente(modo, llm_ativo, compacto):
    classe = "ma-llm" if llm_ativo else ""
    envoltorio = "" if compacto else ' class="ma-ag-pagina"'
    st.html(f'<div{envoltorio}><div class="ma-ag-topo">{svg("mascote")}<div><b>Assistente do Mandato Aberto</b>'
            f'<small><i class="{classe}"></i>{escape(modo)}</small></div></div>'
            '<p class="ma-aviso-chat">⚠ Respostas geradas com inteligência artificial podem conter erros. '
            'Confira nos dados e nas fontes indicadas.</p></div>')


def boas_vindas(compacto):
    texto = ("Pergunte sobre os gastos da cota parlamentar. Respondo só com os dados da plataforma, "
             "confiro cada resposta e não acuso ninguém, não dou opinião política nem dados pessoais.")
    st.html(f'<div class="ma-ag-boasvindas"><h3>Olá! Como posso ajudar?</h3><p>{texto}</p></div>')


def digitando():
    return (f'<div class="ma-digitando">{svg("mascote-pensando")}<span>Consultando os dados e conferindo'
            '</span><span class="ma-pontos"><i></i><i></i><i></i></span></div>')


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
