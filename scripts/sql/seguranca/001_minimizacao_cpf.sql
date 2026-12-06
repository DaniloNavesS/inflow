-- LGPD (E4): minimização de CPF completo que chega em texto livre (art. 6º, III).
--
-- A CEAPS mascara o campo cpfCnpj do fornecedor pessoa física, mas não os textos: a razão social
-- do empresário individual termina com o CPF dele ("NOME SOBRENOME 00000000000"). A finalidade do
-- projeto não usa esse número (o fornecedor já é identificado pelo CNPJ), então ele é removido na
-- gravação do OLTP, antes de dbt, lake, CDC e painel. O payload original fica só no bronze, que
-- tem acesso restrito e prazo de descarte (002 e 003).
--
-- Idempotente. Roda como dono do banco.

-- Nomes de empresa: qualquer bloco isolado de 11 dígitos ou CPF formatado é retirado. Não se
-- valida o dígito verificador, para pegar também CPF digitado errado na fonte.
CREATE OR REPLACE FUNCTION oltp.omitir_cpf_nome(texto TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN texto ~ '(?<!\d)(\d{11}|\d{3}\.\d{3}\.\d{3}-\d{2})(?!\d)' THEN
            coalesce(nullif(btrim(regexp_replace(
                regexp_replace(texto, '(?<!\d)(\d{11}|\d{3}\.\d{3}\.\d{3}-\d{2})(?!\d)', '', 'g'),
                '\s{2,}', ' ', 'g'), ' -'), ''), 'NÃO INFORMADO')
        ELSE texto
    END
$$;

-- Demais textos (detalhamento e número do documento): só o que é reconhecivelmente CPF, porque
-- números de 11 dígitos também são RENAVAM, nota fiscal e outros.
CREATE OR REPLACE FUNCTION oltp.omitir_cpf_texto(texto TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT regexp_replace(
        regexp_replace(texto, '(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)', '***.***.***-**', 'g'),
        '(\mCPF\M[^0-9]{0,10})\d{11}(?!\d)', '\1***********', 'gi')
$$;

CREATE OR REPLACE FUNCTION oltp.trigger_omitir_cpf_razao_social() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    NEW.razao_social := oltp.omitir_cpf_nome(NEW.razao_social);
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION oltp.trigger_omitir_cpf_despesa() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    NEW.detalhamento := oltp.omitir_cpf_texto(NEW.detalhamento);
    NEW.num_documento := oltp.omitir_cpf_texto(NEW.num_documento);
    RETURN NEW;
END $$;

-- oltp.socios fica de fora de propósito: a carga da RFB reconcilia o retrato comparando
-- nome_socio com o valor lido do arquivo, e reescrever o nome faria o vínculo ser apagado.
CREATE OR REPLACE TRIGGER trg_fornecedores_omitir_cpf
    BEFORE INSERT OR UPDATE OF razao_social ON oltp.fornecedores
    FOR EACH ROW EXECUTE FUNCTION oltp.trigger_omitir_cpf_razao_social();
CREATE OR REPLACE TRIGGER trg_empresas_omitir_cpf
    BEFORE INSERT OR UPDATE OF razao_social ON oltp.empresas
    FOR EACH ROW EXECUTE FUNCTION oltp.trigger_omitir_cpf_razao_social();
CREATE OR REPLACE TRIGGER trg_despesas_omitir_cpf
    BEFORE INSERT OR UPDATE OF detalhamento, num_documento ON oltp.despesas
    FOR EACH ROW EXECUTE FUNCTION oltp.trigger_omitir_cpf_despesa();

-- Saneamento do que já estava gravado. Sem linhas a mudar, não faz nada.
UPDATE oltp.fornecedores SET razao_social = oltp.omitir_cpf_nome(razao_social)
 WHERE razao_social IS DISTINCT FROM oltp.omitir_cpf_nome(razao_social);
UPDATE oltp.empresas SET razao_social = oltp.omitir_cpf_nome(razao_social)
 WHERE razao_social IS DISTINCT FROM oltp.omitir_cpf_nome(razao_social);
UPDATE oltp.despesas
   SET detalhamento = oltp.omitir_cpf_texto(detalhamento),
       num_documento = oltp.omitir_cpf_texto(num_documento)
 WHERE detalhamento IS DISTINCT FROM oltp.omitir_cpf_texto(detalhamento)
    OR num_documento IS DISTINCT FROM oltp.omitir_cpf_texto(num_documento);

-- O histórico SCD2 do dbt guarda versões antigas da razão social e não é recriado pelo build.
DO $$
BEGIN
    IF to_regclass('analytics_history.fornecedores_historico') IS NOT NULL THEN
        UPDATE analytics_history.fornecedores_historico
           SET razao_social = oltp.omitir_cpf_nome(razao_social)
         WHERE razao_social IS DISTINCT FROM oltp.omitir_cpf_nome(razao_social);
    END IF;
END $$;
