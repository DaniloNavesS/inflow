#!/usr/bin/env bash
# Gera o catálogo e a linhagem do dbt num único HTML (`dbt docs generate --static`) e o copia
# para documentation/static/catalogo/, de onde o site o publica em /catalogo/.
#
# Roda num PostgreSQL descartável, com o esquema de scripts/sql/oltp e a origem vazia, igual ao
# primeiro passo de `make test-models`. O catálogo descreve estrutura (tabelas, colunas, tipos,
# descrições, testes e linhagem até as exposições), não os dados da base real: por isso pode
# rodar no GitHub Actions sem chamar as APIs do Senado.
set -euo pipefail
cd "$(dirname "$0")/../.."

export MODELING_UID="${MODELING_UID:-$(id -u)}"
export MODELING_GID="${MODELING_GID:-$(id -g)}"
destino=documentation/static/catalogo
saida=$(mktemp -d)
compose=(docker compose -p inflow-catalogo -f tests/modeling/compose.yml)
VARS='{"data_referencia_comissoes": "2024-12-31", "perfil_qualidade": "fixture"}'

trap '"${compose[@]}" down --volumes --remove-orphans; rm -rf "$saida"' EXIT
"${compose[@]}" up -d --wait postgres
"${compose[@]}" run --build --rm -v "$saida:/app/dbt/target" --entrypoint sh modeling -c \
  "dbt build --vars '$VARS' && dbt docs generate --static --vars '$VARS'"

mkdir -p "$destino"
cp "$saida/static_index.html" "$destino/index.html"
echo "Catálogo em $destino/index.html ($(du -h "$destino/index.html" | cut -f1))"
