# Web backend

**Scope** — FastAPI wiring, routers, shared context, response shaping, security headers and the dashboard API.

**Related knowledge** — [Entry point](../../AGENTS.md) · [Škoda API and polling](api.md) · [Data](data.md) · [Dashboard](dashboard.md) · [Dashboard developer guide](../DASHBOARD.md) · [JSON API](../../docs-site/integrations/json-api.md)

## Rules and decisions

### Layout

- [web.py](../../skoda_mate/web.py) only wires the app: configuration, lifespan, middleware and routers. Do not put
  endpoints back into it.
- One router module per area under [routers/](../../skoda_mate/routers/): pages, auth, setup, mqtt, evcc, vehicles,
  trips, charges, reports, places, prices, settings, webhooks, quality, guide.
- The setup guide ([guide.py](../../skoda_mate/guide.py)) reads "done" from the data itself and stores only what data cannot
  tell (skipped, backup made, card hidden). A new step needs its check there, its text in `static/lib/guide.js` and a case
  in [test_guide.py](../../tests/test_guide.py). Electricity prices saved there replace the seeded examples
  from the start only while nothing is recorded or when the owner ticks it: a real price of 0.30 looks like the example.
- Routers take `ContextDep` ([deps.py](../../skoda_mate/deps.py)) for the shared [AppContext](../../skoda_mate/context.py):
  login rules, the first-run setup code, the tariff, the timestamp and the current vehicle. The Škoda/MQTT lifecycle
  lives in `cloud.py`.
- Shared shaping of API responses belongs in [presenters.py](../../skoda_mate/presenters.py), so one rule applies
  everywhere: a missing value stays null, a date filter means the local day, a CSV cell cannot start a formula.

### Security

- **Security headers stay strict.** Pages load code only from `/static` (no inline `<script>`), and the DOM is built
  with `h()` (text nodes). The headers and the CSP live in [middleware.py](../../skoda_mate/middleware.py); a new
  external host (CDN, image, tiles) goes into `CSP` there, together with a test in [test_auth.py](../../tests/test_auth.py);
  CDN files carry SRI hashes. Body limits are middleware too: 12 MB signed in for a history import, 64 KB anonymous.
- The dashboard password is stored as a salted PBKDF2 hash, the session cookie is signed and brute force is throttled
  ([auth.py](../../skoda_mate/auth.py)). Logins come from the setup form and never from environment variables.
- Setup and login ([routers/setup.py](../../skoda_mate/routers/setup.py), `setup.html`, `login.html`) are English-only
  on purpose: they render before the session and the language setting exist.
- User-facing backend texts are templates in [messages.py](../../skoda_mate/messages.py); the dashboard translates
  them through `<field>_i18n`. Keep the English text and the template in step.

### API behaviour

- Commands return 202 = "request performed", not "done". Gate controls on `overview.features`, `overview.parts` and
  `overview.commands[].supported`, and show the reason instead of hiding silently.
- The public JSON API is documented in [json-api.md](../../docs-site/integrations/json-api.md); the endpoint list and
  the shell contract are in [DASHBOARD.md](../DASHBOARD.md), response shapes in [test_web.py](../../tests/test_web.py).

## Pitfalls

- A missing field is unknown, never false or zero; `null` booleans must not render as "off".
- A new external host without a CSP entry and test silently breaks in the browser; a CDN file without SRI fails review.
- An endpoint added to `web.py` bypasses the one-module-per-area layout and makes tests and types harder to keep.
- A route that reads a request body before the middleware limit runs can still be flooded; keep the guard in front.

## Verification

Run [test_web.py](../../tests/test_web.py), [test_auth.py](../../tests/test_auth.py), [test_hardening.py](../../tests/test_hardening.py)
and [test_setup.py](../../tests/test_setup.py); `uv run --extra dev pytest -q -k web` is the focused run. The browser
checks ([dashboard](dashboard.md#verification)) cover the shell end to end.
