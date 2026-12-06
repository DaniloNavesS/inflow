"""ETL reverso (E4): envia a fila de verificação (P1) dos marts para a API do destino.

A fila é um indicador para um analista conferir, não uma acusação. Cada envio é a
fila completa de um ano, num só lote. O destino (`fila/`) concilia pela chave
(senador_id, ano, mes), como decidido na ADR 0006: insere, atualiza e retira, sem
apagar, o item do ano que não veio, e nunca toca no status nem nas ações do
analista. Por isso reenviar é seguro e o retry fica a cargo do Airflow.

Classificação das falhas, para o Airflow repetir só o que pode dar certo depois:
- ErroTransitorio: destino fora do ar, timeout, 429 ou 5xx. A tarefa repete.
- ErroDefinitivo: token inválido (401/403), lote rejeitado (422), fila vazia com
  itens ativos no destino (409) ou outra 4xx. Repetir daria o mesmo erro; a
  tarefa falha sem gastar as tentativas.
"""
import json
import os
import re
import urllib.error
import urllib.request
from decimal import ROUND_HALF_UP, Decimal

MAX_ITENS_POR_LOTE = 5000  # limite da API (fila/app/schemas.py)
LIMIAR_PADRAO = Decimal("50")
TIMEOUT_SEGUNDOS = 30
STATUS_TRANSITORIOS = {408, 425, 429, 500, 502, 503, 504}
CAMPOS_NUMERICOS = ("valor_total", "media_pares_partido", "desvio_percentual_partido",
                    "media_pares_uf", "desvio_percentual_uf")
CAMPOS_ITEM = ("senador_id", "ano", "mes", "nome_senador", "partido_competencia", "uf_competencia",
               *CAMPOS_NUMERICOS, "limiar")

# Mesma regra de P1 usada pelo painel (painel/consultas.py, _FILA): competências em exercício,
# comparáveis com o partido E com a UF, e com desvio >= limiar nas duas comparações.
# Quando a camada semântica centralizar a métrica, esta consulta deve passar a lê-la de lá.
# Os valores saem arredondados a 2 casas porque a API aceita no máximo 2 casas decimais.
SQL_FILA = """
SELECT c.senador_id, c.ano, c.mes, s.nome AS nome_senador,
       c.partido_competencia, c.uf_competencia,
       round(c.valor_total, 2) AS valor_total,
       round(c.media_pares_partido, 2) AS media_pares_partido,
       round(c.desvio_percentual_partido, 2) AS desvio_percentual_partido,
       round(c.media_pares_uf, 2) AS media_pares_uf,
       round(c.desvio_percentual_uf, 2) AS desvio_percentual_uf
FROM analytics_marts.gestao_comparacao_despesas_mensais c
JOIN analytics_marts.dim_senador s USING (senador_id)
WHERE c.em_exercicio_no_mes AND c.ano = %(ano)s
  AND c.status_comparacao_partido = 'COMPARAVEL' AND c.status_comparacao_uf = 'COMPARAVEL'
  AND c.desvio_percentual_partido >= %(limiar)s AND c.desvio_percentual_uf >= %(limiar)s
ORDER BY c.senador_id, c.ano, c.mes
"""


class ErroTransitorio(RuntimeError):
    """O destino pode aceitar o mesmo lote mais tarde."""


class ErroDefinitivo(RuntimeError):
    """Repetir o mesmo envio daria o mesmo erro."""


def configuracao(env=None):
    """Lê o destino do ambiente. Sem URL ou token, o envio fica desligado (None)."""
    env = os.environ if env is None else env
    url = (env.get("FILA_URL") or "").strip().rstrip("/")
    token = (env.get("FILA_TOKEN_ENVIO") or "").strip()
    if not url or not token:
        return None
    ano = int(env.get("FILA_ANO") or env.get("INGESTION_YEAR") or 2024)
    limiar = Decimal(env.get("FILA_LIMIAR") or LIMIAR_PADRAO)
    if not 2000 <= ano <= 2100:
        raise ErroDefinitivo(f"FILA_ANO fora do intervalo 2000–2100: {ano}")
    if not Decimal(0) < limiar <= Decimal(1000):
        raise ErroDefinitivo(f"FILA_LIMIAR deve estar entre 0 (exclusivo) e 1000: {limiar}")
    return {"url": url, "token": token, "ano": ano, "limiar": limiar}


