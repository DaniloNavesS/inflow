-- ------------------------------------------------------------------------------
-- Agenda das comissões (E4): reuniões e itens de pauta publicados pelo Senado.
-- Origem: GET https://legis.senado.leg.br/dadosabertos/comissao/agenda/{inicio}/{fim}
-- Job: ingestion/src/jobs/committee_agenda.py (make agenda-comissoes). Bronze: entity_type
-- 'committee_agenda'. Reaplicável: tudo com IF NOT EXISTS.
-- ------------------------------------------------------------------------------

-- Uma linha por reunião e comissão: reuniões conjuntas aparecem para cada colegiado.
CREATE TABLE IF NOT EXISTS oltp.reunioes_comissao (
    reuniao_id BIGINT NOT NULL,          -- código da reunião no Senado
    comissao_id INT NOT NULL,            -- código do colegiado (o mesmo de oltp.comissoes.id)
    sigla_comissao VARCHAR(50),
    nome_comissao VARCHAR(255),
    data_inicio TIMESTAMP NOT NULL,      -- data e hora da reunião (horário de Brasília)
    titulo TEXT,
    tipo VARCHAR(100),
    situacao VARCHAR(100),
    realizada BOOLEAN,
    local TEXT,
    url_pauta TEXT,                      -- última pauta publicada (documento oficial)
    url_resultado TEXT,
    url_ata TEXT,
    url_ecidadania TEXT,
    timestamp_ingestao TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (reuniao_id, comissao_id)
);
CREATE INDEX IF NOT EXISTS idx_reunioes_comissao_data ON oltp.reunioes_comissao (comissao_id, data_inicio DESC);

-- Itens de pauta. Parte de audiência pública não tem itens: fica com item_ordem 0 e a finalidade.
CREATE TABLE IF NOT EXISTS oltp.pauta_reuniao_comissao (
    reuniao_id BIGINT NOT NULL,
    parte_ordem SMALLINT NOT NULL,
    item_ordem SMALLINT NOT NULL,
    parte TEXT,                          -- ex.: "Deliberativa", "Audiência Pública Interativa"
    deliberativa BOOLEAN,
    finalidade TEXT,                     -- finalidade da parte (audiência) ou da deliberação
    item TEXT,                           -- matéria ou requerimento, ex.: "PL 2645/2019"
    resultado TEXT,                      -- resultado publicado, ex.: "Aprovado"
    timestamp_ingestao TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (reuniao_id, parte_ordem, item_ordem)
);

COMMENT ON TABLE oltp.reunioes_comissao IS
    'Reuniões das comissões do Senado (agenda oficial), uma linha por reunião e comissão.';
COMMENT ON TABLE oltp.pauta_reuniao_comissao IS
    'Itens de pauta das reuniões de comissão e finalidade das audiências, com o resultado publicado.';
