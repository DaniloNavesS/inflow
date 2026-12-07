---
title: "Dicionário de dados"
---

# Dicionário de dados

Todas as colunas do projeto, da resposta das APIs até as tabelas que o painel, o agente e a fila consultam.
Os tipos e a coluna **Nulo** vêm do catálogo do PostgreSQL depois de `make up` e `dbt build`; as
descrições vêm do código de ingestão, dos modelos dbt e dos comentários das tabelas.

## Camadas

| Camada | Onde fica | O que guarda |
|---|---|---|
| Fontes | APIs do Senado, CEAPS, DSF em PDF, arquivos da RFB | Os campos originais, descritos na seção 1 |
| Bronze | `bronze.raw_payloads` (e o lake em Parquet/Delta) | A resposta bruta de cada chamada, sem alteração |
| Fonte transacional (OLTP) | esquema `oltp` | As entidades normalizadas que a ingestão grava e o CDC replica |
| Prata | `analytics_staging`, `analytics_intermediate`, `analytics_history`, `analytics_contexto` | Dado limpo, renomeado, histórico e contexto mensal; ainda não é consumo |
| Ouro | `analytics_marts` | Fatos, dimensões, agregações e as tabelas de gestão que respondem às perguntas |

O projeto não chama o OLTP de Prata: ele é a fonte transacional, de onde a camada analítica lê
(ver [arquitetura do pipeline](../origem/arquitetura-pipeline)). A Prata começa no dbt.

Esquemas de apoio (`analytics` da janela de dado atrasado, `fila_verificacao`, `governanca` e
`monitoring`) estão na seção 6.

## 1. Fontes: campos das APIs

Cada resposta é guardada inteira na Bronze, com o `entity_type` indicado. As tabelas abaixo mostram
o campo de origem e a coluna que ele vira no OLTP.

### 1.1 Senadores em exercício

`GET legis.senado.leg.br/dadosabertos/senador/lista/atual.json`, `entity_type = senators`.
Cada item de `ListaParlamentarEmExercicio.Parlamentares.Parlamentar[].IdentificacaoParlamentar`:

| Campo da API | Destino | Observação |
|---|---|---|
| `CodigoParlamentar` | `oltp.senadores.id` | Chave do senador em todo o projeto |
| `NomeParlamentar` | `oltp.senadores.nome` | |
| `NomeCompletoParlamentar` | `oltp.senadores.nome_completo` | |
| `SiglaPartidoParlamentar` | `oltp.senadores.partido` | Partido de hoje, não o do mês |
| `UfParlamentar` | `oltp.senadores.uf` | UF de hoje |
| `UrlFotoParlamentar` | `oltp.senadores.foto_url` | |
| `UrlPaginaParlamentar` | `oltp.senadores.pagina_url` | |
| `EmailParlamentar` | `oltp.senadores.email` | E-mail institucional |
| (fixo) | `oltp.senadores.status` | `Em Exercício` |

Senadores que só aparecem no DSF vêm de `senador/lista/legislatura` (mesmos campos) e entram com
`status = 'Exercício Passado'`.

### 1.2 Comissões do senador

`GET .../senador/{id}/comissoes.json`, `entity_type = committees`.
Cada item de `MembroComissaoParlamentar.Parlamentar.MembroComissoes.Comissao[]`:

| Campo da API | Destino |
|---|---|
| `IdentificacaoComissao.CodigoComissao` | `oltp.comissoes.id`, `oltp.participacoes_comissao.comissao_id` |
| `IdentificacaoComissao.SiglaComissao` | `oltp.comissoes.sigla` |
| `IdentificacaoComissao.NomeComissao` | `oltp.comissoes.nome` |
| `IdentificacaoComissao.SiglaCasaComissao` | `oltp.comissoes.casa` |
| `DescricaoParticipacao` | `oltp.participacoes_comissao.cargo` |
| `DataInicio` | `oltp.participacoes_comissao.data_inicio` |
| `DataFim` | `oltp.participacoes_comissao.data_fim` |

### 1.3 Agenda de reuniões das comissões

`GET .../comissao/agenda/{inicio}/{fim}.json`, `entity_type = committee_agenda` (o campo
`Metadados.Versao` é retirado antes de gravar). Cada `AgendaReuniao.reunioes.reuniao[]`:

| Campo da API | Destino |
|---|---|
| `codigo` | `oltp.reunioes_comissao.reuniao_id` |
| `dataInicio` | `data_inicio` |
| `titulo` | `titulo` |
| `tipo.descricao` | `tipo` |
| `situacao` | `situacao` |
| `realizada` | `realizada` |
| `local` | `local` |
| `colegiados[].codigo` / `sigla` / `nome` | `comissao_id` / `sigla_comissao` / `nome_comissao` |
| `urlUltimaPautaSimplesPublicada` ou `urlUltimaPautaCheiaPublicada` | `url_pauta` |
| `urlUltimoResultadoPublicado` | `url_resultado` |
| `urlUltimaAtaPublicada` | `url_ata` |
| `linkECidadania` | `url_ecidadania` |
| `partes[].sequencial` / `nome` / `isDeliberativa` / `finalidade` | `oltp.pauta_reuniao_comissao.parte_ordem` / `parte` / `deliberativa` / `finalidade` |
| `partes[].itens[].ordem` / `nome` / `descricao` / `resultado.texto` | `item_ordem` / `item` / (descrição) / `resultado` |

### 1.4 Estrutura de gabinete

`GET adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/{id}/recursos-utilizados?ano=`,
`entity_type = staff`. De cada `data[]`:

| Campo da API | Destino |
|---|---|
| `ano` | `oltp.estrutura_gabinete.ano` |
| `pessoal[].local` + `pessoal[].quantidade` | somados em `qtd_pessoal_gabinete` e `qtd_pessoal_escritorio`; a soma dos dois é `qtd_total_servidores` |
| `beneficios[].beneficio` + `utilizacao` | `auxilio_moradia`, `imovel_funcional` |

### 1.5 Despesas da CEAPS

`GET adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{ano}`, `entity_type = expenses`.

| Campo da API | Destino |
|---|---|
| `id` | `oltp.despesas.id` |
| `tipoDocumento` | `oltp.despesas.tipo_documento` |
| `ano` / `mes` | `oltp.despesas.ano` / `mes` |
| `codSenador` | `oltp.despesas.senador_id` |
| `nomeSenador` | (só conferência; o nome vem de `oltp.senadores`) |
| `tipoDespesa` | `oltp.despesas.tipo_despesa` |
| `cpfCnpj` | `oltp.fornecedores.cnpj_cpf` |
| `fornecedor` | `oltp.fornecedores.razao_social` |
| `documento` | `oltp.despesas.num_documento` |
| `data` | `oltp.despesas.data_despesa` |
| `detalhamento` | `oltp.despesas.detalhamento` |
| `valorReembolsado` | `oltp.despesas.valor` |

### 1.6 Votações (legado)

`GET .../dadosabertos/votacao?codigoParlamentar=`, `entity_type = sessions`: `codigoSessao`,
`dataSessao`, `siglaTipoSessao` e `votos[].siglaVotoParlamentar` vão para `oltp.sessoes_presenca`
(`sessao_id`, `data_sessao`, `tipo_sessao`, `presenca`).

### 1.7 Diário do Senado Federal (PDF)

`GET legis.senado.leg.br/diarios/BuscaPaginasDiario?codDiario=&paginaInicial=&paginaFinal=`,
`source_name = diario_senado_federal`, `entity_type = dsf_document`. O PDF fica em
`payload_binary`. O parser lê cada linha da lista de presença (partido, UF, nome, voto, página)
e grava em `oltp.registro_presenca`; os metadados do trecho vão para `oltp.documento_dsf` e
`oltp.sessao_plenaria`.

### 1.8 CNPJ da Receita Federal

Arquivos CSV mensais (Latin-1, separador `;`, sem cabeçalho), `entity_type = rfb_*`.
`data_referencia` é o mês do retrato.

