"""E3 e E4: origem -> lake -> modelos dbt -> freshness e ETL reverso da fila de verificação."""
from datetime import timedelta
import json
import logging
import os

import pendulum
from airflow.sdk import DAG, Param, task
from airflow.providers.standard.operators.bash import BashOperator


def log_task_event(context, event):
    """Somente metadados permitidos: não serializa contexto ou texto da exceção."""
    ti = context.get("task_instance") or context.get("ti")
    error = context.get("exception")
    payload = {
        "event": event,
        "dag_id": getattr(ti, "dag_id", None),
        "task_id": getattr(ti, "task_id", None),
        "run_id": getattr(ti, "run_id", None),
        "attempt": getattr(ti, "try_number", None),
        "error_type": type(error).__name__ if error is not None else "UnknownError",
    }
    logging.getLogger("inflow.orchestration").error(json.dumps(payload, ensure_ascii=False))


def on_task_failure(context):
    log_task_event(context, "task_failed")


def on_task_retry(context):
    log_task_event(context, "task_retry")


DEFAULT_ARGS = {
    "owner": "manu-yza",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
    "execution_timeout": timedelta(hours=2),
    "on_failure_callback": on_task_failure,
    "on_retry_callback": on_task_retry,
}


# Um slot serializa tarefas de escrita; não trava um DAG inteiro entre tarefas.
EXCLUSIVE_POOL = "inflow_exclusivo"
MAX_BACKFILL_YEARS = 10


def como(papel, comando):
    """Troca a conexão para o papel da tarefa (E4, privilégio mínimo). As variáveis são lidas pelo
    shell na execução; sem elas, vale a conexão padrão do contêiner."""
    return (f'export DB_USER="${{{papel}_DB_USER:-$DB_USER}}" '
            f'DB_PASSWORD="${{{papel}_DB_PASSWORD:-$DB_PASSWORD}}"; exec {comando}')


def ingestion_task(env=None):
    return BashOperator(
        task_id="ingerir_origem",
        bash_command=como("INGESTAO", "/opt/inflow/ingestion-venv/bin/python main.py"),
        cwd="/opt/inflow/ingestion",
        env=env,
        append_env=True,
        pool=EXCLUSIVE_POOL,
        do_xcom_push=False,
    )


def lake_task(trigger_rule="none_failed_min_one_success"):
    return BashOperator(
        task_id="materializar_lake",
        bash_command=como("LAKE", "/opt/inflow/analytics-venv/bin/python main.py lake"),
        cwd="/opt/inflow/analytics",
        trigger_rule=trigger_rule,
        pool=EXCLUSIVE_POOL,
        do_xcom_push=False,
    )


# Transformações dbt: leem o OLTP e publicam o schema analytics. Mesmo pool das
# cargas para não reconstruir os modelos durante uma reingestão concorrente.
def models_task():
    return BashOperator(
        task_id="transformar_modelos",
        bash_command=como("TRANSFORMACAO",
                          "/opt/inflow/analytics-venv/bin/python /opt/inflow/orchestration/modelos.py build"),
        cwd="/opt/inflow/dbt",
        pool=EXCLUSIVE_POOL,
        do_xcom_push=False,
    )


MODELS_PIPELINE = "dbt_models"
ETL_REVERSO_PATH = "/opt/inflow/orchestration/etl_reverso.py"

# ETL reverso: o destino pode ficar fora do ar por minutos, então esta tarefa tem mais
# tentativas, com espera crescente (30 s, 1, 2, 4 e 5 min). Reenviar é seguro: o destino
# concilia pela chave (senador, ano, mês) e não toca no que o analista registrou.
# As tentativas cobrem cerca de 12,5 min; quedas maiores ficam para o reenvio de hora em hora.
ETL_REVERSO_RETRY = {
    "retries": 5,
    "retry_delay": timedelta(seconds=30),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=5),
}


