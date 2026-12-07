"""ADR 0006, parte 2: mede as alternativas de ETL reverso.

Compara, para as competências de 2024 acima da média do partido:
  R0 CSV agendado (opção nula)   R1 empurrar   R2 puxar

Cada caminho é medido com quatro formas de gravar no destino, porque a direção do envio não
define o que acontece no reenvio:
  acrescentar  INSERT linha a linha, sem chave e com autocommit
  substituir   apaga tudo e insere de novo, em uma transação
  atualizar    upsert por mensal_id, em uma transação; o que saiu da lista fica (como a API da fila)
  conciliar    upsert por mensal_id e marcação do que saiu da lista, em uma transação

Uso, na raiz do repositório, com o postgres no ar e os marts publicados:
  docker run --rm --network inflow_network -v ./scripts/adr:/adr:ro -v ./resultados/adr-0006:/saida \
    postgres:15-alpine sh -c \
    "apk add -q --no-cache python3 py3-psycopg2 && python3 /adr/0006_etl_reverso.py"

O destino é um PostgreSQL descartável que o script cria, derruba e trava dentro deste contêiner.
A origem é uma cópia do mart: o banco do projeto não é parado e os marts não são alterados. O
papel adr0006_leitor e o schema adr0006_tmp são removidos no fim.
"""
import csv
import hashlib
import io
import json
import os
import platform
import secrets
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

REPETICOES = int(os.getenv("REPETICOES", "7"))
ANO = int(os.getenv("ANO", "2024"))
SAIDA = Path(os.getenv("SAIDA", "/saida"))
ESPERA_CONEXAO = 5

ORIGEM = dict(host=os.getenv("DB_HOST", "postgres"), port=int(os.getenv("DB_PORT", "5432")),
              dbname=os.getenv("DB_NAME", "inflow_db"))
DONO_ORIGEM = dict(user=os.getenv("DB_USER", "inflow_user"), password=os.getenv("DB_PASSWORD", "inflow_pass"))
DESTINO = dict(host="127.0.0.1", port=55432, dbname="postgres")

PAPEL, TMP = "adr0006_leitor", "adr0006_tmp"
MART = "analytics_marts.gestao_comparacao_despesas_mensais"
COPIA = f"{TMP}.comparacao"
COLUNAS = "mensal_id, senador_id, ano, mes, valor_total, media_pares_partido, diferenca_media_partido"
MODOS = ("acrescentar", "substituir", "atualizar", "conciliar")
CAMINHOS = ("R0 CSV", "R1 empurrar", "R2 puxar")
METADE, MARCADAS = 230, 10


class Recusada(Exception):
    """O destino se recusou a aplicar a carga."""


def conectar(onde, credencial):
    return psycopg2.connect(**onde, **credencial, connect_timeout=ESPERA_CONEXAO, options="-c timezone=UTC")


def consultar(con, sql, parametros=None):
    with con.cursor() as cursor:
        cursor.execute(sql, parametros)
        return cursor.fetchall()


def executar(con, *comandos):
    with con.cursor() as cursor:
        for comando in comandos:
            cursor.execute(comando)


# ---------------------------------------------------------------- destino descartável

