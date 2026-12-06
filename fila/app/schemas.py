"""Contrato da API: o que o ETL reverso envia e o que o analista registra."""
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Resultado = Literal["SEM_INCONSISTENCIA", "JUSTIFICADO", "EM_ESCLARECIMENTO", "ENCAMINHADO"]
Status = Literal["PENDENTE", "SEM_INCONSISTENCIA", "JUSTIFICADO", "EM_ESCLARECIMENTO", "ENCAMINHADO"]
MAX_ITENS_POR_LOTE = 5000


class ItemEntrada(BaseModel):
    """Uma competência da fila, como sai de painel/consultas.fila_verificacao."""

    model_config = ConfigDict(extra="forbid")

    senador_id: int = Field(gt=0)
    ano: int = Field(ge=2000, le=2100)
    mes: int = Field(ge=1, le=12)
    nome_senador: str = Field(min_length=1, max_length=200)
    partido_competencia: str | None = Field(default=None, max_length=50)
    uf_competencia: str | None = Field(default=None, min_length=2, max_length=2)
    valor_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    media_pares_partido: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    desvio_percentual_partido: Decimal | None = Field(default=None, max_digits=10, decimal_places=2)
    media_pares_uf: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    desvio_percentual_uf: Decimal | None = Field(default=None, max_digits=10, decimal_places=2)
    limiar: Decimal = Field(gt=0, le=1000, max_digits=6, decimal_places=2)

    @field_validator("uf_competencia")
    @classmethod
    def _uf_maiuscula(cls, v):
        return v.upper() if v else v


class LoteEntrada(BaseModel):
    """A fila completa de um ano (ADR 0006): o item ativo desse ano que não vier no lote é retirado.
    Um ano tem no máximo 81 cadeiras x 12 meses, bem abaixo do limite de itens."""

    model_config = ConfigDict(extra="forbid")

    ano: int = Field(ge=2000, le=2100)
    itens: list[ItemEntrada] = Field(max_length=MAX_ITENS_POR_LOTE)

    @field_validator("itens")
    @classmethod
    def _sem_repetidos(cls, itens):
        chaves = [(i.senador_id, i.ano, i.mes) for i in itens]
        if len(chaves) != len(set(chaves)):
            raise ValueError("o lote repete a mesma competência de um senador")
        return itens

    @model_validator(mode="after")
    def _itens_do_ano_do_lote(self):
        if any(i.ano != self.ano for i in self.itens):
            raise ValueError("todo item deve ser do ano do lote")
        return self


class ResumoLote(BaseModel):
    lote_id: str
    recebidos: int
    inseridos: int
    atualizados: int  # inclui o item retirado que voltou à fila
    inalterados: int
    retirados: int    # ativos do ano que não vieram no lote


class AcaoEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resultado: Resultado
    analista: str = Field(min_length=1, max_length=120)
    # Texto livre: não deve conter dado pessoal (CPF, endereço etc.).
    observacao: str | None = Field(default=None, max_length=1000)

    @field_validator("analista")
    @classmethod
    def _sem_espacos_nas_pontas(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("informe o analista")
        return v


class AcaoSaida(BaseModel):
    acao_id: int
    item_id: int
    resultado: Resultado
    analista: str
    observacao: str | None
    registrada_em: datetime


class ItemSaida(BaseModel):
    item_id: int
    senador_id: int
    ano: int
    mes: int
    nome_senador: str
    partido_competencia: str | None
    uf_competencia: str | None
    valor_total: Decimal
    media_pares_partido: Decimal | None
    desvio_percentual_partido: Decimal | None
    media_pares_uf: Decimal | None
    desvio_percentual_uf: Decimal | None
    limiar: Decimal
    status: Status
    lote_id: str
    recebido_em: datetime
    atualizado_em: datetime
    retirado_em: datetime | None


class ItemDetalhe(ItemSaida):
    acoes: list[AcaoSaida]


class PaginaItens(BaseModel):
    total: int
    itens: list[ItemSaida]
    aviso: str = "Indicador de verificação: a diferença em relação aos pares não indica irregularidade."
