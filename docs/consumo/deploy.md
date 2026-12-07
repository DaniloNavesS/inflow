---
title: Deploy do painel
---

# Deploy do painel

Só o **painel** (com o agente) vai para a nuvem. O pipeline (ingestão, lake, CDC, dbt e Airflow)
continua rodando na máquina da equipe, e `make publicar-marts` copia os marts para um Postgres
gerenciado, que o painel lê.

```text
máquina local                                   nuvem
make ingestion && make models                   Neon (Postgres)            Vercel ou Render (Docker)
  analytics_marts ──── make publicar-marts ────► analytics_marts ◄───────── painel + agente
  monitoring (data da coleta) ─────────────────► monitoring.pipeline_runs     (somente leitura)
```

Para a nuvem vão só as tabelas que o painel consulta. Ficam na máquina local o `oltp`, o `bronze`
(que guarda as respostas brutas, inclusive com CPF) e os esquemas de governança.

## Plataformas recomendadas

| Peça | Recomendação | Plano gratuito (conferido em 06/12/2026) | Por quê |
|---|---|---|---|
| Banco | [Neon](https://neon.com/docs/introduction/plans) | 1 GB por projeto, 100 CU-hora por mês, suspende após 5 min sem uso; sem prazo de expiração | Postgres comum: o `pg_dump` dos marts entra sem adaptação |
| Painel | [Render](https://render.com/docs/free) | Web service com Docker, 512 MB; dorme após 15 min sem acesso e leva cerca de 1 min para acordar; 750 h por mês | Usa o `painel/Dockerfile` como está e lê a configuração de `render.yaml` |
| Painel | [Vercel Hobby](https://vercel.com/docs/plans/hobby) | Runtime de contêineres e WebSockets em beta; 2 GB de memória e conexão WebSocket de até 5 min | Usa `Dockerfile.vercel` e `vercel.json`; a sessão pode reconectar |

Evite o Postgres gratuito do Render: ele **expira 30 dias** depois de criado e é apagado depois de mais
14 dias. Se a primeira visita lenta (cerca de 1 minuto) incomodar na defesa, abra o painel alguns
minutos antes ou use um plano pago do Render. Alternativas: [Railway](https://docs.railway.com/pricing/plans)
(US$ 5 de uso grátis por mês, contêiner com 0,5 GB de RAM) e o Streamlit Community Cloud, que roda
o app direto do GitHub, sem o Dockerfile.

## Passo a passo

1. **Banco no Neon.** Crie um projeto na região AWS US East (N. Virginia). Guarde a URL de conexão
   do dono (`neondb_owner`). No SQL Editor, crie o papel do painel:
   `CREATE ROLE painel_leitura LOGIN PASSWORD '<senha forte>';`
2. **Publique os marts.** Na máquina local, com a base carregada:
   ```bash
   make ingestion && make agenda-comissoes && make models
   DESTINO_URL='postgresql://neondb_owner:<senha>@<host>.neon.tech/neondb?sslmode=require' \
   LEITOR=painel_leitura make publicar-marts
   ```
   O script recria `analytics_marts` no destino, copia a data da última coleta e dá só leitura ao
   `painel_leitura`. Rode de novo sempre que atualizar os modelos.
3. **Painel no Render.** Em *New → Blueprint*, aponte para este repositório: o `render.yaml` cria o
   serviço. Preencha as variáveis pedidas:
   - `DATABASE_URL`: a URL do `painel_leitura` (não a do dono);
   - `OPENAI_API_KEY`: a chave da OpenAI (sem chave, o agente responde só por regras).
4. **Confira.** Abra a URL do serviço. O cabeçalho mostra "Dados coletados em" e "Modelos
   atualizados em" com as datas da publicação.

## Painel atual na Vercel

A Vercel também pode executar o Streamlit atual como contêiner. O `Dockerfile.vercel` na raiz
instala `painel/requirements.txt`, inicia `painel/app.py` na porta 80 e o `vercel.json` seleciona
o runtime de contêiner com Fluid Compute. O `docker-compose.yml` continua sendo apenas para uso local.

Depois de publicar os marts no PostgreSQL da nuvem pelo passo 2 acima:

1. Importe este repositório como um novo projeto na Vercel, com **Root Directory** na raiz do
   repositório e **Framework Preset: Container**. O arquivo `Dockerfile.vercel` é detectado
   automaticamente. Também é possível usar `vercel deploy` na raiz após autenticar a CLI.
2. Em **Settings → Environment Variables**, configure `DATABASE_URL` com a URL do usuário
   `painel_leitura` (nunca a URL do dono), `DB_SSLMODE=require` e, se desejar o agente com LLM,
   `AGENTE_PROVEDOR=openai` e `OPENAI_API_KEY`. Defina essas variáveis para Production e Preview
   se quiser testar as prévias com dados. Não coloque senhas em `vercel.json` nem no Git.
3. Faça o deploy e abra a URL gerada. Confirme `/_stcore/health`, carregue a página inicial e
   interaja com um filtro ou uma página: o health check sozinho não confirma a conexão WebSocket
   nem a leitura do banco. A Vercel roteia o contêiner para a porta 80, usada pelo Dockerfile.

O projeto foi publicado em https://mandato-aberto-painel.vercel.app. Para atualizar após uma mudança
local, execute `vercel deploy --prod` na raiz do repositório com a CLI autenticada e vinculada ao
projeto. A integração automática com o GitHub ainda não foi configurada.

O [runtime de contêineres](https://vercel.com/kb/guide/docker) e o suporte a
[WebSockets](https://vercel.com/kb/guide/do-vercel-serverless-functions-support-websocket-connections)
estão em beta. No plano Hobby, cada conexão WebSocket tem duração máxima de 300 segundos. Uma
reconexão pode iniciar uma nova sessão do Streamlit e perder filtros e histórico do chat. O estado
local do disjuntor também pode sumir quando a instância é encerrada ou substituída.

## Configuração do painel

| Variável | Uso |
|---|---|
| `DATABASE_URL` | URL do Postgres. Quando definida, substitui `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` e `DB_PASSWORD` |
| `DB_SSLMODE` | `require` na nuvem; vazio localmente |
| `PORT` | Porta do Streamlit; as plataformas definem sozinhas (padrão `8501`) |
| `AGENTE_PROVEDOR`, `OPENAI_API_KEY`, `AGENTE_MODELO_OPENAI`, `ANTHROPIC_API_KEY`, `AGENTE_MODELO` | Provedor e modelo do agente ([Agente](./agente.mdx)) |
| `AGENTE_FUSO` | Fuso da reabertura do agente quando acabam os créditos |

A imagem tem `HEALTHCHECK` em `/_stcore/health`, o mesmo caminho que o `render.yaml` declara.

## Limites conhecidos

- **Dados defasados.** A nuvem mostra o que foi publicado por último. Publicar faz parte do ciclo:
  `make ingestion && make agenda-comissoes && make models && make publicar-marts`.
- **Disco efêmero.** O estado do disjuntor do agente e o limite global de perguntas por hora ficam
  no contêiner e zeram quando ele dorme ou reinicia (ver [Agente](./agente.mdx#sem-créditos-na-api)).
- **Uma instância.** O plano gratuito roda uma instância; com mais de uma, cada uma tem o próprio
  limite de perguntas.
- **Validação na nuvem.** Em 07/12/2026, o banco Neon recebeu 23 tabelas de marts; o usuário
  `painel_leitura` consultou 21.455 despesas em modo somente leitura. O domínio Vercel respondeu
  HTTP 200, o health check retornou `ok` e uma sessão WebSocket recebeu mensagens iniciais do
  Streamlit com o título do painel, sem erro de banco. A imagem local, usando a mesma URL de leitura,
  executou consultas do painel com sucesso. A navegação visual completa no navegador ainda não foi
  verificada.
