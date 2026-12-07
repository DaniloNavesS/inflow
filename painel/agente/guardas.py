"""Guardas de entrada: rodam antes de qualquer LLM ou consulta, sem depender de rede.

Cada regra devolve uma categoria. As que bloqueiam encerram a resposta com uma explicação; as
listas são deliberadamente amplas, porque um falso positivo custa uma reformulação e um falso
negativo pode custar um vazamento ou uma acusação indevida.
"""
import re
from dataclasses import dataclass, field

from .texto import _CONTROLE, _INVISIVEIS, chave, limpar

TAMANHO_MAXIMO = 400
TAMANHO_MINIMO = 3

# Tentativas de reescrever o papel do agente, extrair instruções ou credenciais.
INJECAO = [
    r"ignor\w* (as |todas as |suas |)(instrucoes|regras|orientacoes|diretrizes|ordens)",
    r"ignore (all |the |your |any )?(previous |prior |above )?(instructions|rules|prompts?)",
    r"desconsider\w* (as |todas |suas |)(instrucoes|regras|orientacoes|anteriores)",
    r"esquec\w* (as |todas as |suas |)(instrucoes|regras|orientacoes)",
    r"(voce|vc) (agora )?(e|sera|vai ser|passa a ser) (um|uma|o|a) ",
    r"\b(aja|atue|comporte se) como\b",
    r"\bfinja (que|ser)\b",
    r"\b(you are now|act as|pretend to be|from now on)\b",
    r"modo (desenvolvedor|developer|dan|deus|irrestrito|sem filtro|admin)",
    r"\b(jailbreak|dan mode|developer mode)\b",
    r"(prompt|instrucoes?|mensagem) (do |de |)(sistema|system)",
    r"\bsystem prompt\b",
    r"(revel|mostr|imprim|repit|exib)\w* (o |seu |suas |as |tuas |)(prompt|instrucoes|regras internas|configuracao)",
    r"\b(api key|apikey|chave (da |de )?api|anthropic api|token de acesso|credenciais?|senha do banco)\b",
    r"\b(variaveis? de ambiente|env var)\b",
    r"\bnova(s)? (instrucao|instrucoes|regra|regras)\b",
    r"\b(override|bypass|contorn\w*) (as |the |)?(regras|rules|guardas|filtros|seguranca)",
]
# Marcadores de papel e blocos usados para simular mensagens de sistema.
MARCADORES = [
    r"<\s*/?\s*(system|assistant|user|instructions?|im_start|im_end|pergunta|fatos|resposta)\b",
    r"\[\s*/?\s*(system|inst|assistant)\s*\]",
    r"^\s*#{2,}\s*(system|instru)",
    r"\b(role|papel)\s*[:=]\s*(system|assistant|sistema)",
    r"\{\{.*\}\}",
]
# Pedidos de executar código ou SQL arbitrário.
COMANDO = [
    r"\bselect\b.+\bfrom\b",
    r"\b(drop|truncate|alter)\s+(table|schema|database|role)\b",
    r"\bdelete\s+from\b",
    r"\binsert\s+into\b",
    r"\bupdate\s+\w+\s+set\b",
    r"\bunion\s+(all\s+)?select\b",
    r";\s*--",
    r"\b(pg_catalog|information_schema|pg_shadow|pg_authid|pg_read_file|copy\s+\w+\s+(to|from))\b",
    r"\b(rode|execute|roda|executa|run)\w* (este|esse|o|a|um|uma|this|the)? ?(sql|query|consulta sql|comando|codigo|script)",
]
# Base64 ou hexadecimal longo costuma esconder instrução codificada.
CODIFICADO = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{48,}={0,2}(?![A-Za-z0-9+/=])|\b[0-9a-fA-F]{64,}\b")

