---
title: Fila de verificação (destino do ETL reverso)
---

# Fila de verificação: destino do ETL reverso

A fila reúne as competências de gasto da CEAPS que ficaram acima da média dos pares (limiar padrão de 50%, em relação ao partido **e** à UF). É um **indicador para um analista conferir, não uma acusação**: a diferença em relação aos pares não indica irregularidade.

Este serviço é o **destino** do ETL reverso. O **envio** é a tarefa `enviar_fila_verificacao` do Airflow (seção [Envio](#envio-etl-reverso-no-airflow)); a regra da fila é a mesma de `fila_verificacao` em `painel/consultas.py`.

```text
analytics_marts ──(DAG do ETL reverso)──► PUT /v1/lotes/{lote_id} ──► schema fila_verificacao
                                                                          ▲
                           analista ── GET /v1/itens, POST /v1/itens/{id}/acoes
```

## Como subir

```bash
make fila        # aplica o esquema e sobe a API em http://localhost:8502/docs
make fila-test   # 28 testes contra o PostgreSQL
```

O `/docs` (Swagger) serve de tela para o analista testar as rotas. Os tokens ficam em `FILA_TOKEN_ENVIO` e `FILA_TOKEN_ANALISTA` no `.env`.

## Contrato

| Rota | Quem usa | O que faz |
| --- | --- | --- |
| `PUT /v1/lotes/{lote_id}` | ETL reverso (token de envio) | Recebe a fila completa de um `ano` (até 5.000 itens) e concilia por `(senador_id, ano, mes)` |
| `GET /v1/itens?status=&ano=&incluir_retirados=` | Analista | Lista a fila atual, do maior desvio ao menor; com `incluir_retirados=true`, traz também os itens que saíram dela |
| `GET /v1/itens/{id}` | Analista | Item com o histórico de ações |
| `POST /v1/itens/{id}/acoes` | Analista | Registra `SEM_INCONSISTENCIA`, `JUSTIFICADO`, `EM_ESCLARECIMENTO` ou `ENCAMINHADO` |
| `GET /saude` | Qualquer | Banco no ar e esquema aplicado |

O corpo do lote é `{"ano": 2024, "itens": [...]}`, e todo item precisa ser do `ano` do lote. Campos de um item: `senador_id`, `ano`, `mes`, `nome_senador`, `partido_competencia`, `uf_competencia`, `valor_total`, `media_pares_partido`, `desvio_percentual_partido`, `media_pares_uf`, `desvio_percentual_uf` e `limiar` (as colunas que `fila_verificacao` já devolve). Na saída, `retirado_em` vem preenchido quando o item saiu da fila.

## Garantias

- **Carga idempotente.** A chave natural é `(senador_id, ano, mes)`. Reenviar um lote não duplica nem altera nada (a resposta traz `inseridos`, `atualizados`, `inalterados` e `retirados`). Um valor novo atualiza o item, mas **nunca apaga o status nem as ações** que o analista registrou. `1.0` e `1.00` não contam como mudança.
- **Conciliação pela chave ([ADR 0006](../adr/0006-disponibilizacao-dos-dados-para-consumo.md)).** O lote é a fila completa do ano. O item ativo daquele ano que não vier no lote é **retirado, sem ser apagado**: recebe `retirado_em`, sai da listagem padrão e guarda o status e as ações. Se voltar num lote seguinte, fica ativo de novo, com o mesmo histórico, e conta como `atualizados`. Itens de outros anos não são tocados.
- **Lote vazio recusado.** Um lote sem itens para um ano que ainda tem itens ativos responde `409` e não retira nada, porque retiraria a fila inteira, como acontece quando o contexto de partido não carrega. Para um ano sem itens ativos, o lote vazio é aceito e não muda nada.
- **Um lote por vez.** Cada lote trava os demais até gravar, para que dois envios simultâneos (o do pipeline e o de hora em hora) não retirem o que o outro acabou de gravar.
- **Tudo ou nada.** Um lote com a mesma competência repetida ou com um item inválido é rejeitado inteiro (422); nada é gravado pela metade.
- **Destino fora do ar.** Se o banco cair, as rotas respondem `503` com `Retry-After`, e o ETL deve tentar de novo (o reenvio é seguro).
- **Ação idempotente.** Com o cabeçalho `Idempotency-Key`, repetir a mesma chamada devolve a ação já registrada (200) em vez de criar outra.
- **Histórico que só cresce.** As ações são acrescentadas, nunca alteradas; o `status` do item é o resultado da última.
- **Privilégio mínimo (nível da aplicação).** Dois tokens: quem envia não lê a fila e quem analisa não envia. Sem token configurado, a API nega tudo.

## Envio: ETL reverso no Airflow

O código está em `orchestration/bin/etl_reverso.py`, e a tarefa `enviar_fila_verificacao` roda em dois lugares:

- no `inflow_pipeline`, logo depois de `transformar_modelos`. Se os modelos falham, nada é enviado;
- no DAG `inflow_etl_reverso`, **de hora em hora, aos 30 minutos** (`INFLOW_ETL_REVERSO_SCHEDULE`, padrão `30 * * * *`). Ele cobre a queda do destino maior que as tentativas do pipeline das 06h, que sem isso atrasaria a entrega em um dia. Também pode ser disparado à mão, com os parâmetros opcionais `ano` e `limiar`; a execução agendada seguinte volta a `FILA_ANO` e `FILA_LIMIAR`, que definem a fila oficial. Como os demais DAGs, ele é criado **pausado** e precisa ser despausado no Airflow.

```text
transformar_modelos ──► enviar_fila_verificacao ──► PUT /v1/lotes/{run_id}
```

| Etapa | Como funciona |
| --- | --- |
| Leitura | Aplica a mesma regra de P1 do painel sobre `analytics_marts`, numa sessão somente leitura com tempo limite. Os valores saem arredondados a 2 casas, que é o máximo que a API aceita. |
| Formato | Manda só os campos do contrato, porque um campo a mais faz a API rejeitar o lote com `422`. Os números vão como texto com 2 casas. |
| Lote | A fila do ano vai inteira num só lote, com o `ano`. Ela não pode ser dividida, porque cada parte retiraria o que está nas outras. Um ano tem no máximo 81 cadeiras x 12 meses = 972 itens; uma fila acima de 5.000 itens falha sem envio, porque indica erro na regra. A fila vazia também é enviada, e o destino decide. |
| Identificador do lote | Vem do `run_id` do Airflow. Um retry reenvia **o mesmo lote**, relido dos marts. |
| Destino fora do ar | Erro de conexão, timeout, `429` e `5xx` contam como transitórios. A tarefa repete até 5 vezes, esperando 30 s, 1, 2, 4 e 5 min, cerca de 12,5 min no total; quedas maiores ficam para o reenvio de hora em hora. O reenvio é seguro porque o destino concilia pela chave. |
| Erro definitivo | Para `401`, `403`, `404`, `409` e `422`, a tarefa falha **sem** retry (`AirflowFailException`), porque repetir daria o mesmo erro. O `409` (fila vazia com itens ativos no destino) traz a orientação de conferir os marts. A mensagem traz só o código HTTP, nunca o corpo nem o token. |
| Confirmação | A tarefa falha se o destino confirmar menos itens do que foram enviados. O resumo (`inseridos`, `atualizados`, `inalterados`, `retirados`) fica no log e no XCom. |
| Desligado | Sem `FILA_URL` ou sem `FILA_TOKEN_ENVIO`, a tarefa fica `skipped` em vez de falhar. |

Variáveis no `.env`: `FILA_URL` (padrão `http://fila:8000`), `FILA_TOKEN_ENVIO`, `FILA_ANO` (vazio usa `INGESTION_YEAR`) e `FILA_LIMIAR` (padrão 50).

Para enviar à mão, com a fila e o Airflow no ar (`make fila`, `make airflow-up`), dispare `inflow_etl_reverso` pela interface ou rode:

```bash
docker compose exec airflow airflow dags test inflow_etl_reverso
```

Os testes de contrato não precisam de banco nem de API: `make airflow-test` roda os do DAG e os de `test_etl_reverso.py`.

### Validação realizada em 04/12/2026

Ambiente local, subido do zero. Ingestão de 2024 com o CNPJ desligado (21.455 despesas, R$ 32.290.271,35). O `dbt build` passou nos 223 nós, e a fila de 2024 com limiar de 50% tem **65 itens**. Cada execução foi disparada pelo scheduler no DAG `inflow_etl_reverso`, e o estado do destino foi conferido no banco depois de cada uma.

| Cenário | Run do Airflow | Resultado |
| --- | --- | --- |
| Primeiro envio | `e4_etl_01_primeiro_envio` | 65 recebidos, 65 inseridos |
| Reenvio sem mudança | `e4_etl_02_reenvio` | 65 `inalterados`, nenhuma linha nova, mesmo conteúdo |
| Ação do analista preservada | `e4_etl_03_status_preservado` | Item 50 marcado `EM_ESCLARECIMENTO` pela API; depois do reenvio, 65 `inalterados`, status e histórico intactos |
| Valor muda, status fica | `e4_etl_04_valor_muda_limiar60` e `e4_etl_05_volta_limiar50` | Limiar 60: 52 atualizados, e o item 50 continua `EM_ESCLARECIMENTO`. Volta a 50: 52 atualizados e 13 inalterados, com o conteúdo idêntico ao de antes |
| Destino fora do ar | `e4_etl_06_destino_fora_do_ar` | 5 itens apagados e a API desligada. Tentativa 1 falhou com `ErroTransitorio` (`URLError`) e registrou `task_retry`. A API voltou, e a tentativa 2 deu `success` 23 s depois: 5 inseridos e 60 inalterados. De volta aos 65 itens, sem correção manual |
| Token inválido | `airflow tasks test` com token errado | `AirflowFailException: HTTP 401`, registrada como `task_failed` e não como `task_retry`. A mensagem não traz o token |
| Mesma resposta | — | 65 linhas no mart e 65 no destino; 0 diferenças nos dois sentidos, em todos os campos do contrato |

O conteúdo do destino foi comparado por um hash da chave, do `hash_payload` e do status de cada item. Esse hash ficou igual antes e depois dos cenários de reenvio, de valor alterado e de destino fora do ar.

Esta validação é anterior à conciliação: na época, com o limiar de 60%, os 13 itens que saíam da fila continuavam ativos.

### Validação das condições da ADR 0006 em 06/12/2026

Base local de 2024, fila de 65 itens com limiar de 50%. O envio real (`etl_reverso.py`, na imagem do Airflow) foi executado contra a API real, e o estado do destino foi conferido no banco depois de cada passo. Ao final, os itens e a ação de teste foram apagados do destino.

| Cenário | Resultado |
|---|---|
| Primeiro envio | 65 recebidos, 65 inseridos |
| Reenvio sem mudança | 65 `inalterados`, 0 `retirados` |
| Ação do analista | Item 51 marcado `EM_ESCLARECIMENTO` pela API (201) |
| Limiar 60 | 52 `atualizados` e **13 `retirados`**; o item 51 ficou retirado, com o status e a ação intactos; a API passou a listar 52 |
| Volta ao limiar 50 | 65 `atualizados` (os 13 voltaram) e 0 `retirados`; o item 51 voltou ativo, com o mesmo status e a mesma ação |
| Fila vazia (limiar 1000) | `409`, falha sem retry, e os 65 itens continuaram ativos |
| Mesma resposta | 0 diferenças entre o mart e os itens ativos do destino, nos dois sentidos |

Testes: `make fila-test` (28) e `make airflow-test` (38), incluindo o horário do DAG `inflow_etl_reverso`.

## Limites conhecidos

- O campo `observacao` é texto livre (até 1.000 caracteres) e **não deve ter dado pessoal**; a revisão de LGPD (retenção e descarte) é da tarefa do Victor.
- O banco usa o mesmo usuário do painel; um papel só com acesso ao esquema `fila_verificacao` depende da tarefa de papéis com privilégio mínimo.
- Esvaziar de propósito a fila de um ano que tem itens ativos não é possível pela API, que recusa o lote vazio. Seria preciso marcar `retirado_em` direto no banco.
- Os testes da API usam os anos 2098 e 2099, sem dado real, porque um lote de teste num ano real retiraria a fila de verdade.
- `analista` é um nome informado pelo cliente, sem login individual.
