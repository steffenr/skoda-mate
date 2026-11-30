# evcc

Škoda Mate can use [evcc](https://evcc.io) to tell solar charging from grid charging at home. This page explains why,
what Mate takes from evcc, and where the line is.

## Why evcc, and why not more

evcc is a mature, well-maintained product. It knows practically every wallbox on the market, controls them, follows
the PV surplus and meters every charging session. Mate does not rebuild any of that, and it does not try to mirror
evcc's features in its own dashboard either.

Mate needs one thing from it: knowing whether a home charge ran on cheap solar power or on electricity from the grid.
A kWh from your own PV costs you only the feed-in tariff you give up (often around 8 ct); a kWh from the grid costs
the full price (often around 30 ct). Without that distinction every home charge would be priced as grid power. evcc
already measures exactly this, so Mate reads it instead of building its own inverter or meter integration.

Everything else stays in evcc: charge modes, charging plans, battery control, the choice of wallbox and how
it is driven. Use evcc's own interface for those.

## What Mate uses

| What | evcc endpoint | Purpose |
|---|---|---|
| Charging sessions | `GET /api/sessions` | Metered energy, price and solar share of each wallbox session, matched to Mate's charges |
| State | `GET /api/state` | evcc's version, site name and `apiReady` (to confirm evcc answers and is ready), evcc's feed-in tariff and its vehicle list |

That is the whole list. Both are local read requests that evcc answers without a login. Mate never calls an endpoint
that needs evcc's admin password: it cannot read or change evcc's configuration, devices, tariffs, logs or backups.

## Setting it up

1. In Mate, open **Settings → Solar charging (evcc)**, next to Home Assistant.
2. Enter evcc's address on your network, for example `http://192.168.1.10:7070`, and tick **Enabled**.
3. Pick your car from the list of vehicles evcc knows; the list fills in once the address is saved.
4. The **feed-in tariff** on the Charge prices page, under Home, comes from evcc and is read-only. Tick **Override
   feed-in tariff** only if evcc cannot provide one: a second value in Mate can drift apart from the one evcc uses.

evcc's remote access (via evcc.cloud) is not needed: Mate talks to evcc on the local network.

## How it works

- Every 5 minutes Mate first reads evcc's state. Only an answer that carries evcc's version counts as evcc, and only
  once it reports `apiReady` (an evcc still starting up is an error until then; versions without the flag count as
  ready). Settings then shows it next to Connected (for example "evcc 0.319.1 · Zu Hause"). Anything else at the
  address is an error, and no sessions are read from it.
- Mate then reads evcc's sessions and gives each one to the Mate charge it overlaps most in time. These
  requests stay on your network and do not count against Škoda's request budget.
- A home charge with an evcc session then costs what it really cost: the price evcc calculated for the session, with
  the solar share at evcc's feed-in tariff. With the feed-in tariff overridden in Mate, the solar share costs that
  value and the rest the home price.
- DC charges and charges marked Public never get an evcc price. A cost entered by hand always wins; evcc's metered
  price comes before a flat rate set on the home place (Places).
- If evcc cannot be reached, the prices from the last good sync stay and Settings shows the error.

## Off means off

evcc support is an optional module (`skoda_mate/evcc.py`). While it is not set up, none of it is visible or active:
no solar share, no feed-in tariff, and every charge is priced from your tariff alone. Switching it off removes the
evcc figures from all charges.

## Security

Mate only reads from evcc. The browser never talks to evcc directly, only to Mate, and Mate's evcc endpoints sit
behind the dashboard login.
