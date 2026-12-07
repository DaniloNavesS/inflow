#!/usr/bin/env bash
# Publica os marts no Postgres da nuvem que o painel em deploy lê.
#
# O pipeline (ingestão, lake, dbt) continua rodando localmente. Este script copia para o banco
# da nuvem só o que o painel e o agente consultam:
#   - o esquema analytics_marts inteiro (tabelas, índices e dados), recriado a cada execução;
#   - de monitoring.pipeline_runs, só pipeline_name, status e finished_at (data da última coleta).
# Nada do oltp, do bronze nem dos esquemas de governança sai da máquina local.
#
# Uso:
#   DESTINO_URL='postgresql://dono:senha@host/banco?sslmode=require' \
#   LEITOR=painel_leitura bash scripts/deploy/publicar_marts.sh
#
# DESTINO_URL  obrigatório: usuário com permissão de criar esquemas no banco da nuvem.
# LEITOR       opcional: papel que o painel usa na nuvem; recebe só leitura do que foi copiado.
# ORIGEM       `docker` (padrão: o Postgres do Compose) ou `url` (usa ORIGEM_URL e os clientes
#              pg_dump e psql instalados na máquina).
set -euo pipefail
cd "$(dirname "$0")/../.."

: "${DESTINO_URL:?Defina DESTINO_URL com a URL do Postgres da nuvem}"
ORIGEM="${ORIGEM:-docker}"
LEITOR="${LEITOR:-}"

if [[ "$ORIGEM" == docker ]]; then
  compose=(docker compose)
  origem_dump() {
    "${compose[@]}" exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"' -- "$@"
  }
  origem_psql() {
    "${compose[@]}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"' -- "$@"
  }
  # O psql do contêiner fala com a nuvem; a máquina não precisa de cliente do Postgres instalado.
  destino_psql() { "${compose[@]}" exec -T postgres psql "$DESTINO_URL" -v ON_ERROR_STOP=1 -q "$@"; }
else
  : "${ORIGEM_URL:?Com ORIGEM=url, defina ORIGEM_URL}"
  origem_dump() { pg_dump "$ORIGEM_URL" "$@"; }
  origem_psql() { psql "$ORIGEM_URL" "$@"; }
  destino_psql() { psql "$DESTINO_URL" -v ON_ERROR_STOP=1 -q "$@"; }
fi

echo "1/4 Conferindo a origem"
marts=$(origem_psql -At -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'analytics_marts'")
if [[ "$marts" -eq 0 ]]; then
  echo "A origem não tem tabelas em analytics_marts. Rode 'make ingestion' e 'make models' antes." >&2
  exit 1
fi

echo "2/4 Copiando analytics_marts ($marts tabelas)"
# --clean --if-exists recria o esquema; --no-owner/--no-privileges: na nuvem, dono é quem restaura.
origem_dump --schema=analytics_marts --clean --if-exists --no-owner --no-privileges \
  | destino_psql --single-transaction -o /dev/null

echo "3/4 Copiando a data da última coleta"
destino_psql -c "CREATE SCHEMA IF NOT EXISTS monitoring;
  CREATE TABLE IF NOT EXISTS monitoring.pipeline_runs (
      pipeline_name TEXT NOT NULL, status TEXT NOT NULL, finished_at TIMESTAMPTZ);"
{
  echo "BEGIN;"
  echo "TRUNCATE monitoring.pipeline_runs;"
  echo "COPY monitoring.pipeline_runs (pipeline_name, status, finished_at) FROM STDIN;"
  origem_psql -c "COPY (SELECT pipeline_name, status, finished_at FROM monitoring.pipeline_runs
                        WHERE status = 'success') TO STDOUT"
  printf '\\.\n'
  echo "COMMIT;"
} | destino_psql

echo "4/4 Permissões"
if [[ -n "$LEITOR" ]]; then
  destino_psql -v leitor="$LEITOR" <<'SQL'
GRANT USAGE ON SCHEMA analytics_marts, monitoring TO :"leitor";
GRANT SELECT ON ALL TABLES IN SCHEMA analytics_marts TO :"leitor";
GRANT SELECT (pipeline_name, status, finished_at) ON monitoring.pipeline_runs TO :"leitor";
ALTER ROLE :"leitor" SET default_transaction_read_only = on;
SQL
  echo "Leitura concedida a $LEITOR."
else
  echo "LEITOR não definido: o painel vai usar o mesmo usuário de DESTINO_URL (não recomendado)."
fi

linhas=$(destino_psql -At -c "SELECT count(*) FROM analytics_marts.gestao_comparacao_despesas_mensais")
echo "Publicado: $marts tabelas; gestao_comparacao_despesas_mensais com $linhas linhas no destino."
