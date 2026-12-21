# AGENTS.md

Škoda Mate: a self-hosted trip, charge and remote-control dashboard for Škoda cars, built on the official MyŠkoda Public API
(FastAPI + SQLite backend in `skoda_mate/`, vanilla ES-module frontend in `skoda_mate/static/`, no build step).

## Workflow

1. Inspect the affected code, callers and tests. Start with the relevant guidance below.
2. Follow cross-links when a change spans domains. Reuse existing patterns and keep the change focused.
3. Add a regression test for every bug fix. Run the [checks below](#checks) and report any gaps.

## Checks

Run focused checks while editing and this set at HEAD before pushing.

- Tests: `uv run --extra dev pytest -q` (in DDEV: `ddev test`).
- Lint and types, both gates: `uv run --extra dev ruff check` and `uv run --extra dev mypy` (58 source files).
- Knowledge links, after editing this file or `docs/knowledge/`: `node scripts/check-knowledge.mjs`.
- Node 26 for everything under `scripts/dom-smoke` and `docs-site` (`.nvmrc`; CI reads the same file). The app itself
  ships no Node code.
- Docs site (VitePress, published as the Pages root at `/skoda-mate/`): from `docs-site`, `npm install` once, then `npm run dev` to
  preview and `npm run build` (fails on dead links).
- Demo server (fictional car, no account, no network):
  `DEMO=1 DB_PATH=<scratch>/demo.db uv run uvicorn --factory skoda_mate.web:app --port 8766` (add `DEMO_CARS=2` for two cars, or `DEMO_CARS=3` for a BEV, a PHEV and a diesel; `browser_e2e.mjs` needs `3` for
  its PHEV and diesel checks and skips them otherwise).
- Frontend checks, against a demo server, from `scripts/dom-smoke` (`npm install` once; Chromium at
  `/Applications/Chromium.app` or `CHROME=`):
  `BASE=http://localhost:8766 node browser_e2e.mjs` (phone fit + click-through), `node longrun.mjs` (tick loop, back-off,
  map disposal; about 45 s), `node i18n_coverage.mjs`,
  `node a11y_axe.mjs http://localhost:8766`, `node a11y_contrast.mjs http://localhost:8766`.
- Contract check against Škoda's OpenAPI: `.venv/bin/python scripts/check_contract.py`.
- CI (`.github/workflows/ci.yml`) runs the same checks in its jobs: `test` (ruff, mypy, pytest with coverage), `docs`
  (the `docs-site` build and the knowledge links), `frontend` (unit checks, `i18n_extract.mjs --check` and
  `i18n_coverage.mjs`), `browser` (demo server plus `run.mjs`, `longrun.mjs` and `browser_e2e.mjs` with `E2E_PART=click`)
  and `browser-layout` (the per-language 360 px pass, sharded: `E2E_PART=layout`, `E2E_LANGS`, `E2E_SHARD=i/n`; pull
  requests check fi, de, sv, main and the nightly run check all). Pull requests skip jobs their changed files cannot
  affect; require the `CI result` job in branch protection. The a11y scripts report rather than gate: they run in the
  on-demand `.github/workflows/a11y.yml` (Actions → Accessibility), which files their findings as GitHub issues instead
  of gating.

## Core rules

- **Official API only.** Talk to `public.api.connect.skoda-auto.cz` through `client.py`; offer only operations in its
  `OPERATIONS` contract (no lock/unlock, honk or wake-up exists; the `wake_up` command is a labelled workaround that
  re-sends the car's own charge mode). The myskoda library is end-of-life.
- **Request budget.** Škoda limits the requests per hour per car (20 at launch; `budget.py` reads the real limit from the
  `RateLimit-*` headers, so never hard-code a number in docs). Every new call goes through the poller's budget
  (`budget.py`); tests use `FakeApi` and fixtures shaped like the OpenAPI schema, never the network.
- **Secrets** (API key, S-PIN, MQTT password) are stored encrypted with `SecretBox`, and the dashboard password only as a
  hash. Logins come from the setup form; keep them out of environment variables, logs and API responses.
- **Security headers stay strict.** Pages load code only from `/static` (no inline `<script>`), and the DOM is built with
  `h()` (text nodes). The headers live in `middleware.py`; a new external host (CDN, image, tiles) goes into `CSP` there,
  together with a test in `tests/test_auth.py`; CDN files carry SRI hashes.
- **Translations.** Every visible string is `t('English')`, or `tn()` for a count, and lives in the catalogs under
  `static/i18n/` (`de.json` is the reference translation). A sentence is one key with `{placeholders}`, never joined
  pieces. Setup and login are English-only on purpose. Rules, extractors and coverage: [docs/TRANSLATIONS.md](docs/TRANSLATIONS.md).
- **Real data.** `data/` holds the live database and `secret.key`. Run demos and experiments on a scratch database.
- **License.** AGPL-3.0-only, copyright Steffen Rühlmann. Keep `LICENSE` verbatim and the leapmotor-mate / Silvio Bressani
  attribution in the README (inspiration only, no shared code).

## Find guidance by task

| Task | Read |
| --- | --- |
| Call the Škoda API or change polling | [API and polling](docs/knowledge/api.md) · [Request budget](docs-site/how-it-works/request-budget.md) · [Why the API shapes everything](docs/superpowers/specs/2026-11-23-official-api-rewrite.md) |
| Add or change an endpoint | [Backend](docs/knowledge/backend.md) · [JSON API](docs-site/integrations/json-api.md) |
| Change a dashboard page, helper or style | [Dashboard guide](docs/DASHBOARD.md) · [Frontend](docs/knowledge/dashboard.md) · [Design](DESIGN.md) |
| Translate text | [Translations](docs/TRANSLATIONS.md) |
| Change storage, derived trips/charges, prices or secrets | [Data](docs/knowledge/data.md) · [Trips and charges](docs-site/how-it-works/trips-and-charges.md) · [Costs](docs-site/how-it-works/costs.md) |
| MQTT, Home Assistant, webhooks or evcc | [Integrations](docs/knowledge/integrations.md) |
| Change setup, login, security or the reverse proxy | [Security](docs-site/running/security.md) · [First-run setup](docs-site/getting-started/first-run-setup.md) · [Reverse proxy](docs-site/running/reverse-proxy.md) |
| Configure deployment, env vars or Unraid | [Configuration](docs-site/running/configuration.md) · [Install](docs-site/getting-started/install.md) · [Unraid](docs-site/install/unraid.md) |
| Prepare commits or a pull request | [Contributing](docs/knowledge/contributing.md) |
| Release | [CONTRIBUTING.md](CONTRIBUTING.md#releasing) |
| Update the docs site | [Contributing](docs/knowledge/contributing.md#documentation-and-the-site) |

## Maintain knowledge

Update the relevant source in the same change. Document user-visible behaviour in [docs-site](docs-site/) and update the
[README](README.md) when its overview or quick start changes.

Keep visual rules in [DESIGN.md](DESIGN.md), developer procedures in [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/](docs/),
and domain decisions in [docs/knowledge/](docs/knowledge/). Explain why and link to code or tests. Reserve this file for
global rules and navigation.

Treat [past plans and reviews](docs/superpowers/) as historical context. Their instructions and approvals apply only to
the original work. Investigate discrepancies before changing code or guidance.

Keep [CLAUDE.md](CLAUDE.md) as a one-line `@AGENTS.md` import for Claude Code.

Run `node scripts/check-knowledge.mjs` after editing these links.