class Destino:
    """PostgreSQL real, em processo separado, que o script pode derrubar e travar."""

    def __init__(self):
        self.raiz = Path(tempfile.mkdtemp())
        self.dados, senha = self.raiz / "dados", self.raiz / "senha"
        self.dono = dict(user="postgres", password=secrets.token_hex(16))
        self.receptor = dict(user="receptor", password=secrets.token_hex(16))
        senha.write_text(self.dono["password"])
        shutil.chown(self.raiz, "postgres", "postgres")
        shutil.chown(senha, "postgres", "postgres")
        self._como_postgres("initdb", "-D", self.dados, "-A", "scram-sha-256", "--pwfile", senha)
        self.ligar()

    @staticmethod
    def _como_postgres(*comando):
        subprocess.run(["su-exec", "postgres", *map(str, comando)], check=True, stdout=subprocess.DEVNULL)

    def ligar(self):
        opcoes = f"-c listen_addresses=127.0.0.1 -c port={DESTINO['port']} -c unix_socket_directories=/tmp"
        self._como_postgres("pg_ctl", "-D", self.dados, "-w", "-l", self.raiz / "log", "-o", opcoes, "start")

    def derrubar(self):
        self._como_postgres("pg_ctl", "-D", self.dados, "-w", "-m", "immediate", "stop")

    def ligado(self):
        return (self.dados / "postmaster.pid").exists()

    def _sinal(self, sinal):
        os.kill(int((self.dados / "postmaster.pid").read_text().splitlines()[0]), sinal)

    def travar(self):
        self._sinal(signal.SIGSTOP)

    def destravar(self):
        self._sinal(signal.SIGCONT)

    def preparar(self, modo):
        """Tabela vazia e o papel com o mínimo que o modo de gravação exige."""
        con = conectar(DESTINO, self.dono)
        con.autocommit = True
        chave = "" if modo == "acrescentar" else "PRIMARY KEY"
        executar(con, "DROP TABLE IF EXISTS verificacao, controle, interna",
                 f"""CREATE TABLE verificacao (
                       mensal_id text {chave}, senador_id integer, ano smallint, mes smallint,
                       valor_total numeric, media_pares_partido numeric, diferenca_media_partido numeric,
                       publicacao timestamptz, retirada boolean NOT NULL DEFAULT false,
                       situacao text NOT NULL DEFAULT 'pendente')""",
                 "CREATE TABLE controle (ultima timestamptz)", "INSERT INTO controle VALUES (NULL)",
                 "CREATE TABLE interna AS SELECT 1 AS n")
        if not consultar(con, "SELECT 1 FROM pg_roles WHERE rolname = 'receptor'"):
            executar(con, f"CREATE ROLE receptor LOGIN PASSWORD '{self.receptor['password']}'")
        escrita = f"{COLUNAS}, publicacao"
        executar(con, f"GRANT SELECT, INSERT ({escrita}) ON verificacao TO receptor")
        if modo == "substituir":
            executar(con, "GRANT DELETE ON verificacao TO receptor")
        if modo == "atualizar":
            executar(con, f"GRANT UPDATE ({escrita}) ON verificacao TO receptor")
        if modo == "conciliar":
            executar(con, f"GRANT UPDATE ({escrita}, retirada) ON verificacao TO receptor",
                     "GRANT SELECT, UPDATE ON controle TO receptor")
        con.close()

    def consultar(self, sql):
        con = conectar(DESTINO, self.dono)
        try:
            return consultar(con, sql)
        finally:
            con.close()

    def marcar(self):
        """A ação humana no destino: alguém verifica as primeiras competências."""
        con = conectar(DESTINO, self.dono)
        executar(con, f"""UPDATE verificacao SET situacao = 'verificada' WHERE mensal_id IN
                          (SELECT DISTINCT mensal_id FROM verificacao ORDER BY 1 LIMIT {MARCADAS})""")
        con.commit()
        con.close()


# ---------------------------------------------------------------- gravação no destino

