-- Privilégio mínimo (E4): um papel por serviço; o dono do banco fica só para migrações e testes.
-- Matriz e justificativas em docs/seguranca/acesso.md.
--
-- Declarativo e idempotente: revoga tudo dos papéis do projeto e concede de novo, então uma
-- concessão feita à mão desaparece na próxima execução. Roda como dono, pelo aplicar.sh, que
-- passa as senhas como variáveis do psql.

-- ---------------------------------------------------------------- papéis
SELECT format('CREATE ROLE %I', p)
FROM unnest(ARRAY['inflow_ingestao', 'inflow_lake', 'inflow_transformacao', 'inflow_painel',
                  'inflow_etl_reverso', 'inflow_fila', 'inflow_cdc', 'inflow_retencao',
                  'inflow_leitura_marts']) AS p
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = p) \gexec

ALTER ROLE inflow_leitura_marts NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE inflow_ingestao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_ingestao';
ALTER ROLE inflow_lake LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_lake';
ALTER ROLE inflow_transformacao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_transformacao';
ALTER ROLE inflow_painel LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_painel';
ALTER ROLE inflow_etl_reverso LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_etl_reverso';
ALTER ROLE inflow_fila LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_fila';
ALTER ROLE inflow_cdc LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE REPLICATION NOBYPASSRLS PASSWORD :'senha_cdc';
ALTER ROLE inflow_retencao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'senha_retencao';

ALTER ROLE inflow_painel SET default_transaction_read_only = on;  -- reforço; a barreira são os GRANTs
ALTER ROLE inflow_etl_reverso SET default_transaction_read_only = on;

-- ---------------------------------------------------------------- schemas do dbt
-- O dbt passa a ser dono dos schemas que publica (e do que o dono do banco já tinha criado neles).
CREATE SCHEMA IF NOT EXISTS analytics_staging;
CREATE SCHEMA IF NOT EXISTS analytics_intermediate;
CREATE SCHEMA IF NOT EXISTS analytics_marts;
CREATE SCHEMA IF NOT EXISTS analytics_contexto;
CREATE SCHEMA IF NOT EXISTS analytics_history;

SELECT format('ALTER SCHEMA %I OWNER TO inflow_transformacao', nspname)
FROM pg_namespace
WHERE nspname IN ('analytics_staging', 'analytics_intermediate', 'analytics_marts',
                  'analytics_contexto', 'analytics_history') \gexec

SELECT format('ALTER %s %I.%I OWNER TO inflow_transformacao',
              CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END,
              n.nspname, c.relname)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('analytics_staging', 'analytics_intermediate', 'analytics_marts',
                    'analytics_contexto', 'analytics_history')
  AND c.relkind IN ('r', 'p', 'v', 'm') \gexec

-- ---------------------------------------------------------------- zera o que havia
SELECT format('REVOKE ALL ON ALL %s IN SCHEMA %I FROM %I CASCADE', tipo, n.nspname, p)
FROM pg_namespace n
CROSS JOIN unnest(ARRAY['TABLES', 'SEQUENCES', 'FUNCTIONS']) AS tipo
CROSS JOIN unnest(ARRAY['inflow_ingestao', 'inflow_lake', 'inflow_transformacao', 'inflow_painel',
                        'inflow_etl_reverso', 'inflow_fila', 'inflow_cdc', 'inflow_retencao',
                        'inflow_leitura_marts']) AS p
WHERE n.nspname IN ('public', 'oltp', 'bronze', 'monitoring', 'analytics', 'fila_verificacao', 'governanca',
                    'analytics_staging', 'analytics_intermediate', 'analytics_marts',
                    'analytics_contexto', 'analytics_history')
  -- o dono dos objetos do dbt não perde os próprios privilégios
  AND NOT (p = 'inflow_transformacao' AND starts_with(n.nspname, 'analytics_')) \gexec

SELECT format('REVOKE ALL ON SCHEMA %I FROM %I CASCADE', n.nspname, p)
FROM pg_namespace n
CROSS JOIN unnest(ARRAY['inflow_ingestao', 'inflow_lake', 'inflow_transformacao', 'inflow_painel',
                        'inflow_etl_reverso', 'inflow_fila', 'inflow_cdc', 'inflow_retencao',
                        'inflow_leitura_marts']) AS p
WHERE n.nspname IN ('public', 'oltp', 'bronze', 'monitoring', 'analytics', 'fila_verificacao', 'governanca') \gexec

REVOKE ALL ON DATABASE :"banco" FROM PUBLIC, inflow_ingestao, inflow_lake, inflow_transformacao,
    inflow_painel, inflow_etl_reverso, inflow_fila, inflow_cdc, inflow_retencao, inflow_leitura_marts;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON FUNCTION governanca.aplicar_retencao(BOOLEAN) FROM PUBLIC;