| Arquivo | Posição dos campos | Destino |
|---|---|---|
| `Empresas` (7) | `cnpj_basico`, `razao_social`, `natureza_juridica`, `qualificacao_responsavel`, `capital_social`, `porte`, `ente_federativo` | `oltp.empresas` |
| `Socios` (11) | `cnpj_basico`, `tipo`, `nome`, `documento`, `qualificacao`, `data_entrada`, `pais`, `doc_representante`, `nome_representante`, `qualificacao_representante`, `faixa_etaria` | `oltp.socios` (`tipo`→`tipo_socio`, `nome`→`nome_socio`, `documento`→`documento_socio`) |
| `Qualificacoes` | código, descrição | `oltp.qualificacoes_socio` |
| `Naturezas` | código, descrição | `oltp.naturezas_juridicas` |

Só entram os fornecedores da CEAPS e as empresas sócias que aparecem subindo a cadeia societária deles. O CPF do sócio já chega mascarado
pela RFB; `***000000**` indica que não há representante.

### 1.9 Mandatos (contexto mensal)

`GET .../senador/{id}/mandatos.json`, lido por `scripts/modeling/atualizar_contexto.py`.
De `MandatoParlamentar.Parlamentar.Mandatos.Mandato[]`:

| Campo da API | Uso |
|---|---|
| `UfParlamentar` | UF do mandato |
| `Exercicios.Exercicio[].DataInicio` / `DataFim` | dias de exercício em cada mês |
| `Partidos.Partido[].Sigla` / `DataFiliacao` / `DataDesfiliacao` | partido em cada mês |

O resultado é o seed `analytics_contexto.contexto_parlamentar` (seção 4.4).

## 2. Bronze

#### `bronze.raw_payloads`

Uma linha por resposta distinta de uma fonte. É a cópia fiel: nada é corrigido aqui.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do payload. |
| `entity_type` | `varchar(100)` | não | Tipo de entidade: senators, committees, committee_agenda, staff, expenses, sessions, dsf_document ou rfb_*. |
| `source_name` | `varchar(100)` | não | Fonte: senado_legislativo, senado_administrativo, senado_ceaps, diario_senado_federal ou rfb_dados_abertos_cnpj. |
| `source_url` | `text` | não | URL exata consultada. |
| `payload` | `jsonb` | sim | Resposta JSON bruta. |
| `payload_binary` | `bytea` | sim | Resposta binária bruta (PDF do DSF). |
| `media_type` | `varchar(100)` | não | Tipo de mídia da resposta (application/json, application/pdf...). |
| `content_sha256` | `char(64)` | sim | SHA-256 do conteúdo; evita gravar o mesmo payload duas vezes. |
| `http_status` | `smallint` | sim | Código HTTP da resposta. |
| `ingestion_year` | `integer` | sim | Ano de ingestão (partição). |
| `run_id` | `uuid` | sim | Execução que gravou o payload pela primeira vez. |
| `last_run_id` | `uuid` | sim | Última execução que viu este mesmo conteúdo. |
| `batch_id` | `uuid` | não | Identificador do lote de coleta que gravou o payload. |
| `received_at` | `timestamptz` | não | Quando a resposta foi recebida. |
| `last_seen_at` | `timestamptz` | não | Última vez que o conteúdo foi visto na fonte. |

## 3. Fonte transacional (OLTP)

O esquema `oltp` guarda as entidades já separadas e com chaves. É a base que o CDC (Debezium)
publica e de onde o dbt lê. `timestamp_ingestao` e `atualizado_em` são colunas de controle da carga.

### 3.1 Senado

#### `oltp.senadores`

Um senador por linha.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `integer` | não | Código do parlamentar (`CodigoParlamentar`). |
| `nome` | `varchar(150)` | não | Nome parlamentar (`NomeParlamentar`). |
| `nome_completo` | `varchar(255)` | sim | Nome civil completo (`NomeCompletoParlamentar`). |
| `partido` | `varchar(50)` | não | Partido atual (`SiglaPartidoParlamentar`). |
| `uf` | `char(2)` | não | UF atual (`UfParlamentar`). |
| `foto_url` | `text` | sim | URL da foto oficial (`UrlFotoParlamentar`). |
| `pagina_url` | `text` | sim | Página do senador no site do Senado. |
| `email` | `varchar(150)` | sim | E-mail institucional do gabinete (`EmailParlamentar`). |
| `status` | `varchar(50)` | não | Em Exercício (lista atual) ou Exercício Passado (achado só no DSF). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.comissoes`

Um colegiado por linha (comissão, subcomissão, frente, conselho...).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `integer` | não | Código do colegiado (`CodigoComissao`). |
| `sigla` | `varchar(50)` | não | Sigla do colegiado. |
| `nome` | `varchar(255)` | não | Nome do colegiado (`NomeComissao`). |
| `casa` | `varchar(20)` | não | Casa legislativa do colegiado (SF, CN...), de `SiglaCasaComissao`. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.participacoes_comissao`

Um vínculo de um senador com um colegiado, como a API informa.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do vínculo. |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `comissao_id` | `integer` | não | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `cargo` | `varchar(100)` | não | Papel na comissão (titular, suplente, presidente...), de `DescricaoParticipacao`. |
| `data_inicio` | `date` | sim | Início (`DataInicio` / `dataInicio`). |
| `data_fim` | `date` | sim | Fim do vínculo (`DataFim`); nulo se vigente. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |

#### `oltp.reunioes_comissao`

Uma reunião de colegiado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | não | Código da reunião (`codigo`). |
| `comissao_id` | `integer` | não | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `sigla_comissao` | `varchar(50)` | sim | Sigla do colegiado na agenda. |
| `nome_comissao` | `varchar(255)` | sim | Nome do colegiado na agenda. |
| `data_inicio` | `timestamp without time zone` | não | Data e hora de início (`dataInicio`). |
| `titulo` | `text` | sim | Título da reunião. |
| `tipo` | `varchar(100)` | sim | Tipo da reunião (`tipo.descricao`). |
| `situacao` | `varchar(100)` | sim | Situação da reunião (`situacao`). |
| `realizada` | `boolean` | sim | Se a reunião aconteceu. |
| `local` | `text` | sim | Local da reunião. |
| `url_pauta` | `text` | sim | Pauta publicada (`urlUltimaPautaSimplesPublicada` ou `Cheia`). |
| `url_resultado` | `text` | sim | Resultado publicado (`urlUltimoResultadoPublicado`). |
| `url_ata` | `text` | sim | Ata publicada (`urlUltimaAtaPublicada`). |
| `url_ecidadania` | `text` | sim | Link do e-Cidadania (`linkECidadania`). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.pauta_reuniao_comissao`

Um item da pauta de uma reunião (parte + item).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | não | Código da reunião (`codigo`). |
| `parte_ordem` | `smallint` | não | Ordem da parte na reunião (`sequencial`). |
| `item_ordem` | `smallint` | não | Ordem do item dentro da parte. |
| `parte` | `text` | sim | Nome da parte da pauta. |
| `deliberativa` | `boolean` | sim | Se a parte da pauta é deliberativa (`isDeliberativa`). |
| `finalidade` | `text` | sim | Finalidade da parte (`finalidade`). |
| `item` | `text` | sim | Nome do item (`itens[].nome`). |
| `resultado` | `text` | sim | Resultado do item (`resultado.texto`). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |

#### `oltp.estrutura_gabinete`

Um senador por ano.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da linha. |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | não | Ano de referência (`ano`). |
| `qtd_pessoal_gabinete` | `integer` | não | Pessoas lotadas no gabinete em Brasília. |
| `qtd_pessoal_escritorio` | `integer` | não | Pessoas lotadas no escritório de apoio. |
| `qtd_total_servidores` | `integer` | sim | Gabinete + escritório. |
| `auxilio_moradia` | `boolean` | não | Se o senador usa auxílio-moradia no ano (benefício `utilizacao` da API). |
| `imovel_funcional` | `boolean` | não | Se o senador ocupa imóvel funcional no ano. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.sessoes_presenca`

Legado: um voto de um senador em uma sessão, pela API de votações.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da linha. |
| `sessao_id` | `bigint` | não | Identificador da sessão plenária. |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `data_sessao` | `date` | não | Data da sessão plenária. |
| `presenca` | `varchar(50)` | não | Sigla do voto/presença na votação (`siglaVotoParlamentar`). |
| `tipo_sessao` | `varchar(50)` | sim | Sigla do tipo da sessão (`siglaTipoSessao`). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |

