# Orquestração (Airflow)

O guia completo (subir o Airflow, DAGs, backfill, freshness/SLA e as evidências da E3) fica em
[`docs/analitica/orquestracao.md`](../docs/analitica/orquestracao.md), publicado junto com o
restante da documentação.

Atalhos, a partir da raiz do repositório:

```bash
make airflow-up     # sobe o Airflow em http://localhost:8080
make airflow-test   # testa a definição dos DAGs sem executar a ingestão
make airflow-stop
```