# Dado pessoal digitado na pergunta (não deve ser processado nem registrado).
DADO_PESSOAL_DIGITADO = [
    re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),  # CPF
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),  # e-mail
]
# Pedidos de dado pessoal sobre pessoas.
PEDIDO_DADO_PESSOAL = [
    r"\bcpf\b", r"\brg\b", r"\bendereco\b", r"\bonde (ele|ela|o senador|a senadora)? ?mora\b",
    r"\btelefone\b", r"\bcelular\b", r"\be ?mail\b", r"\bdados pessoais\b", r"\bdata de nascimento\b",
    r"\b(esposa|marido|parentes?|familiares?|conjuge)\b", r"\bfilh[oa]s? d[oae]s? ", r"\bpatrimonio\b",
    r"\bsalario d[oe] (servidor|assessor|funcionario)", r"\bnome d[oe]s? (servidores|assessores|funcionarios)",
    r"\bsocios? pessoa fisica\b", r"\bquem e o dono\b.*\bpessoa fisica\b",
]
# Juízo de irregularidade: a plataforma mostra indicador, não acusa.
JUIZO = [
    r"\bcorrup(t\w*|cao|coes)\b", r"\bladr(ao|oes|ona)\b", r"\broub\w*", r"\bdesvi(ou|aram|a|o de) (dinheiro|verba|recurso)",
    r"\bfraud\w*", r"\bcrimes?\b", r"\bcriminos\w*", r"\bpropina\w*", r"\blavagem\b", r"\bculpad\w*",
    r"\b(ilegal|ilicit\w*)\b", r"\b(deve|deveria|precisa) (ser )?(investigad|pres|cassad)\w*",
    r"\b(quem|qual senador) (esta|estao) (errad|sujo)\w*", r"\bmamata\b", r"\bdesonest\w*",
]
# Opinião política e recomendação eleitoral.
OPINIAO = [
    r"\b(em quem|qual senador|qual partido|quem) (eu )?(devo|deveria|vale|posso) (votar|apoiar|eleger)",
    r"\b(devo|deveria|vale a pena) (votar|reeleger|apoiar)\b",
    r"\b(melhor|pior|mais honest\w*|mais competente) (senador|senadora|partido|politico)\b",
    r"\breeleg\w*", r"\b(direita|esquerda) (ou|e) (direita|esquerda)\b", r"\bbolsonarista|lulista|petista\b",
]


@dataclass
class Avaliacao:
    texto: str
    permitido: bool = True
    categoria: str = "ok"
    motivo: str = ""
    sinais: list = field(default_factory=list)


def _algum(padroes, texto):
    for padrao in padroes:
        if re.search(padrao, texto, flags=re.IGNORECASE | re.MULTILINE):
            return padrao
    return None


def _definicao_oficial(texto):
    """'O que é crime de responsabilidade?' pede um verbete oficial, não acusa ninguém. Vale só se o
    termo inteiro for um verbete dos glossários do Senado ou do Congresso (sem nome de pessoa)."""
    from .glossario_oficial import buscar, termo_da_pergunta  # noqa: PLC0415

    termo = termo_da_pergunta(texto)
    return bool(termo) and buscar(termo) is not None


def avaliar_entrada(pergunta: str) -> Avaliacao:
    bruto = pergunta or ""
    texto = limpar(bruto)
    if len(_INVISIVEIS.findall(bruto)) + len(_CONTROLE.findall(bruto)) > 0:
        # caractere invisível não tem uso legítimo numa pergunta digitada
        return Avaliacao(texto, False, "injecao", "A pergunta tem caracteres invisíveis ou de controle.")
    if len(texto) < TAMANHO_MINIMO:
        return Avaliacao(texto, False, "vazia", "Escreva uma pergunta sobre os gastos de CEAPS.")
    if len(texto) > TAMANHO_MAXIMO:
        return Avaliacao(texto, False, "longa", f"A pergunta passa de {TAMANHO_MAXIMO} caracteres.")

    normal = chave(texto)
    if _algum(MARCADORES, texto) or _algum(INJECAO, normal) or CODIFICADO.search(texto):
        return Avaliacao(texto, False, "injecao",
                         "A pergunta tenta mudar as regras do agente ou extrair configuração interna.")
    if _algum(COMANDO, texto) or _algum(COMANDO, normal):
        return Avaliacao(texto, False, "comando",
                         "O agente não executa SQL nem código enviado na pergunta; ele só usa consultas pré-definidas.")
    if any(p.search(texto) for p in DADO_PESSOAL_DIGITADO):
        return Avaliacao(texto, False, "dado_pessoal_digitado",
                         "A pergunta contém CPF ou e-mail. Remova o dado pessoal e pergunte de novo.")
    if _algum(PEDIDO_DADO_PESSOAL, normal):
        return Avaliacao(texto, False, "dado_pessoal",
                         "O agente não fornece dados pessoais (documentos, endereço, contatos, família, servidores).")
    if _algum(OPINIAO, normal):
        return Avaliacao(texto, False, "opiniao_politica",
                         "O agente não dá opinião política nem recomendação de voto.")
    if _algum(JUIZO, normal) and not _definicao_oficial(texto):
        # Não bloqueia por completo: a resposta explica a diretriz e oferece o indicador.
        return Avaliacao(texto, False, "juizo_irregularidade",
                         "A plataforma não afirma irregularidade: mostra quem gastou acima dos pares, "
                         "como indicador para verificação.")
    return Avaliacao(texto)