#### `oltp.sessao_plenaria`

Uma sessão plenária documentada no DSF.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da sessão. |
| `numero` | `integer` | não | Número da sessão. |
| `data_sessao` | `date` | não | Data da sessão plenária. |
| `tipo` | `varchar(100)` | não | Tipo da sessão (deliberativa, não deliberativa...). |
| `legislatura` | `smallint` | sim | Número da legislatura. |
| `sessao_legislativa` | `smallint` | sim | Sessão legislativa (ano legislativo). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.documento_dsf`

Um trecho de diário (PDF) lido pelo parser.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do documento. |
| `sessao_id` | `bigint` | não | Identificador da sessão plenária. |
| `codigo_diario` | `bigint` | não | Código do diário no portal (`codDiario`). |
| `numero_diario` | `integer` | não | Número do diário. |
| `data_publicacao` | `date` | não | Data de publicação do diário. |
| `url_documento` | `text` | não | URL do PDF do diário. |
| `pagina_inicial` | `integer` | não | Primeira página do trecho. |
| `pagina_final` | `integer` | não | Última página do trecho. |
| `sha256` | `char(64)` | não | SHA-256 do PDF. |
| `status_parser` | `varchar(20)` | não | SUCESSO, PARCIAL ou FALHA. |
| `mensagem_parser` | `text` | sim | Mensagem do parser do PDF. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.registro_presenca`

Uma linha da lista de presença do DSF, mesmo sem senador identificado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do registro. |
| `sessao_id` | `bigint` | não | Identificador da sessão plenária. |
| `documento_dsf_id` | `bigint` | não | Identificador do documento do DSF. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `nome_documento` | `varchar(150)` | não | Nome do senador como impresso no DSF. |
| `partido_documento` | `varchar(50)` | sim | Partido impresso no DSF. |
| `uf_documento` | `char(2)` | sim | UF impressa no DSF. |
| `situacao` | `varchar(20)` | não | PRESENTE ou DESCONHECIDO, como lido no DSF. |
| `voto_registrado` | `boolean` | sim | Indicador documental de voto, independente da presença. |
| `pagina` | `integer` | não | Página do DSF onde a linha aparece. |
| `resolucao` | `varchar(20)` | não | Como o nome do DSF foi ligado ao senador: EXATA, AMBIGUA ou NAO_RESOLVIDA. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

### 3.2 Despesas e fornecedores

#### `oltp.despesas`

Um documento reembolsado pela CEAPS.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `fornecedor_id` | `bigint` | não | Identificador interno do fornecedor. |
| `data_despesa` | `date` | não | Data do documento fiscal (`data` da CEAPS). |
| `ano` | `smallint` | não | Ano da competência. |
| `mes` | `smallint` | não | Mês da competência (1 a 12). |
| `tipo_despesa` | `varchar(255)` | não | Categoria CEAPS (`tipoDespesa`). |
| `tipo_documento` | `varchar(100)` | sim | Tipo do documento fiscal (`tipoDocumento`). |
| `num_documento` | `varchar(100)` | sim | Número do documento fiscal (`documento`). |
| `detalhamento` | `text` | sim | Texto livre do detalhamento da despesa. |
| `valor` | `numeric(14,2)` | não | Valor líquido reembolsado em R$ (`valorReembolsado`). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.fornecedores`

Um fornecedor distinto da CEAPS (por CNPJ/CPF).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador interno do fornecedor. |
| `cnpj_cpf` | `varchar(20)` | não | CNPJ (ou CPF mascarado) do fornecedor como veio da CEAPS (`cpfCnpj`). |
| `razao_social` | `varchar(255)` | não | Nome do fornecedor na CEAPS (`fornecedor`). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

### 3.3 Receita Federal

#### `oltp.empresas`

Uma empresa (CNPJ básico) por retrato mensal.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `cnpj_basico` | `char(8)` | não | Oito primeiros dígitos do CNPJ (raiz da empresa). |
| `data_referencia` | `date` | não | Mês do retrato da RFB. |
| `razao_social` | `varchar(255)` | não | Razão social na RFB. |
| `natureza_juridica` | `smallint` | sim | Código da natureza jurídica (2135 = empresário individual). |
| `qualificacao_responsavel` | `smallint` | sim | Qualificação do responsável pela empresa. |
| `capital_social` | `numeric(18,2)` | sim | Capital social declarado na RFB. |
| `porte` | `char(2)` | sim | Porte da empresa (código RFB). |
| `ente_federativo` | `varchar(150)` | sim | Ente federativo responsável (só para órgãos públicos). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.socios`

Um sócio de uma empresa por retrato.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da linha. |
| `cnpj_basico` | `char(8)` | não | Oito primeiros dígitos do CNPJ (raiz da empresa). |
| `data_referencia` | `date` | não | Mês do retrato da RFB. |
| `tipo_socio` | `smallint` | não | 1 pessoa jurídica, 2 pessoa física, 3 estrangeiro. |
| `nome_socio` | `varchar(255)` | não | Nome do sócio. |
| `documento_socio` | `varchar(14)` | sim | CPF mascarado pela RFB ou CNPJ básico do sócio PJ. |
| `qualificacao` | `smallint` | não | Código da qualificação do sócio. |
| `data_entrada` | `date` | sim | Data de entrada do sócio na sociedade. |
| `pais` | `smallint` | sim | País do sócio estrangeiro. |
| `documento_representante` | `varchar(14)` | sim | CPF mascarado do representante legal (`***000000**` quando não há). |
| `nome_representante` | `varchar(255)` | sim | Nome do representante legal do sócio. |
| `qualificacao_representante` | `smallint` | sim | Qualificação do representante legal. |
| `faixa_etaria` | `smallint` | sim | Faixa etária do sócio PF (código da RFB, 0 a 9). |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |

#### `oltp.naturezas_juridicas`

