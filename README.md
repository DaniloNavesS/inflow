# Mandato Aberto

Plataforma de dados sobre os gastos da Cota para o Exercício da Atividade Parlamentar dos Senadores
(CEAPS), construída com dados abertos do Senado Federal. Ela compara o gasto mensal de cada senador
com os pares do mesmo partido e da mesma UF, para priorizar o que verificar primeiro. Estar acima da
média é um indicador para verificar, não uma acusação.

**Documentação completa:** https://danilonavess.github.io/inflow/docs/intro (fonte em [`docs/`](docs/)).

**Painel publicado:** https://mandato-aberto-painel.vercel.app

## Executar do zero

Requer Docker, Docker Compose e GNU Make.

```bash
cp .env.example .env
make ingestion   # sobe o PostgreSQL, aplica as migrações e carrega as APIs do Senado
make models      # dbt build: publica fatos, dimensões e métricas em analytics_marts
make painel      # painel em http://localhost:8501
```

O banco fica em `localhost:5433` (`inflow_db`, usuário `inflow_user`, senha `inflow_pass`, valores
de `.env.example`; é o dono, para administração, e cada serviço usa o
próprio [papel](docs/seguranca/acesso.md)). Para reprocessar, execute `make ingestion` de novo: a carga é idempotente. A carga
de sócios de fornecedores (CNPJ da Receita Federal) baixa cerca de 2,1 GB na primeira execução do mês;
para desligá-la, use `ENABLE_CNPJ_OWNERS=0` no `.env`.

O passo a passo com validações e variáveis de ambiente está em
[`docs/como-executar.mdx`](docs/como-executar.mdx).

## Comandos

| Etapa | Comando | O que faz |
|---|---|---|
| Origem (E1) | `make start` | Sobe o PostgreSQL e aguarda o healthcheck |
| | `make ingestion` | Migrações + carga das APIs do Senado |
| | `make db-shell` | Abre o `psql` |
| Mudanças e lake (E2) | `make cdc-up`, `make cdc-register` | Sobe Kafka/Debezium e registra o conector de despesas |
| | `make cdc-test`, `make cdc-semantics`, `make cdc-replay-demo` | Propagação, semântica de entrega e replay |
| | `make janela`, `make janela-test` | Regra de dado atrasado |
| | `make lake`, `make lake-freshness` | Parquet/Delta, comparação com o PostgreSQL e SLA do lake |
| Camada analítica (E3) | `make models`, `make test-models` | `dbt build` e validação em banco descartável |
| | `make quality` | Testes de qualidade dos marts, resumidos por dimensão |
| | `make models-docs` | Catálogo e linhagem do dbt |
| | `make airflow-up`, `make airflow-test` | Airflow em http://localhost:8080 e teste dos DAGs |
| Consumo (E4) | `make painel`, `make test-painel` | Painel Streamlit e testes das consultas |
| | `make agente-test` | Testes do agente de perguntas (guardrails, sem LLM) |
| Governança (E4) | `make seguranca`, `make test-seguranca` | Papéis por serviço e teste de acesso negado |
| | `make lgpd-descarte`, `make lgpd-descarte-aplicar` | Simula e aplica o descarte por prazo de retenção |
| Testes gerais | `make test`, `make test-lake`, `make cnpj-test` | Suítes em bancos descartáveis |
| Documentação | `make docs` | Site Docusaurus em http://localhost:3000 |
| Ambiente | `make ps`, `make logs`, `make down`, `make clean` | `clean` apaga também os volumes |

`make help` lista todos os alvos.

## Pergunta central

As consultas da pergunta central de 2024 estão em `scripts/sql/analytics/001_pergunta_central.sql`:
gastos mensais, composição por categoria e fornecedor e comparação com os outros senadores do mesmo
partido e da mesma UF históricos. O contexto oficial de partido e UF de 2024 está versionado. Para
atualizar ou incluir outro ano, rode `make models-context CONTEXT_YEAR=<ano>` antes de `make models`.

`make lake` grava os resultados e tempos da comparação entre PostgreSQL, Parquet e Delta em
`lake/consumo.json` e registra a execução em `monitoring.pipeline_runs`. `make lake-freshness`
verifica o SLA de 26 horas desde o último lake completo (agenda diária com duas horas de margem).

## Organização do repositório

| Pasta | Conteúdo |
|---|---|
| `ingestion/` | Coletores das APIs do Senado e da RFB, jobs de carga, CDC e monitoramento |
| `scripts/sql/` | Esquema versionado (`oltp`, `bronze`, `monitoring`), aplicado em ordem numérica |
| `analytics/` | Lake (Parquet/Delta com DuckDB) e projeto dbt (`analytics/dbt`) |
| `orchestration/` | DAGs do Airflow |
| `painel/` | Painel Streamlit e agente de perguntas |
| `tests/` | Testes de ingestão, CDC, lake, modelos e painel |
| `docs/` | Documentação: perguntas, arquitetura, ADRs (`docs/adr/`), diário (`docs/diario/`) e processo |
| `documentation/` | Configuração do site Docusaurus que publica `docs/` |
| `AI-USAGE.md` | Registro de uso de IA |