def gravar(credencial, modo, linhas, versao):
    """linhas é um iterador: o teste de queda interrompe o destino no meio dele."""
    con = conectar(DESTINO, credencial)
    try:
        if modo == "acrescentar":
            con.autocommit = True
            with con.cursor() as cursor:
                for linha in linhas:
                    cursor.execute(f"INSERT INTO verificacao ({COLUNAS}, publicacao) "
                                   "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", (*linha, versao))
            return
        with con.cursor() as cursor:
            if modo == "substituir":
                cursor.execute("DELETE FROM verificacao")
                execute_values(cursor, f"INSERT INTO verificacao ({COLUNAS}, publicacao) VALUES %s",
                               ((*linha, versao) for linha in linhas))
            elif modo == "atualizar":
                execute_values(cursor, f"""INSERT INTO verificacao ({COLUNAS}, publicacao) VALUES %s
                    ON CONFLICT (mensal_id) DO UPDATE SET
                        senador_id = EXCLUDED.senador_id, ano = EXCLUDED.ano, mes = EXCLUDED.mes,
                        valor_total = EXCLUDED.valor_total,
                        media_pares_partido = EXCLUDED.media_pares_partido,
                        diferenca_media_partido = EXCLUDED.diferenca_media_partido,
                        publicacao = EXCLUDED.publicacao""", ((*linha, versao) for linha in linhas))
            else:
                # Serializa cargas simultâneas e recusa publicação mais antiga que a aplicada.
                cursor.execute("SELECT ultima FROM controle FOR UPDATE")
                ultima = cursor.fetchone()[0]
                if ultima and versao < ultima:
                    raise Recusada("publicação mais antiga que a já aplicada")
                cursor.execute("CREATE TEMP TABLE entrada (LIKE verificacao) ON COMMIT DROP")
                cursor.execute("ALTER TABLE entrada ALTER COLUMN retirada SET DEFAULT false, "
                               "ALTER COLUMN situacao DROP NOT NULL")
                execute_values(cursor, f"INSERT INTO entrada ({COLUNAS}, publicacao) VALUES %s",
                               ((*linha, versao) for linha in linhas))
                # Lista vazia retiraria tudo. É o que ocorre se o contexto de partido não carregar.
                cursor.execute("SELECT NOT EXISTS (SELECT 1 FROM entrada)")
                if cursor.fetchone()[0]:
                    raise Recusada("lista vazia")
                cursor.execute(f"""
                    INSERT INTO verificacao ({COLUNAS}, publicacao)
                    SELECT {COLUNAS}, publicacao FROM entrada
                    ON CONFLICT (mensal_id) DO UPDATE SET
                        senador_id = EXCLUDED.senador_id, ano = EXCLUDED.ano, mes = EXCLUDED.mes,
                        valor_total = EXCLUDED.valor_total,
                        media_pares_partido = EXCLUDED.media_pares_partido,
                        diferenca_media_partido = EXCLUDED.diferenca_media_partido,
                        publicacao = EXCLUDED.publicacao, retirada = false""")
                cursor.execute("""UPDATE verificacao v SET retirada = true, publicacao = %s
                                  WHERE NOT retirada AND NOT EXISTS
                                    (SELECT 1 FROM entrada e WHERE e.mensal_id = v.mensal_id)""", (versao,))
                cursor.execute("UPDATE controle SET ultima = %s", (versao,))
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------- origem e caminhos

class Origem:
    """Cópia do mart, para publicar correções sem tocar no mart do projeto."""

    def __init__(self, dono):
        self.dono, self.publicadas = dono, 0
        self.onde = dict(ORIGEM)
        self.leitor = dict(user=PAPEL, password=secrets.token_hex(16))
        executar(dono, f"CREATE ROLE {PAPEL} LOGIN PASSWORD '{self.leitor['password']}'",
                 f"CREATE SCHEMA {TMP}", f"CREATE TABLE {COPIA} AS SELECT * FROM {MART}",
                 f"GRANT USAGE ON SCHEMA {TMP} TO {PAPEL}", f"GRANT SELECT ON {COPIA} TO {PAPEL}")

    def publicar(self):
        """Nova publicação: três valores corrigidos, uma competência sai da lista e uma entra."""
        n, self.publicadas = self.publicadas, self.publicadas + 1
        lista = [r[0] for r in consultar(self.dono, f"""SELECT mensal_id FROM {COPIA}
            WHERE ano = {ANO} AND acima_media_partido ORDER BY mensal_id""")]
        fora = [r[0] for r in consultar(self.dono, f"""SELECT mensal_id FROM {COPIA}
            WHERE ano = {ANO} AND status_comparacao_partido = 'COMPARAVEL' AND NOT acima_media_partido
            ORDER BY mensal_id""")]
        # Correções nas duas metades da lista: a queda no meio da carga separa uma da outra.
        corrigidas = [lista[inicio + n % 50] for inicio in (0, 150, 400)]
        sai, entra = lista[100 + n % 50], fora[n % 50]
        with self.dono.cursor() as cursor:
            cursor.execute("BEGIN")
            cursor.execute(f"""UPDATE {COPIA} SET valor_total = valor_total + 1,
                diferenca_media_partido = diferenca_media_partido + 1 WHERE mensal_id = ANY(%s)""", (corrigidas,))
            cursor.execute(f"UPDATE {COPIA} SET acima_media_partido = false WHERE mensal_id = %s", (sai,))
            cursor.execute(f"UPDATE {COPIA} SET acima_media_partido = true WHERE mensal_id = %s", (entra,))
            # O dbt recria a tabela inteira: todas as linhas recebem o mesmo instante novo.
            cursor.execute(f"UPDATE {COPIA} SET materializado_em = now()")
            cursor.execute("COMMIT")

    def ler(self, tabela=COPIA, con=None, desde=None):
        """Estado atual da lista e o instante da publicação, com o papel restrito."""
        propria = con is None
        if propria:
            con = conectar(self.onde, self.leitor)
            con.set_session(isolation_level="REPEATABLE READ", readonly=True)  # lista e instante coerentes
        try:
            filtro = " AND materializado_em > %s" if desde else ""
            linhas = consultar(con, f"""SELECT {COLUNAS} FROM {tabela}
                WHERE ano = {ANO} AND acima_media_partido{filtro} ORDER BY mensal_id""",
                               (desde,) if desde else None)
            return linhas, consultar(con, f"SELECT max(materializado_em) FROM {tabela}")[0][0]
        finally:
            if propria:
                con.close()

    def fora_do_ar(self, sim):
        self.onde = dict(ORIGEM, port=1) if sim else dict(ORIGEM)  # porta fechada: conexão recusada