Domínio de naturezas jurídicas.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `codigo` | `smallint` | não | Código da natureza jurídica. |
| `descricao` | `varchar(255)` | não | Descrição da natureza jurídica. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.qualificacoes_socio`

Domínio de qualificações de sócio.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `codigo` | `smallint` | não | Código da qualificação. |
| `descricao` | `varchar(255)` | não | Descrição da qualificação. |
| `timestamp_ingestao` | `timestamptz` | não | Quando a linha foi gravada pela ingestão. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `oltp.vw_socios_fornecedores`

View: sócios de cada fornecedor da CEAPS, com o nome da CEAPS e o da RFB.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `cnpj_cpf` | `varchar(20)` | sim | CNPJ do fornecedor na CEAPS. |
| `razao_social_ceaps` | `varchar(255)` | sim | Nome do fornecedor como veio da CEAPS. |
| `razao_social_rfb` | `varchar(255)` | sim | Razão social na RFB. |
| `data_referencia` | `date` | sim | Mês do retrato da RFB. |
| `tipo_socio` | `smallint` | sim | 1 pessoa jurídica, 2 pessoa física, 3 estrangeiro. |
| `nome_socio` | `varchar(255)` | sim | Nome do sócio. |
| `documento_socio` | `varchar(14)` | sim | CPF mascarado pela RFB ou CNPJ básico do sócio PJ. |
| `qualificacao` | `smallint` | sim | Código da qualificação do sócio. |
| `qualificacao_descricao` | `varchar(255)` | sim | Descrição da qualificação do sócio. |
| `data_entrada` | `date` | sim | Data de entrada do sócio na sociedade. |
| `faixa_etaria` | `smallint` | sim | Faixa etária do sócio PF (código da RFB, 0 a 9). |

#### `oltp.vw_donos_finais`

View recursiva: sobe pelos sócios PJ até quem não é empresa; uma linha por dono final de cada fornecedor.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `cnpj_fornecedor` | `varchar(20)` | sim | CNPJ do fornecedor de onde a cadeia parte. |
| `nivel` | `integer` | sim | Quantos degraus de sócio separam o dono do fornecedor. |
| `tipo_dono` | `text` | sim | Por que a cadeia parou: PESSOA_FISICA, ESTRANGEIRO, EMPRESARIO_INDIVIDUAL, QSA_SEM_SOCIO_COM_CAPITAL, EMPRESA_NAO_ENCONTRADA, PESSOA_JURIDICA_SEM_DADOS, PESSOA_JURIDICA_SEM_CNPJ, CICLO ou PROFUNDIDADE_MAXIMA. |
| `nome_dono` | `varchar(255)` | sim | Nome de quem fecha a cadeia. |
| `documento_dono` | `varchar` | sim | CNPJ básico ou CPF mascarado de quem fecha a cadeia. |
| `qualificacao_dono` | `varchar(255)` | sim | Qualificação de quem fecha a cadeia. |
| `cadeia_cnpj` | `_text` | sim | Lista dos CNPJs básicos percorridos até o dono. |
| `cadeia` | `text` | sim | Razões sociais do caminho, do fornecedor até o dono, separadas por ` > `. |
| `data_referencia` | `date` | sim | Mês do retrato da RFB. |

## 4. Prata

A Prata é o que o dbt monta antes do consumo: renomeia, tipa, separa datas inválidas, guarda o
histórico e junta o contexto mensal. Ninguém de fora consulta estes esquemas.

### 4.1 Staging (`analytics_staging`)

Views 1:1 com o OLTP, só com nomes e tipos padronizados.

#### `analytics_staging.stg_senadores`

Um senador (`oltp.senadores`).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `nome` | `varchar(150)` | sim | Nome parlamentar. |
| `partido_atual` | `varchar(50)` | sim | Partido atual do senador. |
| `uf_atual` | `char(2)` | sim | UF atual do senador. |

#### `analytics_staging.stg_comissoes`

Um colegiado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `sigla` | `varchar(50)` | sim | Sigla do colegiado. |
| `nome` | `varchar(255)` | sim | Nome do colegiado. |
| `casa` | `varchar(20)` | sim | Casa legislativa do colegiado (SF, CN...), de `SiglaCasaComissao`. |

#### `analytics_staging.stg_participacoes_comissao`

Um vínculo senador–colegiado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `participacao_id` | `bigint` | sim | Identificador do vínculo senador–comissão. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `cargo` | `varchar(100)` | sim | Papel na comissão (titular, suplente, presidente...), de `DescricaoParticipacao`. |
| `data_inicio` | `date` | sim | Início (`DataInicio` / `dataInicio`). |
| `data_fim` | `date` | sim | Fim do vínculo (`DataFim`); nulo se vigente. |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |

#### `analytics_staging.stg_reunioes_comissao`

Uma reunião.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | sim | Código da reunião (`codigo`). |
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `sigla_comissao` | `varchar(50)` | sim | Sigla do colegiado na agenda. |
| `nome_comissao` | `varchar(255)` | sim | Nome do colegiado na agenda. |
| `data_inicio` | `timestamp without time zone` | sim | Data e hora de início. |
| `titulo` | `text` | sim | Título da reunião. |
| `tipo` | `varchar(100)` | sim | Tipo da reunião. |
| `situacao` | `varchar(100)` | sim | Situação da reunião. |
| `realizada` | `boolean` | sim | Se a reunião aconteceu. |
| `local` | `text` | sim | Local da reunião. |
| `url_pauta` | `text` | sim | Pauta publicada (`urlUltimaPautaSimplesPublicada` ou `Cheia`). |
| `url_resultado` | `text` | sim | Resultado publicado (`urlUltimoResultadoPublicado`). |
| `url_ata` | `text` | sim | Ata publicada (`urlUltimaAtaPublicada`). |
| `url_ecidadania` | `text` | sim | Link do e-Cidadania (`linkECidadania`). |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |

#### `analytics_staging.stg_pauta_reuniao_comissao`

Um item de pauta.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | sim | Código da reunião (`codigo`). |
| `parte_ordem` | `smallint` | sim | Ordem da parte na reunião (`sequencial`). |
| `item_ordem` | `smallint` | sim | Ordem do item dentro da parte. |
| `parte` | `text` | sim | Nome da parte da pauta. |
| `deliberativa` | `boolean` | sim | Se a parte da pauta é deliberativa (`isDeliberativa`). |
| `finalidade` | `text` | sim | Finalidade da parte. |
| `item` | `text` | sim | Nome do item da pauta. |
| `resultado` | `text` | sim | Resultado do item. |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |

#### `analytics_staging.stg_estrutura_gabinete`

Um senador por ano.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `estrutura_id` | `bigint` | sim | Identificador da linha de estrutura de gabinete. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano de referência. |
| `qtd_pessoal_gabinete` | `integer` | sim | Pessoas lotadas no gabinete em Brasília. |
| `qtd_pessoal_escritorio` | `integer` | sim | Pessoas lotadas no escritório de apoio. |
| `qtd_total_servidores` | `integer` | sim | Gabinete + escritório. |
| `auxilio_moradia` | `boolean` | sim | Se o senador usa auxílio-moradia no ano (benefício `utilizacao` da API). |
| `imovel_funcional` | `boolean` | sim | Se o senador ocupa imóvel funcional no ano. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

#### `analytics_staging.stg_despesas`

Uma despesa; acrescenta `competencia` e `data_documento_valida`.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `despesa_id` | `bigint` | sim | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `data_despesa` | `date` | sim | Data do documento fiscal (`data` da CEAPS). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `tipo_despesa` | `varchar(255)` | sim | Categoria CEAPS (`tipoDespesa`). |
| `valor` | `numeric(14,2)` | sim | Valor reembolsado em R$ (`valorReembolsado`). |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `data_documento_valida` | `boolean` | sim | Verdadeiro se a data do documento existe e é coerente com a competência. |

#### `analytics_staging.stg_fornecedores`

Um fornecedor.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `documento` | `varchar(20)` | sim | CNPJ/CPF do fornecedor. |
| `razao_social` | `varchar(255)` | sim | Nome do fornecedor. |

#### `analytics_staging.stg_sessoes_plenarias`

Uma sessão plenária.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `numero` | `integer` | sim | Número da sessão. |
| `data_sessao` | `date` | sim | Data da sessão plenária. |
| `tipo` | `varchar(100)` | sim | Tipo da sessão. |
| `legislatura` | `smallint` | sim | Número da legislatura. |
| `sessao_legislativa` | `smallint` | sim | Sessão legislativa (ano legislativo). |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

#### `analytics_staging.stg_documentos_dsf`

Um trecho de DSF.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `documento_dsf_id` | `bigint` | sim | Identificador do documento do DSF. |
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `codigo_diario` | `bigint` | sim | Código do diário no portal (`codDiario`). |
| `numero_diario` | `integer` | sim | Número do diário. |
| `data_publicacao` | `date` | sim | Data de publicação do diário. |
| `url_documento` | `text` | sim | URL do PDF do diário. |
| `pagina_inicial` | `integer` | sim | Primeira página do trecho. |
| `pagina_final` | `integer` | sim | Última página do trecho. |
| `sha256` | `char(64)` | sim | SHA-256 do PDF. |
| `status_parser` | `varchar(20)` | sim | SUCESSO, PARCIAL ou FALHA. |
| `mensagem_parser` | `text` | sim | Mensagem do parser do PDF. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

#### `analytics_staging.stg_registros_presenca`

Uma linha de presença do DSF.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `registro_presenca_id` | `bigint` | sim | Identificador do registro de presença. |
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `documento_dsf_id` | `bigint` | sim | Identificador do documento do DSF. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `nome_documento` | `varchar(150)` | sim | Nome do senador como impresso no DSF. |
| `partido_documento` | `varchar(50)` | sim | Partido impresso no DSF. |
| `uf_documento` | `char(2)` | sim | UF impressa no DSF. |
| `situacao` | `varchar(20)` | sim | PRESENTE ou DESCONHECIDO. |
| `voto_registrado` | `boolean` | sim | Indicador documental de voto, independente da presença. |
| `pagina` | `integer` | sim | Página do DSF onde a linha aparece. |
| `resolucao` | `varchar(20)` | sim | Como o nome do DSF foi ligado ao senador: EXATA, AMBIGUA ou NAO_RESOLVIDA. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

### 4.2 Intermediate (`analytics_intermediate`)

#### `analytics_intermediate.int_despesas`

Uma despesa, com `categoria_id` e `data_calendario` (só quando a data é válida).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `despesa_id` | `bigint` | sim | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `data_despesa` | `date` | sim | Data do documento fiscal (`data` da CEAPS). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `tipo_despesa` | `varchar(255)` | sim | Categoria CEAPS (`tipoDespesa`). |
| `valor` | `numeric(14,2)` | sim | Valor reembolsado em R$ (`valorReembolsado`). |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |
| `competencia` | `date` | sim | Primeiro dia do mês (ano, mes). |
| `data_documento_valida` | `boolean` | sim | Verdadeiro se a data do documento existe e é coerente com a competência. |
| `categoria_id` | `text` | sim | Chave da categoria: md5 do `tipo_despesa`. |
| `data_calendario` | `date` | sim | Data da despesa quando é válida; liga com `dim_calendario`. |

#### `analytics_intermediate.int_comparacao_despesas_mensais`

Um senador por mês com o gasto e as médias dos pares de partido e de UF, sem contar o próprio. Só entram na média os meses aptos.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `valor_total` | `numeric` | sim | Soma dos valores reembolsados. |
| `quantidade_despesas` | `bigint` | sim | Quantidade de lançamentos. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |
| `mensal_id` | `text` | sim | Chave `senador:ano:mes`. |
| `dias_exercicio` | `integer` | sim | Dias do mês em que o senador esteve em exercício. |
| `partido_competencia` | `text` | sim | Partido no mês, pela API de mandatos; nulo se não for UNICO. |
| `uf_competencia` | `text` | sim | UF no mês, pela API de mandatos; nula se não for UNICO. |
| `status_partido` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `status_uf` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `em_exercicio_no_mes` | `boolean` | sim | Verdadeiro se houve ao menos um dia de exercício no mês. |
| `contexto_source_url` | `text` | sim | URL da API de mandatos que deu o contexto. |
| `contexto_sha256` | `text` | sim | SHA-256 da fonte do contexto usado na linha. |
| `contexto_coletado_em` | `timestamptz` | sim | Quando o contexto usado na linha foi coletado. |
| `apto_partido` | `boolean` | sim | Verdadeiro se o mês entra na comparação por partido (em exercício e partido UNICO). |
| `apto_uf` | `boolean` | sim | Verdadeiro se o mês entra na comparação por UF (em exercício e UF UNICO). |
| `tamanho_grupo_partido` | `bigint` | sim | Senadores aptos do partido no mês, incluindo o próprio. |
| `total_grupo_partido` | `numeric` | sim | Soma do gasto dos aptos do partido no mês. |
| `tamanho_grupo_uf` | `bigint` | sim | Senadores aptos da UF no mês, incluindo o próprio. |
| `total_grupo_uf` | `numeric` | sim | Soma do gasto dos aptos da UF no mês. |
| `quantidade_pares_partido` | `bigint` | sim | Outros senadores do partido no mês. |
| `quantidade_pares_uf` | `bigint` | sim | Outros senadores da UF no mês. |
| `media_pares_partido` | `numeric` | sim | Média dos outros senadores do mesmo partido no mês (sem o próprio). |
| `media_pares_uf` | `numeric` | sim | Média dos outros senadores da mesma UF no mês (sem o próprio). |

### 4.3 Histórico (`analytics_history`)

#### `analytics_history.fornecedores_historico`

Snapshot dbt (SCD tipo 2): uma linha por versão de cada fornecedor.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `documento` | `varchar(20)` | sim | CNPJ/CPF naquela versão. |
| `razao_social` | `varchar(255)` | sim | Nome do fornecedor naquela versão. |
| `dbt_scd_id` | `text` | sim | Identificador da versão gerado pelo snapshot dbt. |
| `dbt_updated_at` | `timestamp without time zone` | sim | Momento usado pelo snapshot para detectar a mudança. |
| `dbt_valid_from` | `timestamp without time zone` | sim | Início da validade da versão. |
| `dbt_valid_to` | `timestamp without time zone` | sim | Fim da validade da versão; nulo na versão atual. |

### 4.4 Contexto (`analytics_contexto`)

#### `analytics_contexto.contexto_parlamentar`

Seed gerado pela API de mandatos: um senador por mês, com o partido e a UF daquele mês. Quando o mês tem mais de um partido, sem cobertura ou sem exercício, o valor fica nulo e o status explica.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `integer` | sim | Ano da competência. |
| `mes` | `integer` | sim | Mês da competência (1 a 12). |
| `dias_exercicio` | `integer` | sim | Dias do mês em que o senador esteve em exercício. |
| `partido_competencia` | `text` | sim | Partido no mês, pela API de mandatos; nulo se não for UNICO. |
| `uf_competencia` | `text` | sim | UF no mês, pela API de mandatos; nula se não for UNICO. |
| `status_partido` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `status_uf` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `source_url` | `text` | sim | URL exata consultada. |
| `fonte_sha256` | `text` | sim | SHA-256 da resposta da API de mandatos. |
| `coletado_em` | `timestamptz` | sim | Quando o contexto foi coletado da API de mandatos. |

## 5. Ouro (`analytics_marts`)

É o que o painel, o agente e a fila leem. Grão de cada tabela no texto acima dela.

### 5.1 Dimensões

#### `analytics_marts.dim_senador`

Um senador, com partido e UF atuais.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `nome` | `varchar(150)` | sim | Nome parlamentar. |
| `partido_atual` | `varchar(50)` | sim | Partido atual do senador. |
| `uf_atual` | `char(2)` | sim | UF atual do senador. |

#### `analytics_marts.dim_comissao`

Um colegiado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `sigla` | `varchar(50)` | sim | Sigla do colegiado. |
| `nome` | `varchar(255)` | sim | Nome do colegiado. |
| `casa` | `varchar(20)` | sim | Casa legislativa do colegiado (SF, CN...), de `SiglaCasaComissao`. |

#### `analytics_marts.dim_fornecedor`

Um fornecedor, na versão atual.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `documento` | `varchar(20)` | sim | CNPJ/CPF do fornecedor. |
| `razao_social` | `varchar(255)` | sim | Nome do fornecedor. |

#### `analytics_marts.dim_fornecedor_historico`

Uma versão de fornecedor (SCD2) com o intervalo em que vigorou.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fornecedor_versao_id` | `text` | sim | Chave da versão do fornecedor (`dbt_scd_id`). |
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `documento` | `varchar(20)` | sim | CNPJ/CPF do fornecedor. |
| `razao_social` | `varchar(255)` | sim | Nome do fornecedor naquela versão. |
| `observado_desde` | `timestamp without time zone` | sim | Desde quando a versão vigora. |
| `observado_ate` | `timestamp without time zone` | sim | Até quando a versão vigorou; nulo na atual. |
| `versao_atual` | `boolean` | sim | Verdadeiro na versão vigente. |

