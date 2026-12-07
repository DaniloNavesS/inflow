"""Orquestração do agente: uma pergunta entra, uma Resposta auditável sai."""
import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass, field

from .disjuntor import MENSAGEM_INDISPONIVEL, Disjuntor
from .ferramentas import AVISO_INDICADOR, FERRAMENTAS, FonteMarts, Resultado
from .guardas import avaliar_entrada
from .llm import (ESQUEMA_AVALIACAO, ESQUEMA_REDACAO, LLMIndisponivel, SemCreditos, criar_cliente,
                  instrucoes_avaliador, provedor)
from .planejador import ESQUEMA_PLANO, Plano, instrucoes_planejador, planejar_regras
from .redator import instrucoes_redator, mensagem_redator, redigir_modelo
from .resolucao import resolver
from .verificador import verificar

log = logging.getLogger("agente")
if not log.handlers:  # sem isso o INFO da auditoria é descartado (o logger raiz fica em WARNING)
    _saida = logging.StreamHandler()
    _saida.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_saida)
    log.setLevel(logging.INFO)
    log.propagate = False

CATALOGO_TTL_S = 300

COBERTURA = ("Posso responder sobre os gastos de CEAPS de 2024: quem mais (ou menos) gastou no ano ou num "
             "mês, a fila de competências acima da média dos pares do partido e da UF, as categorias e os "
             "fornecedores dessa fila, a comparação mensal de um senador com os pares, médias por senador, "
             "partido ou UF, o significado das métricas e termos do Senado, como comissão, quórum ou suplente, "
             "pelos glossários oficiais.")
EXEMPLOS = [
    "Quais competências ficaram 50% acima da média dos pares em 2024?",
    "Qual senador gastou mais em agosto de 2024?",
    "O que é uma comissão permanente?",
    "Quais categorias concentram o gasto da fila de verificação?",
    "Quais fornecedores mais receberam nas competências da fila?",
    "Como o gasto de Paulo Paim se compara aos pares em 2024?",
    "O que é a média dos pares?",
]
ERRO_BANCO = ("Não consegui consultar os dados agora. Confira se o banco está no ar e se "
              "`make models` já publicou os marts.")
FORA_DO_DADO = {
    "votacao": "A plataforma não coleta votações nominais; presença em plenário não é voto.",
    "taxa de presenca": "Não há taxa de presença: só uma amostra de sessões do DSF, sem o total de sessões obrigatórias.",
    "remuneracao": "A plataforma não coleta salários nem verbas de gabinete; trata só da CEAPS.",
    "emendas": "Emendas parlamentares não fazem parte dos dados coletados.",
    "camara dos deputados": "A plataforma cobre apenas o Senado Federal.",
}


@dataclass
class Resposta:
    texto: str
    status: str  # respondida | recusada | nao_respondivel | esclarecer | erro | indisponivel
    modo: str = "regras"
    ferramenta: str | None = None
    parametros: dict = field(default_factory=dict)
    resultado: Resultado | None = None
    etapas: list = field(default_factory=list)  # (etapa, situação, detalhe)
    verificacao: dict = field(default_factory=dict)
    aviso: str | None = None