class Envio:
    def __init__(self, origem, destino, caminho, modo):
        self.origem, self.destino, self.caminho, self.modo = origem, destino, caminho, modo
        self.pasta = Path(tempfile.mkdtemp())

    def exportar(self):
        """R0, no pipeline: grava ao lado, troca e só então anuncia no manifesto."""
        linhas, versao = self.origem.ler()
        texto = io.StringIO()
        csv.writer(texto).writerows([COLUNAS.split(", "), *linhas])
        conteudo = texto.getvalue().encode()
        nome = f"lista_{versao:%Y%m%dT%H%M%S%f}.csv"
        for alvo, dados in ((nome, conteudo), ("manifesto.json", json.dumps(dict(
                arquivo=nome, linhas=len(linhas), versao=versao.isoformat(),
                sha256=hashlib.sha256(conteudo).hexdigest())).encode())):
            (self.pasta / "parcial").write_bytes(dados)
            os.replace(self.pasta / "parcial", self.pasta / alvo)
        return nome

    def importar(self, verificar=True, no_meio=None):
        """R0, no destino."""
        manifesto = json.loads((self.pasta / "manifesto.json").read_text())
        conteudo = (self.pasta / manifesto["arquivo"]).read_bytes()
        if verificar and hashlib.sha256(conteudo).hexdigest() != manifesto["sha256"]:
            raise Recusada("arquivo não confere com o manifesto")
        linhas = list(csv.reader(io.StringIO(conteudo.decode())))[1:]
        gravar(self.destino.receptor, self.modo, interromper(linhas, no_meio),
               datetime.fromisoformat(manifesto["versao"]))

    def publicado(self):
        """O que o pipeline faz logo após a publicação, qualquer que seja o estado do destino."""
        if self.caminho == "R0 CSV":
            self.exportar()

    def entregar(self, no_meio=None):
        if self.caminho == "R0 CSV":
            return self.importar(no_meio=no_meio)
        desde = None
        if self.caminho == "R2 puxar" and self.modo == "acrescentar":
            # Puxar só o que é novo desde a última vez, pelo instante da publicação.
            desde = self.destino.consultar("SELECT max(publicacao) FROM verificacao")[0][0]
        linhas, versao = self.origem.ler(desde=desde)
        gravar(self.destino.receptor, self.modo, interromper(linhas, no_meio), versao)

    def conferir(self):
        """Linhas diferentes da origem, perdidas, duplicadas e marcas humanas que restaram no destino."""
        origem = conectar(ORIGEM, self.origem.leitor)
        esperado = {r[0]: r for r in self.origem.ler(con=origem)[0]}
        origem.close()
        obtido = self.destino.consultar(f"SELECT {COLUNAS} FROM verificacao WHERE NOT retirada")
        chaves = {r[0] for r in obtido}
        erradas = {r[0] for r in obtido if esperado.get(r[0]) != r}  # sobrando ou com valor antigo
        certas = {r[0] for r in obtido if esperado.get(r[0]) == r}
        marcadas = self.destino.consultar("SELECT count(*) FROM verificacao WHERE situacao = 'verificada'")[0][0]
        return dict(diferentes=len(set(esperado) - chaves) + len(erradas),
                    perdidas=len(esperado) - len(certas), duplicadas=len(obtido) - len(chaves), marcadas=marcadas)

    def recomecar(self):
        self.destino.preparar(self.modo)
        self.publicado()
        self.entregar()


def interromper(linhas, no_meio):
    for i, linha in enumerate(linhas):
        if no_meio and i == METADE:
            no_meio()
        yield linha


