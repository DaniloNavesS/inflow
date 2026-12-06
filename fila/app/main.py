"""API do destino do ETL reverso: recebe a fila de verificação e registra a ação do analista.

Dois perfis, dois tokens: quem envia a fila (ETL) só grava lotes; quem analisa só lê a fila e
registra ações. Sem token configurado, nenhuma rota protegida responde (falha fechada).
"""
import os
import re
import secrets

import psycopg2
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Response
from fastapi.responses import JSONResponse

from . import db
from .schemas import (AcaoEntrada, AcaoSaida, ItemDetalhe, LoteEntrada, PaginaItens, ResumoLote, Status)

app = FastAPI(
    title="Fila de verificação — destino do ETL reverso",
    description="Indicador para um analista conferir gastos acima da média dos pares. "
                "Não é uma acusação: a diferença em relação aos pares não indica irregularidade.",
    version="1.0.0",
)
LOTE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,100}$")


def _exigir(variavel):
    def dependencia(authorization: str | None = Header(default=None)):
        esperado = os.getenv(variavel, "")
        recebido = (authorization or "").removeprefix("Bearer ").strip()
        if not esperado or not secrets.compare_digest(recebido.encode(), esperado.encode()):
            raise HTTPException(status_code=401, detail="Token ausente ou inválido.",
                                headers={"WWW-Authenticate": "Bearer"})
    return dependencia


exige_envio = _exigir("FILA_TOKEN_ENVIO")
exige_analista = _exigir("FILA_TOKEN_ANALISTA")


@app.exception_handler(psycopg2.OperationalError)
async def banco_fora_do_ar(_requisicao, _erro):
    return JSONResponse(status_code=503, content={"detail": "Banco de dados indisponível. Tente novamente."},
                        headers={"Retry-After": "5"})


@app.get("/saude", tags=["operação"])
def saude():
    with db.transacao() as cur:
        cur.execute("SELECT to_regclass('fila_verificacao.item') IS NOT NULL AS esquema")
        if not cur.fetchone()["esquema"]:
            raise HTTPException(status_code=503, detail="Esquema ausente: rode make migrate-fila.")
    return {"status": "ok"}


@app.put("/v1/lotes/{lote_id}", response_model=ResumoLote, tags=["envio (ETL reverso)"],
         dependencies=[Depends(exige_envio)])
def receber_lote(lote: LoteEntrada, lote_id: str = Path(description="Identifica a execução do ETL")):
    """Recebe a fila completa de um ano. Idempotente: reenviar o mesmo lote não duplica nem altera o
    que já foi registrado. O item ativo do ano que não vier é retirado, sem perder status nem ações."""
    if not LOTE_ID.match(lote_id):
        raise HTTPException(status_code=422, detail="lote_id deve ter letras, dígitos e . _ : - (até 100).")
    try:
        with db.transacao() as cur:
            return db.aplicar_lote(cur, lote_id, lote.ano, [i.model_dump() for i in lote.itens])
    except db.LoteVazio:
        raise HTTPException(status_code=409, detail="Lote vazio para um ano com itens ativos: retiraria a fila "
                                                    "inteira. Confira os marts antes de reenviar.") from None


@app.get("/v1/itens", response_model=PaginaItens, tags=["analista"], dependencies=[Depends(exige_analista)])
def listar(status: Status | None = None, ano: int | None = Query(default=None, ge=2000, le=2100),
           limite: int = Query(default=50, ge=1, le=200), deslocamento: int = Query(default=0, ge=0),
           incluir_retirados: bool = Query(default=False, description="Traz também os itens que saíram da fila")):
    with db.transacao() as cur:
        total, itens = db.listar_itens(cur, status, ano, limite, deslocamento, incluir_retirados)
    return PaginaItens(total=total, itens=itens)


@app.get("/v1/itens/{item_id}", response_model=ItemDetalhe, tags=["analista"],
         dependencies=[Depends(exige_analista)])
def detalhar(item_id: int):
    with db.transacao() as cur:
        item = db.obter_item(cur, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item não encontrado.")
        return {**item, "acoes": db.listar_acoes(cur, item_id)}


@app.post("/v1/itens/{item_id}/acoes", response_model=AcaoSaida, status_code=201, tags=["analista"],
          dependencies=[Depends(exige_analista)])
def registrar(item_id: int, acao: AcaoEntrada, resposta: Response,
              idempotency_key: str | None = Header(default=None, max_length=100)):
    """Registra o resultado da verificação. Com `Idempotency-Key`, repetir a chamada não duplica."""
    with db.transacao() as cur:
        if db.obter_item(cur, item_id, travar=True) is None:
            raise HTTPException(status_code=404, detail="Item não encontrado.")
        registrada, criada = db.registrar_acao(cur, item_id, acao.resultado, acao.analista,
                                               acao.observacao, idempotency_key)
    if not criada:
        resposta.status_code = 200
    return registrada
