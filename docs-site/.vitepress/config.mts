import { defineConfig } from 'vitepress'
import { withMermaid } from 'vitepress-plugin-mermaid'

// The docs are the whole Pages site, served from https://steffenr.github.io/skoda-mate/.
// Old /docs/ addresses are redirect pages (scripts/docs_redirects.sh).

export default withMermaid(
  defineConfig({
    title: 'Škoda Mate',
    description:
      'Documentation for Škoda Mate, the self-hosted trip, charge and remote-control dashboard on the official MyŠkoda Public API.',
    lang: 'en',
    base: '/skoda-mate/',
    cleanUrls: true,
    lastUpdated: true,
    head: [['link', { rel: 'icon', href: '/skoda-mate/icon.svg', type: 'image/svg+xml' }]],
    themeConfig: {
      logo: '/icon.svg',
      // Sections follow the site map in docs/superpowers/specs/2026-12-18-docs-site-design.md.
      nav: [
        { text: 'Install', link: '/getting-started/install' },
        { text: 'How it works', link: '/how-it-works/official-api' },
        { text: 'Dashboard', link: '/dashboard/overview' },
        { text: 'Integrations', link: '/integrations/home-assistant' },
        { text: 'Help', link: '/help/faq' },
      ],
      sidebar: [
        {
          text: 'Getting started',
          items: [
            { text: 'Install', link: '/getting-started/install' },
            { text: 'Unraid', link: '/install/unraid' },
            { text: 'First-run setup', link: '/getting-started/first-run-setup' },
            { text: 'Recommended setup', link: '/getting-started/after-setup' },
            { text: 'Try the demo', link: '/getting-started/demo' },
            { text: 'Compared with leapmotor-mate', link: '/getting-started/feature-parity' },
          ],
        },
        {
          text: 'How Mate works',
          items: [
            { text: 'The official API', link: '/how-it-works/official-api' },
            { text: 'Request budget and polling', link: '/how-it-works/request-budget' },
            { text: 'Wake up car', link: '/how-it-works/wake-up' },
            { text: 'How trips and charges are derived', link: '/how-it-works/trips-and-charges' },
            { text: 'Costs and prices', link: '/how-it-works/costs' },
            { text: 'Places, prices and the map', link: '/how-it-works/places' },
            { text: 'Drivetrains', link: '/how-it-works/drivetrains' },
            { text: 'Several cars', link: '/how-it-works/several-cars' },
          ],
        },
        {
          text: 'Using the dashboard',
          // Same order as the dashboard's own sidebar (PAGES in skoda_mate/static/app.js).
          items: [
            { text: 'Overview', link: '/dashboard/overview' },
            { text: 'Trips', link: '/dashboard/trips' },
            { text: 'Charges', link: '/dashboard/charges' },
            { text: 'Prices', link: '/dashboard/prices' },
            { text: 'Battery', link: '/dashboard/battery' },
            { text: 'Fuel', link: '/dashboard/fuel' },
            { text: 'Control', link: '/dashboard/control' },
            { text: 'Statistics', link: '/dashboard/statistics' },
            { text: 'Map', link: '/dashboard/map' },
            { text: 'Places', link: '/how-it-works/places' },
            { text: 'Activity', link: '/dashboard/activity' },
            { text: 'Settings', link: '/dashboard/settings' },
            { text: 'System', link: '/dashboard/system' },
          ],
        },
        {
          text: 'Integrations',
          items: [
            { text: 'Home Assistant', link: '/integrations/home-assistant' },
            { text: 'Webhooks', link: '/integrations/webhooks' },
            { text: 'evcc', link: '/integrations/evcc' },
            { text: 'JSON API', link: '/integrations/json-api' },
          ],
        },
        {
          text: 'Running it',
          items: [
            { text: 'Configuration', link: '/running/configuration' },
            { text: 'Security', link: '/running/security' },
            { text: 'Reverse proxy', link: '/running/reverse-proxy' },
            { text: 'Backup and update', link: '/running/backup-and-update' },
          ],
        },
        {
          text: 'Help',
          items: [
            { text: 'FAQ', link: '/help/faq' },
            { text: 'Pitfalls', link: '/help/pitfalls' },
            { text: 'Troubleshooting', link: '/help/troubleshooting' },
            { text: 'Glossary', link: '/help/glossary' },
          ],
        },
        {
          text: 'About',
          items: [{ text: 'Thanks', link: '/about/thanks' }],
        },
      ],
      socialLinks: [
        { icon: 'github', link: 'https://github.com/steffenr/skoda-mate' },
        {
          icon: { svg: '<svg role="img" viewBox="0 0 32 32" xmlns="http://www.w3.org/2000/svg"><title>Buy me a coffee</title><path d="M9.197 0l-1.619 3.735h-2.407v3.359h0.921l0.943 5.975h-1.473l1.948 10.973 1.249-0.015 1.256 7.973h11.891l0.083-0.531 1.172-7.443 1.188 0.015 1.943-10.973h-1.407l0.937-5.975h1.011v-3.359h-2.557l-1.625-3.735zM9.901 1.073h12.057l1.025 2.375h-14.115zM6.235 4.803h19.525v1.228h-19.525zM6.839 14.136h18.183l-1.568 8.823-7.536-0.079-7.511 0.079z"/></svg>' },
          link: 'https://buymeacoffee.com/steffenr',
          ariaLabel: 'Buy me a coffee',
        },
      ],
      search: { provider: 'local' },
      editLink: {
        pattern: 'https://github.com/steffenr/skoda-mate/edit/main/docs-site/:path',
        text: 'Suggest a change on GitHub',
      },
      footer: {
        message: 'Released under the AGPL-3.0-only licence. Not affiliated with Škoda Auto.',
        copyright: '© 2026 Steffen Rühlmann',
      },
    },
    // A system font stack is available immediately, so labels are measured with the font they are drawn in
    // (the web font loads later and would leave clipped text).
    mermaid: { fontFamily: 'ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif', flowchart: { padding: 12 } },
    vite: {
      // Mermaid pulls in CommonJS-only packages (fastdom, dayjs, …). Without pre-bundling them the dev server
      // fails with "does not provide an export named 'default'", which stops the whole client app: no search,
      // no diagrams and a dead theme switch. The production build is not affected.
      optimizeDeps: { include: ['mermaid'] },
    },
  }),
)