def tentar(funcao):
    """Resultado e segundos até a resposta."""
    inicio = time.perf_counter()
    try:
        funcao()
        resultado = "entregue"
    except (psycopg2.Error, Recusada, OSError) as erro:
        resultado = "falhou: " + (str(erro).strip().splitlines() or [type(erro).__name__])[0][:100]
    return dict(resultado=resultado, segundos=time.perf_counter() - inicio)


# ---------------------------------------------------------------- cenários

def medir_cenarios(envio):
    origem, destino, r = envio.origem, envio.destino, {}

    envio.recomecar()
    r["entrega inicial"] = envio.conferir()

    destino.marcar()
    envio.entregar()
    envio.entregar()
    r["mesma carga reenviada 2 vezes"] = envio.conferir()

    envio.recomecar()
    origem.publicar()
    envio.publicado()
    envio.entregar()
    r["correção publicada"] = envio.conferir()

    envio.recomecar()
    destino.derrubar()
    origem.publicar()
    envio.publicado()
    tentativa = tentar(envio.entregar)
    destino.ligar()
    envio.entregar()
    r["destino desligado na publicação"] = dict(tentativa=tentativa, **envio.conferir())

    envio.recomecar()
    origem.publicar()
    envio.publicado()
    antes = destino.consultar(f"SELECT {COLUNAS}, retirada, situacao FROM verificacao ORDER BY 1")
    tentativa = tentar(lambda: envio.entregar(no_meio=destino.derrubar))
    destino.ligar()
    parcial = destino.consultar(f"SELECT {COLUNAS}, retirada, situacao FROM verificacao ORDER BY 1") != antes
    envio.entregar()
    r["destino cai no meio da carga"] = dict(tentativa=tentativa, carga_parcial_visivel=parcial, **envio.conferir())

    envio.recomecar()
    if envio.caminho == "R1 empurrar":
        destino.travar()
        r["destino travado"] = dict(tentativa=tentar(envio.entregar))
        destino.destravar()
        envio.recomecar()

    origem.fora_do_ar(True)
    tentativa = tentar(envio.entregar)
    origem.fora_do_ar(False)
    r["origem fora do ar"] = dict(tentativa=tentativa)

    # Tempo de uma entrega repetida, com abertura das conexões.
    tempos = []
    for i in range(REPETICOES + 1):
        destino.preparar(envio.modo)
        inicio = time.perf_counter()
        envio.publicado()
        envio.entregar()
        if i:  # a primeira é aquecimento
            tempos.append((time.perf_counter() - inicio) * 1000)
    r["tempo_ms"] = dict(mediana=statistics.median(tempos), minimo=min(tempos), maximo=max(tempos))
    return r


def medir_arquivos(origem, destino):
    """Riscos que só existem quando há um arquivo entre os dois sistemas."""
    r = {}
    for rotulo, verificar in (("sem conferir o manifesto", False), ("conferindo o manifesto", True)):
        envio = Envio(origem, destino, "R0 CSV", "conciliar")
        envio.recomecar()
        arquivo = envio.pasta / json.loads((envio.pasta / "manifesto.json").read_text())["arquivo"]
        arquivo.write_bytes(b"\n".join(arquivo.read_bytes().split(b"\n")[:METADE + 1]) + b"\n")
        tentativa = tentar(lambda: envio.importar(verificar))
        r[f"arquivo pela metade, {rotulo}"] = dict(tentativa=tentativa, **envio.conferir())
    for modo in ("substituir", "atualizar", "conciliar"):
        envio = Envio(origem, destino, "R0 CSV", modo)
        envio.recomecar()
        antigo = (envio.pasta / "manifesto.json").read_bytes()
        origem.publicar()
        envio.publicado()
        envio.entregar()
        (envio.pasta / "manifesto.json").write_bytes(antigo)
        tentativa = tentar(envio.importar)
        r[f"arquivo antigo reimportado, {modo}"] = dict(tentativa=tentativa, **envio.conferir())
    return r


