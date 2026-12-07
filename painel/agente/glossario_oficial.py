"""Busca nos glossários oficiais (snapshot versionado, sem acesso à rede).

O arquivo `glossario_oficial.json` é gerado por `scripts/agente/atualizar_glossario_oficial.py` a
partir do Glossário Legislativo do Senado Federal e, para o que ele não tem, do Glossário
Legislativo do Congresso Nacional. O Senado tem preferência. O agente só devolve verbetes desse
arquivo: o texto do usuário serve para escolher o verbete, nunca para montar URL ou consulta.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from .texto import chave

ARQUIVO = Path(__file__).with_name("glossario_oficial.json")
URL_SENADO = "https://www12.senado.leg.br/noticias/glossario-legislativo"
FONTES = {
    "senado": "Glossário Legislativo do Senado Federal",
    "congresso": "Glossário Legislativo do Congresso Nacional",
}
# Em empate: Senado antes do Congresso; processo legislativo antes de jurídico e econômico.
PRIORIDADE_FONTE = {"senado": 0, "congresso": 1}
PRIORIDADE = {"Legislativo": 0, "Jurídico": 1, "Economia": 2}
TAMANHO_MAXIMO_TERMO = 80

_PERGUNTA = re.compile(
    r"^(?:(?:me |nos )?(?:explique|explica|explicar|defina|definir|conceitue)(?: (?:o que (?:e|sao|significa)))?"
    r"|o que (?:e|sao|significa|quer dizer)|que (?:e|sao)|qual (?:e )?(?:o )?significado de|significado de"
    r"|o significado de|como funciona|como funcionam|para que serve|pra que serve|o que faz"
    r"|qual (?:e )?(?:o |a )?(?:objetivo|finalidade|funcao|papel|competencia) d[aoe]s?"
    r"|quais (?:sao )?(?:os |as )?(?:objetivos|atribuicoes|competencias|funcoes) d[aoe]s?)\s+",
)
_ARTIGO = re.compile(r"^(?:um|uma|uns|umas|o|a|os|as)\s+")


@lru_cache(maxsize=1)
def _dados():
    try:
        bruto = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"termos": [], "coletado_em": None}
    for t in bruto["termos"]:
        nome = chave(t["termo"])
        sigla = re.search(r"\(([^)]+)\)\s*$", t["termo"])
        t["_chaves"] = {nome, chave(re.sub(r"\s*\([^)]*\)\s*$", "", t["termo"]))}
        if sigla:
            t["_chaves"].add(chave(sigla.group(1)))
    return bruto


def coletado_em():
    return _dados().get("coletado_em")


def termo_da_pergunta(texto):
    """'O que é uma comissão?' -> 'comissao'. Devolve None se não parecer pedido de definição."""
    alvo = chave(texto or "").strip(" ?!.")
    m = _PERGUNTA.match(alvo)
    if not m:
        return None
    termo = _ARTIGO.sub("", alvo[m.end():]).strip(" ?!.")
    termo = re.sub(r"\s+(no|do|na|da) senado( federal)?$", "", termo)
    return termo[:TAMANHO_MAXIMO_TERMO] or None


def _singular(palavra):
    for fim, troca in (("oes", "ao"), ("aes", "ao"), ("ais", "al"), ("eis", "el"), ("res", "r"), ("s", "")):
        if len(palavra) > 4 and palavra.endswith(fim):
            return palavra[: -len(fim)] + troca
    return palavra


def buscar(termo):
    """Verbete do glossário para o termo (dict com termo, categoria, definicao, url) ou None."""
    if not termo:
        return None
    alvo = chave(termo)[:TAMANHO_MAXIMO_TERMO].strip()
    if not alvo:
        return None
    singular = " ".join(_singular(p) for p in alvo.split())
    termos = _dados()["termos"]

    def ordem(t):
        # A plataforma é sobre senadores: "suplente" leva a "Suplente de Senador".
        return (PRIORIDADE_FONTE.get(t.get("fonte"), 9), "senad" not in chave(t["termo"]),
                PRIORIDADE.get(t["categoria"], 9), len(t["termo"]))

    exatos = [t for t in termos if alvo in t["_chaves"] or singular in t["_chaves"]]
    if exatos:
        return _publico(min(exatos, key=ordem))
    # "comissão parlamentar de inquérito" casa "Comissão Parlamentar de Inquérito (CPI)" acima;
    # aqui, o verbete que começa pelo termo pedido ("quórum" -> "Quórum de votação").
    prefixos = [t for t in termos if any(k.startswith(singular + " ") or k.startswith(alvo + " ")
                                         for k in t["_chaves"])]
    if prefixos:
        return _publico(min(prefixos, key=ordem))
    return None


def _publico(t):
    fonte = FONTES.get(t.get("fonte"), FONTES["senado"])
    return {"termo": t["termo"], "categoria": t["categoria"], "definicao": t["definicao"],
            "fonte": fonte, "url": t["url"]}
