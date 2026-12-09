// @ts-check
// Docusaurus configuration for the supachunk documentation site,
// deployed to GitHub Pages at https://jeff-vincent.github.io/span-aware-chunk-enhancer/

import {themes as prismThemes} from 'prism-react-renderer';

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'supachunk',
  tagline:
    'Span-tracked RAG preprocessing: stable chunk identity, exact positions, stitched and labelled context.',
  favicon: 'img/favicon.ico',

  future: {
    v4: true,
  },

  url: 'https://jeff-vincent.github.io',
  baseUrl: '/span-aware-chunk-enhancer/',

  organizationName: 'jeff-vincent',
  projectName: 'span-aware-chunk-enhancer',
  trailingSlash: false,

  onBrokenLinks: 'throw',
  markdown: {
    hooks: {
      onBrokenMarkdownLinks: 'throw',
    },
  },

  i18n: {
    defaultLocale: 'en',
    locales: ['en'],
  },

  presets: [
    [
      'classic',
      /** @type {import('@docusaurus/preset-classic').Options} */
      ({
        docs: {
          routeBasePath: '/', // docs-only site
          sidebarPath: './sidebars.js',
          editUrl:
            'https://github.com/jeff-vincent/span-aware-chunk-enhancer/tree/main/website/',
        },
        blog: false,
        pages: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      }),
    ],
  ],

  themeConfig:
    /** @type {import('@docusaurus/preset-classic').ThemeConfig} */
    ({
      colorMode: {
        respectPrefersColorScheme: true,
      },
      navbar: {
        title: 'supachunk',
        items: [
          {
            type: 'docSidebar',
            sidebarId: 'docs',
            position: 'left',
            label: 'Docs',
          },
          {
            href: 'https://github.com/jeff-vincent/span-aware-chunk-enhancer',
            label: 'GitHub',
            position: 'right',
          },
          {
            href: 'https://pypi.org/project/supachunk/',
            label: 'PyPI',
            position: 'right',
          },
        ],
      },
      footer: {
        style: 'dark',
        links: [
          {
            title: 'Docs',
            items: [
              {label: 'Introduction', to: '/'},
              {label: 'Quickstart', to: '/quickstart'},
              {label: 'API Reference', to: '/api/overview'},
            ],
          },
          {
            title: 'Project',
            items: [
              {
                label: 'GitHub',
                href: 'https://github.com/jeff-vincent/span-aware-chunk-enhancer',
              },
              {
                label: 'Issues',
                href: 'https://github.com/jeff-vincent/span-aware-chunk-enhancer/issues',
              },
              {label: 'PyPI', href: 'https://pypi.org/project/supachunk/'},
            ],
          },
        ],
        copyright: `Copyright © ${new Date().getFullYear()} Jeff Vincent. MIT licensed. Built with Docusaurus.`,
      },
      prism: {
        theme: prismThemes.github,
        darkTheme: prismThemes.dracula,
        additionalLanguages: ['bash', 'json'],
      },
    }),
};

export default config;
