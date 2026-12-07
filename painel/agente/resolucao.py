"""Resolução de entidades: transforma texto livre em valores que existem nos marts.

Nada que sai daqui é texto do usuário: senador vira senador_id do catálogo, partido e UF viram
valores da lista lida do banco, ano vira um ano carregado. O que não casa fica como problema.
"""
import re
from dataclasses import dataclass, field

from .ferramentas import GLOSSARIO, LIMIAR_PADRAO, SINONIMOS
from .texto import chave, contem_termo, limpar

UF_POR_NOME = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA",
    "mato grosso do sul": "MS", "mato grosso": "MT", "minas gerais": "MG", "para": "PA",
    "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
    "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR",
    "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}
# Palavras curtas que coincidem com siglas de UF e não devem ser lidas como UF.
UF_AMBIGUAS = {"se", "to", "pa", "es", "ma", "al", "ac", "am", "ap", "ce", "pi", "rs"}
# Siglas de partido que também são palavras do português.
PARTIDOS_PALAVRA = {"pode", "podemos", "novo", "rede", "uniao"}
STOP_NOME ={"de", "da", "do", "das", "dos", "e", "senador", "senadora", "filho", "neto", "junior"}


@dataclass
class Parametros:
    valores: dict = field(default_factory=dict)
    problemas: list = field(default_factory=list)
    candidatos: list = field(default_factory=list)


def _nome_tokens(nome):
    return [t for t in chave(nome).split() if t not in STOP_NOME and len(t) > 1]


def resolver_senador(texto, senadores):
    """Retorna (senador ou None, candidatos). Exige o nome completo ou um sobrenome único."""
    if not texto:
        return None, []
    alvo = chave(texto)
    completos = [s for s in senadores if _nome_tokens(s["nome"]) and
                 all(contem_termo(alvo, t) for t in _nome_tokens(s["nome"]))]
    if len(completos) == 1:
        return completos[0], []
    if len(completos) > 1:  # um nome contido em outro: fica o mais específico
        completos.sort(key=lambda s: -len(_nome_tokens(s["nome"])))
        if len(_nome_tokens(completos[0]["nome"])) > len(_nome_tokens(completos[1]["nome"])):
            return completos[0], []
        return None, completos
    # Nome de estado não é nome de senador ("São Paulo" não é "Paulo Paim").
    for estado in sorted(UF_POR_NOME, key=len, reverse=True):
        alvo = re.sub(rf"(?<![a-z0-9]){estado}(?![a-z0-9])", " ", alvo)
    parciais = {}
    for s in senadores:
        casados = [t for t in _nome_tokens(s["nome"]) if len(t) >= 4 and contem_termo(alvo, t)]
        if casados:
            parciais[s["senador_id"]] = (len(casados), s)
    if not parciais:
        return None, []
    melhor = max(n for n, _ in parciais.values())
    topo = [s for n, s in parciais.values() if n == melhor]
    return (topo[0], []) if len(topo) == 1 else (None, topo)


def resolver_partido(texto, partidos, explicito=False):
    """Partido por sigla. Siglas que são palavras comuns ('pode', 'novo') só valem em maiúsculas
    ou depois de 'partido', exceto em parâmetro explícito."""
    if not texto:
        return None
    alvo = chave(texto)
    for p in sorted(partidos, key=len, reverse=True):
        if not contem_termo(alvo, chave(p)):
            continue
        if (chave(p) in PARTIDOS_PALAVRA and not explicito and not re.search(rf"(?<!\w){re.escape(p)}(?!\w)", texto)
                and not re.search(rf"partido {re.escape(chave(p))}(?![a-z0-9])", alvo)):
            continue
        return p
    return None


def resolver_uf(texto, ufs, explicito=False):
    """UF por nome do estado ou sigla. Sigla ambígua ('se', 'to') só vale em parâmetro explícito."""
    if not texto:
        return None
    alvo = chave(texto)
    for nome in sorted(UF_POR_NOME, key=len, reverse=True):
        if not contem_termo(alvo, nome) or UF_POR_NOME[nome] not in ufs:
            continue
        # "para" é preposição: só vale como estado com acento ou depois de "do/no/pelo/estado".
        if nome == "para" and not explicito and not (
                "Pará" in texto or re.search(r"(?<![a-z0-9])(do|no|pelo|pela|estado do|estado de) para(?![a-z0-9])", alvo)):
            continue
        return UF_POR_NOME[nome]
    for uf in ufs:
        sigla = uf.lower()
        if contem_termo(alvo, sigla) and (explicito or sigla not in UF_AMBIGUAS or
                                          re.search(rf"\b{uf}\b", texto)):
            return uf
    return None


def resolver_termo(texto):
    alvo = chave(texto)
    for termo in sorted(list(GLOSSARIO) + list(SINONIMOS), key=len, reverse=True):
        if contem_termo(alvo, termo):
            return SINONIMOS.get(termo, termo)
    return None


MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}


