import starlight from '@astrojs/starlight';
import { defineConfig, fontProviders } from 'astro/config';
import { bookItems, bookSections } from './src/lib/book.ts';

/** A group of the book, which the sidebar leaves out while its chapter has no list in docs/. */
const book = (label, chapter) => {
  const items = bookItems(chapter);
  return items.length ? [{ label, items }] : [];
};

/** A chapter with tiles: a link to its page, then its sections. Sidebar.astro knows it by that first entry. */
const hub = (label, chapter, ...more) => {
  const sections = bookSections(chapter).map(({ title, items }) => ({
    label: title,
    items: items.map(({ label, link }) => ({ label, link })),
  }));
  return sections.length ? [{ label, items: [{ label, link: `/${chapter}/` }, ...more, ...sections] }] : [];
};

export default defineConfig({
  site: 'https://robertgontarski.github.io',
  base: '/toolkit',
  // Pages with a new name, whose old address installed plugins and bookmarks still ask for. Astro puts the base in front
  // of the old address only.
  redirects: {
    '/skills/jira/': '/toolkit/skills/issues/',
    '/skills/confluence/': '/toolkit/skills/pages/',
  },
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
        Sidebar: './src/components/Sidebar.astro',
        Footer: './src/components/Footer.astro',
      },
      markdown: { processedDirs: ['../'] }, // so that the headings of the READMEs and the changelog get a link too
      sidebar: [
        { label: 'Start', items: ['start/install', 'start/path', 'start/example', 'start/choose'] },
        ...book('How it works', 'how-it-works'),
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
        ...hub('Skills', 'skills'),
        ...hub('Agents', 'agents'),
        ...book('Workflows', 'workflows'),
        ...hub('Hooks', 'hooks', 'hooks/explorer'),
        ...book('MCP servers', 'servers'),
        { label: 'Reference', items: ['reference/components', 'reference/settings'] },
        {
          label: 'Plugins', // their pages come from the READMEs of the plugins, see content.config.ts
          items: [
            { label: 'Jira', link: '/plugins/jira/' },
            { label: 'Confluence', link: '/plugins/confluence/' },
            { label: 'Local models', link: '/plugins/local-models/' },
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
