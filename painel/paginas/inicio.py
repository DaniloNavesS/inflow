"""Início: o que é o painel, por onde começar e os destaques do ano mais recente."""
from urllib.parse import quote

import streamlit as st

import comum
import ui
from agente.agente import EXEMPLOS

coleta, modelos = comum.datas()
anos = comum.anos_disponiveis()
ano = anos[0] if anos else None

st.html(
    f'<section class="ma-hero">{ui.svg("mascote")}'
    '<h1>Como os senadores usam a cota parlamentar</h1>'
    '<p>Compare o gasto de cada senador com o dos colegas de partido e de estado, veja o que merece '
    'verificação e pergunte o que quiser ao assistente.</p></section>'
)

with st.container(key="ma-acoes"):
    esquerda, direita = st.columns(2, gap="medium")
    nomes = comum.senadores()
    escolhido = esquerda.selectbox("Encontre um senador", list(nomes), format_func=nomes.get, index=None,
                                   placeholder="Digite um nome…", key="inicio_busca")
    if escolhido is not None:
        comum.abrir_senador(escolhido)
    with direita.form("inicio_pergunta", border=False, enter_to_submit=True):
        campo, botao = st.columns([5, 1.3], vertical_alignment="bottom")
        pergunta = campo.text_input("Pergunte ao assistente", placeholder=EXEMPLOS[0], max_chars=400)
        if botao.form_submit_button("Perguntar", type="primary", width="stretch") and pergunta.strip():
            comum.perguntar_ao_assistente(pergunta.strip())

if ano is None:
    ui.vazio("Ainda não há dados publicados", "Rode a ingestão e os modelos para ver o painel.")
    st.stop()

# ---------------------------------------------------------------- números do ano
mensal = comum.consultar("gasto_mensal", comum.filtros(anos=[ano]))
por_senador = comum.consultar("media_mensal_senador", comum.filtros(anos=[ano]))
fila = comum.consultar("fila_verificacao", ano, 50, (), ())

ui.secao(f"{ano} em números", f"Dados coletados em {coleta}")
ui.kpis([
    ("Gasto com a cota parlamentar", ui.moeda_curta(mensal["valor_total"].sum()), ui.moeda(mensal["valor_total"].sum())),
    ("Senadores com gasto", ui.inteiro(len(por_senador)), "Com ao menos um lançamento no ano"),
    ("Lançamentos", ui.inteiro(mensal["quantidade_despesas"].sum()), f"Em {len(mensal)} meses"),
    ("Na fila de verificação", ui.inteiro(len(fila)), "Meses 50% ou mais acima dos pares"),
])

# ---------------------------------------------------------------- destaques
partidos = comum.consultar("media_mensal_por_grupo", "partido", comum.filtros(anos=[ano]))
# "Sem partido" não é um partido: fica fora do destaque (aparece na página Partidos).
partidos = partidos[partidos["grupo"].map(ui.grupo) != "Sem partido"]
partidos = partidos.sort_values("media_mensal", ascending=False).head(6)
topo = por_senador.sort_values("valor_total", ascending=False).head(6)

esquerda, direita = st.columns(2, gap="large")
with esquerda:
    ui.secao("Partidos que mais gastam", "por senador, por mês")
    maximo = partidos["media_mensal"].max() if not partidos.empty else 1
    ui.ranking([{
        "nome": ui.grupo(linha.grupo),
        "detalhe": f"{ui.inteiro(linha.senadores)} senadores · {ui.moeda_curta(linha.valor_total)} no ano",
        "valor": ui.moeda(linha.media_mensal, 0),
        "proporcao": linha.media_mensal / maximo,
        "href": f"partidos?grupo={quote(str(linha.grupo))}",
    } for linha in partidos.itertuples()])
    st.page_link(comum.PAGINAS["partidos"], label="Ver todos os partidos e os senadores de cada um",
                 icon=":material/arrow_forward:")
with direita:
    ui.secao(f"Quem mais gastou em {ano}", "gasto no ano")
    maximo = topo["valor_total"].max() if not topo.empty else 1
    ui.ranking([{
        "nome": linha.nome,
        "detalhe": f"{ui.grupo(linha.partido_atual or '—')} · {linha.uf_atual or '—'} · {ui.moeda(linha.media_mensal, 0)} por mês",
        "valor": ui.moeda_curta(linha.valor_total),
        "proporcao": linha.valor_total / maximo,
        "href": f"senador?senador={int(linha.senador_id)}",
    } for linha in topo.itertuples()])
    st.page_link(comum.PAGINAS["partidos"], label="Ver o ranking completo", icon=":material/arrow_forward:")

# ---------------------------------------------------------------- por onde seguir
ui.secao("Explore")
ui.atalhos([
    ("PT", "Partidos e senadores", "Escolha um partido ou estado e veja quanto cada senador gastou.", "partidos"),
    ("SN", "Perfil de um senador", "Gasto mês a mês contra a média dos colegas, fornecedores e atuação.", "senador"),
    ("R$", "Para onde vai o dinheiro", "Gasto mensal, categorias de despesa e os maiores fornecedores.", "gastos"),
    ("FV", "Fila de verificação", "Os meses que ficaram 50% ou mais acima dos pares, para conferir primeiro.", "fila"),
    ("AT", "Atuação parlamentar", "Comissões, tamanho do gabinete e presenças registradas.", "atuacao"),
    ("IA", "Assistente", "Pergunte em linguagem natural; ele responde com os dados e mostra como chegou lá.", "assistente"),
])

ui.rodape(coleta, modelos)
