# Škoda API and polling

**Scope** — The official API client, authentication, the per-car request budget and the polling loop.

**Related knowledge** — [Entry point](../../AGENTS.md) · [Backend](backend.md) · [Data](data.md) · [Official API (user guide)](../../docs-site/how-it-works/official-api.md) · [Request budget (user guide)](../../docs-site/how-it-works/request-budget.md)

## Rules and decisions

### Official API only

Talk to `public.api.connect.skoda-auto.cz` through [client.py](../../skoda_mate/client.py); offer only operations in its
`OPERATIONS` contract. There is no lock, unlock, honk or real wake-up: the `wake_up` command is a labelled workaround
that re-sends the car's own charge mode ([wake-up](../../docs-site/how-it-works/wake-up.md)). The myskoda library is
end-of-life. Why the API shapes everything: [the rewrite spec](../superpowers/specs/2026-11-23-official-api-rewrite.md).

Authentication is an API key from the MyŠkoda app (`X-API-Key`), stored encrypted (see [data](data.md#secrets)). There
is no vehicle listing endpoint, so the VINs come from the user. Errors are RFC 9457 `application/problem+json`.

### Request budget

Škoda limits the requests per hour per car and calls the limit "not final" (20 at launch). [budget.py](../../skoda_mate/budget.py)
reads the real limit from the `RateLimit-*` headers, so never hard-code a number in code or docs. The headers are
authoritative in both directions: Škoda's window resets on its own schedule and can have more room left than a sliding
hour of our calls implies. A local ledger of our calls persists in `api_calls`, so a restart cannot overspend. Slots
reserved for commands may not be used by background polling.

Every new call goes through the budget of the poller ([poller.py](../../skoda_mate/poller.py)): one poll is one request
(all parts come back together), a parked car is read every 20 minutes, a charging, climatising or driving car every 5,
and four slots stay free for commands and *Refresh now*. Intervals are tunable in Settings.

### Connection lifecycle

[cloud.py](../../skoda_mate/cloud.py) owns the poller task, its HTTP client and the MQTT publisher; routers reach it
through `AppContext`. Every method stays safe when nothing is connected: fresh install, demo mode, rejected API key.

## Pitfalls

- A missing field means unknown, not false or zero; `null` booleans must not render as "off". Commands return 202 =
  "request performed", not "done" ([dashboard data facts](../DASHBOARD.md)).
- Trusting our own sliding hour instead of the header can either waste quota or overspend it.
- A car whose active state has not been reported for a while has most likely fallen asleep; it is read at the idle
  interval again instead of pretending the old state is live.
- A new call path without a budget check can starve commands and *Refresh now*.

## Verification

Run the client, budget and poller tests ([test_client.py](../../tests/test_client.py), [test_budget.py](../../tests/test_budget.py),
[test_poller.py](../../tests/test_poller.py)) and the demo test ([test_demo.py](../../tests/test_demo.py)). Tests use
`FakeApi` and fixtures shaped like the OpenAPI schema, never the network. Check the contract against Škoda's OpenAPI
with [check_contract.py](../../scripts/check_contract.py) (`.venv/bin/python scripts/check_contract.py`).
