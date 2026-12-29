# Integrations

**Scope** — Home Assistant over MQTT, webhooks, evcc and the JSON API.

**Related knowledge** — [Entry point](../../AGENTS.md) · [Backend](backend.md) · [Data](data.md) · [Dashboard](dashboard.md)

## Rules and decisions

### Home Assistant over MQTT

- [ha_mqtt.py](../../skoda_mate/ha_mqtt.py) publishes MQTT Discovery: only what the official API provides plus values
  Mate derives ([ha_values.py](../../skoda_mate/ha_values.py)). There is deliberately no lock entity (the API cannot
  lock) and no way to start the auxiliary heater (it needs the S-PIN, and anyone on the broker could use it).
- MQTT commands stay opt-in and allowlisted; starting the auxiliary heater (S-PIN) stays dashboard-only.
- Mate is meant to be the only Škoda client in a home, because every client draws on the same quota. So `cmd/<name>`
  takes a JSON object with the parameters, and `cmd/refresh` reads once ([issue #119](https://github.com/steffenr/skoda-mate/issues/119)).
  Names and limits come from [commands.py](../../skoda_mate/commands.py), never a second copy in `ha_mqtt.py`.
- `command_for` checks a message before the 30-second limit counts it, so a refused one does not block the corrected
  one. Only MQTT refuses unknown parameters (`check_params`): there is nobody at a screen to notice a typo.
- Setup lives in the dashboard (Settings → MQTT): [mqtt_config.py](../../skoda_mate/mqtt_config.py),
  [routers/mqtt.py](../../skoda_mate/routers/mqtt.py). Entities and topics are documented in
  [home-assistant.md](../../docs-site/integrations/home-assistant.md).

### Webhooks

- [webhooks.py](../../skoda_mate/webhooks.py): every delivery is a row first, so one that is waiting survives a
  restart; one queue per webhook; delivery is at least once with `X-Skoda-Mate-Delivery`. The signing secret is stored
  encrypted, shown once and never logged. The URL is not a secret, so one with a user name or password in it is
  refused.
- Events and payloads: [webhooks.md](../../docs-site/integrations/webhooks.md). The event names come from
  [automation.py](../../skoda_mate/automation.py), which the poller passes to `Cloud.dispatch`; the worker belongs to
  the app's lifespan, not to the Škoda connection.

### evcc

- evcc is used, not rebuilt. Mate reads only what tells solar from grid charging (sessions, loadpoint state) and
  offers evcc's three basic charge modes plus Target and Min SoC; everything else stays in evcc's own interface.
- Only local evcc endpoints that need no login, all in [evcc.py](../../skoda_mate/evcc.py); never one that needs
  evcc's admin password. Without evcc set up, none of it shows.
- What Mate takes from evcc (endpoints, matching, pricing): [evcc.md](../../docs-site/integrations/evcc.md).

### JSON API

- The dashboard's endpoints are documented in [json-api.md](../../docs-site/integrations/json-api.md); their shapes
  are in [test_web.py](../../tests/test_web.py).

## Pitfalls

- Do not publish a Home Assistant entity for something the API cannot do or Mate does not know.
- A webhook URL may carry no credentials; the signing secret is shown once, so a user who loses it needs a new one.
- evcc's price is metered; a manual cost still wins.
- An integration that needs the Škoda connection must stay safe when nothing is connected.

## Verification

Run [test_mqtt.py](../../tests/test_mqtt.py), [test_mqtt_settings.py](../../tests/test_mqtt_settings.py),
[test_ha_values.py](../../tests/test_ha_values.py), [test_webhooks.py](../../tests/test_webhooks.py),
[test_evcc.py](../../tests/test_evcc.py) and [test_automation.py](../../tests/test_automation.py). `scripts/minibroker.py`
is a local MQTT broker for trying it by hand, and [test_web.py](../../tests/test_web.py) covers the JSON API.