def mes_no_texto(texto):
    """'em agosto', 'no mês 8' ou '08/2024' -> 8. None se a pergunta não cita mês."""
    alvo = chave(texto)
    for nome, numero in MESES.items():
        if contem_termo(alvo, nome):
            return numero
    m = re.search(r"\bm[eê]s (\d{1,2})\b", texto.lower()) or re.search(r"\b(\d{1,2})/20[0-3]\d\b", texto)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    return None


def ordem_no_texto(texto):
    return "menor" if re.search(r"(?<![a-z])(menos|menor|menores|economic)", chave(texto)) else "maior"


def termo_livre(texto):
    """Termo para o glossário oficial: só letras, dígitos, espaço e hífen, até 80 caracteres."""
    termo = re.sub(r"[^\w\s-]", " ", limpar(texto or ""))
    termo = re.sub(r"\s+", " ", termo).strip()[:80]
    return termo or None


def anos_no_texto(texto):
    return [int(a) for a in re.findall(r"\b(20[0-3]\d)\b", texto)]


def limiar_no_texto(texto):
    m = re.search(r"(\d{1,3}(?:[.,]\d+)?)\s*(%|por cento)", texto)
    return float(m.group(1).replace(",", ".")) if m else None


def resolver(ferramenta, bruto, catalogo, texto_pergunta):
    """Valida e completa os parâmetros brutos (do planejador) contra o catálogo."""
    r = Parametros()
    anos = catalogo["anos"]
    ano = bruto.get("ano")
    if ano is None:
        com_contexto = [a for a, ok in anos.items() if ok]
        ano = max(com_contexto) if com_contexto else (max(anos) if anos else None)
        r.valores["ano_padrao"] = True
    try:
        ano = int(ano)
    except (TypeError, ValueError):
        ano = None
    if ano not in anos:
        r.problemas.append(("ano_indisponivel", ano))
    r.valores["ano"] = ano

    limiar = bruto.get("limiar")
    try:
        limiar = float(limiar) if limiar is not None else LIMIAR_PADRAO
    except (TypeError, ValueError):
        limiar = LIMIAR_PADRAO
    if not 0 < limiar <= 1000:
        r.problemas.append(("limiar_invalido", limiar))
    r.valores["limiar"] = limiar

    if "senador" in ferramenta.parametros:
        senador, candidatos = resolver_senador(bruto.get("senador") or "", catalogo["senadores"])
        if senador is None and not candidatos and bruto.get("senador") is None:
            senador, candidatos = resolver_senador(texto_pergunta, catalogo["senadores"])
        if senador:
            r.valores["senador_id"] = int(senador["senador_id"])
            r.valores["senador_nome"] = senador["nome"]
        elif candidatos:
            r.candidatos = [c["nome"] for c in candidatos[:8]]
            r.problemas.append(("senador_ambiguo", r.candidatos))
        elif "senador" in ferramenta.exige:
            r.problemas.append(("senador_nao_encontrado", bruto.get("senador")))

    if "partido" in ferramenta.parametros and bruto.get("partido"):
        partido = resolver_partido(bruto["partido"], catalogo["partidos"], explicito=True)
        if partido:
            r.valores["partido"] = partido
        else:
            r.problemas.append(("partido_nao_encontrado", bruto["partido"]))
    if "uf" in ferramenta.parametros and bruto.get("uf"):
        uf = resolver_uf(bruto["uf"], catalogo["ufs"], explicito=True)
        if uf:
            r.valores["uf"] = uf
        else:
            r.problemas.append(("uf_nao_encontrada", bruto["uf"]))
    if "grupo" in ferramenta.parametros:
        grupo = bruto.get("grupo")
        if grupo in ("partido", "uf"):
            r.valores["grupo"] = grupo
        else:
            r.problemas.append(("grupo_invalido", grupo))
    if "mes" in ferramenta.parametros:
        mes = bruto.get("mes")
        if mes is None:
            mes = mes_no_texto(texto_pergunta)
        try:
            mes = int(mes) if mes is not None else None
        except (TypeError, ValueError):
            mes = None
        if mes is not None and not 1 <= mes <= 12:
            r.problemas.append(("mes_invalido", mes))
        r.valores["mes"] = mes
    if "ordem" in ferramenta.parametros:
        ordem = bruto.get("ordem")
        r.valores["ordem"] = ordem if ordem in ("maior", "menor") else ordem_no_texto(texto_pergunta)
    if ferramenta.nome == "explicar_termo_legislativo":
        from .glossario_oficial import termo_da_pergunta  # noqa: PLC0415

        termo = termo_livre(bruto.get("termo") or "") or termo_livre(termo_da_pergunta(texto_pergunta) or "")
        if termo:
            r.valores["termo"] = termo
        else:
            r.problemas.append(("termo_desconhecido", bruto.get("termo")))
    elif "termo" in ferramenta.parametros:
        termo = resolver_termo(bruto.get("termo") or "") or resolver_termo(texto_pergunta)
        if termo:
            r.valores["termo"] = termo
        else:
            r.problemas.append(("termo_desconhecido", bruto.get("termo")))
    return r
