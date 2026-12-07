"""Gera o snapshot dos glossários oficiais usados pelo agente para explicar termos.

O agente não acessa a internet ao responder: lê `painel/agente/glossario_oficial.json`, gerado por
este script a partir de duas páginas oficiais, nesta ordem de preferência:

1. Glossário Legislativo da Agência Senado (Senado Federal);
2. Glossário Legislativo do Congresso Nacional (portal conjunto de Senado e Câmara), para termos
   que o do Senado não tem, como quórum, suplente e CPI.

Assim a resposta não depende da rede, o conteúdo é revisado no PR antes de chegar ao painel e
nenhuma URL vem do usuário.

Uso (fora do contêiner, só com a biblioteca padrão):
    python3 scripts/agente/atualizar_glossario_oficial.py
"""
import html
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

SENADO = "https://www12.senado.leg.br/noticias/glossario-legislativo"
CONGRESSO = "https://www.congressonacional.leg.br/legislacao-e-publicacoes/glossario-legislativo"
DESTINO = Path(__file__).resolve().parents[2] / "painel" / "agente" / "glossario_oficial.json"
LIMITE_DEFINICAO = 1200  # caracteres; a resposta do agente tem teto de 1.500
# No glossário do Senado, "Comunicação" é o jargão do manual de redação da Agência (mesa de som,
# pauta de reportagem) e confundiria termos do processo legislativo com o mesmo nome.
CATEGORIAS_SENADO = ("Legislativo", "Jurídico", "Economia")


def _baixar(url):
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (mandato-aberto; glossario)"})
    with urllib.request.urlopen(pedido, timeout=40) as resposta:  # noqa: S310 - URLs fixas e oficiais
        return resposta.read().decode("utf-8", errors="replace")


def _texto(fragmento):
    """HTML em texto simples, um parágrafo por linha, sem remissões ("Ver X.")."""
    fragmento = re.sub(r"</p\s*>|<br\s*/?>", "\n", fragmento, flags=re.I)
    texto = html.unescape(re.sub(r"<[^>]+>", "", fragmento))
    linhas = [re.sub(r"\s+", " ", linha).strip() for linha in texto.splitlines()]
    return "\n".join(linha for linha in linhas if linha and not re.match(r"(?i)ver\b", linha))


def _curto(definicao):
    if len(definicao) > LIMITE_DEFINICAO:
        return definicao[:LIMITE_DEFINICAO].rsplit(" ", 1)[0] + "…"
    return definicao


def extrair_senado(pagina):
    termos = []
    for bloco in pagina.split('<div class="item-glossario">')[1:]:
        nome = re.search(r'class="epsilon">(.*?)</span>', bloco, re.S)
        ancora = re.search(r'href="#([a-z0-9-]+)"', bloco)
        categoria = re.search(r'label-primary">([^<]*)<', bloco)
        corpo = re.search(r'class="collapse">(.*?)</div>', bloco, re.S)
        rotulo = categoria.group(1).strip() if categoria else ""
        if not (nome and ancora and corpo) or rotulo not in CATEGORIAS_SENADO:
            continue
        definicao = _texto(corpo.group(1))
        if definicao:
            termos.append({"termo": _texto(nome.group(1)), "categoria": rotulo, "fonte": "senado",
                           "definicao": _curto(definicao), "url": f"{SENADO}#{ancora.group(1)}"})
    return termos


def extrair_congresso(pagina):
    termos = []
    for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", pagina, re.S):
        link = re.search(r'<a[^>]*href="([^"]+/termo/[a-z0-9_]+)"[^>]*>(.*?)</a>', dt, re.S)
        if not link:
            continue
        # Só os parágrafos da definição; a lista de detalhes (regimentos, traduções) fica de fora.
        paragrafos = re.findall(r"<p[^>]*>(.*?)</p>", dd.split('id="lista-detalhes"')[0], re.S)
        definicao = _texto("</p>".join(paragrafos))
        if definicao:
            # A fonte traz "Suplente de Senador de la República" (tradução colada no nome).
            nome = re.sub(r"\s+de la Rep[úu]blica$", "", _texto(link.group(2)))
            termos.append({"termo": nome, "categoria": "Legislativo", "fonte": "congresso",
                           "definicao": _curto(definicao), "url": link.group(1)})
    return termos


def main():
    senado = extrair_senado(_baixar(SENADO))
    congresso = extrair_congresso(_baixar(CONGRESSO))
    if len(senado) < 100 or len(congresso) < 100:
        sys.exit(f"Extraídos {len(senado)} termos do Senado e {len(congresso)} do Congresso: "
                 "alguma página mudou de formato? Nada foi gravado.")
    DESTINO.write_text(json.dumps({
        "fontes": {
            "senado": {"nome": "Glossário Legislativo do Senado Federal", "url": SENADO},
            "congresso": {"nome": "Glossário Legislativo do Congresso Nacional", "url": CONGRESSO},
        },
        "coletado_em": date.today().isoformat(),
        "termos": senado + congresso,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(senado)} termos do Senado e {len(congresso)} do Congresso gravados em {DESTINO.name}")


if __name__ == "__main__":
    main()