def _carregar_etl_reverso():
    import importlib.util

    spec = importlib.util.spec_from_file_location("etl_reverso", ETL_REVERSO_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def enviar_fila(run_id, params=None):
    """Envia a fila de P1 ao destino. Erro definitivo (401, 409, 422) falha sem retry;
    destino fora do ar levanta erro comum e o Airflow repete com o mesmo lote_id."""
    from airflow.sdk.exceptions import AirflowFailException, AirflowSkipException

    etl = _carregar_etl_reverso()
    env = dict(os.environ)
    params = params or {}
    if params.get("ano"):
        env["FILA_ANO"] = str(params["ano"])
    if params.get("limiar"):
        env["FILA_LIMIAR"] = str(params["limiar"])
    try:
        resumo = etl.executar(run_id, env=env)
    except etl.ErroDefinitivo as erro:
        raise AirflowFailException(str(erro)) from None
    if resumo is None:
        raise AirflowSkipException("ETL reverso desligado: defina FILA_URL e FILA_TOKEN_ENVIO.")
    logging.getLogger("inflow.etl_reverso").info(json.dumps({"event": "fila_enviada", **resumo},
                                                            ensure_ascii=False))
    return resumo


def etl_reverso_task():
    @task(task_id="enviar_fila_verificacao", **ETL_REVERSO_RETRY)
    def enviar(**context):
        return enviar_fila(context["run_id"], context.get("params"))

    return enviar()


def freshness_task(task_id="verificar_freshness", pipeline=None):
    command = "/opt/inflow/analytics-venv/bin/python freshness.py"
    if pipeline:
        command += f" --pipeline {pipeline}"
    return BashOperator(
        task_id=task_id,
        bash_command=como("LAKE", command),
        cwd="/opt/inflow/analytics",
        execution_timeout=timedelta(minutes=2),
        do_xcom_push=False,
    )


with DAG(
    dag_id="inflow_pipeline",
    description="Atualiza origem, lake e modelos dbt; verifica o SLA dos dois.",
    start_date=pendulum.datetime(2026, 11, 1, tz="America/Sao_Paulo"),
    schedule=os.getenv("INFLOW_PIPELINE_SCHEDULE", "0 6 * * *"),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    is_paused_upon_creation=True,
    default_args=DEFAULT_ARGS,
    params={
        "recarregar_origem": Param(True, type="boolean", description="False usa o OLTP já carregado."),
    },
    tags=["inflow", "e3"],
) as pipeline:

    @task.branch(task_id="escolher_origem")
    def escolher_origem(**context):
        return "ingerir_origem" if context["params"]["recarregar_origem"] else "materializar_lake"

    escolha = escolher_origem()
    ingestao = ingestion_task()
    lake = lake_task()
    modelos = models_task()
    escolha >> [ingestao, lake]
    ingestao >> lake >> modelos >> [
        freshness_task(),
        freshness_task("verificar_freshness_modelos", MODELS_PIPELINE),
        etl_reverso_task(),
    ]


def validar_periodo(ano_inicio, ano_fim):
    """Falha cedo, antes de tocar na origem, se o intervalo for inválido."""
    if ano_inicio > ano_fim:
        raise ValueError(f"ano_inicio ({ano_inicio}) é posterior a ano_fim ({ano_fim}).")
    if ano_fim - ano_inicio + 1 > MAX_BACKFILL_YEARS:
        raise ValueError(f"O backfill aceita no máximo {MAX_BACKFILL_YEARS} anos por execução.")


# Backfill manual: a fonte (CEAPS) é anual, então o intervalo é de anos. Reprocessa a
# origem (upsert por id, idempotente) e rematerializa o lake COMPLETO; nunca envia um
# recorte a merge_snapshot, que trata ausências como exclusões.
with DAG(
    dag_id="inflow_backfill",
    description="Reprocessa um intervalo explícito de anos e rematerializa o lake.",
    start_date=pendulum.datetime(2026, 11, 1, tz="America/Sao_Paulo"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    is_paused_upon_creation=True,
    default_args=DEFAULT_ARGS,
    params={
        "ano_inicio": Param(type="integer", minimum=2000, maximum=2100, description="Primeiro ano (inclusive)."),
        "ano_fim": Param(type="integer", minimum=2000, maximum=2100, description="Último ano (inclusive)."),
    },
    tags=["inflow", "e3", "backfill"],
) as backfill:

    @task(task_id="validar_periodo")
    def validar(**context):
        params = context["params"]
        validar_periodo(int(params["ano_inicio"]), int(params["ano_fim"]))

    reingestao = ingestion_task(env={
        "INGESTION_START_YEAR": "{{ params.ano_inicio }}",
        "INGESTION_END_YEAR": "{{ params.ano_fim }}",
    })
    validar() >> reingestao >> lake_task(trigger_rule="all_success") >> models_task() >> [
        freshness_task(),
        freshness_task("verificar_freshness_modelos", MODELS_PIPELINE),
    ]


# ETL reverso de hora em hora (condição 3 da ADR 0006): reenvia a fila dos marts já publicados,
# sem recarregar nada. Cobre a queda do destino maior que as tentativas do pipeline das 06h, que
# sem isso atrasaria a entrega em um dia. Não precisa saber se o envio anterior chegou, porque o
# reenvio é seguro. Também pode ser disparado à mão, com outro ano ou limiar; a execução agendada
# seguinte volta a FILA_ANO e FILA_LIMIAR, que definem a fila oficial.
with DAG(
    dag_id="inflow_etl_reverso",
    description="Envia a fila de verificação (P1) dos marts para a API do destino, de hora em hora.",
    start_date=pendulum.datetime(2026, 11, 1, tz="America/Sao_Paulo"),
    schedule=os.getenv("INFLOW_ETL_REVERSO_SCHEDULE", "30 * * * *"),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    default_args=DEFAULT_ARGS,
    params={
        "ano": Param(None, type=["null", "integer"], minimum=2000, maximum=2100,
                     description="Vazio usa FILA_ANO (ou INGESTION_YEAR)."),
        "limiar": Param(None, type=["null", "number"], exclusiveMinimum=0, maximum=1000,
                        description="Desvio mínimo em %, contra partido e UF. Vazio usa FILA_LIMIAR (50)."),
    },
    tags=["inflow", "e4", "etl-reverso"],
) as etl_reverso:
    etl_reverso_task()


# Independente: detecta atraso mesmo quando o pipeline principal não roda.
with DAG(
    dag_id="inflow_freshness",
    description="Verifica o SLA operacional do lake e dos modelos, sem materializar dados.",
    start_date=pendulum.datetime(2026, 11, 1, tz="America/Sao_Paulo"),
    schedule="15 * * * *",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    default_args=DEFAULT_ARGS,
    tags=["inflow", "monitoramento"],
) as freshness_monitor:
    freshness_task()
    freshness_task("verificar_freshness_modelos", MODELS_PIPELINE)