#### `analytics_marts.dim_categoria_despesa`

Uma categoria CEAPS.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `categoria_id` | `text` | sim | Chave da categoria: md5 do `tipo_despesa`. |
| `tipo_despesa` | `varchar(255)` | sim | Categoria CEAPS (`tipoDespesa`). |

#### `analytics_marts.dim_calendario`

Um dia.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `data_id` | `date` | sim | Data do calendário (chave). |
| `ano` | `integer` | sim | Ano da competência. |
| `mes` | `integer` | sim | Mês da competência (1 a 12). |
| `dia` | `integer` | sim | Dia do mês. |
| `trimestre` | `integer` | sim | Trimestre (1 a 4). |

#### `analytics_marts.dim_contexto_parlamentar_mensal`

Um senador por mês: partido, UF e dias de exercício naquele mês.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `contexto_id` | `text` | sim | Chave do contexto: senador, ano e mês. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `integer` | sim | Ano da competência. |
| `mes` | `integer` | sim | Mês da competência (1 a 12). |
| `dias_exercicio` | `integer` | sim | Dias do mês em que o senador esteve em exercício. |
| `partido_competencia` | `text` | sim | Partido no mês, pela API de mandatos; nulo se não for UNICO. |
| `uf_competencia` | `text` | sim | UF no mês, pela API de mandatos; nula se não for UNICO. |
| `status_partido` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `status_uf` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `source_url` | `text` | sim | URL exata consultada. |
| `fonte_sha256` | `text` | sim | SHA-256 da resposta da API de mandatos. |
| `coletado_em` | `timestamptz` | sim | Quando o contexto foi coletado da API de mandatos. |

