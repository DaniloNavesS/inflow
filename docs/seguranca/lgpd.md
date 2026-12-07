---
title: "LGPD: dados pessoais, base legal, retenção e descarte"
---

# LGPD: dados pessoais, base legal, retenção e descarte

Análise feita para a E4 sobre os dados que o projeto guarda. É uma análise técnica de estudantes, não
um parecer jurídico. As fontes são públicas (Dados Abertos do Senado e do CNPJ da Receita Federal),
mas dado público continua sendo dado pessoal: o art. 7º, § 3º, da
[Lei 13.709/2018](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm) exige
considerar a finalidade, a boa-fé e o interesse público que justificaram a publicação.

**Finalidade:** controle social do gasto da CEAPS, para priorizar o que um analista deve conferir. O
resultado é um indicador, não uma acusação, e não alimenta decisão automatizada sobre ninguém.

## Que dado pessoal existe

O inventário por coluna fica no próprio banco, em `governanca.dado_pessoal`, e um teste falha se ele
citar coluna que não existe.

| Titular | Dado | Onde | Quem lê |
|---|---|---|---|
| Senador | nome, partido, UF, gastos, presença | OLTP, marts, lake, fila | painel, lake, dbt, analista |
| Senador | nome completo, e-mail | `oltp.senadores` | só a ingestão (e o dono) |
| Fornecedor pessoa física (45 em 2024) | nome e CPF **mascarado na fonte** | OLTP, marts, lake | painel, lake, dbt |
| Empresário individual | nome na razão social (o CPF é removido, ver abaixo) | OLTP, marts, lake | painel, lake, dbt |
| Sócio e representante legal | nome, documento mascarado, faixa etária | `oltp.socios` | só a ingestão (e o dono) |
| Analista | nome informado e observação em texto livre | `fila_verificacao.acao` | API da fila |
| Convidados de audiência pública | nome que a pauta oficial cita no texto da finalidade | `oltp.pauta_reuniao_comissao`, marts da agenda | painel, dbt |
| Todos os acima | cópia sem tratamento das respostas das fontes | `bronze.raw_payloads` | só a ingestão (e o dono) |

CNPJ e dados de pessoa jurídica não são dados pessoais. O job de estrutura de gabinete grava no OLTP
só quantidades; **não conferimos** se o payload bruto dessa fonte traz nomes de servidores, e por isso
ele segue a mesma regra restrita do restante do bronze.

## Base legal

| Tratamento | Base proposta | Observação |
|---|---|---|
| Gastos, identificação do senador e do fornecedor | legítimo interesse (art. 7º, IX) com o art. 7º, § 3º | publicidade da despesa pública (Lei 12.527/2011); expectativa do titular que recebe verba pública |
| Sócios de empresas fornecedoras | legítimo interesse (art. 7º, IX) | só para identificar donos; acesso restrito porque o consumo ainda não usa |
| Nome do analista | legítimo interesse (art. 7º, IX) | rastrear quem registrou a verificação |
| Uso na disciplina | art. 4º, II, "b" (fins acadêmicos) | a exceção é parcial: os arts. 7º e 11 continuam valendo |

**Ponto em aberto: partido é dado sensível** (art. 5º, II: opinião e filiação políticas), e o art. 11
não tem legítimo interesse. O partido de um parlamentar é público por força do registro eleitoral e do
exercício do mandato, mas não encontramos no art. 11 uma hipótese que diga isso expressamente. O
squad deve levar essa dúvida à defesa em vez de tratá-la como resolvida. A mitigação atual é usar o
partido só para agregar comparações entre pares.

## O que encontramos e corrigimos: CPF completo no painel

A CEAPS mascara o campo `cpfCnpj` da pessoa física, mas não a razão social. Na carga de 2024
(21.455 lançamentos, baixados em 05/12/2026), **29 fornecedores** tinham 11 dígitos no fim do nome, no
padrão de empresário individual (`NOME 00000000000`), e um número de recibo trazia um CPF formatado.
Esses nomes chegavam a `analytics_marts.dim_fornecedor`, ao painel, ao lake e ao histórico SCD2. A
regra do painel que omite pessoa física não os pegava, porque o documento do cadastro é um CNPJ.

