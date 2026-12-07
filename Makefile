COMPOSE=docker compose

# Nomes próprios: não reutilizar UID/GID do shell.
export MODELING_UID ?= $(shell id -u)
export MODELING_GID ?= $(shell id -g)

.DEFAULT_GOAL := help

# Testes que preparam ou apagam dados rodam como dono do banco; $(1) é o comando do Compose.
dono = -e DB_USER="$$($(1) exec -T postgres printenv POSTGRES_USER)" -e DB_PASSWORD="$$($(1) exec -T postgres printenv POSTGRES_PASSWORD)"

.PHONY: help start down stop restart ps logs ingestion test cnpj-test build-ingestion cnpj migrate-cnpj migrate-cdc migrate-janela migrate-agenda agenda-comissoes janela janela-reset janela-test cdc-up cdc-register cdc-status cdc-test cdc-semantics cdc-replay-demo build-analytics lake-check lake-parquet test-lake docs docs-build db-shell clean

help:
	@printf '%s\n' \
		'Comandos disponíveis:' \
		'  make start            Sobe e aguarda o PostgreSQL ficar saudável' \
		'  make down             Derruba os contêineres' \
		'  make stop             Para os contêineres sem removê-los' \
		'  make restart          Reinicia o PostgreSQL' \
		'  make ps               Lista os contêineres' \
		'  make logs             Acompanha os logs' \
		'  make ingestion        Executa a ingestão' \
		'  make cnpj-test        Roda a integração CNPJ em PostgreSQL descartável' \
		'  make migrate-cnpj     Aplica o esquema CNPJ em banco existente' \
		'  make migrate-cdc      Cria a publication de CDC em banco existente' \
		'  make migrate-janela   Cria o esquema das janelas de despesas em banco existente' \
		'  make janela           Processa um lote das janelas de despesas (dado atrasado)' \
		'  make janela-reset     Recomeça as janelas do zero e reprocessa tudo' \
		'  make janela-test      Roda o teste da regra de dado atrasado' \
		'  make cdc-up           Sobe Zookeeper, Kafka e Kafka Connect' \
		'  make cdc-register     Registra o conector Debezium para despesas' \
		'  make cdc-status       Mostra o status do conector Debezium' \
		'  make cdc-test         Roda o teste de propagação de CDC (UPDATE -> Kafka)' \
		'  make cdc-semantics    Roda o teste de semântica de entrega (replay e deduplicação)' \
		'  make cdc-replay-demo  Executa a demonstração formatada de replay do CDC' \
		'  make test             Executa a ingestão e os testes' \
		'  make build-ingestion  Reconstrói a imagem do ingestor' \
		'  make cnpj             Executa a carga de empresas e sócios da RFB' \
		'  make build-analytics  Reconstrói a imagem da camada analítica' \
		'  make lake-check       Verifica DuckDB, Postgres e a pasta do lake' \
		'  make lake-parquet     Materializa despesas_enriquecidas em Parquet' \
		'  make lake             Materializa Parquet/Delta e compara consultas com o PostgreSQL' \
		'  make lake-freshness   Verifica o SLA desde a última execução completa do lake' \
		'  make airflow-up       Sobe o Airflow local em http://localhost:8080' \
		'  make airflow-test     Testa a definição dos DAGs sem executar a ingestão' \
		'  make lake-delta       Sincroniza despesas em Delta por id, preservando versões' \
		'  make test-lake        Roda os testes da camada analítica' \
		'  make models           Publica os modelos dimensionais com dbt' \
		'  make models-docs      Gera catálogo e linhagem dos modelos dbt' \
		'  make catalogo         Gera o catálogo e a linhagem publicados no site (em /catalogo/)' \
		'  make models-context   Atualiza contexto histórico oficial do ano (padrão 2024)' \
		'  make test-models      Valida os modelos em PostgreSQL descartável' \
		'  make quality          Roda os testes de qualidade nos modelos publicados e resume por dimensão' \
		'  make quality-report   Resume por dimensão a última execução do dbt (build ou test)' \
		'  make benchmark-lake   Compara PostgreSQL/Parquet/Delta/Iceberg por volume' \
		'  make benchmark-lake-real Mede a base real do OLTP em sessão somente leitura' \
		'  make painel           Sobe o painel Streamlit em http://localhost:8501' \
		'  make painel-stop      Para o painel Streamlit' \
		'  make test-painel      Confere as consultas do painel contra os marts publicados' \
		'  make agente-test      Testa as guardas e a verificação do agente (sem banco e sem LLM)' \
		'  make agente-status    Mostra se o agente está fechado por falta de créditos na API' \
		'  make agente-reabrir   Reabre o agente depois de recarregar os créditos' \
		'  make publicar-marts   Copia os marts para o Postgres da nuvem (DESTINO_URL=...)' \
		'  make fila             Sobe a API da fila de verificação (destino do ETL reverso) em http://localhost:8502/docs' \
		'  make fila-test        Testa a API da fila contra o PostgreSQL' \
		'  make seguranca        Reaplica papéis, minimização de CPF e retenção (E4)' \
		'  make test-seguranca   Testa acesso negado, minimização e descarte em banco descartável' \
		'  make lgpd-descarte    Mostra o que venceu o prazo de retenção, sem apagar' \
		'  make lgpd-descarte-aplicar  Apaga o que venceu e registra a execução' \
		'  make docs             Serve a documentação' \
		'  make docs-build       Constrói a imagem da documentação' \
		'  make db-shell         Abre o psql' \
		'  make clean            Derruba os contêineres e remove os volumes'

