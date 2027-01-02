---
layout: home
hero:
  name: Škoda Mate
  text: Trips, charges and costs for your Škoda
  tagline: A self-hosted dashboard on the official MyŠkoda Public API. One container, your own database, no cloud of ours.
  image:
    src: /icon.svg
    alt: Škoda Mate
  actions:
    - theme: brand
      text: Install it
      link: /getting-started/install
    - theme: alt
      text: GitHub
      link: https://github.com/steffenr/skoda-mate
features:
  - title: Trips and charges
    details: Mate turns the car's live readings into trips and charging sessions, with energy, consumption and cost. Estimates are marked as estimates.
    link: /how-it-works/trips-and-charges
  - title: What it cost
    details: Your home, public and fuel prices with their history, cheaper night rates, per-place prices and, with evcc, the solar share of every home charge.
    link: /how-it-works/costs
  - title: Only real controls
    details: Charging, charge limit, climate and the auxiliary heater, exactly what the official API offers for your car.
  - title: Home Assistant and webhooks
    details: MQTT discovery creates a device per car, and signed webhooks tell your own scripts when a trip or charge starts or ends.
    link: /integrations/home-assistant
---

<div class="vp-doc home-extra">

## See it

![The Overview page: an Enyaq at 79 %, plugged in, doors and windows closed](../docs/screenshots/overview.jpg)

<div class="shots">

[![A trip's page](../docs/screenshots/trip.jpg)](/dashboard/trips#a-trip-s-page)
**Trips**, derived from the car's readings, with energy, consumption and what the energy cost.

[![A DC charge with its charging curve](../docs/screenshots/charge.jpg)](/dashboard/charges#a-charge-s-page)
**Charges**, with energy, power and the charging curve.

[![Statistics: distance, energy, cost per 100 km](../docs/screenshots/statistics.jpg)](/dashboard/statistics)
**Statistics** by month: distance, consumption, cost, home against public charging.

[![The map with parked places and charge locations](../docs/screenshots/map.jpg)](/dashboard/map)
**Map** and **places**: where the car stood and charged, and what that cost.

</div>

Screenshots from the built-in [demo](/getting-started/demo): a fictional Enyaq with about two months of history.

## Where to start

New here? [Install](/getting-started/install) Mate, go through the [first-run setup](/getting-started/first-run-setup) and
the [recommended setup](/getting-started/after-setup), or [try the demo](/getting-started/demo) first. **How Mate works** explains what the [official
API](/how-it-works/official-api) allows, [the request budget](/how-it-works/request-budget), [how trips and charges are
derived](/how-it-works/trips-and-charges) and [how costs are calculated](/how-it-works/costs). Then there is [a page for
each part of the dashboard](/dashboard/overview), the integrations, [running it safely](/running/security), and help
when something is off: a [FAQ](/help/faq), the [pitfalls](/help/pitfalls) people run into and
[troubleshooting](/help/troubleshooting).

## Thanks

Mate is free and open. [Buy me a coffee](https://buymeacoffee.com/steffenr) if it saves you time, and see who has
[contributed](/about/thanks).

## Quick start

```bash
docker run -d --name skoda-mate -p 8080:8080 -v "$PWD/data:/data" --restart unless-stopped \
  steffenr/skoda-mate:latest
```

Then open `http://localhost:8080` and follow the first-run setup. You need an API key, created in the MyŠkoda app
([go.skoda.eu/api-keys](https://go.skoda.eu/api-keys)); everything is published under the AGPL-3.0 on [GitHub](https://github.com/steffenr/skoda-mate).

</div>
