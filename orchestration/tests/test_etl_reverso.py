"""ETL reverso: leitura, formato do lote, idempotência do id e classificação das falhas.
Sem banco nem API reais: a conexão e o HTTP são simulados."""
import importlib.util
import io
import json
import os
import unittest
import urllib.error
from decimal import Decimal

PATH = os.getenv("INFLOW_ETL_REVERSO_PATH", "/opt/inflow/orchestration/etl_reverso.py")
ENV = {"FILA_URL": "http://fila:8000/", "FILA_TOKEN_ENVIO": "token-envio", "FILA_ANO": "2024"}

LINHA = {
    "senador_id": 5012, "ano": 2024, "mes": 3, "nome_senador": "Senador Exemplo",
    "partido_competencia": "XYZ", "uf_competencia": "DF",
    "valor_total": Decimal("45000.1"), "media_pares_partido": Decimal("20000.00"),
    "desvio_percentual_partido": Decimal("125.00"), "media_pares_uf": Decimal("25000.00"),
    "desvio_percentual_uf": Decimal("80.00"),
}


def load():
    spec = importlib.util.spec_from_file_location("etl_reverso", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Cursor:
    def __init__(self, linhas):
        self.linhas, self.executado = linhas, []
        self.description = [(c,) for c in (linhas[0] if linhas else LINHA)]

    def execute(self, sql, params):
        self.executado.append((sql, params))

    def fetchall(self):
        return [tuple(linha.values()) for linha in self.linhas]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Conexao:
    def __init__(self, linhas):
        self.cursor_ = Cursor(linhas)
        self.fechada = False

    def cursor(self):
        return self.cursor_

    def close(self):
        self.fechada = True


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def api(resumo=None, erro=None):
    """Simula urlopen: devolve o resumo ecoando quantos itens chegaram, ou levanta o erro."""
    chamadas = []

    def abrir(requisicao, timeout):
        corpo = json.loads(requisicao.data)
        chamadas.append({"url": requisicao.full_url, "metodo": requisicao.get_method(),
                         "auth": requisicao.get_header("Authorization"), "itens": corpo["itens"],
                         "corpo": corpo, "timeout": timeout})
        if erro is not None:
            raise erro
        n = len(corpo["itens"])
        dados = resumo or {"recebidos": n, "inseridos": n, "atualizados": 0, "inalterados": 0}
        return Resposta(json.dumps(dados).encode())

    return abrir, chamadas


def http_error(codigo):
    return urllib.error.HTTPError("http://fila:8000/v1/lotes/x", codigo, "erro", {}, io.BytesIO(b"{}"))


class EtlReversoTests(unittest.TestCase):
    def setUp(self):
        self.etl = load()

    def test_disabled_without_url_or_token(self):
        self.assertIsNone(self.etl.configuracao({}))
        self.assertIsNone(self.etl.configuracao({"FILA_URL": "http://fila:8000"}))
        self.assertIsNone(self.etl.configuracao({"FILA_TOKEN_ENVIO": "x"}))
        self.assertIsNone(self.etl.executar("run", env={}, conectar=self.fail, abrir=self.fail))

    def fail(self, *args, **kwargs):
        raise AssertionError("não deveria ler nem enviar com o envio desligado")

    def test_configuration_defaults_and_validation(self):
        cfg = self.etl.configuracao({**ENV, "FILA_ANO": "", "INGESTION_YEAR": "2023"})
        self.assertEqual((cfg["url"], cfg["ano"], cfg["limiar"]), ("http://fila:8000", 2023, Decimal("50")))
        with self.assertRaises(self.etl.ErroDefinitivo):
            self.etl.configuracao({**ENV, "FILA_ANO": "1999"})
        with self.assertRaises(self.etl.ErroDefinitivo):
            self.etl.configuracao({**ENV, "FILA_LIMIAR": "0"})

    def test_item_has_exactly_the_contract_fields_with_two_decimals(self):
        item = self.etl.montar_item({**LINHA, "diferenca_media_partido": 1, "quantidade_pares_uf": 2}, 50)
        self.assertEqual(tuple(item), self.etl.CAMPOS_ITEM)  # campo a mais faria a API devolver 422
        self.assertEqual(item["valor_total"], "45000.10")
        self.assertEqual(item["limiar"], "50.00")
        self.assertIsNone(self.etl.montar_item({**LINHA, "media_pares_uf": None}, 50)["media_pares_uf"])

    def test_reads_in_read_only_query_and_closes_connection(self):
        conexao = Conexao([LINHA])
        itens = self.etl.ler_fila(2024, Decimal("50"), conectar=lambda: conexao)
        sql, params = conexao.cursor_.executado[0]
        self.assertEqual(params, {"ano": 2024, "limiar": Decimal("50")})
        self.assertIn("analytics_marts.gestao_comparacao_despesas_mensais", sql)
        self.assertNotRegex(sql.upper(), r"\b(INSERT|UPDATE|DELETE)\b")
        self.assertTrue(conexao.fechada)
        self.assertEqual(itens[0]["senador_id"], 5012)

    def test_batch_id_is_stable_and_accepted_by_the_api(self):
        run_id = "manual__2026-12-04T20:15:35.123+00:00"
        self.assertEqual(self.etl.id_lote(run_id), self.etl.id_lote(run_id))  # retry = mesmo lote
        self.assertRegex(self.etl.id_lote(run_id), r"^[A-Za-z0-9._:-]{1,100}$")
        self.assertRegex(self.etl.id_lote("x" * 200, 2, 3), r"^x{1,100}\.p2de3$")
        self.assertLessEqual(len(self.etl.id_lote("x" * 200, 2, 3)), 100)

    def test_splits_at_the_api_limit_and_sends_empty_queue(self):
        self.assertEqual([len(p) for p in self.etl.dividir(list(range(5001)))], [5000, 1])
        self.assertEqual(self.etl.dividir([]), [[]])

    def test_sends_put_with_token_and_sums_summary(self):
        abrir, chamadas = api()
        resumo = self.etl.executar("run-1", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)
        self.assertEqual(chamadas[0]["url"], "http://fila:8000/v1/lotes/run-1")
        self.assertEqual(chamadas[0]["metodo"], "PUT")
        self.assertEqual(chamadas[0]["auth"], "Bearer token-envio")
        self.assertEqual(resumo["recebidos"], 1)
        self.assertEqual(resumo["lotes"], ["run-1"])

    def test_single_batch_declares_the_whole_queue_of_the_year(self):
        """ADR 0006: só com a fila inteira o destino pode retirar o que saiu e recusar lista vazia."""
        abrir, chamadas = api()
        resumo = self.etl.executar("run-1", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)
        self.assertEqual(chamadas[0]["corpo"]["lista_completa"], True)
        self.assertEqual(chamadas[0]["corpo"]["ano"], resumo["ano"])

    def test_empty_queue_is_still_sent_as_the_whole_queue(self):
        abrir, chamadas = api()
        self.etl.executar("run-1", env=ENV, conectar=lambda: Conexao([]), abrir=abrir)
        self.assertEqual(chamadas[0]["corpo"], {"itens": [], "ano": chamadas[0]["corpo"]["ano"], "lista_completa": True})

    def test_split_batches_never_declare_the_whole_queue(self):
        abrir, chamadas = api()
        self.etl.dividir = lambda itens: [itens[:1], itens[1:]]
        self.etl.executar("run-1", env=ENV, conectar=lambda: Conexao([LINHA, {**LINHA, "mes": 8}]), abrir=abrir)
        self.assertEqual(len(chamadas), 2)
        self.assertTrue(all("lista_completa" not in c["corpo"] for c in chamadas))

    def test_destination_down_is_transient_so_airflow_retries(self):
        for erro in (urllib.error.URLError(ConnectionRefusedError()), TimeoutError(), http_error(503),
                     http_error(502), http_error(429)):
            abrir, _ = api(erro=erro)
            with self.subTest(erro=erro), self.assertRaises(self.etl.ErroTransitorio):
                self.etl.executar("run", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)

    def test_rejected_batch_or_bad_token_fails_without_retry(self):
        for codigo in (401, 403, 404, 422):
            abrir, _ = api(erro=http_error(codigo))
            with self.subTest(codigo=codigo), self.assertRaises(self.etl.ErroDefinitivo):
                self.etl.executar("run", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)

    def test_error_message_does_not_leak_token(self):
        abrir, _ = api(erro=http_error(401))
        with self.assertRaises(self.etl.ErroDefinitivo) as captured:
            self.etl.executar("run", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)
        self.assertNotIn("token-envio", str(captured.exception))

    def test_partial_confirmation_is_an_error(self):
        abrir, _ = api(resumo={"recebidos": 0, "inseridos": 0, "atualizados": 0, "inalterados": 0})
        with self.assertRaises(self.etl.ErroDefinitivo):
            self.etl.executar("run", env=ENV, conectar=lambda: Conexao([LINHA]), abrir=abrir)


if __name__ == "__main__":
    unittest.main()