start:
	$(COMPOSE) up -d --wait postgres

down:
	$(COMPOSE) down

stop:
	$(COMPOSE) stop

restart:
	$(COMPOSE) restart postgres

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f postgres ingestion

build-ingestion:
	$(COMPOSE) build ingestion

migrate-cnpj: start
	$(COMPOSE) exec -T postgres sh -c 'psql --single-transaction -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /migrations/012_cnpj_owners.sql -f /migrations/013_donos_finais.sql'

migrate-cdc: start
	$(COMPOSE) exec -T postgres sh -c 'psql --single-transaction -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /migrations/014_cdc_publication.sql'

migrate-agenda: start
	$(COMPOSE) exec -T postgres sh -c 'psql --single-transaction -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /migrations/016_agenda_comissoes.sql'

# Agenda das comissões (reuniões e pautas oficiais) dos últimos AGENDA_COMISSOES_DIAS dias (padrão 90).
agenda-comissoes: migrate-agenda build-ingestion
	$(COMPOSE) run --rm ingestion python main.py agenda

migrate-janela: start
	$(COMPOSE) exec -T postgres sh -c 'psql --single-transaction -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /migrations/015_janela_despesas.sql'

janela: migrate-janela build-ingestion
	$(COMPOSE) run --rm ingestion python main.py janela

janela-reset: migrate-janela build-ingestion
	$(COMPOSE) run --rm ingestion python main.py janela --reiniciar

janela-test: migrate-janela build-ingestion
	$(COMPOSE) run --rm $(call dono,$(COMPOSE)) ingestion pytest -v -p no:cacheprovider /tests/test_janela_dado_atrasado.py

cdc-up: migrate-cdc
	$(COMPOSE) up -d --wait zookeeper kafka kafka-connect

cdc-register: cdc-up
	bash scripts/cdc/register-connector.sh

cdc-status:
	$(COMPOSE) exec -T kafka-connect curl -s http://localhost:8083/connectors/inflow-despesas-connector/status | python3 -m json.tool

cdc-test: cdc-register build-ingestion
	$(COMPOSE) run --rm $(call dono,$(COMPOSE)) -e CDC_INTEGRATION_TEST=1 ingestion pytest -q -p no:cacheprovider /tests/test_cdc_integration.py

cdc-semantics: cdc-register build-ingestion
	$(COMPOSE) run --rm $(call dono,$(COMPOSE)) -e CDC_INTEGRATION_TEST=1 ingestion pytest -v -p no:cacheprovider /tests/test_delivery_semantics.py

cdc-replay-demo: cdc-register build-ingestion
	$(COMPOSE) run --rm $(call dono,$(COMPOSE)) -v ./scripts:/scripts:ro -e KAFKA_HOST=kafka ingestion python /scripts/cdc/replay_demo.py

ingestion: migrate-cnpj migrate-janela migrate-agenda build-ingestion
	$(COMPOSE) run --rm ingestion

cnpj: migrate-cnpj
	$(COMPOSE) run --rm ingestion python main.py cnpj

