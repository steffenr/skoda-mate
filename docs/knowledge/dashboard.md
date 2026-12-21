# Dashboard frontend

**Scope** — The vanilla ES-module dashboard: shell, pages, shared helpers, styling and translations.

**Related knowledge** — [Entry point](../../AGENTS.md) · [Dashboard developer guide](../DASHBOARD.md) · [Design system](../../DESIGN.md) · [Translations](../TRANSLATIONS.md) · [Backend](backend.md)

## Rules and decisions

### Shell and pages

- [DASHBOARD.md](../DASHBOARD.md) is the shell contract: `ctx`, the tick loop for tabs left open for days, map
  disposal and the data facts every page depends on. Read it before changing a page or anything in
  [static/lib/](../../skoda_mate/static/lib/).
- One route table: `PAGES` in [app.js](../../skoda_mate/static/app.js). A page is one entry plus
  `static/pages/<name>.js`; sidebar, router, nav highlight and preloading all derive from it. Never add a second list.
- A page module returns an optional cleanup function. Detail routes reuse a page module with a different pattern
  (`trips/:id` → `trip`).
- The car's profile gates pages (`requires`); a direct link to a hidden page renders "Not available for this car",
  never a 404.
- Visual rules (colour, type, spacing, components, motion, copy) are in [DESIGN.md](../../DESIGN.md).

### DOM and styles

- Build the DOM with `h()` from [dom.js](../../skoda_mate/static/lib/dom.js): text nodes only, no `innerHTML` ever.
  Names, addresses and notes come from outside, so escaping is not optional.
- Shared components go in [ui.js](../../skoda_mate/static/lib/ui.js) (`card`, `chip`, `table`, `modal`,
  `confirmDialog`, `toast`, …). Page rules stay in `pages-a.css` / `pages-b.css` next to their page; tokens and
  components in `style.css`.
- Mobile first (360 px), keyboard operable, visible focus, labels on inputs, colour never the only signal, reduced
  motion respected, light and dark from the CSS variables only, and empty/loading/error states for every fetch.
  Destructive actions ask first. [overview.js](../../skoda_mate/static/pages/overview.js) is the house style.

### Translations

- Every visible string is `t('English')`, or `tn()` for a count, with an entry in every offered catalog under
  [i18n/](../../skoda_mate/static/i18n/) ([de.json](../../skoda_mate/static/i18n/de.json) is the reference). A sentence
  is one key with `{placeholders}`, never joined pieces. A text that reaches `t()` through a variable is marked
  `N_('English')`.
- Nav labels are `label:` entries in `PAGES`.
- Setup and login are English-only on purpose.
- After a change run [i18n_extract.mjs](../../scripts/dom-smoke/i18n_extract.mjs),
  [scripts/i18n_backend.py](../../scripts/i18n_backend.py) and [i18n_coverage.mjs](../../scripts/dom-smoke/i18n_coverage.mjs).
  The full rules are in [TRANSLATIONS.md](../TRANSLATIONS.md).

## Pitfalls

- A page still loading when the user moves on cannot register a tick handler; the router also closes its dialogs.
- A Leaflet map keeps listening to window resizes until `map.remove()`; let the router dispose it.
- A late answer for another car or tab must be ignored; keep the sequence numbers the pages use.
- Translating a piece and joining it into another sentence breaks grammar in other languages.
- A missing field is unknown, not zero; render "–"/"unknown" instead of a made-up value.

## Verification

From [scripts/dom-smoke](../../scripts/dom-smoke/) (Node 26, one `npm ci`), against the demo server: `node run.mjs`
renders every route in jsdom, `node longrun.mjs` checks the tick loop and map disposal,
`BASE=http://localhost:8766 node browser_e2e.mjs` checks phone fit and click-through, and `node a11y_axe.mjs` /
`node a11y_contrast.mjs` report accessibility findings. Translation checks: `node i18n_extract.mjs --check`,
`node i18n_coverage.mjs`, plus `scripts/i18n_backend.py` for the backend keys (see [TRANSLATIONS.md](../TRANSLATIONS.md)).
