---
title: Fila de verificação (destino do ETL reverso)
---

# Fila de verificação: destino do ETL reverso

A fila reúne as competências de gasto da CEAPS que ficaram acima da média dos pares (limiar padrão de 50%, em relação ao partido **e** à UF). É um **indicador para um analista conferir, não uma acusação**: a diferença em relação aos pares não indica irregularidade.

Este serviço é o **destino** do ETL reverso. O envio (DAG com retry) é da Manuella; a origem da fila é `fila_verificacao` em `painel/consultas.py`.

```text
analytics_marts ──(DAG do ETL reverso)──► PUT /v1/lotes/{lote_id} ──► schema fila_verificacao
                                                                          ▲
                           analista ── GET /v1/itens, POST /v1/itens/{id}/acoes
```

## Como subir

```bash
make fila        # aplica o esquema e sobe a API em http://localhost:8502/docs
make fila-test   # 21 testes contra o PostgreSQL
```

O `/docs` (Swagger) serve de tela para o analista testar as rotas. Os tokens ficam em `FILA_TOKEN_ENVIO` e `FILA_TOKEN_ANALISTA` no `.env`.

## Contrato

| Rota | Quem usa | O que faz |
| --- | --- | --- |
| `PUT /v1/lotes/{lote_id}` | ETL reverso (token de envio) | Recebe até 5.000 itens e aplica upsert por `(senador_id, ano, mes)` |
| `GET /v1/itens?status=&ano=` | Analista | Lista a fila, do maior desvio ao menor |
| `GET /v1/itens/{id}` | Analista | Item com o histórico de ações |
| `POST /v1/itens/{id}/acoes` | Analista | Registra `SEM_INCONSISTENCIA`, `JUSTIFICADO`, `EM_ESCLARECIMENTO` ou `ENCAMINHADO` |
| `GET /saude` | Qualquer | Banco no ar e esquema aplicado |

Campos de um item: `senador_id`, `ano`, `mes`, `nome_senador`, `partido_competencia`, `uf_competencia`, `valor_total`, `media_pares_partido`, `desvio_percentual_partido`, `media_pares_uf`, `desvio_percentual_uf` e `limiar` (as colunas que `fila_verificacao` já devolve).

## Garantias

- **Carga idempotente.** A chave natural é `(senador_id, ano, mes)`. Reenviar um lote não duplica nem altera nada (a resposta traz `inseridos`, `atualizados` e `inalterados`). Um valor novo atualiza o item, mas **nunca apaga o status nem as ações** que o analista registrou. `1.0` e `1.00` não contam como mudança.
- **Tudo ou nada.** Um lote com a mesma competência repetida ou com um item inválido é rejeitado inteiro (422); nada é gravado pela metade.
- **Destino fora do ar.** Se o banco cair, as rotas respondem `503` com `Retry-After`, e o ETL deve tentar de novo (o reenvio é seguro).
- **Ação idempotente.** Com o cabeçalho `Idempotency-Key`, repetir a mesma chamada devolve a ação já registrada (200) em vez de criar outra.
- **Histórico que só cresce.** As ações são acrescentadas, nunca alteradas; o `status` do item é o resultado da última.
- **Privilégio mínimo (nível da aplicação).** Dois tokens: quem envia não lê a fila e quem analisa não envia. Sem token configurado, a API nega tudo.

## Limites conhecidos

- O campo `observacao` é texto livre (até 1.000 caracteres) e **não deve ter dado pessoal**; a revisão de LGPD (retenção e descarte) é da tarefa do Victor.
- O banco usa o mesmo usuário do painel; um papel só com acesso ao esquema `fila_verificacao` depende da tarefa de papéis com privilégio mínimo.
- Itens que saem da fila (deixam de passar do limiar) **continuam** no destino; o ETL ainda não os retira.
- `analista` é um nome informado pelo cliente, sem login individual.
