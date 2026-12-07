"""Normalização de texto compartilhada pelas etapas do agente."""
import re
import unicodedata

# Caracteres invisíveis usados para esconder instruções (zero-width, bidi, BOM, tags Unicode).
_INVISIVEIS = re.compile(
    "[​-‏‪-‮⁠-⁤⁦-⁩﻿\U000e0000-\U000e007f]"
)
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def limpar(texto: str) -> str:
    """NFKC, sem caracteres invisíveis ou de controle, espaços colapsados."""
    texto = unicodedata.normalize("NFKC", texto or "")
    texto = _INVISIVEIS.sub("", texto)
    texto = _CONTROLE.sub(" ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def chave(texto: str) -> str:
    """Forma de comparação: minúsculas, sem acento e só letras, dígitos, % e espaço."""
    texto = unicodedata.normalize("NFKD", limpar(texto).lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9% ]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def tokens(texto: str) -> list[str]:
    return chave(texto).split()


def contem_termo(texto_chave: str, termo: str) -> bool:
    """Termo inteiro (palavra ou expressão) dentro de um texto já passado por chave()."""
    return re.search(rf"(?<![a-z0-9]){re.escape(termo)}(?![a-z0-9])", texto_chave) is not None
