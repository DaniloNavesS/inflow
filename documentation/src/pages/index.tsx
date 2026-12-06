import type {ReactNode} from 'react';
import useBaseUrl from '@docusaurus/useBaseUrl';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import Layout from '@theme/Layout';
import Heading from '@theme/Heading';
import styles from './index.module.css';

// Resposta real do assistente (modo de regras) à pergunta abaixo, conferida em 06/12/2026.
const PERGUNTA = 'O que é a média dos pares?';
const RESPOSTA =
  'Média do gasto dos outros senadores do mesmo partido (ou da mesma UF) na mesma competência, considerando só quem estava em exercício e teve lançamentos no mês. O próprio senador fica fora.';

const etapas = [
  {n: '01', titulo: 'Coletamos do Senado', texto: 'Os gastos da cota parlamentar vêm direto do portal de dados abertos do Senado Federal.'},
  {n: '02', titulo: 'Organizamos e conferimos', texto: 'Cada lançamento é organizado por senador, mês e categoria, e conferido contra a fonte.'},
  {n: '03', titulo: 'Comparamos com os pares', texto: 'O gasto de cada mês é posto ao lado da média dos colegas do mesmo partido e da mesma UF.'},
  {n: '04', titulo: 'Você explora', texto: 'No painel, com filtros e gráficos, ou perguntando ao assistente em linguagem natural.'},
];

const recursos = [
  {titulo: 'Gastos comparados aos pares', texto: 'O gasto mensal de cada senador ao lado da média dos colegas de partido e de UF, com filtros por ano, partido, UF, senador e categoria.', aba: '', acao: 'Abrir os gastos'},
  {titulo: 'Assistente de perguntas', texto: 'Pergunte em linguagem natural e receba a resposta com os dados usados e o caminho até ela.', aba: 'assistente', acao: 'Fazer uma pergunta'},
  {titulo: 'O que merece atenção primeiro', texto: 'Os meses em que o gasto ficou 50% ou mais acima dos pares de partido e UF, para priorizar a verificação.', aba: '', acao: 'Ver a fila de verificação'},
  {titulo: 'Atuação além dos gastos', texto: 'Comissões que cada senador integra, tamanho do gabinete e presenças registradas no Diário do Senado.', aba: 'comissoes', acao: 'Ver a atuação'},
];

const garantias = [
  'Responde só com os números que a plataforma já calcula.',
  'Confere a resposta antes de mostrar e explica como chegou nela.',
  'Não acusa ninguém, não opina sobre política e não fornece dados pessoais.',
];

const principios = [
  {titulo: 'Fonte oficial', texto: 'Todos os números vêm dos dados abertos do Senado Federal.'},
  {titulo: 'Data à vista', texto: 'O painel mostra quando os dados foram coletados e atualizados.'},
  {titulo: 'Indicador, não acusação', texto: 'Estar acima da média dos pares prioriza a verificação. Não indica irregularidade.'},
  {titulo: 'Linguagem clara', texto: 'Cada número vem com o que ele significa e o que ele não significa.'},
];

function usePainel() {
  const {siteConfig} = useDocusaurusContext();
  const base = String(siteConfig.customFields?.painelUrl ?? 'http://localhost:8501').replace(/\/$/, '');
  return (aba = '') => (aba ? `${base}/?aba=${aba}` : `${base}/`);
}

function Previa(): ReactNode {
  return (
    <div className={styles.previa} aria-label="Exemplo de conversa com o assistente">
      <div className={styles.previaTopo}>
        <img src={useBaseUrl('/img/marca/mascote.svg')} alt="" width={28} height={28} />
        <div>
          <strong>Assistente do Mandato Aberto</strong>
          <span>Responde com os dados da plataforma</span>
        </div>
      </div>
      <div className={styles.previaCorpo}>
        <p className={styles.bolhaUsuario}>{PERGUNTA}</p>
        <div className={styles.bolhaAssistente}>
          <img src={useBaseUrl('/img/marca/mascote-respondeu.svg')} alt="" width={30} height={30} />
          <div>
            <p><strong>Média dos pares:</strong> {RESPOSTA}</p>
            <span className={styles.checagem}>✓ Checagens aprovadas</span>
          </div>
        </div>
      </div>
      <div className={styles.previaEntrada}>
        <span>Pergunte sobre os gastos da CEAPS…</span>
        <i aria-hidden="true">↑</i>
      </div>
    </div>
  );
}