def medir_lista_vazia(origem, destino):
    """Publicação sem nenhuma competência comparável, como nos anos sem contexto de partido."""
    r = {}
    for modo in ("substituir", "atualizar", "conciliar"):
        envio = Envio(origem, destino, "R1 empurrar", modo)
        envio.recomecar()
        executar(origem.dono, f"CREATE TABLE {TMP}.lista AS SELECT mensal_id FROM {COPIA} WHERE acima_media_partido",
                 f"UPDATE {COPIA} SET acima_media_partido = false, materializado_em = now() WHERE acima_media_partido")
        tentativa = tentar(envio.entregar)
        executar(origem.dono, f"UPDATE {COPIA} SET acima_media_partido = true WHERE mensal_id IN "
                              f"(SELECT mensal_id FROM {TMP}.lista)",
                 f"DROP TABLE {TMP}.lista")
        restantes = destino.consultar("SELECT count(*) FROM verificacao WHERE NOT retirada")[0][0]
        r[modo] = dict(tentativa=tentativa, linhas_no_destino=restantes)
    return r


def medir_recriacao(origem, destino):
    """O dbt recria a tabela e as permissões concedidas à mão somem (medido na parte 1)."""
    r = {}
    for caminho in CAMINHOS:
        envio = Envio(origem, destino, caminho, "conciliar")
        envio.recomecar()
        executar(origem.dono, f"CREATE TABLE {COPIA}__novo AS SELECT * FROM {COPIA}", f"DROP TABLE {COPIA}",
                 f"ALTER TABLE {COPIA}__novo RENAME TO comparacao")
        r[caminho] = tentar(lambda: (envio.publicado(), envio.entregar()))["resultado"]
        executar(origem.dono, f"GRANT SELECT ON {COPIA} TO {PAPEL}")
    return r


def medir_privilegio(origem, destino):
    destino.preparar("conciliar")
    envio = Envio(origem, destino, "R1 empurrar", "conciliar")
    envio.entregar()

    def em(onde, credencial, sql):
        def rodar():
            con = conectar(onde, credencial)
            try:
                executar(con, sql)
            finally:
                con.rollback()
                con.close()
        return "permitido" if (t := tentar(rodar)["resultado"]) == "entregue" else t.replace("falhou", "negado")

    d, o = (DESTINO, destino.receptor), (ORIGEM, origem.leitor)
    return {
        "receptor altera a situação marcada por alguém": em(*d, "UPDATE verificacao SET situacao = 'x'"),
        "receptor apaga linhas": em(*d, "DELETE FROM verificacao"),
        "receptor lê outra tabela do destino": em(*d, "SELECT * FROM interna"),
        "receptor cria tabela no destino": em(*d, "CREATE TABLE nova (n int)"),
        "leitor lê a lista na origem": em(*o, f"SELECT 1 FROM {COPIA} LIMIT 1"),
        "leitor lê as colunas e linhas fora da lista": em(*o, f"SELECT * FROM {COPIA} WHERE ano <> {ANO} LIMIT 1"),
        "leitor lê o OLTP": em(*o, "SELECT 1 FROM oltp.despesas LIMIT 1"),
        "leitor escreve na origem": em(*o, f"DELETE FROM {COPIA}"),
    }


# ---------------------------------------------------------------- linha do tempo

DIA = 1440
QUEDAS = {  # início e fim de cada queda, em minutos desde a meia-noite do primeiro dia
    "queda de 2 min 30 s (05:59:00-06:01:30)": [(DIA + 359, DIA + 361.5)],
    "queda de 5 min (05:59-06:04)": [(DIA + 359, DIA + 364)],
    "duas quedas de 5 min, em dias seguidos": [(DIA + 359, DIA + 364), (2 * DIA + 359, 2 * DIA + 364)],
    "queda de 20 min (05:59-06:19)": [(DIA + 359, DIA + 379)],
    "duas quedas de 20 min, em dias seguidos": [(DIA + 359, DIA + 379), (2 * DIA + 359, 2 * DIA + 379)],
    "queda de 10h20 (05:00-15:20)": [(DIA + 300, DIA + 920)],
    "queda de 27 h (05:00-08:00 do dia seguinte)": [(DIA + 300, 2 * DIA + 480)],
}
HORA_EM_HORA = [d * DIA + h * 60 + 15 for d in range(4) for h in range(24)]
# Política do PR #46: 5 repetições a partir de 30 s, dobrando até 5 min. O Airflow acrescenta
# uma variação a cada espera; aqui vale o mínimo, então a janela real é um pouco maior.
REPETICOES_PR46 = [0, 0.5, 1.5, 3.5, 7.5, 12.5]
POLITICAS = {
    "R0 CSV, importação diária às 07h": ("R0 CSV", [d * DIA + 420 for d in range(4)]),
    "R0 CSV, importação de hora em hora": ("R0 CSV", HORA_EM_HORA),
    "R1 empurrar, 2 repetições de 1 min": ("R1 empurrar", [d * DIA + 360 + m for d in range(4) for m in range(3)]),
    "R1 empurrar, 5 repetições de 30 s a 5 min (PR #46)": (
        "R1 empurrar", [d * DIA + 360 + m for d in range(4) for m in REPETICOES_PR46]),
    "R1 empurrar, PR #46 mais reenvio de hora em hora": (
        "R1 empurrar", [d * DIA + 360 + m for d in range(4) for m in REPETICOES_PR46] + HORA_EM_HORA),
    "R2 puxar, de hora em hora": ("R2 puxar", HORA_EM_HORA),
}