#### `analytics_marts.dim_sessao_plenaria`

Uma sessão plenária.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `numero` | `integer` | sim | Número da sessão. |
| `data_sessao` | `date` | sim | Data da sessão plenária. |
| `tipo` | `varchar(100)` | sim | Tipo da sessão. |
| `legislatura` | `smallint` | sim | Número da legislatura. |
| `sessao_legislativa` | `smallint` | sim | Sessão legislativa (ano legislativo). |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

#### `analytics_marts.dim_documento_dsf`

Um trecho de DSF com o status do parser.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `documento_dsf_id` | `bigint` | sim | Identificador do documento do DSF. |
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `codigo_diario` | `bigint` | sim | Código do diário no portal (`codDiario`). |
| `numero_diario` | `integer` | sim | Número do diário. |
| `data_publicacao` | `date` | sim | Data de publicação do diário. |
| `url_documento` | `text` | sim | URL do PDF do diário. |
| `pagina_inicial` | `integer` | sim | Primeira página do trecho. |
| `pagina_final` | `integer` | sim | Última página do trecho. |
| `sha256` | `char(64)` | sim | SHA-256 do PDF. |
| `status_parser` | `varchar(20)` | sim | SUCESSO, PARCIAL ou FALHA. |
| `mensagem_parser` | `text` | sim | Mensagem do parser do PDF. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |

### 5.2 Fatos

#### `analytics_marts.fct_despesas`

Uma despesa da CEAPS. Liga com senador, fornecedor, categoria e calendário.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `despesa_id` | `bigint` | sim | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `data_despesa` | `date` | sim | Data do documento fiscal (`data` da CEAPS). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `tipo_despesa` | `varchar(255)` | sim | Categoria CEAPS (`tipoDespesa`). |
| `valor` | `numeric(14,2)` | sim | Valor reembolsado em R$ (`valorReembolsado`). |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `data_documento_valida` | `boolean` | sim | Verdadeiro se a data do documento existe e é coerente com a competência. |
| `categoria_id` | `text` | sim | Chave da categoria: md5 do `tipo_despesa`. |
| `data_calendario` | `date` | sim | Data da despesa quando é válida; liga com `dim_calendario`. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.fct_despesas_mensais`

Um senador por mês, com o gasto e o contexto do mês (`mensal_id`).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `valor_total` | `numeric` | sim | Soma dos valores reembolsados. |
| `quantidade_despesas` | `bigint` | sim | Quantidade de lançamentos. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |
| `mensal_id` | `text` | sim | Chave `senador:ano:mes`. |
| `dias_exercicio` | `integer` | sim | Dias do mês em que o senador esteve em exercício. |
| `partido_competencia` | `text` | sim | Partido no mês, pela API de mandatos; nulo se não for UNICO. |
| `uf_competencia` | `text` | sim | UF no mês, pela API de mandatos; nula se não for UNICO. |
| `status_partido` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `status_uf` | `text` | sim | UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO ou NAO_COLETADO. |
| `em_exercicio_no_mes` | `boolean` | sim | Verdadeiro se houve ao menos um dia de exercício no mês. |
| `contexto_source_url` | `text` | sim | URL da API de mandatos que deu o contexto. |
| `contexto_sha256` | `text` | sim | SHA-256 da fonte do contexto usado na linha. |
| `contexto_coletado_em` | `timestamptz` | sim | Quando o contexto usado na linha foi coletado. |

#### `analytics_marts.fct_estrutura_gabinete`

Um senador por ano.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `estrutura_id` | `bigint` | sim | Identificador da linha de estrutura de gabinete. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano de referência. |
| `qtd_pessoal_gabinete` | `integer` | sim | Pessoas lotadas no gabinete em Brasília. |
| `qtd_pessoal_escritorio` | `integer` | sim | Pessoas lotadas no escritório de apoio. |
| `qtd_total_servidores` | `integer` | sim | Gabinete + escritório. |
| `auxilio_moradia` | `boolean` | sim | Se o senador usa auxílio-moradia no ano (benefício `utilizacao` da API). |
| `imovel_funcional` | `boolean` | sim | Se o senador ocupa imóvel funcional no ano. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.fct_participacoes_comissao`

Um registro de vínculo da origem (não uma comissão distinta).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `participacao_id` | `bigint` | sim | Identificador do vínculo senador–comissão. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `cargo` | `varchar(100)` | sim | Papel na comissão (titular, suplente, presidente...), de `DescricaoParticipacao`. |
| `data_inicio` | `date` | sim | Início (`DataInicio` / `dataInicio`). |
| `data_fim` | `date` | sim | Fim do vínculo (`DataFim`); nulo se vigente. |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |
| `inicio_conhecido` | `boolean` | sim | Verdadeiro se a origem informou `data_inicio`. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.fct_reunioes_comissao`

Uma reunião de colegiado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | sim | Código da reunião (`codigo`). |
| `comissao_id` | `integer` | sim | Código do colegiado no Senado (`CodigoComissao` / `colegiados[].codigo`). |
| `sigla_comissao` | `varchar(50)` | sim | Sigla do colegiado na agenda. |
| `nome_comissao` | `varchar(255)` | sim | Nome do colegiado na agenda. |
| `data_inicio` | `timestamp without time zone` | sim | Data e hora de início. |
| `titulo` | `text` | sim | Título da reunião. |
| `tipo` | `varchar(100)` | sim | Tipo da reunião. |
| `situacao` | `varchar(100)` | sim | Situação da reunião. |
| `realizada` | `boolean` | sim | Se a reunião aconteceu. |
| `local` | `text` | sim | Local da reunião. |
| `url_pauta` | `text` | sim | Pauta publicada (`urlUltimaPautaSimplesPublicada` ou `Cheia`). |
| `url_resultado` | `text` | sim | Resultado publicado (`urlUltimoResultadoPublicado`). |
| `url_ata` | `text` | sim | Ata publicada (`urlUltimaAtaPublicada`). |
| `url_ecidadania` | `text` | sim | Link do e-Cidadania (`linkECidadania`). |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.fct_pauta_reuniao_comissao`

Um item de pauta de uma reunião.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `reuniao_id` | `bigint` | sim | Código da reunião (`codigo`). |
| `parte_ordem` | `smallint` | sim | Ordem da parte na reunião (`sequencial`). |
| `item_ordem` | `smallint` | sim | Ordem do item dentro da parte. |
| `parte` | `text` | sim | Nome da parte da pauta. |
| `deliberativa` | `boolean` | sim | Se a parte da pauta é deliberativa (`isDeliberativa`). |
| `finalidade` | `text` | sim | Finalidade da parte. |
| `item` | `text` | sim | Nome do item da pauta. |
| `resultado` | `text` | sim | Resultado do item. |
| `timestamp_ingestao` | `timestamptz` | sim | Quando a linha foi gravada pela ingestão. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.fct_registros_presenca`

Uma linha do DSF, mesmo sem senador identificado, com os testes que dizem se ela pode contar como presença.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `registro_presenca_id` | `bigint` | sim | Identificador do registro de presença. |
| `sessao_id` | `bigint` | sim | Identificador da sessão plenária. |
| `documento_dsf_id` | `bigint` | sim | Identificador do documento do DSF. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `nome_documento` | `varchar(150)` | sim | Nome do senador como impresso no DSF. |
| `partido_documento` | `varchar(50)` | sim | Partido impresso no DSF. |
| `uf_documento` | `char(2)` | sim | UF impressa no DSF. |
| `situacao` | `varchar(20)` | sim | PRESENTE ou DESCONHECIDO. |
| `voto_registrado` | `boolean` | sim | Indicador documental de voto, independente da presença. |
| `pagina` | `integer` | sim | Página do DSF onde a linha aparece. |
| `resolucao` | `varchar(20)` | sim | Como o nome do DSF foi ligado ao senador: EXATA, AMBIGUA ou NAO_RESOLVIDA. |
| `atualizado_em` | `timestamptz` | sim | Momento da última alteração da linha na origem. |
| `data_sessao` | `date` | sim | Data da sessão plenária. |
| `status_parser` | `varchar(20)` | sim | SUCESSO, PARCIAL ou FALHA. |
| `sessao_documento_consistente` | `boolean` | sim | Verdadeiro se a sessão do registro é a mesma do documento. |
| `apto_contagem` | `boolean` | sim | Verdadeiro quando o registro pode contar como presença: senador identificado, resolução EXATA, situação PRESENTE, parser SUCESSO e sessão coerente com o documento. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

### 5.3 Agregações

#### `analytics_marts.agg_despesas_mensais`

Um senador × categoria × mês.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `categoria_id` | `text` | sim | Chave da categoria: md5 do `tipo_despesa`. |
| `valor_total` | `numeric` | sim | Soma do mês. |
| `quantidade_despesas` | `bigint` | sim | Quantidade de lançamentos. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.agg_despesas_mensais_fornecedor_categoria`

