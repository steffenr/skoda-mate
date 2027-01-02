# JSON API

The dashboard is built on Mate's own JSON API, and scripts can use the same endpoints. A script with the API token can
do everything a signed-in browser can do.

## Access

Set `API_TOKEN` to a long random value ([Configuration](/running/configuration)) and send it as a bearer token:

```bash
export MATE=http://localhost:8080 TOKEN=…
curl -s -H "Authorization: Bearer $TOKEN" "$MATE/api/vehicles"
```

Without `API_TOKEN` there is no token access; only a signed-in browser can call the API. The token is as powerful as
the login, so keep it out of shared scripts and logs.

Every endpoint is listed with its parameters at `/docs` (an interactive page, in a signed-in browser) and
`/openapi.json`. The endpoints follow the dashboard and are not a stable, versioned interface: check the release notes
when a script breaks after an update.

## Cars

Every car has a numeric id, used in the paths below as `{vid}`. `GET /api/vehicles` lists the cars with VIN, name,
drivetrain and latest battery level.

| Endpoint | Returns |
|---|---|
| `GET /api/vehicles/{vid}/overview` | What the Overview shows: the latest reading, charging, doors and windows, position, last trip and charge. `guide` lists the steps of the [setup guide](/getting-started/after-setup) as `open`, `done` or `skipped` |
| `GET /api/vehicles/{vid}/trips` | Trips, newest first. `from`, `to`, `q` (search), `min_km`, `limit` (up to 500), `offset` |
| `GET /api/vehicles/{vid}/charges` | Charges, newest first. `from`, `to`, `kind`, `limit` (up to 500), `offset` |
| `GET /api/vehicles/{vid}/stats` | The monthly totals behind Statistics |
| `GET /api/vehicles/{vid}/events` | The event list from Activity |
| `GET /api/vehicles/{vid}/capabilities` | The operations Škoda offers for this car |
| `GET /api/vehicles/{vid}/export/trips.csv` | Trips as CSV in the MyŠkoda app's layout; also `charges.csv`, `events.csv` and `snapshots.csv` |
| `GET /api/backup` | A consistent copy of the database |

## Commands

Commands use the same [request budget](/how-it-works/request-budget) as the Control page, and only the operations the
car offers work. `GET /api/vehicles/{vid}/commands` lists them with their parameters and the budget left.

```bash
# Set the charge limit to 80 %
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "set_charge_limit", "params": {"percent": 80}}' "$MATE/api/vehicles/1/command"

# Read the car now (costs one request)
curl -s -X POST -H "Authorization: Bearer $TOKEN" "$MATE/api/vehicles/1/refresh"
```

| Name | Parameters |
|---|---|
| `start_charging`, `stop_charging` | none |
| `set_charge_limit` | `percent`: 50 to 100; most cars take steps of 10 |
| `set_charge_mode` | `mode` |
| `set_charge_current` | `current` (`REDUCED` or `MAXIMUM`) or `ampere`, whichever the car lists |
| `start_climate` | `temperature`: 15.5 to 30 °C; optional `without_external_power`: `true` or `false` |
| `stop_climate`, `start_ventilation`, `stop_ventilation`, `stop_aux_heating` | none |
| `wake_up` | none; see [Wake up car](/how-it-works/wake-up) |

A command Škoda refuses comes back with Škoda's error. For automations in Home Assistant the
[MQTT integration](/integrations/home-assistant#commands-with-parameters) is usually simpler: it takes the same
parameters for charging and climate and needs no token. To have events pushed to you, use
[webhooks](/integrations/webhooks).
