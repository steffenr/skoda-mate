# AGENTS.md

Škoda Mate: a self-hosted trip, charge and remote-control dashboard for Škoda cars, built on the official MyŠkoda Public API
(FastAPI + SQLite backend in `skoda_mate/`, vanilla ES-module frontend in `skoda_mate/static/`, no build step).

## Read before changing

- Any dashboard page or `static/lib/` code: [docs/DASHBOARD.md](docs/DASHBOARD.md) (shell contract, helpers, data facts).
- Anything visual (colour, type, spacing, components, motion, copy): [DESIGN.md](DESIGN.md).
- MQTT / Home Assistant: [docs/HOME-ASSISTANT.md](docs/HOME-ASSISTANT.md).
- evcc (solar vs grid charging, optional module): [docs/EVCC.md](docs/EVCC.md).
- Why the API shapes everything: `docs/superpowers/specs/2026-11-23-official-api-rewrite.md`.

## Commands

- Tests: `uv run --extra dev pytest -q` (in DDEV: `ddev test`). Keep the suite green; every fix gets a test.
- Lint and types, both gates: `uv run --extra dev ruff check` and `uv run --extra dev mypy` (53 source files).
- Node 26 for everything under `scripts/dom-smoke` (`.nvmrc`; CI reads the same file). The app itself ships no Node code.
- Demo server (fictional car, no account, no network):
  `DEMO=1 DB_PATH=<scratch>/demo.db uv run uvicorn --factory skoda_mate.web:app --port 8766` (add `DEMO_CARS=2` for two cars, or `DEMO_CARS=3` for a BEV, a PHEV and a diesel; `browser_e2e.mjs` needs `3` for
  its PHEV and diesel checks and skips them otherwise).
- Frontend checks, against a demo server, from `scripts/dom-smoke` (`npm install` once; Chromium at
  `/Applications/Chromium.app` or `CHROME=`):
  `BASE=http://localhost:8766 node browser_e2e.mjs` (phone fit + click-through), `node longrun.mjs` (tick loop, back-off,
  map disposal; about 45 s), `node i18n_coverage.mjs`,
  `node a11y_axe.mjs http://localhost:8766`, `node a11y_contrast.mjs http://localhost:8766`.
- Contract check against Škoda's OpenAPI: `.venv/bin/python scripts/check_contract.py`.
- CI (`.github/workflows/ci.yml`) runs the same four things: `test` (ruff, mypy, pytest with coverage), `frontend`
  (unit checks, `i18n_extract.mjs --check` and `i18n_coverage.mjs`), `browser` (demo server plus `run.mjs`, `longrun.mjs` and
  `browser_e2e.mjs` with `E2E_PART=click`) and `browser-layout` (the per-language 360 px pass, sharded: `E2E_PART=layout`,
  `E2E_LANGS`, `E2E_SHARD=i/n`; pull requests check fi, de, sv, main and the nightly run check all). Pull requests skip jobs
  their changed files cannot affect; require the `CI result` job in branch protection. The a11y scripts report rather than gate: they run in the on-demand
  `.github/workflows/a11y.yml` (Actions → Accessibility), which files their findings as
  GitHub issues instead of gating.

## Commits

- **One logical change per commit.** Never land a whole feature as one big commit: split it into the pieces a reviewer
  reads separately — API contract and plumbing, command rules, web UI, demo data, translations, docs. A change that
  touches several of these is several commits, not one.
- **Stage by path** (`git add <paths>`, then `git diff --staged`). Never `git add -A` or `git commit -a`: unrelated
  files, generated data and formatting-only edits must not ride along.
- **Subject is `type(scope): imperative summary`** (for example `feat(api): map setChargingCurrent (API 1.3.0)`), at
  most about 72 characters. The body says what changed and why, names the user-visible effect and mentions the API
  version, issue or migration when that matters.
- **No `wip`, `more` or "fix review" commits.** Amend, rebase or split before pushing; keep the history a reader can
  follow.
