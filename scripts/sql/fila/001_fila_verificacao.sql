-- Destino do ETL reverso (E4): fila de verificação dos gastos acima da média dos pares.
-- A fila é um indicador para um analista conferir, não uma acusação. Esquema próprio e gravável,
-- separado de analytics_marts (que o painel só lê) e do OLTP.

CREATE SCHEMA IF NOT EXISTS fila_verificacao;

-- Um item por competência de um senador. A chave natural torna o envio idempotente: reenviar o
-- mesmo lote não duplica linhas nem apaga o que o analista já registrou.
CREATE TABLE IF NOT EXISTS fila_verificacao.item (
    item_id BIGSERIAL PRIMARY KEY,
    senador_id INT NOT NULL,
    ano SMALLINT NOT NULL CHECK (ano BETWEEN 2000 AND 2100),
    mes SMALLINT NOT NULL CHECK (mes BETWEEN 1 AND 12),
    nome_senador TEXT NOT NULL,
    partido_competencia TEXT,
    uf_competencia CHAR(2),
    valor_total NUMERIC(14, 2) NOT NULL,
    media_pares_partido NUMERIC(14, 2),
    desvio_percentual_partido NUMERIC(10, 2),
    media_pares_uf NUMERIC(14, 2),
    desvio_percentual_uf NUMERIC(10, 2),
    limiar NUMERIC(6, 2) NOT NULL,
    hash_payload CHAR(64) NOT NULL, -- muda só se um valor enviado mudar
    lote_id TEXT NOT NULL,          -- identifica a execução do ETL que enviou por último
    status TEXT NOT NULL DEFAULT 'PENDENTE'
        CHECK (status IN ('PENDENTE', 'SEM_INCONSISTENCIA', 'JUSTIFICADO', 'EM_ESCLARECIMENTO', 'ENCAMINHADO')),
    recebido_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (senador_id, ano, mes)
);
CREATE INDEX IF NOT EXISTS ix_fila_item_status ON fila_verificacao.item (status, ano, mes);

-- Registro de ações do analista: só se acrescenta, nunca se altera.
CREATE TABLE IF NOT EXISTS fila_verificacao.acao (
    acao_id BIGSERIAL PRIMARY KEY,
    item_id BIGINT NOT NULL REFERENCES fila_verificacao.item(item_id),
    resultado TEXT NOT NULL
        CHECK (resultado IN ('SEM_INCONSISTENCIA', 'JUSTIFICADO', 'EM_ESCLARECIMENTO', 'ENCAMINHADO')),
    analista TEXT NOT NULL CHECK (length(btrim(analista)) > 0),
    observacao TEXT,
    chave_idempotencia TEXT, -- o cliente repete a mesma chave ao reenviar uma ação
    registrada_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_fila_acao_chave
    ON fila_verificacao.acao (item_id, chave_idempotencia) WHERE chave_idempotencia IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_fila_acao_item ON fila_verificacao.acao (item_id, registrada_em);

-- ADR 0006, condição 1: a competência que sai da fila é RETIRADA, nunca apagada. O item guarda
-- quando e em qual lote saiu; o status e as ações do analista continuam como estavam. Se ela
-- voltar à fila num lote seguinte, é reativada. O arquivo é reaplicado a cada migrate-fila, por isso
-- as mudanças usam IF NOT EXISTS.
ALTER TABLE fila_verificacao.item ADD COLUMN IF NOT EXISTS retirado_em TIMESTAMPTZ;
ALTER TABLE fila_verificacao.item ADD COLUMN IF NOT EXISTS lote_retirada TEXT;
CREATE INDEX IF NOT EXISTS ix_fila_item_ativos ON fila_verificacao.item (ano) WHERE retirado_em IS NULL;

-- Histórico das entradas e saídas da fila: só se acrescenta, nunca se altera.
CREATE TABLE IF NOT EXISTS fila_verificacao.movimento (
    movimento_id BIGSERIAL PRIMARY KEY,
    item_id BIGINT NOT NULL REFERENCES fila_verificacao.item(item_id),
    evento TEXT NOT NULL CHECK (evento IN ('RETIRADO', 'REATIVADO')),
    lote_id TEXT NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_fila_movimento_item ON fila_verificacao.movimento (item_id, registrado_em);
