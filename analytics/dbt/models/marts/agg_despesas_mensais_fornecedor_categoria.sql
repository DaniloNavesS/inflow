-- Detalhamento mensal para a pergunta central, sem juntar fatos institucionais.
--
-- Índice das consultas que filtram um senador (maiores fornecedores, no painel) ou juntam
-- as competências da fila (P3, no agente). A revisão dos gatilhos da ADR 0005, na E4, mediu
-- 953 páginas lidas por Seq Scan, acima do limite de 300, e 170 com este índice. Como na
-- fct_despesas, o índice é declarado aqui porque o dbt recria a tabela a cada build, e o
-- ANALYZE coleta as estatísticas que a tabela recriada não tem.
{{ config(
    indexes=[
        {'columns': ['senador_id', 'ano', 'mes']}
    ],
    post_hook="analyze {{ this }}"
) }}

select senador_id, ano, mes, competencia, fornecedor_id, categoria_id,
       sum(valor) as valor_total, count(*) as quantidade_despesas,
       max(materializado_em) as materializado_em
from {{ ref('fct_despesas') }}
group by senador_id, ano, mes, competencia, fornecedor_id, categoria_id