test:
	@set -e; \
	compose='$(COMPOSE) -p inflow-test-suite -f docker-compose.yml -f tests/docker-compose.test.yml'; \
	trap "$$compose down --volumes --remove-orphans" EXIT; \
	$$compose up -d --build --wait postgres; \
	$$compose run --build --rm ingestion; \
	$$compose run --rm $(call dono,$$compose) ingestion pytest -q -p no:cacheprovider --ignore=/tests/test_cnpj_integration.py /tests
	$(MAKE) cnpj-test

cnpj-test:
	@set -e; \
	compose='$(COMPOSE) -p inflow-cnpj-integration -f tests/docker-compose.cnpj.yml'; \
	trap "$$compose down --volumes --remove-orphans" EXIT; \
	$$compose run --build --rm integration pytest -q -p no:cacheprovider /tests/test_cnpj_integration.py

build-analytics:
	$(COMPOSE) build analytics

.PHONY: lake lake-delta lake-consumption
lake: start build-analytics
	$(COMPOSE) run --rm analytics python main.py lake

lake-delta: start build-analytics
	$(COMPOSE) run --rm analytics python main.py delta

lake-consumption: lake

.PHONY: lake-freshness
lake-freshness:
	$(COMPOSE) run --rm --no-deps analytics python freshness.py

.PHONY: airflow-up airflow-test airflow-stop
airflow-up:
	$(COMPOSE) --profile orchestration up -d --build --wait airflow

airflow-test:
	$(COMPOSE) build airflow
	$(COMPOSE) run --rm --no-deps airflow python -m unittest discover -s /opt/inflow/tests -v

airflow-stop:
	$(COMPOSE) stop airflow airflow-db

lake-check: start
	$(COMPOSE) run --rm analytics python main.py check

lake-parquet: start
	$(COMPOSE) run --rm analytics python main.py parquet

test-lake:
	@echo 'Testes funcionais do lake: nomes dos testes, tempos das consultas e resultado final.'
	@set -e; \
	compose='$(COMPOSE) -p inflow-analytics-tests -f tests/docker-compose.analytics.yml'; \
	trap "$$compose down --volumes --remove-orphans" EXIT; \
	$$compose up -d --build --wait postgres; \
	$$compose run --build --rm analytics

BENCHMARK_ROWS ?= 10000 100000 1000000
BENCHMARK_REPETITIONS ?= 5
.PHONY: benchmark-lake benchmark-lake-real
benchmark-lake-real: start
	@mkdir -p resultados/benchmark-lake
	$(COMPOSE) run --build --rm benchmark-real --source oltp --repetitions $(BENCHMARK_REPETITIONS)

benchmark-lake:
	@mkdir -p resultados/benchmark-lake
	@echo 'Benchmark com dados sintéticos e banco descartável. Relatórios em resultados/benchmark-lake/.'
	@set -e; \
	compose='$(COMPOSE) -p inflow-lake-benchmark -f tests/docker-compose.benchmark.yml'; \
	trap "$$compose down --volumes --remove-orphans" EXIT; \
	$$compose up -d --wait postgres; \
	$$compose run --build --rm benchmark --rows $(BENCHMARK_ROWS) --repetitions $(BENCHMARK_REPETITIONS)

docs:
	$(COMPOSE) --profile docs up --build docs

docs-build:
	$(COMPOSE) --profile docs build docs

db-shell:
	$(COMPOSE) exec postgres \
		psql -U $${POSTGRES_USER:-inflow_user} \
		-d $${POSTGRES_DB:-inflow_db}

clean:
	$(COMPOSE) down -v

.PHONY: models models-docs models-prepare test-models catalogo
models-prepare:
	mkdir -p analytics/dbt/target analytics/dbt/logs

models: start models-prepare
	$(COMPOSE) run --build --rm modeling build

test-models:
	bash tests/modeling/run.sh

models-docs: start models-prepare
	$(COMPOSE) run --build --rm modeling docs generate

# Catálogo publicado: HTML único gerado em PostgreSQL descartável e copiado para o site.
catalogo:
	bash scripts/catalogo/gerar.sh

# Qualidade: testa os marts já publicados (sem reconstruir) e resume por dimensão.
# run_results.json é apagado antes para que uma falha de conexão não reporte o resultado
# de uma execução anterior. O código de saída vem do relatório: 1 se algum teste falhou.
.PHONY: quality quality-report
quality: start models-prepare
	rm -f analytics/dbt/target/run_results.json
	-$(COMPOSE) run --build --rm modeling test
	python3 scripts/quality/relatorio_qualidade.py --target analytics/dbt/target

