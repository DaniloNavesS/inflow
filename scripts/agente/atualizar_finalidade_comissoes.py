"""Gera o snapshot da finalidade oficial de cada comissão, usado pelo painel e pelo assistente.

Fontes oficiais do Senado Federal, nesta ordem:

1. Dados Abertos, lista de colegiados (`Finalidade`), que cobre CPIs, subcomissões, comissões
   temporárias e mistas;
2. PDF de atribuições do Regimento Interno de cada comissão (`/atividade/comissoes/download/
   atribuicoes/<código>`), para as comissões permanentes, que não têm finalidade na lista.

O painel não acessa a internet ao responder: lê `painel/agente/comissoes_oficiais.json`. As URLs são
fixas e montadas só com o código numérico que a própria lista oficial devolve.

Uso (fora do contêiner; precisa do `pdftotext`, do pacote poppler-utils):
    python3 scripts/agente/atualizar_finalidade_comissoes.py
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

LISTA = "https://legis.senado.leg.br/dadosabertos/comissao/lista/colegiados.json"
ATRIBUICOES = "https://legis.senado.leg.br/atividade/comissoes/download/atribuicoes/{codigo}"
PAGINA = "https://legis.senado.leg.br/comissoes/comissao?codcol={codigo}"
DESTINO = Path(__file__).resolve().parents[2] / "painel" / "agente" / "comissoes_oficiais.json"
LIMITE_TEXTO = 6000  # caracteres entregues ao assistente; o painel mostra o começo
CABECALHO = re.compile(r"^(RESOLUÇÃO|Dá nova redação|TÍTULO|DAS COMISSÕES|CAPÍTULO|DA COMPETÊNCIA|SEÇÃO|"
                       r"Das Atribuições|\(\*\)|\.{5,}|\s*\d+\s*$)", re.I)


def _baixar(url):
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (mandato-aberto; comissoes)",
                                                  "Accept": "application/json, application/pdf"})
    with urllib.request.urlopen(pedido, timeout=40) as resposta:  # noqa: S310 - URLs fixas e oficiais
        return resposta.read(), resposta.headers.get_content_type()


def _colegiados():
    dados = json.loads(_baixar(LISTA)[0])

    def listas(o):
        if isinstance(o, dict):
            for v in o.values():
                yield from listas(v)
        elif isinstance(o, list):
            yield o

    return max(listas(dados), key=len)


def _texto_pdf(conteudo):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as arquivo:
        arquivo.write(conteudo)
        arquivo.flush()
        saida = subprocess.run(["pdftotext", "-enc", "UTF-8", arquivo.name, "-"], capture_output=True,
                               text=True, timeout=60, check=False).stdout
    linhas = [re.sub(r"\s+", " ", linha).strip() for linha in saida.splitlines()]
    linhas = [linha for linha in linhas if linha and not CABECALHO.match(linha)]
    # Junta as linhas quebradas pelo layout do PDF; parágrafo novo em artigo, inciso ou alínea.
    texto = ""
    for linha in linhas:
        novo = re.match(r"^(Art\.|§|Parágrafo|[IVXLC]+ -|[a-z]\) )", linha)
        texto += ("\n" if novo and texto else " " if texto else "") + linha
    inicio = texto.find("Art.")  # o que vem antes é cabeçalho da resolução
    return texto[inicio if inicio >= 0 else 0:].strip()


def _mesma_comissao(texto, nome):
    """O artigo diz "À Comissão de X compete": X precisa ser a comissão do código pedido."""
    m = re.search(r"À (Comiss[ãa]o[^,:]*?) compete", texto[:400])
    if not m:
        return True
    def palavras(t):
        return {p for p in re.findall(r"\w+", t.lower()) if len(p) > 3 and not p.startswith("comiss")}
    citada, esperada = palavras(m.group(1)), palavras(nome or "")
    return len(citada & esperada) >= max(1, len(esperada) // 2)


def main():
    if not shutil.which("pdftotext"):
        sys.exit("Instale o pdftotext (pacote poppler-utils) para ler as atribuições das comissões permanentes.")
    comissoes = {}
    sem_finalidade = []
    for c in _colegiados():
        codigo = str(c.get("Codigo") or "").strip()
        if not codigo.isdigit():
            continue
        base = {"sigla": c.get("Sigla"), "nome": c.get("Nome"), "tipo": c.get("DescricaoTipoColegiado"),
                "casa": c.get("SiglaCasa"), "pagina": PAGINA.format(codigo=codigo)}
        finalidade = re.sub(r"\s+", " ", c.get("Finalidade") or "").strip()
        if finalidade:
            comissoes[codigo] = {**base, "finalidade": finalidade[:LIMITE_TEXTO],
                                 "fonte": "Dados Abertos do Senado Federal (lista de colegiados)", "url": LISTA}
        else:
            sem_finalidade.append((codigo, base))
    for codigo, base in sem_finalidade:
        url = ATRIBUICOES.format(codigo=codigo)
        try:
            conteudo, tipo = _baixar(url)
        except urllib.error.URLError:
            continue
        if tipo != "application/pdf" or not conteudo:
            continue
        texto = _texto_pdf(conteudo)
        if texto and not _mesma_comissao(texto, base["nome"]):
            print(f"Ignorado: as atribuições do código {codigo} falam de outra comissão que não "
                  f"{base['nome']!r} (PDF desatualizado na fonte).", file=sys.stderr)
            continue
        if texto:
            comissoes[codigo] = {**base, "finalidade": texto[:LIMITE_TEXTO],
                                 "fonte": "Regimento Interno do Senado Federal (atribuições da comissão)", "url": url}
    if len(comissoes) < 100:
        sys.exit(f"Só {len(comissoes)} comissões com finalidade: a fonte mudou de formato? Nada foi gravado.")
    DESTINO.write_text(json.dumps({"coletado_em": date.today().isoformat(), "comissoes": comissoes},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    permanentes = sum(1 for c in comissoes.values() if "Regimento" in c["fonte"])
    print(f"{len(comissoes)} comissões gravadas em {DESTINO.name} ({permanentes} pelas atribuições do Regimento)")


if __name__ == "__main__":
    main()
