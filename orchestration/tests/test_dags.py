"""Contrato do DAG, sem banco, ingestão externa ou escrita no lake."""
import unittest
import json
import os
import sys
from types import SimpleNamespace
from unittest import mock

from airflow.dag_processing.dagbag import DagBag
from airflow.sdk.definitions.param import NOTSET

sys.path.insert(0, "/opt/airflow/dags")  # importa enviar_fila direto do arquivo do DAG

FRESHNESS_TASKS = {"verificar_freshness", "verificar_freshness_modelos"}
ETL_REVERSO_TASK = "enviar_fila_verificacao"


class DagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bag = DagBag(dag_folder="/opt/airflow/dags")

    def test_imports(self):
        self.assertEqual(self.bag.import_errors, {})
        self.assertEqual(set(self.bag.dags),
                         {"inflow_pipeline", "inflow_freshness", "inflow_backfill", "inflow_etl_reverso"})

    def test_dependencies_and_failure_blocking(self):
        dag = self.bag.dags["inflow_pipeline"]
        self.assertEqual(dag.get_task("ingerir_origem").downstream_task_ids, {"materializar_lake"})
        self.assertEqual(dag.get_task("materializar_lake").downstream_task_ids, {"transformar_modelos"})
        self.assertEqual(dag.get_task("transformar_modelos").downstream_task_ids,
                         FRESHNESS_TASKS | {ETL_REVERSO_TASK})
        self.assertEqual(dag.get_task("materializar_lake").trigger_rule, "none_failed_min_one_success")
        for name in ("transformar_modelos", *FRESHNESS_TASKS, ETL_REVERSO_TASK):
            self.assertEqual(dag.get_task(name).trigger_rule, "all_success")

    def test_schedule_and_no_automatic_backfill(self):
        dag = self.bag.dags["inflow_pipeline"]
        self.assertEqual(dag.schedule, os.getenv("INFLOW_PIPELINE_SCHEDULE", "0 6 * * *"))
        self.assertEqual(dag.timezone.name, "America/Sao_Paulo")
        self.assertFalse(dag.catchup)
        self.assertEqual(dag.max_active_runs, 1)

    def test_retry_and_timeout_on_external_work(self):
        for name in ("ingerir_origem", "materializar_lake", "transformar_modelos", *FRESHNESS_TASKS):
            task = self.bag.dags["inflow_pipeline"].get_task(name)
            self.assertEqual(task.retries, 2)
            self.assertEqual(task.retry_delay.total_seconds(), 60)
            self.assertGreater(task.execution_timeout.total_seconds(), 0)

    def test_freshness_has_independent_schedule(self):
        dag = self.bag.dags["inflow_freshness"]
        self.assertEqual(dag.schedule, "15 * * * *")
        self.assertEqual(set(dag.task_ids), FRESHNESS_TASKS)

    def test_models_freshness_is_measured_apart_from_the_lake(self):
        for dag_id in ("inflow_pipeline", "inflow_backfill", "inflow_freshness"):
            dag = self.bag.dags[dag_id]
            self.assertNotIn("--pipeline", dag.get_task("verificar_freshness").bash_command)
            self.assertTrue(dag.get_task("verificar_freshness_modelos").bash_command
                            .endswith("freshness.py --pipeline dbt_models"))

    def test_models_task_runs_dbt_build_through_the_monitored_wrapper(self):
        task = self.bag.dags["inflow_pipeline"].get_task("transformar_modelos")
        self.assertIn("/opt/inflow/orchestration/modelos.py build", task.bash_command)

    def test_each_task_connects_with_its_own_role(self):
        dag = self.bag.dags["inflow_pipeline"]
        for name, role in (("ingerir_origem", "INGESTAO"), ("materializar_lake", "LAKE"),
                           ("transformar_modelos", "TRANSFORMACAO"), ("verificar_freshness", "LAKE")):
            command = dag.get_task(name).bash_command
            self.assertIn(f'DB_USER="${{{role}_DB_USER:-$DB_USER}}"', command)
            self.assertIn(f'DB_PASSWORD="${{{role}_DB_PASSWORD:-$DB_PASSWORD}}"', command)

    def test_backfill_is_manual_with_required_interval(self):
        dag = self.bag.dags["inflow_backfill"]
        self.assertIsNone(dag.schedule)
        self.assertFalse(dag.catchup)
        self.assertEqual(dag.max_active_runs, 1)
        for name in ("ano_inicio", "ano_fim"):
            self.assertIs(dag.params.get_param(name).value, NOTSET)

    def test_backfill_dependencies_and_failure_blocking(self):
        dag = self.bag.dags["inflow_backfill"]
        self.assertEqual(dag.get_task("validar_periodo").downstream_task_ids, {"ingerir_origem"})
        self.assertEqual(dag.get_task("ingerir_origem").downstream_task_ids, {"materializar_lake"})
        self.assertEqual(dag.get_task("materializar_lake").downstream_task_ids, {"transformar_modelos"})
        self.assertEqual(dag.get_task("transformar_modelos").downstream_task_ids, FRESHNESS_TASKS)
        for name in ("ingerir_origem", "materializar_lake", "transformar_modelos", *FRESHNESS_TASKS):
            self.assertEqual(dag.get_task(name).trigger_rule, "all_success")

    def test_backfill_passes_interval_to_ingestion_without_losing_environment(self):
        task = self.bag.dags["inflow_backfill"].get_task("ingerir_origem")
        self.assertEqual(task.env["INGESTION_START_YEAR"], "{{ params.ano_inicio }}")
        self.assertEqual(task.env["INGESTION_END_YEAR"], "{{ params.ano_fim }}")
        self.assertTrue(task.append_env)

    def test_backfill_validates_interval_before_touching_the_source(self):
        check = self.bag.dags["inflow_backfill"].get_task("validar_periodo").python_callable
        check(params={"ano_inicio": 2023, "ano_fim": 2024})
        with self.assertRaises(ValueError):
            check(params={"ano_inicio": 2024, "ano_fim": 2023})
        with self.assertRaises(ValueError):
            check(params={"ano_inicio": 2000, "ano_fim": 2024})

    def test_loads_share_one_slot_pool(self):
        for dag_id, names in (
            ("inflow_pipeline", ("ingerir_origem", "materializar_lake", "transformar_modelos")),
            ("inflow_backfill", ("ingerir_origem", "materializar_lake", "transformar_modelos")),
        ):
            for name in names:
                self.assertEqual(self.bag.dags[dag_id].get_task(name).pool, "inflow_exclusivo")

    def test_failure_callback_does_not_disclose_exception_or_context_secrets(self):
        task = self.bag.dags["inflow_pipeline"].get_task("materializar_lake")
        ti = SimpleNamespace(dag_id="inflow_pipeline", task_id=task.task_id,
                             run_id="test-failure", try_number=3)
        with self.assertLogs("inflow.orchestration", level="ERROR") as captured:
            for callback in task.on_failure_callback:
                callback({"task_instance": ti,
                          "exception": RuntimeError("password=segredo"),
                          "DB_PASSWORD": "segredo"})
        payload = json.loads(captured.records[0].getMessage())
        self.assertEqual(payload["event"], "task_failed")
        self.assertEqual(payload["attempt"], 3)
        self.assertEqual(payload["error_type"], "RuntimeError")
        self.assertNotIn("segredo", captured.records[0].getMessage())

    def test_retry_callback_and_failure_callback_cover_every_dag(self):
        for dag in self.bag.dags.values():
            for task in dag.tasks:
                self.assertTrue(task.on_failure_callback)
                self.assertTrue(task.on_retry_callback)
                self.assertTrue(all(callable(cb) for cb in task.on_failure_callback))
                self.assertTrue(all(callable(cb) for cb in task.on_retry_callback))

    def test_failure_callback_accepts_missing_exception(self):
        callbacks = self.bag.dags["inflow_freshness"].get_task("verificar_freshness").on_failure_callback
        with self.assertLogs("inflow.orchestration", level="ERROR") as captured:
            for callback in callbacks:
                callback({})
        self.assertEqual(json.loads(captured.records[0].getMessage())["error_type"], "UnknownError")

    def test_reverse_etl_runs_only_after_models_are_published(self):
        dag = self.bag.dags["inflow_pipeline"]
        self.assertEqual(dag.get_task(ETL_REVERSO_TASK).upstream_task_ids, {"transformar_modelos"})
        self.assertEqual(dag.get_task(ETL_REVERSO_TASK).downstream_task_ids, set())

    def test_reverse_etl_retries_longer_with_backoff(self):
        for dag_id in ("inflow_pipeline", "inflow_etl_reverso"):
            task = self.bag.dags[dag_id].get_task(ETL_REVERSO_TASK)
            self.assertEqual(task.retries, 5)
            self.assertEqual(task.retry_delay.total_seconds(), 30)
            self.assertTrue(task.retry_exponential_backoff)
            self.assertEqual(task.max_retry_delay.total_seconds(), 300)
            self.assertEqual(task.execution_timeout.total_seconds(), 300)

    def test_reverse_etl_dag_resends_every_hour_with_optional_parameters(self):
        dag = self.bag.dags["inflow_etl_reverso"]
        # ADR 0006, condição 3: o reenvio cobre a queda maior que as tentativas do pipeline.
        self.assertEqual(dag.schedule, os.getenv("INFLOW_ETL_REVERSO_SCHEDULE", "30 * * * *"))
        self.assertEqual(dag.timezone.name, "America/Sao_Paulo")
        self.assertFalse(dag.catchup)
        self.assertEqual(dag.max_active_runs, 1)
        self.assertEqual(set(dag.task_ids), {ETL_REVERSO_TASK})
        for name in ("ano", "limiar"):
            self.assertIsNone(dag.params.get_param(name).value)

    def test_reverse_etl_skips_when_destination_is_not_configured(self):
        from airflow.sdk.exceptions import AirflowSkipException
        import inflow
        with mock.patch.dict(os.environ, {"FILA_URL": "", "FILA_TOKEN_ENVIO": ""}):
            with self.assertRaises(AirflowSkipException):
                inflow.enviar_fila("run-sem-destino")

    def test_reverse_etl_rejected_batch_fails_without_spending_retries(self):
        from airflow.sdk.exceptions import AirflowFailException
        import inflow
        etl = inflow._carregar_etl_reverso()
        with mock.patch.object(inflow, "_carregar_etl_reverso", return_value=etl),                 mock.patch.object(etl, "executar", side_effect=etl.ErroDefinitivo("HTTP 422")):
            with self.assertRaises(AirflowFailException):
                inflow.enviar_fila("run-422")

    def test_reverse_etl_destination_down_raises_a_retryable_error(self):
        from airflow.sdk.exceptions import AirflowFailException
        import inflow
        etl = inflow._carregar_etl_reverso()
        with mock.patch.object(inflow, "_carregar_etl_reverso", return_value=etl),                 mock.patch.object(etl, "executar", side_effect=etl.ErroTransitorio("HTTP 503")):
            with self.assertRaises(etl.ErroTransitorio) as captured:
                inflow.enviar_fila("run-503")
        self.assertNotIsInstance(captured.exception, AirflowFailException)

    def test_reverse_etl_dag_params_override_environment(self):
        import inflow
        etl = inflow._carregar_etl_reverso()
        recebido = {}
        with mock.patch.object(inflow, "_carregar_etl_reverso", return_value=etl),                 mock.patch.object(etl, "executar",
                                  side_effect=lambda run_id, env: recebido.update(env) or {"recebidos": 0}):
            inflow.enviar_fila("run", {"ano": 2023, "limiar": 75})
        self.assertEqual((recebido["FILA_ANO"], recebido["FILA_LIMIAR"]), ("2023", "75"))


if __name__ == "__main__":
    unittest.main()