def ler_fila(ano, limiar, conectar=None):
    """Lê a fila dos marts numa sessão somente leitura e com tempo limite."""
    if conectar is None:
        import psycopg2  # só no contêiner; os testes de contrato injetam a conexão

        def conectar():
            return psycopg2.connect(
                host=os.getenv("DB_HOST", "postgres"), port=os.getenv("DB_PORT", "5432"),
                dbname=os.getenv("DB_NAME", "inflow_db"), user=os.getenv("DB_USER", "inflow_user"),
                password=os.getenv("DB_PASSWORD", "inflow_pass"), connect_timeout=5,
                options="-c statement_timeout=30000 -c default_transaction_read_only=on",
            )
    conn = conectar()
    try:
        with conn.cursor() as cur:
            cur.execute(SQL_FILA, {"ano": int(ano), "limiar": Decimal(limiar)})
            colunas = [c[0] for c in cur.description]
            linhas = [dict(zip(colunas, linha)) for linha in cur.fetchall()]
    finally:
        conn.close()
    return [montar_item(linha, limiar) for linha in linhas]


def _decimal_2(valor):
    if valor is None:
        return None
    return str(Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def montar_item(linha, limiar):
    """Converte uma linha do mart no item que a API aceita: só os campos do contrato
    (campo a mais faz a API rejeitar o lote) e números como texto com 2 casas."""
    item = {
        "senador_id": int(linha["senador_id"]),
        "ano": int(linha["ano"]),
        "mes": int(linha["mes"]),
        "nome_senador": linha["nome_senador"],
        "partido_competencia": linha.get("partido_competencia"),
        "uf_competencia": linha.get("uf_competencia"),
        "limiar": _decimal_2(limiar),
    }
    for campo in CAMPOS_NUMERICOS:
        item[campo] = _decimal_2(linha.get(campo))
    return {campo: item[campo] for campo in CAMPOS_ITEM}


def id_lote(run_id):
    """Identificador estável por execução: um retry reenvia com o mesmo id.
    A API aceita só letras, dígitos e . _ : - (até 100 caracteres)."""
    return re.sub(r"[^A-Za-z0-9._:-]", "_", run_id or "manual")[:100]


def enviar_lote(url, token, lote_id, ano, itens, abrir=urllib.request.urlopen):
    """PUT /v1/lotes/{lote_id} com a fila completa do ano.
    Devolve o resumo da API (inseridos, atualizados, inalterados, retirados)."""
    corpo = json.dumps({"ano": ano, "itens": itens}, ensure_ascii=False).encode("utf-8")
    requisicao = urllib.request.Request(
        f"{url}/v1/lotes/{lote_id}", data=corpo, method="PUT",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with abrir(requisicao, timeout=TIMEOUT_SEGUNDOS) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        # Não repassa o corpo inteiro: pode ecoar dados do lote. O status basta para decidir.
        detalhe = f"HTTP {erro.code} ao enviar o lote {lote_id}"
        if erro.code == 409:
            detalhe += ": fila vazia e o destino ainda tem itens ativos no ano; confira os marts"
        if erro.code in STATUS_TRANSITORIOS:
            raise ErroTransitorio(detalhe) from None
        raise ErroDefinitivo(detalhe) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as erro:
        raise ErroTransitorio(f"Destino inacessível ({type(erro).__name__}) ao enviar o lote {lote_id}") from None


def executar(run_id, env=None, conectar=None, abrir=urllib.request.urlopen):
    """Lê a fila do ano e a envia num só lote. Devolve o resumo, ou None se o envio estiver desligado.

    A fila vazia também é enviada: o destino a aceita se o ano não tem itens ativos e a recusa (409)
    se tem, porque retiraria a fila inteira, como quando o contexto de partido não carrega.
    """
    cfg = configuracao(env)
    if cfg is None:
        return None
    itens = ler_fila(cfg["ano"], cfg["limiar"], conectar=conectar)
    # O destino retira o que não vier no lote, então a fila do ano não pode ser dividida. Um ano tem
    # no máximo 81 cadeiras x 12 meses; passar do limite indica erro na regra da fila.
    if len(itens) > MAX_ITENS_POR_LOTE:
        raise ErroDefinitivo(f"A fila de {cfg['ano']} tem {len(itens)} itens, acima do limite de "
                             f"{MAX_ITENS_POR_LOTE} por lote.")
    lote_id = id_lote(run_id)
    retorno = enviar_lote(cfg["url"], cfg["token"], lote_id, cfg["ano"], itens, abrir=abrir)
    resumo = {"ano": cfg["ano"], "limiar": str(cfg["limiar"]), "lote": lote_id}
    for chave in ("recebidos", "inseridos", "atualizados", "inalterados", "retirados"):
        resumo[chave] = int(retorno.get(chave, 0))
    if resumo["recebidos"] != len(itens):
        raise ErroDefinitivo(f"O destino confirmou {resumo['recebidos']} de {len(itens)} itens enviados.")
    return resumo


if __name__ == "__main__":
    print(json.dumps(executar(os.getenv("FILA_LOTE_ID", "manual")), ensure_ascii=False))
