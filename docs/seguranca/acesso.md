---
title: "Controle de acesso: um papel por serviço"
---

# Controle de acesso: um papel por serviço

Antes da E4, todos os serviços conectavam como o dono do banco, e o "somente leitura" do painel era
um padrão de sessão que o próprio cliente podia desligar. Agora cada serviço tem um papel só com o que
usa. O dono (`POSTGRES_USER`) fica para migrações, testes que preparam dados, `make db-shell` e o
`benchmark-real`.

## Matriz

| Papel | Usado por | Lê | Grava |
|---|---|---|---|
| `inflow_ingestao` | ingestão, CNPJ, janelas; tarefa de ingestão | `oltp`, `bronze`, `monitoring`, janelas | insere e atualiza; `DELETE` só em `oltp.socios`, `oltp.pauta_reuniao_comissao` (a pauta de cada reunião é regravada a cada carga) e `analytics.janela_controle` |
| `inflow_lake` | `analytics`; tarefas de lake e freshness | despesas, fornecedores, empresas; **senadores só `id, nome, partido, uf`; sócios só as chaves** | `monitoring` |
| `inflow_transformacao` | dbt; tarefa de modelos | as 11 sources, inclusive reuniões e pautas das comissões (senadores só 4 colunas) | schemas `analytics_*` do dbt (é o dono) e `monitoring.pipeline_runs` |
| `inflow_painel` | Streamlit e agente | `analytics_marts`; 3 colunas de `monitoring.pipeline_runs` | nada |
| `inflow_etl_reverso` | conexão padrão do Airflow (envio da fila) | `analytics_marts` | nada no banco; entrega pela API |
| `inflow_fila` | API da fila | `fila_verificacao` | itens (insere e atualiza), ações e movimentos de retirada e reativação da ADR 0006 (**só insere**) |
| `inflow_cdc` | Debezium | `oltp.despesas`, com `REPLICATION` | nada |
| `inflow_retencao` | `make lgpd-descarte*` | `governanca` | só pela função de descarte |

`analytics_marts` é lido pelo grupo `inflow_leitura_marts`. Como o dbt recria as tabelas a cada
build, a leitura é mantida por privilégio padrão.

O recorte exigido pela E4 é **por coluna**: `email` e `nome_completo` de `oltp.senadores` e os dados
de `oltp.socios` são negados a quem não precisa deles.

## Como é aplicado

O serviço `seguranca` do Compose roda `scripts/sql/seguranca/aplicar.sh` como dono, e os demais só
sobem depois que ele termina. Vale para volume novo ou existente, sem passo manual. O script é
declarativo: revoga tudo dos papéis do projeto e concede de novo.

```bash
make seguranca        # reaplica
make test-seguranca   # banco descartável: aplica, roda o dbt com o papel dele e testa
```

As senhas vêm das variáveis `*_DB_PASSWORD` (ver `.env.example`). No Airflow, a conexão padrão é a do
papel de menor privilégio e cada tarefa troca para o seu na execução.

Os alvos que apagam dados para testar (`make test`, `janela-test`, `cdc-*`, `fila-test`) rodam o
`pytest` como dono.

## Teste de acesso negado

`tests/seguranca/test_seguranca.py` conecta como cada papel e espera `permission denied`, com o
somente leitura de sessão desligado, para a negativa vir dos `GRANT`s. Exemplos:

| Papel | Tentativa | Resultado |
|---|---|---|
| `inflow_painel` | `SELECT email FROM oltp.senadores` | negado |
| `inflow_lake` | `SELECT nome_socio FROM oltp.socios` | negado |
| `inflow_ingestao` | `DELETE FROM bronze.raw_payloads` | negado |
| `inflow_fila` | `UPDATE fila_verificacao.acao ...` | negado |
| `inflow_etl_reverso` | `INSERT INTO fila_verificacao.acao ...` | negado |
| `inflow_painel` | `SELECT * FROM governanca.aplicar_retencao(false)` | negado |

## Limites

- A API da fila continua autenticando pessoas por token compartilhado; o papel do banco é do serviço.
- Quem tem a senha do dono, ou acesso ao Docker, contorna tudo isto.
- O Airflow recebe as senhas dos três papéis de escrita no mesmo contêiner: a separação entre as
  tarefas reduz erro, mas não isola um contêiner comprometido.