- **Tests belong with the change they prove** (or in a directly following commit named for them); docs may be their own
  commit when they cover several changes. Run the gates at HEAD before pushing (`ruff`, `mypy`, `pytest`, i18n,
  contract check) and report the result in the PR.
- **Hooks enforce the mechanical part.** Once per clone run `git config core.hooksPath .githooks`. `commit-msg` rejects a
  subject that is not `type(scope): summary`, says nothing (`wip`, `more`, `fix`) or runs past 100 characters (a note
  from 73); `pre-commit` refuses staged live data and secrets (`data/`, databases, `secret.key`, `.env`,
  `settings.local.json`). Never bypass them with `--no-verify`.
- **`/commit-split`** (`.claude/commands/`) groups the uncommitted changes into the commits above, shows the plan with
  subjects and paths, and commits only after approval. It never pushes or rewrites history.

## Documentation and site after a change

A user-visible change is not done until the places below say the same thing. Do it in the same branch, as its own
`docs:` commit (the site as `docs(site):`), before the release is cut. Check each row; "nothing to change" is a valid
answer, but look.

| What changed | Update |
|---|---|
| Feature, price or cost rule, page, setting | `README.md` feature table and the section that explains it; the matching file in `docs/` (`DASHBOARD.md`, `EVCC.md`, `PLACES.md`, `INSIGHTS.md`); `docs/FEATURE-PARITY.md` when a feature lands or is ruled out |
| MQTT / Home Assistant entity or topic | `docs/HOME-ASSISTANT.md` **and** `site/docs/home-assistant.html` (hand-written HTML, keep it identical in meaning) |
| Webhook event or payload | `docs/WEBHOOKS.md` **and** `site/docs/webhooks.html` |
| Env var, port, data path, image name | `README.md`, `docs/UNRAID.md`, `unraid/`, `docker-compose.yml`, `ca_profile.xml` (see Docs in sync) |
| Developer workflow: a command, gate, hook, script, agent or CI job | `README.md` "Development", `AGENTS.md` "Commands" and "Commits" (including the check counts such as "53 source files"), `docs/DASHBOARD.md` for frontend helpers and shell contract |
| Anything a visitor of the landing page would want to know | `site/index.html` plus **all 15** `site/i18n/*.json` files |

Site rules:

- The landing page is static HTML in `site/`; the English text lives twice, as the fallback in `site/index.html` and as
  `en.json`. Change both, with the same words. Texts are keyed (`data-i18n="c4_p"`); a new card needs a new key in every
  language file, never an English string left in another language's file.
- Keep each card to one or two sentences; detail belongs in `docs/`, not on the landing page.
- Edit the JSON with a script that round-trips the file (`json.dumps(d, ensure_ascii=False, indent=1)` plus the trailing
  newline) so the diff shows only the changed keys. Translate in the voice of the existing text (de/fi/sv etc. use the
  same terms as the app, see `scripts/i18n_terms.md`).
- Pages deploys from `main` when `site/**` changes (`.github/workflows/pages.yml`); nothing to run by hand.

Tools: the `docs-site-updater` subagent (`.claude/agents/`) does the walk above for everything since the last tag; run it
before a release or when a feature branch is finished. `scripts/check_docs_coverage.sh [tag]` is the gate: it fails when
feat/fix commits left README and `docs/` untouched, or when only some `site/i18n` files changed. It reads commits, so
commit the docs first.

Changelog: `CHANGELOG.md` is generated, never edited by hand. `scripts/changelog.sh > CHANGELOG.md` lists every release
tag (newest first, with "Unreleased" on top) as Added (`feat`), Changed (`refactor`, `perf`) and Fixed (`fix`); docs,
tests, translations, dependency bumps and chores are left out. So subjects must be `type(scope): imperative summary`
and say the user-visible effect: the subject is the changelog line. Regenerate it as a `docs(changelog)` commit before
cutting a release, then read `git log <last-tag>..HEAD --oneline` and check that every `feat`/`fix` has its docs and
site change. The release workflow still publishes GitHub's generated notes for the release page.

