
import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';

// This runs in Node.js - Don't use client-side code here (browser APIs, JSX...)

const config: Config = {
  title: 'Mandato Aberto',
  tagline: 'Dados públicos. Mais clareza.',
  favicon: 'img/inflow.svg',

  future: {
    v4: true, // Improve compatibility with the upcoming Docusaurus v4
  },

  // Set the production url of your site here
  url: 'https://DaniloNavesS.github.io',
  // Set the /<baseUrl>/ pathname under which your site is served
  // For GitHub pages deployment, it is often '/<projectName>/'
  baseUrl: process.env.DOCUSAURUS_BASE_URL ?? '/mandato-aberto/',

  // GitHub pages deployment config.
  // If you aren't using GitHub pages, you don't need these.
  organizationName: 'DaniloNavesS', // Usually your GitHub org/user name.
  projectName: 'mandato-aberto', // Usually your repo name.

  onBrokenLinks: 'throw',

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
          editUrl: 'https://github.com/DaniloNavesS/mandato-aberto/tree/main/',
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
      items: [
        {type: 'docSidebar', sidebarId: 'plataforma', label: 'Plataforma', position: 'right'},
        {type: 'docSidebar', sidebarId: 'decisoes', label: 'Decisões (ADR)', position: 'right'},
        {type: 'docSidebar', sidebarId: 'squad', label: 'Squad', position: 'right'},
        {href: 'https://github.com/DaniloNavesS/mandato-aberto', label: 'GitHub', position: 'right'},
      ],
    },
    footer: {
      style: 'light',
      copyright: `© ${new Date().getFullYear()} Mandato Aberto · Projeto acadêmico de Banco de Dados`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