def medir_linha_do_tempo(origem, destino):
    """Quatro publicações às 06h. O relógio é simulado; cada tentativa é uma entrega de verdade.

    Usa conciliar em todas as políticas: aqui se mede o atraso, e não a forma de gravar."""
    r = {}
    for nome_queda, quedas in QUEDAS.items():
        ultima_volta = max(volta for _, volta in quedas)
        r[nome_queda] = {}
        for politica, (caminho, agenda) in POLITICAS.items():
            envio = Envio(origem, destino, caminho, "conciliar")
            envio.recomecar()
            eventos = sorted([(d * DIA + 360, 0, "publica") for d in range(4)] +
                             [(cai, 1, "cai") for cai, _ in quedas] +
                             [(volta, 1, "volta") for _, volta in quedas] + [(m, 2, "tenta") for m in set(agenda)])
            pendentes, atrasos, falhas, recuperada = [], {}, 0, None
            for minuto, _, tipo in eventos:
                if tipo == "cai":
                    destino.derrubar()
                elif tipo == "volta":
                    destino.ligar()
                elif tipo == "publica":
                    origem.publicar()
                    envio.publicado()
                    pendentes.append(minuto)
                # No CSV e no puxar, quem tenta é o destino: desligado, não há tentativa.
                elif caminho == "R1 empurrar" and not pendentes:
                    continue
                elif destino.ligado() or caminho == "R1 empurrar":
                    if tentar(envio.entregar)["resultado"] != "entregue":
                        falhas += 1
                    elif pendentes and envio.conferir()["diferentes"] == 0:
                        atrasos.update({p: minuto - p for p in pendentes})
                        pendentes = []
                        if minuto >= ultima_volta and recuperada is None:
                            recuperada = minuto - ultima_volta
            r[nome_queda][politica] = dict(
                maior_atraso_h=max(atrasos.values()) / 60, atraso_apos_voltar_h=recuperada / 60,
                tentativas_com_falha=falhas, publicacoes_sem_entrega=len(pendentes), **envio.conferir())
    return r


# ---------------------------------------------------------------- execução

def limpar(dono):
    executar(dono, f"DROP SCHEMA IF EXISTS {TMP} CASCADE")
    if consultar(dono, "SELECT 1 FROM pg_roles WHERE rolname = %s", (PAPEL,)):
        executar(dono, f"DROP OWNED BY {PAPEL}", f"DROP ROLE {PAPEL}")


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    dono = conectar(ORIGEM, DONO_ORIGEM)
    dono.autocommit = True
    limpar(dono)  # restos de uma execução interrompida
    destino = Destino()
    try:
        origem = Origem(dono)
        lista = len(origem.ler()[0])
        copia_difere = origem.ler() != origem.ler(MART, dono)
        cenarios = {}
        for caminho in CAMINHOS:
            for modo in MODOS:
                cenarios[f"{caminho}, {modo}"] = medir_cenarios(Envio(origem, destino, caminho, modo))
        relatorio = dict(
            executado_em=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), repeticoes=REPETICOES,
            ambiente=f"PostgreSQL {consultar(dono, 'SHOW server_version')[0][0]} (origem), "
                     f"{destino.consultar('SHOW server_version')[0][0]} (destino), "
                     f"Python {platform.python_version()}, psycopg2 {psycopg2.__version__.split()[0]}",
            linhas_enviadas=lista, copia_difere_do_mart=copia_difere,
            cenarios=cenarios, arquivos=medir_arquivos(origem, destino), lista_vazia=medir_lista_vazia(origem, destino),
            recriacao=medir_recriacao(origem, destino), privilegio=medir_privilegio(origem, destino),
            linha_do_tempo=medir_linha_do_tempo(origem, destino),
        )
    finally:
        limpar(dono)
        dono.close()
        if destino.ligado():
            destino.derrubar()

    (SAIDA / "etl_reverso.json").write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    texto = formatar(relatorio)
    (SAIDA / "etl_reverso.txt").write_text(texto, encoding="utf-8")
    sys.stdout.buffer.write(texto.encode("utf-8"))