GRANT CONNECT ON DATABASE :"banco" TO inflow_ingestao, inflow_lake, inflow_transformacao,
    inflow_painel, inflow_etl_reverso, inflow_fila, inflow_cdc, inflow_retencao;
GRANT TEMPORARY ON DATABASE :"banco" TO inflow_transformacao;

-- ---------------------------------------------------------------- ingestão
GRANT USAGE ON SCHEMA oltp, bronze, monitoring, analytics TO inflow_ingestao;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA oltp, bronze, monitoring TO inflow_ingestao;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA oltp, bronze, monitoring, analytics TO inflow_ingestao;
GRANT SELECT, INSERT, UPDATE ON analytics.janela_controle, analytics.janela_despesas_estado,
    analytics.janela_despesas_lancamentos TO inflow_ingestao;
GRANT SELECT ON analytics.vw_despesas_janela_mensal TO inflow_ingestao;
-- Únicos DELETE: reconciliar o retrato de sócios, regravar a pauta de cada reunião das comissões
-- (a fonte não tem chave estável por item) e reiniciar as janelas (make janela-reset).
GRANT DELETE ON oltp.socios, oltp.pauta_reuniao_comissao, analytics.janela_controle TO inflow_ingestao;

-- ---------------------------------------------------------------- lake e freshness
-- Recorte por coluna: sem e-mail e nome completo de senador; nenhum dado de sócio e sem bronze.
GRANT USAGE ON SCHEMA oltp, monitoring TO inflow_lake;
GRANT SELECT ON oltp.despesas, oltp.fornecedores, oltp.empresas, oltp.naturezas_juridicas TO inflow_lake;
GRANT SELECT (id, nome, partido, uf) ON oltp.senadores TO inflow_lake;
-- Só as chaves, para o `make lake-check` contar as linhas.
GRANT SELECT (cnpj_basico, data_referencia) ON oltp.socios TO inflow_lake;
GRANT SELECT, INSERT, UPDATE ON monitoring.pipeline_runs, monitoring.job_runs TO inflow_lake;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA monitoring TO inflow_lake;

-- ---------------------------------------------------------------- dbt
GRANT USAGE ON SCHEMA oltp, monitoring TO inflow_transformacao;
GRANT SELECT ON oltp.despesas, oltp.fornecedores, oltp.comissoes, oltp.participacoes_comissao,
    oltp.estrutura_gabinete, oltp.sessao_plenaria, oltp.documento_dsf, oltp.registro_presenca,
    oltp.reunioes_comissao, oltp.pauta_reuniao_comissao
    TO inflow_transformacao;
GRANT SELECT (id, nome, partido, uf) ON oltp.senadores TO inflow_transformacao;
GRANT SELECT, INSERT, UPDATE ON monitoring.pipeline_runs TO inflow_transformacao;

-- ---------------------------------------------------------------- consumo
GRANT USAGE ON SCHEMA analytics_marts TO inflow_leitura_marts;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics_marts TO inflow_leitura_marts;
-- O dbt recria as tabelas a cada build; o privilégio padrão mantém a leitura.
ALTER DEFAULT PRIVILEGES FOR ROLE inflow_transformacao IN SCHEMA analytics_marts
    GRANT SELECT ON TABLES TO inflow_leitura_marts;
GRANT inflow_leitura_marts TO inflow_painel, inflow_etl_reverso;
GRANT USAGE ON SCHEMA monitoring TO inflow_painel;
GRANT SELECT (pipeline_name, status, finished_at) ON monitoring.pipeline_runs TO inflow_painel;

-- ---------------------------------------------------------------- destino do ETL reverso
-- Os históricos de ações e de movimentos (retirada e reativação, ADR 0006) só crescem: sem
-- UPDATE nem DELETE em acao e movimento.
GRANT USAGE ON SCHEMA fila_verificacao TO inflow_fila;
GRANT SELECT, INSERT, UPDATE ON fila_verificacao.item TO inflow_fila;
GRANT SELECT, INSERT ON fila_verificacao.acao TO inflow_fila;
GRANT SELECT, INSERT ON fila_verificacao.movimento TO inflow_fila;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA fila_verificacao TO inflow_fila;

-- ---------------------------------------------------------------- CDC
GRANT USAGE ON SCHEMA oltp TO inflow_cdc;
GRANT SELECT ON oltp.despesas TO inflow_cdc;

-- ---------------------------------------------------------------- descarte
GRANT USAGE ON SCHEMA governanca TO inflow_retencao;
GRANT SELECT ON governanca.politica_retencao, governanca.registro_descarte, governanca.dado_pessoal
    TO inflow_retencao;
GRANT EXECUTE ON FUNCTION governanca.aplicar_retencao(BOOLEAN) TO inflow_retencao;
