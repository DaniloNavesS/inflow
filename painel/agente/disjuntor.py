"""Disjuntor do agente: sem créditos na API do LLM, o agente fecha para todos até o dia seguinte.

Quando o provedor responde que acabaram os créditos (ver `llm.sem_creditos`), o agente abre o
disjuntor: grava um arquivo com o horário de reabertura (a próxima meia-noite no fuso
AGENTE_FUSO) e, até lá, a aba mostra só um aviso, sem chamar a API nem responder por regras.
Na primeira pergunta depois da reabertura o agente tenta a API de novo; se ainda não houver
crédito, fecha outra vez até o dia seguinte.

O estado fica num arquivo (AGENTE_DISJUNTOR_ARQUIVO) para valer para todas as sessões do
processo e sobreviver a um reinício do Streamlit. Em plataformas com disco efêmero ele some
quando o contêiner reinicia; o custo é uma chamada a mais, que fecha o disjuntor de novo.

Uso pela equipe, dentro do contêiner do painel (ou `make agente-status` e `make agente-reabrir`):
    python agente_cli.py status    # aberto ou fechado, motivo e horário de reabertura
    python agente_cli.py reabrir   # reabre o agente já, depois de recarregar os créditos
"""
import datetime as dt
import json
import logging
import os
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger("inflow_agente")

ARQUIVO_PADRAO = "/tmp/inflow-agente/disjuntor.json"
FUSO_PADRAO = "America/Sao_Paulo"
MENSAGEM_INDISPONIVEL = (
    "O agente está temporariamente indisponível. Encontramos um problema e a equipe de "
    "desenvolvimento já está trabalhando para resolvê-lo. Tente novamente mais tarde."
)


class Disjuntor:
    def __init__(self, arquivo=None, fuso=None, agora=None):
        self.arquivo = Path(arquivo or os.getenv("AGENTE_DISJUNTOR_ARQUIVO", ARQUIVO_PADRAO))
        self.fuso = ZoneInfo(fuso or os.getenv("AGENTE_FUSO", FUSO_PADRAO))
        self._agora = agora or (lambda: dt.datetime.now(self.fuso))

    def estado(self):
        """Dict com motivo e reabertura enquanto aberto; None se fechado ou se o arquivo não vale."""
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            reabre_em = dt.datetime.fromisoformat(dados["reabre_em"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if reabre_em.tzinfo is None or self._agora() >= reabre_em:
            return None
        return dados

    def aberto(self):
        return self.estado() is not None

    def abrir(self, motivo):
        """Fecha o agente até a próxima meia-noite local. Devolve o horário de reabertura."""
        agora = self._agora().astimezone(self.fuso)
        amanha = agora.date() + dt.timedelta(days=1)
        reabre_em = dt.datetime.combine(amanha, dt.time.min, tzinfo=self.fuso)
        dados = {"motivo": motivo, "desde": agora.isoformat(), "reabre_em": reabre_em.isoformat()}
        try:
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            # Escrita atômica: outra sessão nunca lê o arquivo pela metade.
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.arquivo.parent,
                                             delete=False, suffix=".tmp") as tmp:
                json.dump(dados, tmp)
            os.replace(tmp.name, self.arquivo)
        except OSError as erro:
            log.error("não foi possível gravar o disjuntor do agente: %s", type(erro).__name__)
        # ERROR no log: é o sinal para a equipe recarregar os créditos.
        log.error(json.dumps({"evento": "agente_fechado", **dados}, ensure_ascii=False))
        return reabre_em

    def fechar(self):
        self.arquivo.unlink(missing_ok=True)

