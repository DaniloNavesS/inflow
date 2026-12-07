-- LGPD (E4): inventário de dados pessoais, política de retenção e descarte registrado.
-- Detalhes e base legal em docs/seguranca/lgpd.md. Idempotente; roda como dono do banco.

CREATE SCHEMA IF NOT EXISTS governanca;

-- Inventário consultável (e utilizável pelo catálogo). coluna '*' = o registro inteiro.
CREATE TABLE IF NOT EXISTS governanca.dado_pessoal (
    esquema TEXT NOT NULL,
    tabela TEXT NOT NULL,
    coluna TEXT NOT NULL,
    categoria TEXT NOT NULL,
    titular TEXT NOT NULL,
    finalidade TEXT NOT NULL,
    PRIMARY KEY (esquema, tabela, coluna)
);

-- Declarativo: o arquivo é a fonte da verdade, linhas removidas daqui somem do banco.
DELETE FROM governanca.dado_pessoal;
INSERT INTO governanca.dado_pessoal (esquema, tabela, coluna, categoria, titular, finalidade) VALUES
    ('oltp', 'senadores', 'nome', 'identificação', 'senador', 'atribuir o gasto ao parlamentar'),
    ('oltp', 'senadores', 'nome_completo', 'identificação', 'senador', 'resolver nomes no DSF'),
    ('oltp', 'senadores', 'email', 'contato funcional', 'senador', 'nenhuma no consumo; só cadastro'),
    ('oltp', 'senadores', 'partido', 'opinião política (sensível)', 'senador', 'comparar com pares'),
    ('oltp', 'fornecedores', 'cnpj_cpf', 'documento (CPF mascarado ou CNPJ)', 'fornecedor', 'identificar quem recebeu'),
    ('oltp', 'fornecedores', 'razao_social', 'identificação', 'fornecedor', 'identificar quem recebeu'),
    ('oltp', 'empresas', 'razao_social', 'identificação (empresário individual)', 'fornecedor', 'cadastro da empresa'),
    ('oltp', 'socios', 'nome_socio', 'identificação', 'sócio', 'donos de empresas fornecedoras'),
    ('oltp', 'socios', 'documento_socio', 'documento (CPF mascarado ou CNPJ)', 'sócio', 'subir a cadeia societária'),
    ('oltp', 'socios', 'nome_representante', 'identificação', 'representante legal', 'nenhuma no consumo'),
    ('oltp', 'socios', 'documento_representante', 'documento mascarado', 'representante legal', 'nenhuma no consumo'),
    ('oltp', 'socios', 'faixa_etaria', 'demográfico', 'sócio', 'nenhuma no consumo'),
    ('oltp', 'registro_presenca', 'nome_documento', 'identificação', 'senador', 'presença documentada'),
    ('oltp', 'despesas', 'detalhamento', 'texto livre (pode citar pessoas e veículos)', 'diversos', 'conferir o lançamento'),
    ('oltp', 'despesas', 'num_documento', 'texto livre', 'diversos', 'conferir o lançamento'),
    ('oltp', 'pauta_reuniao_comissao', 'finalidade', 'texto livre (pode citar convidados de audiência)', 'convidados e parlamentares', 'mostrar a pauta oficial'),
    ('bronze', 'raw_payloads', '*', 'cópia bruta das fontes, sem mascaramento', 'todos os acima', 'reprocessar e auditar'),
    ('analytics_marts', 'dim_senador', 'nome', 'identificação', 'senador', 'painel'),
    ('analytics_marts', 'dim_fornecedor', 'razao_social', 'identificação', 'fornecedor', 'painel'),
    ('analytics_marts', 'dim_fornecedor', 'documento', 'CPF mascarado ou CNPJ', 'fornecedor', 'painel'),
    ('analytics_marts', 'dim_fornecedor_historico', 'razao_social', 'identificação', 'fornecedor', 'histórico SCD2'),
    ('analytics_marts', 'dim_fornecedor_historico', 'documento', 'CPF mascarado ou CNPJ', 'fornecedor', 'histórico SCD2'),
    ('analytics_marts', 'fct_registros_presenca', 'nome_documento', 'identificação', 'senador', 'presença documentada'),
    ('fila_verificacao', 'item', 'nome_senador', 'identificação associada a indicador', 'senador', 'priorizar verificação'),
    ('fila_verificacao', 'acao', 'analista', 'identificação', 'analista', 'saber quem verificou'),
    ('fila_verificacao', 'acao', 'observacao', 'texto livre', 'diversos', 'registrar a verificação'),
    ('fila_verificacao', 'movimento', 'lote_id', 'identificador técnico, sem dado pessoal', 'nenhum', 'saber quando o item saiu ou voltou');

