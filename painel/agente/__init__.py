"""Agente de perguntas do Mandato Aberto.

O fluxo de uma pergunta é fixo e cada etapa pode encerrar a resposta:

1. guardas de entrada  (guardas.py)      normaliza, detecta injeção, dado pessoal e diretrizes
2. planejamento        (planejador.py)   escolhe UMA ferramenta da lista fechada e seus parâmetros
3. resolução           (resolucao.py)    confere cada parâmetro contra os valores que existem nos marts
4. respondibilidade    (agente.py)       decide se a pergunta pode ser respondida com o dado disponível
5. consulta            (ferramentas.py)  SQL fixo e parametrizado, sessão somente leitura
6. redação             (redator.py)      texto a partir dos fatos; LLM opcional
7. autoavaliação       (verificador.py)  números, nomes, linguagem e formato conferidos contra os fatos

O LLM (Claude ou GPT, ver llm.py) nunca escreve SQL, nunca escolhe tabela e nunca vê credenciais.
Sem ANTHROPIC_API_KEY nem OPENAI_API_KEY, o agente funciona em modo determinístico.
"""
from .agente import Agente, Resposta  # noqa: F401
