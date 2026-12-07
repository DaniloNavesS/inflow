"""Finalidade oficial das comissões (snapshot versionado, sem acesso à rede).

`comissoes_oficiais.json` é gerado por `scripts/agente/atualizar_finalidade_comissoes.py` a partir
dos Dados Abertos do Senado (finalidade de CPIs, subcomissões e comissões temporárias) e das
atribuições do Regimento Interno (comissões permanentes). O texto do usuário só escolhe a comissão.
"""
import json
from functools import lru_cache
from pathlib import Path

from .texto import chave

ARQUIVO = Path(__file__).with_name("comissoes_oficiais.json")


@lru_cache(maxsize=1)
def _dados():
    try:
        return json.loads(ARQUIVO.read_text(encoding="utf-8")).get("comissoes", {})
    except (OSError, ValueError):
        return {}


def por_codigo(codigo):
    """Comissão pelo código do Senado (o mesmo de dim_comissao.comissao_id) ou None."""
    try:
        c = _dados().get(str(int(codigo)))
    except (TypeError, ValueError):
        return None
    return dict(c, codigo=int(codigo)) if c else None


def buscar(termo):
    """Comissão pela sigla ("CCJ") ou pelo nome completo, sem acento nem caixa. None se não achar."""
    alvo = chave(termo or "")
    if not alvo:
        return None
    for codigo, c in _dados().items():
        if alvo == chave(c.get("sigla") or "") or alvo == chave(c.get("nome") or ""):
            return dict(c, codigo=int(codigo))
    # "comissão de meio ambiente" sem o "de" ou com outra preposição: nome contido, só se único
    candidatos = [(codigo, c) for codigo, c in _dados().items()
                  if len(alvo) >= 12 and alvo in chave(c.get("nome") or "")]
    if len(candidatos) == 1:
        codigo, c = candidatos[0]
        return dict(c, codigo=int(codigo))
    return None
