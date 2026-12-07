"""Privacidade e LGPD: que dados o painel mostra, de onde vêm, o que acontece com o que o usuário faz."""
import streamlit as st

import comum
import ui

coleta, modelos = comum.datas()
ui.pagina("Privacidade e LGPD",
          "Como o Mandato Aberto trata os dados que mostra e o que acontece com o que você faz aqui.",
          meta=f"Política vigente para a versão do painel com dados coletados em {coleta}")

st.markdown("""
### Quem somos
O Mandato Aberto é um projeto acadêmico da disciplina de Banco de Dados 2 da Universidade de Brasília
(UnB). Não é um serviço do Senado Federal e não tem vínculo com partidos ou parlamentares. Dúvidas,
correções e pedidos sobre dados pessoais podem ser enviados pelas
[issues do repositório do projeto](https://github.com/DaniloNavesS/inflow/issues).

### De onde vêm os dados
Todos os números vêm dos **dados abertos do Senado Federal**: a Cota para o Exercício da Atividade
Parlamentar (CEAPS), as comissões e a agenda das comissões, os quantitativos de gabinete e o Diário
do Senado Federal. Nada é comprado de terceiros nem coletado de redes sociais. Um erro na origem só
pode ser corrigido pelo Senado; aqui, mostramos quando cada carga foi feita.

### Que dados pessoais aparecem
- **Senadores:** nome, partido, UF, gastos com a cota, comissões e estrutura de gabinete. São
  informações sobre o exercício de mandato público, divulgadas pelo próprio Senado por transparência.
- **Fornecedores pessoa física:** o Senado já publica o CPF mascarado (`***.123.456-**`). Na fila de
  verificação e no assistente, o nome dessas pessoas é **omitido**, porque não é necessário para
  priorizar a verificação (princípio da necessidade, LGPD art. 6º, III). Na lista geral de maiores
  fornecedores, o nome e o documento aparecem como o Senado publica; esse tratamento está em revisão na
  análise de LGPD do projeto.
- **Empresas (CNPJ):** dados de pessoa jurídica não são dados pessoais para a LGPD (art. 5º, I). A
  exceção é quando a razão social é o nome de uma pessoa, como em microempreendedores individuais
  (MEI); esse caso também está na análise de LGPD do projeto.
- **Servidores:** o painel mostra só quantitativos de pessoal, nunca nomes.

### Base legal
O tratamento usa dados tornados públicos pelo Senado, com a finalidade de dar transparência ao uso de
recursos públicos, em linha com a Lei de Acesso à Informação (Lei nº 12.527/2011) e com a LGPD
(Lei nº 13.709/2018, art. 7º, §§ 3º e 4º), que permite tratar dados de acesso público respeitando a
finalidade, a boa-fé e o interesse público que justificaram a sua divulgação. **Dado público não deixa
de ser protegido**: por isso mostramos só o necessário para a finalidade e não cruzamos esses dados com
outras fontes para criar perfis de pessoas.

### O que acontece com o que você faz aqui
- **Sem cadastro e sem login.** O painel não pede nome, e-mail nem qualquer dado seu.
- **Sem rastreamento.** Não usamos cookies de publicidade nem ferramentas de análise; a coleta de
  estatísticas de uso do Streamlit está desligada.
- **Preferência de tema.** A escolha entre claro e escuro fica salva só no seu navegador
  (armazenamento local), e você pode apagá-la limpando os dados do site.
- **Perguntas ao assistente.** Quando há uma chave de API configurada, a pergunta e os dados públicos
  usados na resposta são enviados ao provedor do modelo (OpenAI ou Anthropic) para gerar o texto. Na
  OpenAI, as chamadas são feitas com `store=False`, para que a conversa não seja guardada pelo
  provedor. O registro do painel guarda só um código (hash) da pergunta, o tamanho e o resultado das
  checagens, não o texto. **Não escreva dados pessoais nas perguntas.**

### Sobre a inteligência artificial
O assistente e os resumos de pauta usam inteligência artificial. **A IA pode cometer erros**: omitir
itens, interpretar mal um resultado ou redigir algo impreciso. Por isso o assistente responde só com os
dados da plataforma, confere cada resposta antes de mostrar e indica as fontes, e os resumos de pauta
trazem os links dos documentos oficiais do Senado. Na dúvida, vale sempre o documento oficial. Estar
acima da média dos pares é um indicador para priorizar a verificação, **não indica irregularidade**.

### Retenção e seus direitos
Os dados públicos são atualizados a cada carga; o histórico bruto das respostas das APIs do Senado é
guardado para rastrear a origem de cada número, e o prazo de retenção e descarte está em definição na
análise de LGPD do projeto. Você pode pedir informação, correção ou revisão de um dado pessoal (LGPD,
art. 18) pelas issues do repositório. Quando o dado vier errado da origem, indicaremos como pedir a
correção ao Senado.
""")

ui.rodape(coleta, modelos)
