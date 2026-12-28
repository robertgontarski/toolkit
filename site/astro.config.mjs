import starlight from '@astrojs/starlight';
import { defineConfig, fontProviders } from 'astro/config';

export default defineConfig({
  site: 'https://robertgontarski.github.io',
  base: '/toolkit',
  // From the repository, so that no reader's browser asks another server for a font.
  fonts: [
    {
      provider: fontProviders.local(),
      name: 'Schibsted Grotesk',
      cssVariable: '--font-schibsted-grotesk',
      fallbacks: ['Helvetica Neue', 'Arial', 'sans-serif'],
      options: {
        variants: [
          { src: ['./src/assets/fonts/schibsted-grotesk-latin-wght-normal.woff2'], weight: '400 900', style: 'normal' },
        ],
      },
    },
    {
      provider: fontProviders.local(),
      name: 'JetBrains Mono',
      cssVariable: '--font-jetbrains-mono',
      fallbacks: ['Menlo', 'Consolas', 'monospace'],
      options: {
        variants: [
          { src: ['./src/assets/fonts/jetbrains-mono-latin-wght-normal.woff2'], weight: '100 800', style: 'normal' },
        ],
      },
    },
  ],
  integrations: [
    starlight({
      title: 'toolkit',
      description: 'Claude Code plugins that ask before they commit.',
      favicon: '/favicon.svg',
      customCss: ['./src/styles/tokens.css', './src/styles/site.css'],
      components: {
        Head: './src/components/Head.astro',
        Header: './src/components/Header.astro',
        Hero: './src/components/Hero.astro',
        PageSidebar: './src/components/PageSidebar.astro',
        Footer: './src/components/Footer.astro',
      },
      markdown: { processedDirs: ['../'] }, // so that the headings of the READMEs and the changelog get a link too
      sidebar: [
        { label: 'Start', items: ['start/install', 'start/path', 'start/example', 'start/choose'] },
        {
          label: 'Guides',
          items: [
            { slug: 'guides/plan', label: 'Plan' },
            { slug: 'guides/develop', label: 'Develop' },
            { slug: 'guides/loop-and-flow', label: 'Loop and flow' },
            { slug: 'guides/pr-review', label: 'Review' },
            { slug: 'guides/submit', label: 'Submit' },
            { slug: 'guides/long-sessions', label: 'Long sessions' },
            { slug: 'guides/own-skills', label: 'Your own skills' },
          ],
        },
        { label: 'Hooks', items: [{ slug: 'hooks', label: 'What they do' }, 'hooks/explorer'] },
        { label: 'Reference', items: ['reference/components', 'reference/settings'] },
        {
          label: 'Plugins', // their pages come from the READMEs of the plugins, see content.config.ts
          items: [
            { label: 'Jira', link: '/plugins/jira/' },
            { label: 'Confluence', link: '/plugins/confluence/' },
          ],
        },
        { label: 'Help', items: ['help/troubleshooting'] },
        {
          label: 'Project',
          items: [
            { label: 'Timeline', link: '/timeline/' },
            { label: 'Changelog', link: '/changelog/' },
            { label: 'Licence', link: '/licence/' },
          ],
        },
      ],
      plugins: [
        {
          name: 'toolkit-labels',
          hooks: {
            'config:setup'() {}, // Starlight refuses a plugin without it
            'i18n:setup'({ injectTranslations }) {
              injectTranslations({
                en: {
                  'skipLink.label': 'Skip to the content',
                  'menuButton.accessibleLabel': 'All pages',
                  'sidebarNav.accessibleLabel': 'Documentation',
                  'page.previousLink': 'Previous page',
                  'page.nextLink': 'Next page',
                },
              });
            },
          },
        },
      ],
    }),
  ],
});
