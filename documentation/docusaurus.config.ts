
import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';

// This runs in Node.js - Don't use client-side code here (browser APIs, JSX...)

// Endereço do painel (Streamlit). No deploy, defina PAINEL_URL com a URL pública do painel.
const painelUrl = (process.env.PAINEL_URL ?? 'http://localhost:8501').replace(/\/$/, '');

const config: Config = {
  title: 'Mandato Aberto',
  tagline: 'Dados públicos. Mais clareza.',
  favicon: 'img/marca/marca.svg',

  stylesheets: [
    'https://fonts.googleapis.com/css2?family=Geist:wght@300..700&family=Geist+Mono:wght@400..600&display=swap',
  ],

  future: {
    v4: true, // Improve compatibility with the upcoming Docusaurus v4
  },

  // Set the production url of your site here
  url: 'https://DaniloNavesS.github.io',
  // Set the /<baseUrl>/ pathname under which your site is served
  // For GitHub pages deployment, it is often '/<projectName>/'
  baseUrl: process.env.DOCUSAURUS_BASE_URL ?? '/inflow/',

  // GitHub pages deployment config.
  // If you aren't using GitHub pages, you don't need these.
  organizationName: 'DaniloNavesS', // Usually your GitHub org/user name.
  projectName: 'inflow', // Usually your repo name.

  onBrokenLinks: 'throw',

  customFields: {painelUrl},

  // Even if you don't use internationalization, you can use this field to set
  // useful metadata like html lang. For example, if your site is Chinese, you
  // may want to replace "en" with "zh-Hans".
  i18n: {
    defaultLocale: 'pt-BR',
    locales: ['pt-BR'],
  },

  presets: [
    [
      'classic',
      {
        docs: {
          // Fonte única: a pasta docs/ na raiz do repositório (docs/adr, docs/diario...).
          path: '../docs',
          sidebarPath: './sidebars.ts',
          editUrl: 'https://github.com/DaniloNavesS/inflow/tree/main/',
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      } satisfies Preset.Options,
    ],
  ],

  themeConfig: {
    // Replace with your project's social card
    colorMode: {
      respectPrefersColorScheme: true,
    },
    navbar: {
      title: 'Mandato Aberto',
      logo: {alt: 'Mandato Aberto', src: 'img/marca/marca.svg'},
      items: [
        {href: `${painelUrl}/`, label: 'Painel', position: 'right', target: '_self'},
        {href: `${painelUrl}/?aba=assistente`, label: 'Assistente', position: 'right', target: '_self'},
      ],
    },
    footer: {
      style: 'dark',
      links: [
        {label: 'Painel', href: `${painelUrl}/`, target: '_self'},
        {label: 'Assistente', href: `${painelUrl}/?aba=assistente`, target: '_self'},
        {label: 'Dados abertos do Senado', href: 'https://www12.senado.leg.br/dados-abertos/conjuntos'},
      ],
      copyright: `© ${new Date().getFullYear()} Mandato Aberto · Dados públicos da cota parlamentar do Senado Federal`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
