---
title: "0006: Leitura direta dos marts e ETL reverso empurrado com conciliação pela chave"
sidebar_label: "0006: Leitura e ETL reverso"
sidebar_position: 6
---

# 0006: Leitura direta dos marts e ETL reverso empurrado com conciliação pela chave

- **Status:** aceito, com a integração do [PR #48](https://github.com/DaniloNavesS/inflow/pull/48);
  as três condições foram implementadas em seguida
- **Data:** 2026-11-25 (contexto e critérios); 2026-12-06 (medição, decisão e implementação das
  condições)
- **Decisor:** Vilmar Fagundes, frente da ADR da E4
- **Entrega:** E4, disponibilização por consumo analítico e ETL reverso

## Contexto

Os marts respondem à pergunta central da E1, mas a E4 pede que o dado chegue a quem decide e
volte a um sistema em que alguém age. Esta ADR decide duas coisas:

1. **Leitura:** de onde o consumidor analítico lê as métricas.
2. **ETL reverso:** como a métrica chega ao sistema de destino, e o que acontece quando ele está
   fora do ar.

A ferramenta que guarda a definição das métricas pertence à frente da camada semântica. Aqui, toda
alternativa parte da mesma definição publicada pelo dbt.

### Carga

| Característica | Valor | Origem |
|---|---|---|
| Despesas carregadas | 21.430 em 2024; 111.837 na série 2020–2025 | [Carga](../negocio/caracterizacao-da-carga.md) e [ADR 0005](./0005-granularidade-da-fato-e-indice-por-plano-de-execucao.md) |
| Grão entregue aos consumidores | Senador × mês: 974 linhas em 2024; 5.657 na série | [ADR 0004](./0004-modelagem-dimensional-com-dbt.md) e [ADR 0005](./0005-granularidade-da-fato-e-indice-por-plano-de-execucao.md) |
| Fila do ETL reverso | 65 competências de 2024 (P1: 50% ou mais acima dos pares do partido **e** da UF) | [Perguntas de gestão](../negocio/perguntas.mdx) |
| Publicação | Uma por dia, às 06h | [Orquestração](../analitica/orquestracao.md) |
| SLA dos modelos | 26 horas | [Orquestração](../analitica/orquestracao.md) |
| Consulta de gestão | Até 2 s | [Carga](../negocio/caracterizacao-da-carga.md) |
| Concorrência | Um escritor e poucos leitores | [Carga](../negocio/caracterizacao-da-carga.md) |

### Consumidores

- **Analista de gestão:** explora o gasto e a comparação com os pares no [painel](../consumo/painel.mdx)
  e no [agente](../consumo/agente.mdx).
- **Quem verifica a fila:** recebe as competências de P1 na
  [fila de verificação](../consumo/fila-verificacao.md) e registra o resultado de cada uma. Esse
  registro é o motivo de existir do destino. Estar acima da média é um indicador aritmético, não
  indica irregularidade.

### Restrições

- Execução local em Docker Compose, por uma equipe pequena.
- O consumidor não pode depender do usuário dono do banco, usado hoje por todos os serviços.
- O destino pode estar fora do ar no momento da publicação.

## Alternativas consideradas

### Leitura

| | Alternativa | O que oferece | O que cobra |
|---|---|---|---|
| L0 | **Opção nula: CSV agendado** | Nenhum serviço novo; abre em qualquer ferramenta; o leitor não acessa o banco | Cópia defasada até a próxima exportação; perde os tipos; o arquivo entregue sai do controle de acesso do banco |
| L1 | **Warehouse:** consulta aos marts no PostgreSQL | Caminho atual do painel; dado publicado visível de imediato; controle de acesso do banco | Consumidor acoplado ao esquema e à disponibilidade do banco |
| L2 | **Federação:** DuckDB com o PostgreSQL anexado | Junta o banco a arquivos na mesma consulta, sem copiar | Mais um motor; continua dependendo do banco e transfere linhas a cada consulta |
| L3 | **Cópia em Parquet** | Preserva os tipos e é lida sem o banco | A mesma defasagem do CSV, e exige leitor de Parquet |

A [ADR 0003](./0003-consumo-analitico-duckdb-parquet-e-delta.md) comparou Parquet e Delta com o
PostgreSQL sobre o lançamento. Aqui o objeto é outro: a métrica pronta, no grão mensal.

### ETL reverso

| | Alternativa | O que oferece | O que cobra |
|---|---|---|---|
| R0 | **Opção nula: CSV agendado** | O arquivo espera o destino; sem credencial entre sistemas | O destino precisa detectar o arquivo novo, importá-lo e evitar duplicação |
| R1 | **Empurrar:** o pipeline grava no destino após publicar | Chega logo após a publicação; a falha aparece no Airflow | O pipeline guarda credencial do destino e precisa repetir quando ele cai |
| R2 | **Puxar:** o destino lê os marts em intervalos | O destino retoma quando volta; o pipeline não o conhece | O destino acessa o banco e depende do esquema; atraso de até um intervalo |

A direção não decide sozinha o que acontece no reenvio. Por isso, cada caminho foi medido com
quatro formas de gravar no destino: **acrescentar** (insere sem chave), **substituir** (apaga e
insere), **atualizar** (upsert pela chave; o que sai da lista fica, como faz hoje a API da fila) e
**conciliar** (upsert pela chave e marca como retirado o que saiu da lista).

## Critérios de decisão

Definidos **antes da medição**, para que o resultado não escolha a régua. Uma alternativa só é
elegível se atender a todos os critérios que se aplicam a ela:

| Critério | Limite | Vale para |
|---|---|---|
| Mesma resposta | Zero linhas diferentes em relação ao mart | Leitura e ETL reverso |
| Latência da consulta | Mediana de até 2 s | Leitura |
| Defasagem | Até 26 horas após a publicação | Leitura e ETL reverso |
| Reenvio | Nenhuma linha duplicada ao repetir a mesma carga | ETL reverso |
| Destino fora do ar | Nenhuma linha perdida depois que ele volta, sem correção manual | ETL reverso |
| Privilégio mínimo | Funciona sem o usuário dono do banco | Leitura e ETL reverso |

Entre as elegíveis, escolhemos a **mais simples de operar**: menos serviços, credenciais e cópias
do dado. A velocidade além do limite não desempata, porque a carga não precisa dela.

**Requisito acrescentado depois da medição:** o reenvio não pode apagar o que quem verifica já
registrou. Ele decorre do próprio contexto, mas não estava na tabela, e a medição mostrou que
"substituir" passa em todos os critérios acima apagando esse registro. Fica declarado aqui, em
vez de reescrito na tabela, para não parecer que estava lá desde o início.

## Medição

Ambiente: notebook com Windows 11 e Docker Desktop; PostgreSQL 15.19, DuckDB 1.5.6, Python 3.11
(leitura) e 3.14 (ETL reverso). Cada script foi executado três vezes. As linhas diferentes, os
testes de acesso e os cenários de falha deram iguais nas três; só os tempos variaram, e as tabelas
mostram uma execução. O ETL reverso teve uma quarta execução, depois de corrigido o cálculo do
atraso após a volta do destino, e os demais cenários repetiram as três anteriores. Tempos são a
mediana de 7 execuções após aquecimento, com abertura da conexão.

### Leitura

Sobre `gestao_comparacao_despesas_mensais` (5.657 linhas), com um papel restrito que só lê esse
mart. Os caminhos que trocam de motor foram medidos **diretos** (tipos inferidos) e **tipados**
(tipos declarados). A tabela mostra a consulta mais pesada, o mart completo; as outras três
(resumo anual, detalhe de um senador e a lista do ETL reverso) seguem o mesmo padrão.

| Caminho | Linhas diferentes | Mediana | Defasagem | Sem o dono | Elegível |
|---|---:|---:|---|---|---|
| L0 CSV, direto | 974 | 146 ms | até a próxima exportação | sim | não |
| L0 CSV, tipado | 0 | 298 ms | até a próxima exportação | sim | sim |
| **L1 warehouse** | **0** | **40 ms** | **nenhuma** | **sim** | **sim** |
| L2 federação, direta | 969 | 169 ms | nenhuma | sim | não |
| L2 federação, tipada | 0 | 150 ms | nenhuma | sim | sim |
| L3 Parquet, direto | 969 | 67 ms | até a próxima exportação | sim | não |
| L3 Parquet, tipado | 0 | 94 ms | até a próxima exportação | sim | sim |

- **Os tipos decidem, não o formato.** O mart usa `numeric` sem precisão, e o DuckDB o lê como
  número de ponto flutuante. A maior diferença é de 10⁻¹⁰, sem efeito em reais, mas reprova no
  critério de zero linhas. Declarando os tipos, as diferenças somem.
- **Arquivo e banco falham de jeitos opostos.** Numa cópia do mart, uma correção apareceu na hora
  em L1 e L2 e só na próxima exportação em L0 e L3. Uma coluna renomeada quebrou L1 e L2; os
  arquivos continuaram respondendo com o nome antigo.
- **O dbt apaga a permissão concedida à mão.** Concedemos leitura a um papel e rodamos
  `dbt run --select gestao_comparacao_despesas_mensais`: o papel perdeu o acesso, porque a
  materialização recria a tabela.
- **A trava de somente leitura do painel não é real.** Com o usuário dono, a própria conexão
  desliga a trava (`SET TRANSACTION READ WRITE`) e escreve.

### ETL reverso

Destino: um PostgreSQL descartável, que o script cria, derruba e trava. Origem: uma cópia do mart,
lida por um papel restrito. A lista medida tem 460 linhas (2024, acima da média do partido), um
recorte mais largo que as 65 da fila. O comportamento medido não depende do tamanho.

| Forma de gravar | Reenvio | Correção publicada | Queda no meio da carga | Lista vazia publicada (R1) | Registro de quem verifica |
|---|---|---|---|---|---|
| Acrescentar | 920 duplicadas (R0 e R1) | 4 diferentes e 459 duplicadas | carga parcial visível; em R2, 1 perdida | não medido | mantido |
| Substituir | 0 duplicadas | 0 diferentes | sem perda | **apaga as 460** | **apagado (0 de 10)** |
| Atualizar | 0 duplicadas | **1 diferente: a que saiu da lista continua ativa** | sem perda | mantém as 460, que deveriam sair | mantido |
| **Conciliar** | **0 duplicadas** | **0 diferentes** | **sem perda** | **recusa e mantém as 460** | **mantido (10 de 10)** |

Os resultados de cada forma foram iguais em R0, R1 e R2, salvo onde a tabela indica. Outros
cenários:

- **Destino travado** (aceita a conexão e não responde): o envio falha em 5 s, pelo tempo limite
  da conexão. Em R0 e R2 não se aplica, porque quem grava é o próprio destino.
- **Origem fora do ar:** só R0 entrega, com o último arquivo exportado.
- **Arquivo entre os sistemas (R0):** lido pela metade sem conferência, deixa 230 linhas erradas.
  Um manifesto com o hash do arquivo impede isso, e a data da publicação recusa arquivo antigo.
- **Privilégio:** o papel que recebe no destino não altera o registro de quem verifica, não apaga,
  não lê outras tabelas e não cria tabelas. Em R2, o papel de leitura do destino enxerga o mart
  inteiro, e não só a lista.
- **Tempo de uma entrega conciliada:** cerca de 0,1 s.

**Defasagem com o destino fora do ar.** Publicações às 06h durante quatro dias, com relógio
simulado e cada tentativa sendo uma entrega real, conciliada:

| Política | Queda de 5 min às 06h | Queda de 20 min às 06h | Duas quedas de 20 min, em dias seguidos | Queda de 10h20 | Queda de 27 h |
|---|---:|---:|---:|---:|---:|
| R0, importação de hora em hora | 15 min | 1 h 15 min | 1 h 15 min | 10 h 15 min | 26 h 15 min |
| R1, 5 repetições de 30 s a 5 min (PR #46) | 7,5 min | **24 h** | **48 h** | **24 h** | **48 h** |
| R1, as mesmas 5 repetições e reenvio de hora em hora | 7,5 min | 1 h 15 min | 1 h 15 min | 10 h 15 min | 26 h 15 min |
| R2, de hora em hora | 15 min | 1 h 15 min | 1 h 15 min | 10 h 15 min | 26 h 15 min |

Os valores são o maior atraso entre a publicação e a entrega. Nenhuma política perdeu linha, e
todas terminaram com zero diferenças. Só com as repetições do PR #46, uma queda de 20 min às 06h
adia a entrega para a publicação seguinte, e duas em dias seguidos passam das 26 h. Com a queda de
27 h, nenhuma política cumpre o limite, porque a própria queda passa dele; depois que o destino
volta, as de hora em hora entregam em até 15 min. A janela das repetições usa a espera mínima: o
Airflow acrescenta uma variação a cada uma, e a janela real é um pouco maior.

### Elegibilidade no ETL reverso

- **Acrescentar** reprova no reenvio, e **atualizar** reprova na mesma resposta: a competência que
  sai da fila continua ativa no destino.
- **Substituir** passa nos critérios, mas apaga o registro de quem verifica.
- **Conciliar** passa em tudo nos três caminhos, com uma condição em cada um: R0 precisa do
  manifesto; R1 precisa de um reenvio que dure mais que a janela de repetições; R2 precisa de um
  papel que enxergue só a lista.

| Elegível com conciliar | Serviços novos | Credenciais entre sistemas | Cópias do dado |
|---|---|---|---|
| R0 CSV | importador e agendador no destino | nenhuma | arquivo e manifesto |
| **R1 empurrar** | **nenhum: uma tarefa no DAG que já existe** | **1, o token de envio, no pipeline** | **nenhuma** |
| R2 puxar | agendador no destino | 1, de leitura no banco, no destino | nenhuma |

## Decisão

**Leitura: L1, warehouse.** O painel e o agente leem os marts no PostgreSQL, com um papel próprio
de leitura, e não com o usuário dono. É a mais simples das elegíveis: nenhum motor novo, nenhuma
cópia e nenhum processo de exportação. A permissão do papel é declarada como privilégio padrão do
schema dos marts, para sobreviver à recriação das tabelas pelo dbt.

**ETL reverso: R1, empurrar, com gravação conciliada pela chave.** A tarefa
`enviar_fila_verificacao` roda no `inflow_pipeline` depois de `transformar_modelos` e envia a fila
à API do destino, que aplica upsert por `(senador_id, ano, mes)` e preserva o registro de quem
verifica. Para cumprir os critérios, a decisão exige três condições:

1. **Retirar, sem apagar, a competência que sai da fila.** O destino a marca como retirada e
   guarda o histórico. Hoje a API não faz isso, e reprova na mesma resposta.
2. **Recusar uma lista vazia** quando o destino tem itens ativos. Só passa a ser necessário com a
   condição 1, que sem essa guarda retiraria tudo.
3. **Reenviar depois da janela de repetições.** As 5 repetições do PR #46 cobrem cerca de 12,5 min.
   O DAG `inflow_etl_reverso` passa a rodar de hora em hora; como o reenvio é seguro, ele não
   precisa saber se o envio anterior chegou.

## Consequências

**O que ganhamos:** a mesma resposta do mart no painel, no agente e na fila, sem cópia
intermediária. A falha de envio aparece no Airflow, onde o squad já olha o pipeline, e o reenvio
é seguro. Quem verifica não perde o que registrou, mesmo com reenvio, correção ou destino fora do
ar.

**O que perdemos:**

- O painel e o agente dependem do banco no ar: não há cópia para ler sem ele.
- Os consumidores ficam acoplados aos nomes das colunas: renomear uma coluna quebra a leitura na
  hora, como a medição mostrou. Mudar o mart passa a exigir conferir painel, agente e envio.
- O pipeline guarda o token de envio do destino, que precisa ser trocado se vazar.
- A API aceita duas casas decimais. A fila é igual ao mart até o centavo, não até a 16ª casa.
- O reenvio de hora em hora só vale com o DAG `inflow_etl_reverso` despausado. Pausado, uma queda
  maior que 12,5 min às 06h volta a atrasar a entrega em um dia.
- Esvaziar de propósito a fila de um ano com itens ativos deixa de ser possível pela API, que recusa
  a lista vazia; exige marcar a retirada direto no banco.

**O que se torna irreversível:** o registro de quem verifica fica preso à chave
`(senador_id, ano, mes)`. Mudar o grão do mart ou a chave da fila exige migrar esse histórico, e
reconstruir o destino do zero, como "substituir" faria, deixa de ser uma opção.

**O que custa reverter:** baixo na leitura, porque L3 Parquet tipado é uma exportação a mais, já
medida. Médio no ETL reverso: puxar exigiria agendador no destino e um papel no banco que enxergue
só a lista.

## Implementação das condições

Implementadas em 06/12/2026, depois do aceite: as condições 1 e 2 por Ana Luiza e Yzabella Miranda,
na API da fila e no envio ([PR #49](https://github.com/DaniloNavesS/inflow/pull/49)), e a condição 3
por Vilmar Fagundes e Manuella Valadares, no Airflow. Na integração, Vilmar acrescentou a trava de
um lote por vez. O código integrado foi validado em 07/12/2026 com o envio real contra a API real
([validação](../consumo/fila-verificacao.md#validação-das-condições-da-adr-0006-em-07122026)).

| Condição | Como ficou | Verificação |
|---|---|---|
| 1. Retirar sem apagar | O lote declara a fila completa de um `ano` (`lista_completa`); o item ativo do ano que não vier recebe `retirado_em`, sai da listagem padrão e guarda status e ações. Se voltar, fica ativo de novo. Cada saída e volta fica em `movimentos` | Limiar de 50% para 60%: 13 retirados, com o status e a ação do analista intactos; de volta a 50%, os 13 voltaram |
| 2. Recusar lista vazia | A API responde `409` à lista completa vazia de um ano com itens ativos; o envio falha sem retry | Fila vazia: `409`, e os 65 itens continuaram ativos |
| 3. Reenviar depois da janela | O DAG `inflow_etl_reverso` roda de hora em hora, aos 30 minutos | Horário conferido no DAG carregado pelo Airflow e em teste |

Como a retirada depende de o lote trazer o ano inteiro, o envio só declara a lista completa quando
a fila cabe num lote; uma fila partida só insere e atualiza. Cada lote também trava os demais até
gravar, para que o envio do pipeline e o de hora em hora não retirem o que o outro acabou de gravar.

## Gatilho de revisão

- Uma consulta de gestão passar de **2 s em três medições**: medir L3 Parquet tipado para o
  painel.
- Surgir um consumidor **fora da rede do Docker Compose** ou sem credencial no banco: entregar L3
  Parquet tipado, com manifesto.
- A entrega da fila passar de **26 h após a publicação duas vezes em 30 dias**: rever a política
  de reenvio ou passar a puxar.
- A fila passar de **5.000 itens** em um envio, o limite de um lote da API. A fila partida não
  retira o que saiu dela, e a condição 1 deixa de valer.
- Surgir um **segundo destino** de ETL reverso: cada um exigiria um token no pipeline, e um
  arquivo publicado (R0) ou o puxar passam a disputar.

## Evidências no repositório

- Scripts de medição: `scripts/adr/0006_leitura.py` e `scripts/adr/0006_etl_reverso.py`. O
  cabeçalho de cada um traz o comando para repetir.
- Resultados: [leitura](/data/adr-0006/leitura.txt) e [ETL reverso](/data/adr-0006/etl_reverso.txt),
  em `documentation/static/data/adr-0006/`.
- [Fila de verificação](../consumo/fila-verificacao.md): contrato da API, envio e validações de
  04/12/2026 e de 07/12/2026.
- Implementação das condições: `fila/app/`, `scripts/sql/fila/001_fila_verificacao.sql`,
  `orchestration/bin/etl_reverso.py`, `orchestration/dags/inflow.py` e os testes em `tests/fila/` e
  `orchestration/tests/`.
