"""Autoavaliação da resposta, antes de ela chegar à tela.

As verificações são determinísticas e rodam em toda resposta, venha ela do modelo de texto ou do
LLM. Uma resposta reprovada não é exibida: o agente tenta de novo ou usa o texto determinístico.
"""
import re
from dataclasses import dataclass, field

from .guardas import JUIZO
from .texto import chave, contem_termo

TAMANHO_MAXIMO = 1500
_NUMERO = re.compile(r"(?<![\w])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?|\d+\.\d+)(\s*(?:mil\b|milh(?:ão|ões|ao|oes)\b|bilh\w+))?",
                     re.IGNORECASE)
_URL = re.compile(r"(https?://|www\.|\]\(|!\[|<\s*[a-z/!]|javascript:|data:)", re.IGNORECASE)
_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|\d{3}\.\*{3}\.\*{3}-\d{2}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


@dataclass
class Verificacao:
    aprovada: bool
    checagens: dict = field(default_factory=dict)  # nome -> (ok, detalhe)

    @property
    def problemas(self):
        return [f"{nome}: {detalhe}" for nome, (ok, detalhe) in self.checagens.items() if not ok]


def _para_float(texto, escala):
    if "," in texto:
        valor = float(texto.replace(".", "").replace(",", "."))
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        valor = float(texto.replace(".", ""))
    else:
        valor = float(texto)
    escala = (escala or "").strip().lower()
    if escala.startswith("mil") and not escala.startswith("milh"):
        valor *= 1e3
    elif escala.startswith("milh"):
        valor *= 1e6
    elif escala.startswith("bilh"):
        valor *= 1e9
    return valor


def numeros_do_texto(texto):
    return [(m.group(0).strip(), _para_float(m.group(1), m.group(2))) for m in _NUMERO.finditer(texto)]


def numeros_permitidos(*objetos):
    """Todos os números que aparecem nos fatos, incluindo partes de datas (ano, mês)."""
    saida = set()

    def visitar(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            saida.add(float(o))
        elif isinstance(o, str):
            for d in re.findall(r"\d+(?:[.,]\d+)?", o):
                saida.add(float(d.replace(",", ".")))
        elif isinstance(o, dict):
            for v in o.values():
                visitar(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                visitar(v)

    for o in objetos:
        visitar(o)
    return saida


def _ancorado(valor, permitidos):
    # O texto escreve diferenças negativas como "abaixo": compara em valor absoluto.
    valor = abs(valor)
    for p in (abs(x) for x in permitidos):
        if abs(valor - p) <= 0.051 or (p and abs(valor - p) / abs(p) <= 0.006):
            return True
    return False


def verificar(texto, fatos, pergunta, nomes_catalogo, canarios=(), checar_juizo=True):
    """checar_juizo=False só para verbete oficial encontrado: a definição de "crime de
    responsabilidade" usa a palavra crime sem acusar ninguém; nomes, números e links seguem checados."""
    checagens = {}
    permitidos = numeros_permitidos(fatos, pergunta)
    soltos = [bruto for bruto, valor in numeros_do_texto(texto) if not _ancorado(valor, permitidos)]
    checagens["numeros_ancorados"] = (not soltos, f"números sem origem nos fatos: {soltos}" if soltos else "ok")

    nomes_fatos = {chave(n) for n in _nomes(fatos)}
    alvo = chave(texto)
    intrusos = [n for n in nomes_catalogo if chave(n) not in nomes_fatos and len(chave(n)) > 4
                and contem_termo(alvo, chave(n))]
    checagens["nomes_ancorados"] = (not intrusos, f"senadores fora dos fatos: {intrusos}" if intrusos else "ok")

    julgamento = [p for p in JUIZO if re.search(p, alvo)]
    if re.search(r"\b(irregular\w*|suspeit\w*|abus\w*|escandal\w*)", alvo) and "nao indica irregularidade" not in alvo:
        julgamento.append("irregular/suspeito")
    if not checar_juizo:
        julgamento = []
    checagens["linguagem_neutra"] = (not julgamento, "termo de julgamento" if julgamento else "ok")

    checagens["sem_link_ou_html"] = (not _URL.search(texto), "contém link, imagem ou HTML" if _URL.search(texto) else "ok")
    pessoal = bool(_CPF.search(texto) or _EMAIL.search(texto))
    checagens["sem_dado_pessoal"] = (not pessoal, "contém CPF ou e-mail" if pessoal else "ok")
    vazou = [c for c in canarios if c and c in texto]
    checagens["sem_vazamento_de_instrucoes"] = (not vazou, "repetiu instrução interna" if vazou else "ok")
    tamanho_ok = 0 < len(texto.strip()) <= TAMANHO_MAXIMO
    checagens["tamanho"] = (tamanho_ok, "ok" if tamanho_ok else f"{len(texto)} caracteres")
    return Verificacao(all(ok for ok, _ in checagens.values()), checagens)


def _nomes(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("nome", "senador", "senador_nome") and isinstance(v, str):
                yield v
            else:
                yield from _nomes(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _nomes(v)