export default function Home(): ReactNode {
  const painel = usePainel();
  return (
    <Layout
      title="Gasto parlamentar com contexto"
      description="Compare o gasto de cada senador com os colegas de partido e UF, explore o painel e pergunte ao assistente do Mandato Aberto.">
      <main className={styles.home}>
        <header className={styles.hero}>
          <div className={styles.heroGrade}>
            <div className={styles.heroTexto}>
              <span className={styles.sobrelinha}>Dados abertos do Senado Federal</span>
              <Heading as="h1">
                Cada gasto da cota parlamentar, <span>lido ao lado dos pares.</span>
              </Heading>
              <p className={styles.subtitulo}>
                Veja quanto cada senador gastou com a cota parlamentar (CEAPS), mês a mês, comparado à média dos
                colegas do mesmo partido e da mesma UF. Explore o painel ou pergunte ao assistente.
              </p>
              <div className={styles.acoes}>
                <a className={styles.botaoPrimario} href={painel()}>
                  Abrir o painel <span aria-hidden="true">→</span>
                </a>
                <a className={styles.botaoSecundario} href={painel('assistente')}>
                  Perguntar ao assistente
                </a>
              </div>
              <p className={styles.nota}>Um indicador para priorizar a verificação. Nunca uma acusação.</p>
            </div>
            <Previa />
          </div>
        </header>

        <section className={styles.secao} aria-labelledby="como-funciona">
          <div className={styles.cabecalho}>
            <span className={styles.rotulo}>Como funciona</span>
            <Heading as="h2" id="como-funciona">Do portal do Senado até a sua pergunta.</Heading>
          </div>
          <ol className={styles.etapas}>
            {etapas.map((e) => (
              <li key={e.n} className={styles.etapa}>
                <span className={styles.numero}>{e.n}</span>
                <strong>{e.titulo}</strong>
                <p>{e.texto}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className={styles.secao} aria-labelledby="recursos">
          <div className={styles.cabecalho}>
            <span className={styles.rotulo}>O que você encontra</span>
            <Heading as="h2" id="recursos">Tudo o que o dado público mostra, num só lugar.</Heading>
          </div>
          <div className={styles.recursos}>
            {recursos.map((r) => (
              <a key={r.titulo} href={painel(r.aba)} className={styles.recurso}>
                <Heading as="h3">{r.titulo}</Heading>
                <p>{r.texto}</p>
                <span className={styles.link}>{r.acao} <span aria-hidden="true">→</span></span>
              </a>
            ))}
          </div>
        </section>

        <section className={styles.assistente} aria-labelledby="assistente">
          <div className={styles.assistenteArte}>
            <img src={useBaseUrl('/img/marca/mascote.svg')} alt="Mascote do assistente: um pequeno robô azul" width={168} height={168} />
          </div>
          <div className={styles.assistenteTexto}>
            <span className={styles.rotulo}>Assistente</span>
            <Heading as="h2" id="assistente">Pergunte do seu jeito.</Heading>
            <p>“Como o gasto do meu senador se compara aos colegas?” O assistente entende a pergunta e responde com os dados da plataforma.</p>
            <ul>
              {garantias.map((g) => <li key={g}>{g}</li>)}
            </ul>
            <a className={styles.link} href={painel('assistente')}>Conversar com o assistente <span aria-hidden="true">→</span></a>
          </div>
        </section>

        <section className={styles.secao} aria-labelledby="principios">
          <div className={styles.cabecalho}>
            <span className={styles.rotulo}>Por que confiar</span>
            <Heading as="h2" id="principios">Transparência também no método.</Heading>
          </div>
          <div className={styles.principios}>
            {principios.map((p) => (
              <div key={p.titulo}>
                <strong>{p.titulo}</strong>
                <p>{p.texto}</p>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.chamada} aria-labelledby="comecar">
          <div>
            <Heading as="h2" id="comecar">Acompanhe quem representa você.</Heading>
            <p>Escolha um senador, um partido ou uma UF e veja como os gastos se comparam aos dos colegas.</p>
          </div>
          <div className={styles.acoes}>
            <a className={styles.botaoClaro} href={painel()}>Abrir o painel</a>
            <a className={styles.botaoContorno} href={painel('assistente')}>Perguntar ao assistente</a>
          </div>
        </section>
      </main>
    </Layout>
  );
}