A correção é minimização na gravação (art. 6º, III), em
`scripts/sql/seguranca/001_minimizacao_cpf.sql`:

- gatilhos em `oltp.fornecedores` e `oltp.empresas` retiram CPF da razão social;
- gatilho em `oltp.despesas` mascara CPF formatado, ou precedido de "CPF", em `detalhamento` e
  `num_documento` (números de 11 dígitos soltos ficam: no `detalhamento` de 2024 são RENAVAM);
- o que já estava gravado, inclusive no snapshot do dbt, é saneado na mesma execução.

O CPF é removido, e não mascarado, porque a finalidade não precisa dele (o CNPJ já identifica) e para
não somar mais uma máscara parcial: a do Senado (`NNN.***.***-NN`) e a da Receita (`***NNNNNN**`) são
complementares, então quem lê as duas para a mesma pessoa reconstrói o CPF. Por isso
`documento_socio` não é visível ao lake, ao dbt nem ao painel.

Limites: números de documento com 11 dígitos sem formatação não são alterados, porque não há como
distingui-los de numeração de nota; e `oltp.socios` não passa pelo gatilho (a carga reconcilia o nome
com o arquivo da Receita).

### Depois de atualizar um ambiente que já tinha dados

| Cópia | O que fazer |
|---|---|
| OLTP e snapshot do dbt | nada: a aplicação da segurança saneia |
| Marts | `make models` |
| Lake (versões antigas do Delta guardam o valor anterior) | apagar `lake/` e rodar `make lake` |
| Tópico do Kafka | recriar o volume `inflow_kafka_data`; o projeto não configura retenção do tópico |
| `bronze` | continua com o original, até o descarte por prazo |

## Retenção e descarte

| Conjunto (`governanca.politica_retencao`) | Prazo | Conta a partir de |
|---|---|---|
| `bronze_rfb` | 90 dias | última vez que o payload foi visto |
| `bronze_senado` | 1 ano | última vez que o payload foi visto |
| `retratos_rfb` (empresas e sócios) | 2 anos | mês do retrato; o mais recente de cada empresa fica |
| `fila_verificacao` (itens, ações e movimentos) | 5 anos | última mudança do item, da última ação ou do último movimento |
| `monitoramento` | 1 ano | início da execução; o último sucesso de cada pipeline fica |

Os prazos são **decisão proposta pelo squad**, não exigência legal. Gastos, cadastro de senadores e de
fornecedores não têm prazo: são o registro histórico que a finalidade analisa.

```bash
make lgpd-descarte           # só conta o que venceu
make lgpd-descarte-aplicar   # apaga e registra em governanca.registro_descarte
```

O descarte só passa pela função `governanca.aplicar_retencao`, executada pelo papel
`inflow_retencao`, que não tem `DELETE` em nenhuma tabela. No conjunto da fila, as ações e os
movimentos do item caem antes dele. A [ADR 0006](../adr/0006-disponibilizacao-dos-dados-para-consumo.md)
proíbe apagar o item que **sai da fila** (ele é retirado, não apagado); o descarte por prazo é outra
regra: só alcança item sem mudança, ação nem movimento há 5 anos. A execução é **manual**: ainda não há
agendamento no Airflow.

## Direitos do titular e outros pontos

- Pedidos de acesso, correção ou eliminação (art. 18) não têm canal nem lista de supressão. Uma
  exclusão manual voltaria na próxima carga. Correções devem ser feitas na fonte (Senado ou Receita).
- Com `ANTHROPIC_API_KEY` preenchida, o agente envia a um serviço no exterior a pergunta digitada e
  resultados agregados, com nomes de senadores e de fornecedores (art. 33). Sem a chave, nada sai.
- A tabela de maiores fornecedores do painel mostra o nome de fornecedor pessoa física; a de
  fornecedores da fila já o omite. Vale aplicar a mesma regra nas duas.
- `observacao` e `analista`, na fila, são texto livre: a orientação é não escrever dado pessoal.
- Fora deste trabalho: criptografia em repouso, TLS entre os contêineres, senhas em cofre e
  designação de encarregado (art. 41). O ambiente é local e as senhas do `.env.example` são de
  desenvolvimento.
