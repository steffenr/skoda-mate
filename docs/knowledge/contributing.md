# Contributing

**Scope** — Preparing changes, commits and pull requests; keeping the docs and the site in step.

**Related knowledge** — [Entry point](../../AGENTS.md) · [CONTRIBUTING.md](../../CONTRIBUTING.md) · [Dashboard](dashboard.md) · [CHANGELOG.md](../../CHANGELOG.md)

## Commits

- **One logical change per commit.** Never land a whole feature as one big commit: split it into the pieces a reviewer
  reads separately - API contract and plumbing, command rules, web UI, demo data, translations, docs. A change that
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
  contract check) and report the result in the pull request.
- **Hooks enforce the mechanical part.** Once per clone run `git config core.hooksPath .githooks`. [commit-msg](../../.githooks/commit-msg)
  rejects a subject that is not `type(scope): summary`, says nothing (`wip`, `more`, `fix`) or runs past 100 characters (a note
  from 73); [pre-commit](../../.githooks/pre-commit) refuses staged live data and secrets (`data/`, databases, `secret.key`, `.env`,
  `settings.local.json`). Never bypass them with `--no-verify`.
- **`/commit-split`** ([.claude/commands/commit-split.md](../../.claude/commands/commit-split.md)) groups the uncommitted changes into the commits above, shows the plan with
  subjects and paths, and commits only after approval. It never pushes or rewrites history.

## Documentation and the site

A user-visible change is not done until the places below say the same thing. Do it in the same branch, as its own
`docs:` commit (the site as `docs(site):`), before the release is cut. Check each row; "nothing to change" is a valid
answer, but look.

| What changed | Update |
|---|---|
| Feature, price or cost rule, page, setting | the docs home (`docs-site/index.md`) when it is a headline feature; the matching page in `docs-site/` (`dashboard/<page>.md`, one per dashboard page; `how-it-works/*.md` for the rules behind it, such as `costs.md` or `trips-and-charges.md`; `integrations/evcc.md`) and `docs/DASHBOARD.md` for the code side; `docs-site/getting-started/feature-parity.md` when a feature lands or is ruled out |
| MQTT / Home Assistant entity or topic | `docs-site/integrations/home-assistant.md` |
| Webhook event or payload | `docs-site/integrations/webhooks.md` |
| Env var, port, data path, image name | `docs-site/running/configuration.md`, `docs-site/getting-started/install.md`, `docs-site/install/unraid.md`, `unraid/`, `docker-compose.yml`, `ca_profile.xml`; `README.md` for the image name and the quick start (see Docs in sync) |
| Setup, login, security, backup or update | `docs-site/getting-started/first-run-setup.md`, `docs-site/running/security.md`, `docs-site/running/reverse-proxy.md`, `docs-site/running/backup-and-update.md` |
| JSON endpoint or command | `docs-site/integrations/json-api.md` |
| A new symptom, error message or common mistake | `docs-site/help/troubleshooting.md`, `docs-site/help/pitfalls.md` or `docs-site/help/faq.md` |
| A docs page added, moved or removed | `docs-site/.vitepress/config.mts` (nav and sidebar); a moved page keeps its old address as a redirect in `docs-site/public/` |
| Developer workflow: a command, gate, hook, script, agent or CI job | `CONTRIBUTING.md`, `AGENTS.md` "Checks" and this page (including the check counts such as "58 source files"), `docs/DASHBOARD.md` for frontend helpers and shell contract |
| Someone other than the maintainer contributed (code, translation, fix, docs) | `docs-site/about/thanks.md`: one row per person with what they contributed, name from `git shortlog -sne` unless they ask otherwise; extend the row when they contribute again. Bots and tool accounts are not listed. Buy Me a Coffee supporters are added there only with their OK. |

Text check (Anti-Slop): every text you write or change, in the docs site, README or app copy, is checked
against the copywriting rules of <https://github.com/miqdadbadjuber/Anti-Slop> (`skills/antislop-copywriting/SKILL.md`)
before it is committed. Check the whole page you touched, not only the new lines, and fix what you find in the same
change. Look for: empty vocabulary (unlock, seamless, robust, journey), significance inflation, claims without
evidence, filler openers and closers ("Let's dive in", "I hope this helps"), em dashes, mic-drop closers, "not just X,
but Y" turns, reflexive hedging and intensifiers (really, very, simply), and invented facts. Do not sterilize: keep
plain, specific sentences with a voice. A quick scan: `grep -n -i -E "—|seamless|unlock|robust|simply|really"` over the
changed files.

Site rules (the docs are the whole GitHub Pages site, no separate landing page):

- The docs site is English only, Markdown built by VitePress as the Pages root. Link between its
  pages with site paths (`/integrations/webhooks#events`); from README and `docs/` link to the published page
  (`https://steffenr.github.io/skoda-mate/…`). `docs/` keeps what is for developers and agents.
- Pages deploys from `main` when `docs-site/**` or `docs/screenshots/**` changes (`.github/workflows/pages.yml`); nothing to run by
  hand.

Tools: the `docs-site-updater` subagent ([.claude/agents/](../../.claude/agents/)) does the walk above for everything since the last tag; run it
before a release or when a feature branch is finished. [check_docs_coverage.sh](../../scripts/check_docs_coverage.sh) is the gate: it fails when
feat/fix commits left README, `docs/` and `docs-site/` untouched, and warns
when feat commits left `docs-site/` untouched. It reads commits, so commit the docs first.

Changelog: `CHANGELOG.md` is generated, never edited by hand. `scripts/changelog.sh > CHANGELOG.md` lists every release
tag (newest first, with "Unreleased" on top) as Added (`feat`), Changed (`refactor`, `perf`) and Fixed (`fix`); docs,
tests, translations, dependency bumps and chores are left out. So subjects must be `type(scope): imperative summary`
and say the user-visible effect: the subject is the changelog line. Regenerate it as a `docs(changelog)` commit before
cutting a release, then read `git log <last-tag>..HEAD --oneline` and check that every `feat`/`fix` has its docs and
site change. The release workflow still publishes GitHub's generated notes for the release page.

## Knowledge pages

`docs/knowledge/` holds the domain decisions AGENTS.md used to carry inline. When adding a page, link it from
[AGENTS.md](../../AGENTS.md) or a reachable topic page. Include scope, related guidance, rules with reasons, pitfalls
and verification where relevant. Link to the implementation and tests. A backlink alone leaves the page unreachable,
and [check-knowledge.mjs](../../scripts/check-knowledge.mjs) fails on it.

## Verification

Run the checks from [AGENTS.md](../../AGENTS.md#checks) at HEAD before pushing and report results and gaps in the
pull request. Release steps are in [CONTRIBUTING.md](../../CONTRIBUTING.md#releasing).