## Rules

- **Official API only.** Talk to `public.api.connect.skoda-auto.cz` through `client.py`; offer only operations in its
  `OPERATIONS` contract (no lock/unlock, honk or wake-up exists; the `wake_up` command is a labelled workaround that
  re-sends the car's own charge mode). The myskoda library is end-of-life.
- **Request budget.** Škoda allows ~20 requests per hour per car. Every new call goes through the poller's budget
  (`budget.py`); tests use `FakeApi` and fixtures shaped like the OpenAPI schema, never the network.
- **Secrets** (API key, S-PIN, MQTT password) are stored encrypted with `SecretBox`, and the dashboard password only as a
  hash. Logins come from the setup form; keep them out of environment variables, logs and API responses.
- **Security headers stay strict.** Pages load code only from `/static` (no inline `<script>`), and the DOM is built with
  `h()` (text nodes). The headers live in `middleware.py`; a new external host (CDN, image, tiles) goes into `CSP` there,
  together with a test in `tests/test_auth.py`; CDN files carry SRI hashes.
- **Backend layout.** `web.py` only wires the app; endpoints are one module per area under `routers/` and take
  `ContextDep` (`context.AppContext`). Shared shaping of API responses belongs in `presenters.py`, the Škoda/MQTT
  lifecycle in `cloud.py`. Do not put endpoints back into `web.py`.
- **MQTT commands** stay opt-in and allowlisted; starting the auxiliary heater (S-PIN) stays dashboard-only.
- **evcc is used, not rebuilt.** Mate reads only what tells solar from grid charging (sessions, loadpoint state) and
  offers evcc's three basic charge modes plus Target and Min SoC; everything else stays in evcc's own interface. Only
  local evcc endpoints that need no login, all in `evcc.py`; never one that needs evcc's admin password. Without evcc
  set up, none of it shows.
- **Translations** ([docs/TRANSLATIONS.md](docs/TRANSLATIONS.md)). Every visible string is `t('English')`, or `tn()` for a
  count, with an entry in `static/i18n/de.json`. A sentence is one key with `{placeholders}`, never joined pieces. A
  text that reaches `t()` through a variable is marked `N_('English')`. Backend texts shown to users are templates in
  `skoda_mate/messages.py`. After a change run `i18n_extract.mjs`, `scripts/i18n_backend.py` and `i18n_coverage.mjs`.
  Nav labels are `label:` entries in the `PAGES` table (`static/app.js`). Setup and login are English-only on purpose
  (they render before the session and the language setting exist).
- **Routes.** One table, `PAGES` in `static/app.js`: a page is one entry plus `static/pages/<name>.js`. Sidebar, router,
  nav highlight and preloading all derive from it, so never add a second list.
- **Docs in sync.** README for env vars, setup and security; `docs/HOME-ASSISTANT.md` for entities and topics;
  `docs/EVCC.md` for what Mate takes from evcc (endpoints, matching, pricing);
  `docs/FEATURE-PARITY.md` when a feature lands or is ruled out; `docs/UNRAID.md` plus `unraid/` when the port, the data
  path or an environment variable changes (template and compose file mirror the image). The published image name
  (`steffenr/skoda-mate`) and its tags live in README, `docker-compose.yml`, `unraid/` and `docs/UNRAID.md`; change them
  everywhere at once. `ca_profile.xml` in the repository root is required by the Community Applications submission (it
  needs a non-empty `<Profile>`); keep its profile text, icon and links in sync with `unraid/skoda-mate.xml` and the
  README, and re-run the validate/scan step at <https://ca.unraid.net/submit/new> after template changes.
- **Real data.** `data/` holds the live database and `secret.key`. Run demos and experiments on a scratch database.
- **License.** AGPL-3.0-only, copyright Steffen Rühlmann. Keep `LICENSE` verbatim and the leapmotor-mate / Silvio Bressani
  attribution in the README (inspiration only, no shared code).
