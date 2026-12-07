#!/bin/sh
# Aplica minimização, LGPD e papéis. Idempotente. Usa as variáveis PG* (conexão como dono do banco)
# e as senhas dos papéis. Chamado pelo serviço `seguranca` do Compose e pelos testes.
set -eu
export PGOPTIONS="-c client_min_messages=warning ${PGOPTIONS:-}"
sql="$(cd "$(dirname "$0")/.." && pwd)"

# Tabelas que os papéis e a minimização citam e que não vêm do initdb (volumes antigos ou banco
# sem `make ingestion`). Todas as migrações abaixo são idempotentes.
psql -q -v ON_ERROR_STOP=1 --single-transaction \
    -f "$sql/oltp/012_cnpj_owners.sql" \
    -f "$sql/oltp/013_donos_finais.sql" \
    -f "$sql/oltp/015_janela_despesas.sql" \
    -f "$sql/oltp/016_agenda_comissoes.sql" \
    -f "$sql/fila/001_fila_verificacao.sql"

psql -q -v ON_ERROR_STOP=1 --single-transaction \
    -v banco="${PGDATABASE:?}" \
    -v senha_ingestao="${INGESTAO_DB_PASSWORD:?}" \
    -v senha_lake="${LAKE_DB_PASSWORD:?}" \
    -v senha_transformacao="${TRANSFORMACAO_DB_PASSWORD:?}" \
    -v senha_painel="${PAINEL_DB_PASSWORD:?}" \
    -v senha_etl_reverso="${ETL_REVERSO_DB_PASSWORD:?}" \
    -v senha_fila="${FILA_DB_PASSWORD:?}" \
    -v senha_cdc="${CDC_DB_PASSWORD:?}" \
    -v senha_retencao="${RETENCAO_DB_PASSWORD:?}" \
    -f "$sql/seguranca/001_minimizacao_cpf.sql" \
    -f "$sql/seguranca/002_lgpd.sql" \
    -f "$sql/seguranca/003_papeis.sql"

echo "Segurança aplicada: minimização de CPF, retenção e papéis."
