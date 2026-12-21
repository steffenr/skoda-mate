# Contributing

Setup, checks and releasing for Škoda Mate. Agents and the detailed repository rules are in [AGENTS.md](AGENTS.md).

## Development

The repository ships its DDEV setup (`.ddev/config.yaml`, `config.skoda-mate.yaml`, the uv/Python image, `ddev test`).
No host Python needed; SQLite means no database container.

```bash
ddev start          # first start builds the image, ~1 min
ddev launch         # https://skoda-mate.ddev.site → setup form
ddev logs -f        # app log, including the first-run setup code
ddev test           # pytest in the container (args: ddev test -k recorder)
```

uvicorn runs with `--reload`. **The DDEV site opens the real data of this checkout** (`./data/`), not a sandbox. For
demo data without DDEV, use a scratch database:

```bash
uv venv --python 3.15 && uv pip install -e '.[dev]'
DEMO=1 DB_PATH=/tmp/demo.db .venv/bin/uvicorn --factory skoda_mate.web:app   # http://localhost:8000
```

- Backend: Python 3.15, FastAPI, httpx, SQLite. `pytest` runs against fixtures shaped like the official OpenAPI schema;
  `ruff` and `mypy` are the gates.
- Frontend: vanilla ES modules, no build step ([docs/DASHBOARD.md](docs/DASHBOARD.md)); design system in
  [DESIGN.md](DESIGN.md).
- Checks: `uv run --extra dev pytest -q`, `uv run --extra dev ruff check`, `uv run --extra dev mypy`. The frontend checks
  need **Node 26** (`.nvmrc`, so `nvm use` does it) and one `npm ci` in `scripts/dom-smoke`; `run.mjs` renders every page
  in jsdom against a demo server, `a11y_axe.mjs` and `a11y_contrast.mjs` are the accessibility
  checks. CI runs the fast checks on every push; the accessibility audit runs on demand
  (**Actions → Accessibility → Run workflow**) and files its findings as GitHub issues.
- Commits: one logical change each, subject `type(scope): imperative summary`. Run `git config core.hooksPath .githooks`
  once per clone: `commit-msg` checks the subject and `pre-commit` refuses staged live data and secrets. In Claude Code,
  `/commit-split` groups uncommitted work into such commits and asks before committing.
- Docs and site: a user-visible change also updates the user guides in `docs-site/` (and the README only if the quick start
  changes); `docs/` holds the developer docs.
  Before a release, run `scripts/check_docs_coverage.sh` (it compares the commits since the last tag with the changed
  docs); the `docs-site-updater` agent in `.claude/agents/` does the editing. The table of what belongs where is in
  [docs/knowledge/contributing.md](docs/knowledge/contributing.md).
- Docs site: VitePress in `docs-site/`, published as the GitHub Pages site by the Pages workflow (`scripts/docs_redirects.sh` keeps the old `/docs/` addresses alive). Preview with
  `npm install` and `npm run dev` there (Node 26); `npm run build` fails on dead links and runs in CI.
- Agent instructions: [AGENTS.md](AGENTS.md). Feature comparison: [feature parity](https://steffenr.github.io/skoda-mate/getting-started/feature-parity).

## Releasing

Maintainers only: **Actions → Release → Run workflow**, pick `patch`, `minor` or `major`. It runs the tests, bumps the
version in `pyproject.toml`, `uv.lock` and `skoda_mate/__init__.py`, commits `chore(release): X`, pushes commit and tag
atomically, and publishes the release. Nothing is tagged unless the tests pass; the tag must point at `main`. The
release then publishes the image as `X.Y.Z`, `X.Y` and (non-prereleases) `latest`, with the tag's version stamped in, so
sidebar, System page and `/health` agree even for a release created by hand in the GitHub UI.

Needs three repository secrets: `RELEASE_PAT` (fine-grained, **Contents: Read & write**; `GITHUB_TOKEN` cannot be used
because its pushes and releases trigger no further workflows), `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` (read/write).