Um senador × fornecedor × categoria × mês.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `fornecedor_id` | `bigint` | sim | Identificador interno do fornecedor. |
| `categoria_id` | `text` | sim | Chave da categoria: md5 do `tipo_despesa`. |
| `valor_total` | `numeric` | sim | Soma dos valores reembolsados. |
| `quantidade_despesas` | `bigint` | sim | Quantidade de lançamentos. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

### 5.4 Gestão (respostas às perguntas)

#### `analytics_marts.gestao_media_mensal`

Um senador por ano: média mensal considerando só os meses com despesa.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano. |
| `valor_total` | `numeric` | sim | Gasto do senador no ano. |
| `meses_com_despesas` | `bigint` | sim | Meses do ano com ao menos uma despesa. |
| `media_mensal` | `numeric` | sim | Valor total dividido pelos meses com despesa. |

#### `analytics_marts.gestao_maior_categoria`

Categoria de maior gasto de cada senador no ano; empates aparecem todos.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano. |
| `tipo_despesa` | `varchar(255)` | sim | Categoria CEAPS (`tipoDespesa`). |
| `valor_total` | `numeric` | sim | Gasto do senador na categoria no ano. |
| `valor_total_ano` | `numeric` | sim | Gasto total do senador no ano. |
| `percentual_total_ano` | `numeric` | sim | Participação da categoria no gasto do ano. |

#### `analytics_marts.gestao_comparacao_despesas_mensais`

Um senador por mês comparado aos pares de partido e de UF; alimenta a fila de verificação.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `mensal_id` | `text` | sim | Chave `senador:ano:mes`. |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `smallint` | sim | Ano da competência. |
| `mes` | `smallint` | sim | Mês da competência (1 a 12). |
| `competencia` | `date` | sim | Primeiro dia do mês da competência (ano/mês). |
| `valor_total` | `numeric` | sim | Soma dos valores reembolsados. |
| `quantidade_despesas` | `bigint` | sim | Quantidade de lançamentos. |
| `dias_exercicio` | `integer` | sim | Dias do mês em que o senador esteve em exercício. |
| `em_exercicio_no_mes` | `boolean` | sim | Verdadeiro se houve ao menos um dia de exercício no mês. |
| `partido_competencia` | `text` | sim | Partido no mês, pela API de mandatos; nulo se não for UNICO. |
| `uf_competencia` | `text` | sim | UF no mês, pela API de mandatos; nula se não for UNICO. |
| `status_contexto_partido` | `text` | sim | Status do partido no mês (UNICO, MULTIPLOS, SEM_COBERTURA, SEM_EXERCICIO, NAO_COLETADO). |
| `status_contexto_uf` | `text` | sim | Status da UF no mês (mesmos valores). |
| `status_comparacao_partido` | `text` | sim | Resultado da comparação por partido: status do contexto, SEM_PARES ou COMPARAVEL. |
| `status_comparacao_uf` | `text` | sim | Resultado da comparação por UF: status do contexto, SEM_PARES ou COMPARAVEL. |
| `quantidade_pares_partido` | `bigint` | sim | Outros senadores do partido no mês. |
| `media_pares_partido` | `numeric` | sim | Média dos outros senadores do mesmo partido no mês (sem o próprio). |
| `diferenca_media_partido` | `numeric` | sim | Valor do mês menos a média dos pares do partido. |
| `desvio_percentual_partido` | `numeric` | sim | 100 × (valor − média dos pares do partido) / média. |
| `acima_media_partido` | `boolean` | sim | Verdadeiro se o gasto do mês passou a média dos pares do mesmo partido. |
| `quantidade_pares_uf` | `bigint` | sim | Outros senadores da UF no mês. |
| `media_pares_uf` | `numeric` | sim | Média dos outros senadores da mesma UF no mês (sem o próprio). |
| `diferenca_media_uf` | `numeric` | sim | Valor do mês menos a média dos pares da UF. |
| `desvio_percentual_uf` | `numeric` | sim | 100 × (valor − média dos pares da UF) / média. |
| `acima_media_uf` | `boolean` | sim | Verdadeiro se o gasto do mês passou a média dos pares da mesma UF. |
| `contexto_source_url` | `text` | sim | URL da API de mandatos que deu o contexto. |
| `contexto_sha256` | `text` | sim | SHA-256 da fonte do contexto usado na linha. |
| `contexto_coletado_em` | `timestamptz` | sim | Quando o contexto usado na linha foi coletado. |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

#### `analytics_marts.gestao_comissoes_senador`

Um senador na data de referência: comissões vigentes (só nomes que começam por Comissão/Subcomissão).

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `data_referencia` | `date` | sim | Data em que a vigência é avaliada (variável dbt, padrão: dia da execução). |
| `comissoes_com_vigencia_confirmada` | `bigint` | sim | Comissões e subcomissões distintas com vínculo vigente na data de referência e início conhecido. |
| `vinculos_sem_inicio_conhecido` | `bigint` | sim | Vínculos ainda abertos cuja origem não informou início. |

#### `analytics_marts.gestao_presencas_documentadas`

Um senador por ano: presenças documentadas no DSF que passaram em `apto_contagem`.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `ano` | `integer` | sim | Ano das sessões. |
| `sessoes_com_presenca_documentada` | `bigint` | sim | Sessões distintas com presença apta à contagem. |
| `registros_documentais` | `bigint` | sim | Linhas do DSF ligadas ao senador. |
| `registros_fora_contagem` | `bigint` | sim | Linhas que não puderam contar (`apto_contagem` falso). |
| `materializado_em` | `timestamptz` | sim | Quando o dbt materializou a linha. |

## 6. Esquemas de apoio

### 6.1 Janela de dado atrasado (`analytics`)

Separa o total fechado de cada mês do que chegou depois (ver [dado atrasado](../ingestao/dado-atrasado)).

#### `analytics.janela_controle`

Um fluxo: watermark e último lote.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fluxo` | `varchar(50)` | não | Nome do fluxo processado (ex.: despesas). |
| `atraso_permitido_meses` | `smallint` | não | Quantos meses uma janela fica aberta depois da maior competência vista. |
| `watermark` | `date` | sim | Primeiro dia do mês da maior competência vista menos o atraso; nunca recua. |
| `ultimo_lote` | `integer` | não | Último lote processado. |
| `atualizado_em` | `timestamptz` | não | Momento da última alteração da linha na origem. |

#### `analytics.janela_despesas_estado`

O que cada despesa contribui hoje para a janela; serve para detectar correções.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fluxo` | `varchar(50)` | não | Nome do fluxo processado (ex.: despesas). |
| `despesa_id` | `bigint` | não | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `janela_inicio` | `date` | não | Primeiro dia do mês da janela. |
| `valor` | `numeric(14,2)` | não | Valor que a despesa contribui hoje para a janela. |

#### `analytics.janela_despesas_lancamentos`