quality-report:
	python3 scripts/quality/relatorio_qualidade.py --target analytics/dbt/target

CONTEXT_YEAR ?= 2024
.PHONY: models-context
models-context: start
	python3 scripts/modeling/atualizar_contexto.py --ano $(CONTEXT_YEAR)

.PHONY: painel painel-stop test-painel agente-test agente-status agente-reabrir publicar-marts fila fila-stop migrate-fila fila-test
painel: start
	$(COMPOSE) --profile painel up -d --build --wait painel
	@echo "Painel em http://localhost:8501"

painel-stop:
	$(COMPOSE) --profile painel stop painel

test-painel: start
	$(COMPOSE) --profile painel run --build --rm -v ./tests/painel:/tests/painel:ro painel \
		python -m pytest -v -p no:cacheprovider /tests/painel

# Agente: testes de guardas, planejamento, resolução e autoavaliação. Não precisam de banco nem de LLM.
agente-test:
	$(COMPOSE) --profile painel run --build --rm --no-deps -e ANTHROPIC_API_KEY= \
		-v ./tests/painel:/tests/painel:ro painel \
		python -m pytest -v -p no:cacheprovider /tests/painel/test_agente.py /tests/painel/test_llm.py /tests/painel/test_disjuntor.py

# Destino do ETL reverso: API que recebe a fila de verificação e registra a ação do analista.
migrate-fila: start
	$(COMPOSE) exec -T postgres sh -c 'psql --single-transaction -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /migrations/030_fila_verificacao.sql'

fila: migrate-fila
	$(COMPOSE) --profile fila up -d --build --wait fila
	@echo "API da fila em http://localhost:$${FILA_PORT:-8502}/docs"

fila-stop:
	$(COMPOSE) --profile fila stop fila

fila-test: migrate-fila
	$(COMPOSE) --profile fila run --build --rm $(call dono,$(COMPOSE)) -e DB_HOST=postgres -e DB_PORT=5432 \
		-v ./tests/fila:/tests/fila:ro -v ./scripts/sql/fila:/scripts/sql/fila:ro fila \
		sh -c 'pip install -q pytest httpx && python -m pytest -v -p no:cacheprovider /tests/fila'

# Disjuntor do agente: sem créditos na API, ele fecha até o dia seguinte (painel/agente/disjuntor.py).
agente-status:
	$(COMPOSE) --profile painel exec painel python agente_cli.py status

agente-reabrir:
	$(COMPOSE) --profile painel exec painel python agente_cli.py reabrir

# Deploy: copia analytics_marts e a data da última coleta para o Postgres da nuvem (docs/consumo/deploy.md).
publicar-marts: start
	bash scripts/deploy/publicar_marts.sh

# E4: privilégio mínimo e LGPD (docs/seguranca/). Os serviços já aplicam a segurança ao subir.
.PHONY: seguranca test-seguranca lgpd-descarte lgpd-descarte-aplicar
seguranca: start
	$(COMPOSE) run --rm seguranca

RETENCAO_ENV = $(COMPOSE) run --rm --entrypoint sh seguranca -c 'PGUSER=inflow_retencao PGPASSWORD="$$RETENCAO_DB_PASSWORD" psql -v ON_ERROR_STOP=1 -c "$$0"'

lgpd-descarte: seguranca
	$(RETENCAO_ENV) 'SELECT * FROM governanca.aplicar_retencao()'

lgpd-descarte-aplicar: seguranca
	$(RETENCAO_ENV) 'SELECT * FROM governanca.aplicar_retencao(false)'

test-seguranca: models-prepare
	@set -e; \
	compose='$(COMPOSE) -p inflow-seguranca-tests -f tests/docker-compose.seguranca.yml'; \
	trap "$$compose down --volumes --remove-orphans" EXIT; \
	$$compose up -d --wait postgres; \
	$$compose run --rm seguranca; \
	$$compose run --build --rm modeling build --vars '{"data_referencia_comissoes": "2024-12-31", "perfil_qualidade": "fixture"}'; \
	$$compose run --rm seguranca; \
	$$compose run --build --rm testes