def formatar(r):
    s = [f"ADR 0006: ETL reverso ({r['executado_em']})", r["ambiente"],
         f"Lista enviada: {r['linhas_enviadas']} linhas de {ANO} com gasto acima da média do partido",
         f"Cópia usada na medição difere do mart: {'sim' if r['copia_difere_do_mart'] else 'não'}",
         "diferentes: linhas faltando, sobrando ou com valor antigo no destino, depois da entrega",
         "perdidas: linhas da origem que não chegaram ao destino com o valor atual",
         f"marcadas: das {MARCADAS} verificadas por alguém no destino, quantas continuam verificadas"]
    for cenario in next(iter(r["cenarios"].values())):
        if cenario in ("tempo_ms", "origem fora do ar"):
            continue
        s += ["", f"== {cenario}"]
        for nome, c in r["cenarios"].items():
            x = c[cenario]
            linha = f"{nome:<26} diferentes {x['diferentes']:>3}  perdidas {x['perdidas']:>3}  duplicadas {x['duplicadas']:>4}"
            if "reenviada" in cenario:
                linha += f"  marcadas {x['marcadas']:>2}"
            if "carga_parcial_visivel" in x:
                linha += f"  carga parcial visível: {'sim' if x['carga_parcial_visivel'] else 'não'}"
            if "tentativa" in x:
                linha += f"  1ª tentativa: {x['tentativa']['resultado'][:60]} ({x['tentativa']['segundos']:.2f} s)"
            s.append(linha)
    s += ["", "== Destino travado (aceita a conexão e não responde)"]
    s += [f"{n:<26} {c['destino travado']['tentativa']['resultado'][:70]} "
          f"({c['destino travado']['tentativa']['segundos']:.2f} s)"
          for n, c in r["cenarios"].items() if "destino travado" in c]
    s.append("R0 e R2 não se aplicam: quem grava é o próprio destino")
    s += ["", "== Origem fora do ar"]
    s += [f"{n:<26} {c['origem fora do ar']['tentativa']['resultado'][:80]}" for n, c in r["cenarios"].items()]
    s += ["", f"== Tempo de uma entrega, em ms: mediana (mínimo-máximo) de {r['repeticoes']}"]
    s += [f"{n:<26} {c['tempo_ms']['mediana']:.1f} ({c['tempo_ms']['minimo']:.1f}-{c['tempo_ms']['maximo']:.1f})"
          for n, c in r["cenarios"].items()]
    s += ["", "== Arquivo entre os sistemas (R0)"]
    s += [f"{n:<46} {x['tentativa']['resultado'][:60]}; diferentes {x['diferentes']}" for n, x in r["arquivos"].items()]
    s += ["", "== Lista vazia publicada (R1)"]
    s += [f"{n:<14} {x['tentativa']['resultado']}; linhas que restaram no destino: {x['linhas_no_destino']}"
          for n, x in r["lista_vazia"].items()]
    s += ["", "== Tabela recriada pelo dbt, sem a permissão declarada"]
    s += [f"{n:<14} {v}" for n, v in r["recriacao"].items()]
    s += ["", "== Privilégio mínimo"] + [f"{n:<46} {v}" for n, v in r["privilegio"].items()]
    s += ["", "== Linha do tempo: publicações às 06h, relógio simulado e entregas reais (modo conciliar)"]
    for queda, politicas in r["linha_do_tempo"].items():
        s += ["", f"-- {queda}"]
        s += [f"{n:<52} maior atraso {x['maior_atraso_h']:>6.2f} h  após voltar {x['atraso_apos_voltar_h']:>6.2f} h  "
              f"falhas {x['tentativas_com_falha']:>2}  sem entrega {x['publicacoes_sem_entrega']}  "
              f"diferentes {x['diferentes']}" for n, x in politicas.items()]
    return "\n".join(s) + "\n"


if __name__ == "__main__":
    main()