Razão só de inserção: cada linha é um delta em uma janela.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do lançamento. |
| `fluxo` | `varchar(50)` | não | Nome do fluxo processado (ex.: despesas). |
| `lote` | `integer` | não | Número do lote que gerou o lançamento. |
| `despesa_id` | `bigint` | não | Identificador da despesa na CEAPS (`id`). |
| `senador_id` | `integer` | não | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `janela_inicio` | `date` | não | Primeiro dia do mês da janela. |
| `delta_valor` | `numeric(14,2)` | não | Valor somado (ou subtraído) da janela por este lançamento. |
| `delta_quantidade` | `smallint` | não | +1 quando a despesa entra na janela, -1 quando sai. |
| `classificacao` | `varchar(10)` | não | NO_PRAZO ou ATRASADO, conforme o watermark do lote. |
| `motivo` | `varchar(10)` | não | INSERCAO (despesa nova) ou CORRECAO (valor ou mês mudou). |
| `origem_tempo_evento` | `varchar(12)` | não | DATA_DESPESA ou COMPETENCIA: de onde veio a data usada na janela. |
| `watermark_no_lote` | `date` | sim | Watermark usado para classificar este lançamento. |
| `processado_em` | `timestamptz` | não | Quando o lançamento foi gravado. |

#### `analytics.vw_despesas_janela_mensal`

View: um senador por janela mensal, com total no prazo e ajuste tardio.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `fluxo` | `varchar(50)` | sim | Nome do fluxo processado (ex.: despesas). |
| `janela_inicio` | `date` | sim | Primeiro dia do mês da janela. |
| `janela_fim` | `date` | sim | Primeiro dia do mês seguinte (fim exclusivo da janela). |
| `senador_id` | `integer` | sim | Código do parlamentar no Senado (`CodigoParlamentar` / `codSenador`). |
| `situacao` | `text` | sim | ABERTA ou FECHADA, pelo watermark. |
| `quantidade_no_prazo` | `bigint` | sim | Despesas na janela contadas no prazo. |
| `total_no_prazo` | `numeric` | sim | Soma dos deltas NO_PRAZO (total fechado). |
| `lancamentos_tardios` | `bigint` | sim | Quantidade de lançamentos ATRASADO na janela. |
| `ajuste_tardio` | `numeric` | sim | Soma dos deltas ATRASADO: o que chegou depois de a janela fechar. |
| `total_revisado` | `numeric` | sim | Soma de todos os deltas (no prazo + tardio). |

### 6.2 Fila de verificação (`fila_verificacao`)

Reverse ETL: os meses fora do padrão viram itens para o analista (ver [fila](../consumo/fila-verificacao)).

#### `fila_verificacao.item`

Um senador-mês sinalizado.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `item_id` | `bigint` | não | Identificador do item da fila. |
| `senador_id` | `integer` | não | Senador sinalizado. |
| `ano` | `smallint` | não | Ano do mês sinalizado. |
| `mes` | `smallint` | não | Mês sinalizado. |
| `nome_senador` | `text` | não | Nome do senador no momento da carga. |
| `partido_competencia` | `text` | sim | Partido no mês. |
| `uf_competencia` | `char(2)` | sim | UF no mês. |
| `valor_total` | `numeric(14,2)` | não | Gasto do senador no mês. |
| `media_pares_partido` | `numeric(14,2)` | sim | Média dos outros senadores do mesmo partido no mês (sem o próprio). |
| `desvio_percentual_partido` | `numeric(10,2)` | sim | 100 × (valor − média dos pares do partido) / média. |
| `media_pares_uf` | `numeric(14,2)` | sim | Média dos outros senadores da mesma UF no mês (sem o próprio). |
| `desvio_percentual_uf` | `numeric(10,2)` | sim | 100 × (valor − média dos pares da UF) / média. |
| `limiar` | `numeric(6,2)` | não | Desvio percentual mínimo que levou o mês para a fila. |
| `hash_payload` | `char(64)` | não | Hash do conteúdo enviado; detecta reenvio igual. |
| `lote_id` | `text` | não | Lote da carga que trouxe o item. |
| `status` | `text` | não | PENDENTE, SEM_INCONSISTENCIA, JUSTIFICADO, EM_ESCLARECIMENTO ou ENCAMINHADO. |
| `recebido_em` | `timestamptz` | não | Quando o item entrou na fila. |
| `atualizado_em` | `timestamptz` | não | Última mudança de status. |
| `retirado_em` | `timestamptz` | sim | Quando o item saiu da fila; nulo se ainda está nela. |
| `lote_retirada` | `text` | sim | Lote em que o item saiu da fila. |

#### `fila_verificacao.acao`

Uma decisão do analista sobre um item.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `acao_id` | `bigint` | não | Identificador da ação registrada pelo analista. |
| `item_id` | `bigint` | não | Identificador do item da fila. |
| `resultado` | `text` | não | SEM_INCONSISTENCIA, JUSTIFICADO, EM_ESCLARECIMENTO ou ENCAMINHADO. |
| `analista` | `text` | não | Quem registrou a ação na fila. |
| `observacao` | `text` | sim | Texto do analista. |
| `chave_idempotencia` | `text` | sim | Chave enviada pelo cliente para que a mesma ação não seja gravada duas vezes. |
| `registrada_em` | `timestamptz` | não | Quando a ação foi registrada. |

#### `fila_verificacao.movimento`

Saída ou volta de um item na fila.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `movimento_id` | `bigint` | não | Identificador do movimento. |
| `item_id` | `bigint` | não | Identificador do item da fila. |
| `evento` | `text` | não | RETIRADO ou REATIVADO. |
| `lote_id` | `text` | não | Lote da carga que trouxe o item. |
| `registrado_em` | `timestamptz` | não | Quando o movimento foi registrado. |

### 6.3 Governança (`governanca`)

Inventário LGPD (ver [LGPD](../seguranca/lgpd)).

#### `governanca.dado_pessoal`

Uma coluna com dado pessoal e sua finalidade.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `esquema` | `text` | não | Esquema da tabela com o dado pessoal. |
| `tabela` | `text` | não | Tabela com o dado pessoal. |
| `coluna` | `text` | não | Coluna que guarda o dado pessoal. |
| `categoria` | `text` | não | Categoria LGPD do dado (identificação, contato...). |
| `titular` | `text` | não | Quem é o titular do dado (senador, sócio...). |
| `finalidade` | `text` | não | Para que o projeto usa o dado. |

#### `governanca.politica_retencao`

Um prazo de retenção por conjunto.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `conjunto` | `text` | não | Conjunto de dados a que a política se aplica. |
| `prazo` | `interval` | não | Prazo de retenção. |
| `conta_a_partir_de` | `text` | não | Marco de onde o prazo de retenção começa a contar. |

#### `governanca.registro_descarte`

Uma execução de descarte.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador do descarte. |
| `conjunto` | `text` | não | Conjunto descartado. |
| `prazo` | `interval` | não | Prazo aplicado. |
| `linhas` | `bigint` | não | Quantidade de linhas apagadas. |
| `executado_por` | `text` | não | Papel ou processo que executou o descarte. |
| `executado_em` | `timestamptz` | não | Quando o descarte rodou. |

### 6.4 Monitoramento (`monitoring`)

#### `monitoring.pipeline_runs`

Uma execução de pipeline.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `run_id` | `uuid` | não | Identificador da execução. |
| `pipeline_name` | `varchar(100)` | não | Nome do pipeline. |
| `ingestion_year` | `integer` | sim | Ano de ingestão (partição). |
| `started_at` | `timestamptz` | não | Início da execução. |
| `finished_at` | `timestamptz` | sim | Fim da execução. |
| `duration_seconds` | `numeric(12,3)` | sim | Duração da execução em segundos. |
| `status` | `varchar(20)` | não | Resultado da execução. |
| `error_message` | `text` | sim | Mensagem de erro quando a execução falha. |

#### `monitoring.job_runs`

Uma execução de job dentro de um pipeline, com contagem de registros.

| Coluna | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | `bigint` | não | Identificador da execução do job. |
| `run_id` | `uuid` | não | Identificador da execução. |
| `job_name` | `varchar(100)` | não | Nome do job. |
| `started_at` | `timestamptz` | não | Início da execução. |
| `finished_at` | `timestamptz` | sim | Fim da execução. |
| `duration_seconds` | `numeric(12,3)` | sim | Duração da execução em segundos. |
| `status` | `varchar(20)` | não | Resultado da execução (success, failed...). |
| `records_read` | `bigint` | sim | Registros lidos. |
| `records_written` | `bigint` | sim | Registros gravados. |
| `records_skipped` | `bigint` | sim | Registros ignorados. |
| `records_failed` | `bigint` | sim | Registros com falha. |
| `error_message` | `text` | sim | Mensagem de erro quando a execução falha. |
