"""As exposições do dbt listam exatamente os marts que cada consumidor consulta.

A linhagem publicada no catálogo termina nas exposições. Se uma consulta do painel passar a
ler outro mart e `exposures.yml` não acompanhar, o grafo deixa de mostrar o caminho até o
consumo; este teste falha nesse caso. Não precisa de banco nem de PyYAML.
"""
from pathlib import Path
import re
import unittest

RAIZ = Path(__file__).resolve().parents[2]
EXPOSICOES = RAIZ / 'analytics/dbt/models/exposures.yml'
CONSUMIDORES = {
    'painel': ['painel/consultas.py', 'painel/app.py'],
    'agente': ['painel/agente/*.py'],
    'fila_verificacao': ['orchestration/bin/etl_reverso.py'],
}


def dependencias_declaradas():
    """{exposição: {mart}} lido de exposures.yml."""
    deps, atual = {}, None
    for linha in EXPOSICOES.read_text(encoding='utf-8').splitlines():
        nome = re.match(r'\s*- name: (\w+)\s*$', linha)
        if nome:
            atual = nome.group(1)
            deps[atual] = set()
        ref = re.search(r"ref\('(\w+)'\)", linha)
        if ref and atual:
            deps[atual].add(ref.group(1))
    return deps


def marts_consultados(padroes):
    arquivos = [a for p in padroes for a in sorted(RAIZ.glob(p))]
    texto = '\n'.join(a.read_text(encoding='utf-8') for a in arquivos)
    return arquivos, set(re.findall(r'analytics_marts\.(\w+)', texto))


class ExposicoesTests(unittest.TestCase):
    def test_cada_consumidor_tem_exposicao(self):
        self.assertEqual(set(dependencias_declaradas()), set(CONSUMIDORES))

    def test_dependencias_iguais_as_consultas(self):
        declaradas = dependencias_declaradas()
        for exposicao, padroes in CONSUMIDORES.items():
            arquivos, consultados = marts_consultados(padroes)
            if not arquivos:
                # O envio do ETL reverso pode ainda não estar na branch; nada a comparar.
                continue
            with self.subTest(exposicao=exposicao):
                self.assertEqual(declaradas[exposicao], consultados)


if __name__ == '__main__':
    unittest.main()