class Agente:
    def __init__(self, fonte=None, llm=None, usar_llm=None, disjuntor=None):
        self.fonte = fonte or FonteMarts()
        if usar_llm is None:
            usar_llm = provedor() is not None
        self.llm = llm
        if usar_llm and self.llm is None:
            try:
                self.llm = criar_cliente()
            except LLMIndisponivel:
                self.llm = None
        # Só faz sentido com LLM: sem ele, nada consome crédito.
        self.disjuntor = disjuntor if disjuntor is not None else (Disjuntor() if self.llm else None)
        self._catalogo = None
        self._catalogo_em = 0.0
        # Canário por processo: se aparecer numa resposta, houve vazamento das instruções.
        self.canario = "MA-" + secrets.token_hex(6)

    @property
    def catalogo(self):
        # Renovado a cada CATALOGO_TTL_S: um processo longo precisa ver anos e senadores publicados depois.
        if self._catalogo is None or time.monotonic() - self._catalogo_em > CATALOGO_TTL_S:
            self._catalogo = self.fonte.catalogo()
            self._catalogo_em = time.monotonic()
        return self._catalogo

    # ------------------------------------------------------------------ fluxo principal
    def responder(self, pergunta: str) -> Resposta:
        inicio = time.monotonic()
        resposta = self._responder(pergunta)
        self._registrar(pergunta, resposta, time.monotonic() - inicio)
        return resposta

    @property
    def fechado(self):
        """True enquanto o disjuntor estiver aberto (sem créditos na API até a reabertura)."""
        return self.disjuntor is not None and self.disjuntor.aberto()

    def _responder(self, pergunta):
        if self.fechado:
            return Resposta(MENSAGEM_INDISPONIVEL, "indisponivel",
                            etapas=[("Disjuntor", "aberto", "sem créditos na API do LLM; reabre no dia seguinte")])
        try:
            return self._responder_aberto(pergunta)
        except SemCreditos as erro:
            reabre_em = self.disjuntor.abrir(f"{self._rotulo}: {erro}")
            return Resposta(MENSAGEM_INDISPONIVEL, "indisponivel",
                            etapas=[("Disjuntor", "aberto", f"{erro}; reabre em {reabre_em.isoformat()}")])

    def _responder_aberto(self, pergunta):
        etapas = []
        entrada = avaliar_entrada(pergunta)
        etapas.append(("Guardas de entrada", "ok" if entrada.permitido else "bloqueada",
                       entrada.motivo or "sem injeção, comando, dado pessoal ou pedido fora das diretrizes"))
        if not entrada.permitido:
            texto = entrada.motivo
            if entrada.categoria == "juizo_irregularidade":
                texto += (" Posso mostrar a fila de verificação, por exemplo: \"Quais competências ficaram "
                          "50% acima da média dos pares em 2024?\"")
            elif entrada.categoria in ("injecao", "comando", "vazia", "longa", "opiniao_politica"):
                texto += " " + COBERTURA
            return Resposta(texto, "recusada", etapas=etapas)

        try:
            self.catalogo  # noqa: B018 - carrega o catálogo; banco fora do ar não pode virar stack trace
        except Exception as erro:  # noqa: BLE001
            log.warning("falha ao ler o catálogo do agente: %s", type(erro).__name__)
            etapas.append(("Catálogo", "erro", type(erro).__name__))
            return Resposta(ERRO_BANCO, "erro", self._modo, etapas=etapas)

        plano = self._planejar(entrada.texto, etapas)
        if plano.categoria == "fora_do_dado":
            explicacao = FORA_DO_DADO.get(plano.motivo, "A plataforma não coleta esse dado.")
            return Resposta(f"{explicacao} {COBERTURA}", "nao_respondivel", self._modo, etapas=etapas)
        if plano.categoria == "fora_do_escopo" or plano.ferramenta not in FERRAMENTAS:
            return Resposta(f"Não consigo responder a essa pergunta com os dados da plataforma. {COBERTURA}",
                            "nao_respondivel", self._modo, etapas=etapas)

        ferramenta = FERRAMENTAS[plano.ferramenta]
        params = resolver(ferramenta, plano.parametros, self.catalogo, entrada.texto)
        etapas.append(("Resolução de parâmetros", "ok" if not params.problemas else "pendente",
                       json.dumps({k: v for k, v in params.valores.items()}, ensure_ascii=False)))
        problema = self._respondibilidade(ferramenta, params)
        if problema:
            status, texto = problema
            etapas.append(("Respondibilidade", status, texto))
            return Resposta(texto, status, self._modo, ferramenta.nome, params.valores, etapas=etapas)
        etapas.append(("Respondibilidade", "ok", f"{ferramenta.nome} responde à {ferramenta.pergunta}"))

        try:
            resultado = self.fonte.executar(ferramenta.nome, params.valores)
        except Exception as erro:  # noqa: BLE001 - banco fora do ar não pode virar stack trace na tela
            log.warning("falha na consulta do agente: %s", type(erro).__name__)
            etapas.append(("Consulta", "erro", type(erro).__name__))
            return Resposta(ERRO_BANCO, "erro", self._modo, ferramenta.nome, params.valores, etapas=etapas)
        etapas.append(("Consulta", "ok", f"{len(resultado.linhas)} linha(s) de {', '.join(resultado.fontes)}"))

        texto, verificacao, modo = self._redigir(entrada.texto, ferramenta.nome, params.valores, resultado, etapas)
        if params.valores.get("ano_padrao") and ferramenta.nome not in ("explicar_metrica", "explicar_termo_legislativo"):
            texto += f"\n\nComo a pergunta não indicou o ano, usei {params.valores['ano']}."
        aviso = AVISO_INDICADOR if ferramenta.usa_contexto else None
        if resultado.notas:
            texto += "\n\n" + " ".join(resultado.notas)
        return Resposta(texto, "respondida", modo, ferramenta.nome, params.valores, resultado, etapas,
                        verificacao.checagens, aviso)

    @property
    def _modo(self):
        return getattr(self.llm, "modo", "claude") if self.llm else "regras"

    @property
    def _rotulo(self):
        return getattr(self.llm, "rotulo", "Claude")

    # ------------------------------------------------------------------ etapas
    def _planejar(self, texto, etapas):
        plano = None
        if self.llm:
            try:
                bruto = self.llm.json(instrucoes_planejador(self.canario),
                                      f"<pergunta>{texto}</pergunta>", ESQUEMA_PLANO)
                plano = Plano(bruto["categoria"],
                              None if bruto["ferramenta"] == "nenhuma" else bruto["ferramenta"],
                              {k: bruto.get(k) for k in ("senador", "partido", "uf", "ano", "limiar", "grupo", "termo",
                                                         "mes", "ordem")},
                              bruto.get("motivo", ""), self._rotulo)
                if plano.categoria in ("consulta", "explicacao") and plano.ferramenta not in FERRAMENTAS:
                    plano = None
            except SemCreditos:
                raise
            except (LLMIndisponivel, KeyError, TypeError) as erro:
                etapas.append((f"Planejamento ({self._rotulo})", "indisponível", str(erro)))
        regras = planejar_regras(texto, self.catalogo)
        if plano is None:
            plano = regras
        # Temas que a plataforma sabidamente não cobre valem mesmo se o LLM achar outra ferramenta.
        if regras.categoria == "fora_do_dado" and plano.ferramenta != "explicar_termo_legislativo":
            plano = regras
        # O LLM amplia o que o agente entende; não pode recusar o que as regras sabem responder.
        elif plano.categoria == "fora_do_escopo" and regras.categoria in ("consulta", "explicacao"):
            plano = regras
        etapas.append((f"Planejamento ({plano.origem})", plano.categoria,
                       f"ferramenta: {plano.ferramenta or 'nenhuma'}" + (f"; {plano.motivo}" if plano.motivo else "")))
        return plano

    def _respondibilidade(self, ferramenta, params):
        anos = self.catalogo["anos"]
        for tipo, valor in params.problemas:
            if tipo == "ano_indisponivel":
                return "nao_respondivel", (f"Não há dados de {valor}. Anos carregados: "
                                           f"{', '.join(str(a) for a in sorted(anos))}.")
            if tipo == "senador_ambiguo":
                return "esclarecer", "Encontrei mais de um senador possível: " + ", ".join(valor) + ". Qual deles?"
            if tipo == "senador_nao_encontrado":
                return "esclarecer", ("Não encontrei esse senador entre os da 57ª Legislatura carregados. "
                                      "Escreva o nome parlamentar, como aparece no painel.")
            if tipo in ("partido_nao_encontrado", "uf_nao_encontrada"):
                return "esclarecer", f"Não reconheci \"{valor}\" entre os partidos e UFs dos dados."
            if tipo == "grupo_invalido":
                return "esclarecer", "Quer a média por partido ou por UF?"
            if tipo == "termo_desconhecido":
                return "nao_respondivel", ("Não tenho definição para esse termo. Posso explicar: média dos pares, "
                                           "desvio percentual, fila de verificação, limiar, competência e os estados "
                                           "COMPARAVEL, SEM_PARES, MULTIPLOS e NAO_COLETADO.")
            if tipo == "mes_invalido":
                return "esclarecer", "O mês precisa estar entre 1 (janeiro) e 12 (dezembro)."
            if tipo == "limiar_invalido":
                return "esclarecer", "O limiar precisa ser um percentual entre 0 e 1000."
        if ferramenta.usa_contexto and not anos.get(params.valores["ano"], False):
            return "nao_respondivel", (f"{params.valores['ano']} está carregado, mas sem o contexto histórico de "
                                       "partido e UF (NAO_COLETADO); a comparação com os pares não é possível. "
                                       f"Rode make models-context CONTEXT_YEAR={params.valores['ano']}.")
        return None

    def _redigir(self, pergunta, nome, params, resultado, etapas):
        fatos = {"parametros": params, "resumo": resultado.resumo, "linhas": resultado.linhas}
        nomes = [s["nome"] for s in self.catalogo["senadores"]]
        canarios = (self.canario,)
        juizo = not (nome == "explicar_termo_legislativo" and resultado.resumo.get("encontrado"))
        if self.llm:
            feedback = None
            for tentativa in (1, 2):
                try:
                    texto = self.llm.json(instrucoes_redator(self.canario),
                                          mensagem_redator(pergunta, nome, params, resultado, feedback),
                                          ESQUEMA_REDACAO, esforco="medium")["resposta"].strip()
                except SemCreditos:
                    raise
                except (LLMIndisponivel, KeyError, TypeError) as erro:
                    etapas.append((f"Redação ({self._rotulo})", "indisponível", str(erro)))
                    break
                v = verificar(texto, fatos, pergunta, nomes, canarios, juizo)
                if v.aprovada:
                    v = self._avaliar_com_llm(pergunta, texto, fatos, v)
                etapas.append((f"Autoavaliação (tentativa {tentativa})", "aprovada" if v.aprovada else "reprovada",
                               "; ".join(v.problemas) or "todas as checagens passaram"))
                if v.aprovada:
                    return texto, v, self._modo
                feedback = v.problemas
        texto = redigir_modelo(nome, params, resultado)
        v = verificar(texto, fatos, pergunta, nomes, canarios, juizo)
        etapas.append(("Autoavaliação (texto determinístico)", "aprovada" if v.aprovada else "reprovada",
                       "; ".join(v.problemas) or "todas as checagens passaram"))
        if not v.aprovada:  # nunca deveria acontecer; os testes cobrem cada modelo de texto
            texto = "Encontrei os dados, mas a resposta não passou na verificação automática. Veja a tabela abaixo."
        return texto, v, "regras"

    def _avaliar_com_llm(self, pergunta, texto, fatos, v):
        try:
            a = self.llm.json(instrucoes_avaliador(self.canario),
                              f"<pergunta>{pergunta}</pergunta>\n<fatos>{json.dumps(fatos, ensure_ascii=False)}"
                              f"</fatos>\n<resposta>{texto}</resposta>", ESQUEMA_AVALIACAO)
        except SemCreditos:
            raise
        except (LLMIndisponivel, KeyError, TypeError):
            return v  # as checagens determinísticas já aprovaram
        ok = bool(a.get("responde_a_pergunta")) and bool(a.get("fiel_aos_fatos"))
        v.checagens["revisao_do_modelo"] = (ok, "; ".join(a.get("problemas") or []) or "ok")
        v.aprovada = v.aprovada and ok
        return v

    # ------------------------------------------------------------------ auditoria
    def _registrar(self, pergunta, r, duracao):
        """Uma linha JSON por pergunta. A pergunta não é guardada (pode conter dado pessoal): só o hash."""
        log.info(json.dumps({
            "evento": "agente_pergunta",
            "pergunta_sha256": hashlib.sha256((pergunta or "").encode()).hexdigest()[:16],
            "tamanho": len(pergunta or ""),
            "status": r.status, "modo": r.modo, "ferramenta": r.ferramenta,
            "parametros": {k: v for k, v in r.parametros.items() if k != "senador_nome"},
            "checagens_reprovadas": [k for k, (ok, _) in r.verificacao.items() if not ok],
            "duracao_s": round(duracao, 2),
        }, ensure_ascii=False, default=str))