-- Prazos. Só o dono altera; mudar prazo é decisão registrada neste arquivo.
CREATE TABLE IF NOT EXISTS governanca.politica_retencao (
    conjunto TEXT PRIMARY KEY,
    prazo INTERVAL NOT NULL CHECK (prazo > INTERVAL '0'),
    conta_a_partir_de TEXT NOT NULL
);
INSERT INTO governanca.politica_retencao (conjunto, prazo, conta_a_partir_de) VALUES
    ('bronze_rfb', INTERVAL '90 days', 'última vez que o payload da RFB foi visto'),
    ('bronze_senado', INTERVAL '1 year', 'última vez que o payload do Senado foi visto'),
    ('retratos_rfb', INTERVAL '2 years', 'mês do retrato; o mais recente de cada empresa fica'),
    ('fila_verificacao', INTERVAL '5 years', 'última mudança do item, da sua última ação ou do seu último movimento'),
    ('monitoramento', INTERVAL '1 year', 'início da execução; o último sucesso de cada pipeline fica')
ON CONFLICT (conjunto) DO UPDATE
    SET prazo = EXCLUDED.prazo, conta_a_partir_de = EXCLUDED.conta_a_partir_de;

CREATE TABLE IF NOT EXISTS governanca.registro_descarte (
    id BIGSERIAL PRIMARY KEY,
    conjunto TEXT NOT NULL,
    prazo INTERVAL NOT NULL,
    linhas BIGINT NOT NULL,
    executado_por TEXT NOT NULL,
    executado_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Único caminho de descarte. Por padrão só conta (simulação). SECURITY DEFINER: quem executa não
-- precisa de DELETE em nenhuma tabela e não escolhe o que apagar nem o prazo.
-- As contagens são das linhas da tabela principal; dependentes caem por cascata (sócios, jobs).
CREATE OR REPLACE FUNCTION governanca.aplicar_retencao(simular BOOLEAN DEFAULT TRUE)
RETURNS TABLE (conjunto TEXT, linhas BIGINT)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
#variable_conflict use_column
DECLARE
    regra RECORD;
    total BIGINT;
    comando TEXT;
BEGIN
    FOR regra IN
        SELECT p.conjunto, p.prazo, a.tabela, a.filtro, a.antes
        FROM governanca.politica_retencao p
        JOIN (VALUES
            ('bronze_rfb', 'bronze.raw_payloads',
             $f$starts_with(x.entity_type, 'rfb_') AND x.last_seen_at < now() - $1$f$, NULL::TEXT[]),
            ('bronze_senado', 'bronze.raw_payloads',
             $f$NOT starts_with(x.entity_type, 'rfb_') AND x.last_seen_at < now() - $1$f$, NULL),
            ('retratos_rfb', 'oltp.empresas',
             $f$x.data_referencia < (current_date - $1)::date AND x.data_referencia < (
                    SELECT max(e.data_referencia) FROM oltp.empresas e WHERE e.cnpj_basico = x.cnpj_basico)$f$,
             NULL),
            ('fila_verificacao', 'fila_verificacao.item',
             $f$x.atualizado_em < now() - $1 AND NOT EXISTS (
                    SELECT 1 FROM fila_verificacao.acao a
                    WHERE a.item_id = x.item_id AND a.registrada_em >= now() - $1) AND NOT EXISTS (
                    SELECT 1 FROM fila_verificacao.movimento m
                    WHERE m.item_id = x.item_id AND m.registrado_em >= now() - $1)$f$,
             -- Dependentes antes do item: ações e movimentos (ADR 0006) apontam para ele. Um
             -- comando por posição, porque EXECUTE ... USING não aceita vários na mesma string.
             ARRAY[$f$DELETE FROM fila_verificacao.acao WHERE item_id IN (
                    SELECT x.item_id FROM fila_verificacao.item x WHERE %s)$f$,
                   $f$DELETE FROM fila_verificacao.movimento WHERE item_id IN (
                    SELECT x.item_id FROM fila_verificacao.item x WHERE %s)$f$]),
            ('monitoramento', 'monitoring.pipeline_runs',
             $f$x.started_at < now() - $1 AND x.run_id NOT IN (
                    SELECT DISTINCT ON (r.pipeline_name) r.run_id FROM monitoring.pipeline_runs r
                    WHERE r.status = 'success' ORDER BY r.pipeline_name, r.finished_at DESC NULLS LAST)$f$,
             NULL)
        ) AS a(conjunto, tabela, filtro, antes) ON a.conjunto = p.conjunto
        ORDER BY p.conjunto
    LOOP
        CONTINUE WHEN to_regclass(regra.tabela) IS NULL;
        IF simular THEN
            EXECUTE format('SELECT count(*) FROM %s x WHERE %s', regra.tabela, regra.filtro)
                INTO total USING regra.prazo;
        ELSE
            FOREACH comando IN ARRAY coalesce(regra.antes, '{}'::TEXT[]) LOOP
                EXECUTE format(comando, regra.filtro) USING regra.prazo;
            END LOOP;
            EXECUTE format('DELETE FROM %s x WHERE %s', regra.tabela, regra.filtro) USING regra.prazo;
            GET DIAGNOSTICS total = ROW_COUNT;
            INSERT INTO governanca.registro_descarte (conjunto, prazo, linhas, executado_por)
            VALUES (regra.conjunto, regra.prazo, total, session_user);
        END IF;
        conjunto := regra.conjunto;
        linhas := total;
        RETURN NEXT;
    END LOOP;
END $$;
