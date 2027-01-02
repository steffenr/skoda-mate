# Škoda Mate

Self-hosted trip tracking, charge logging and remote control for Škoda cars, like _TeslaMate for Škoda_. It uses Škoda's
official public API with an **API key** from the MyŠkoda app, so no Škoda password is involved. It derives trips and
charges from its own readings and keeps the history in a local SQLite database.

> **Personal use only.** Škoda licenses the public API for private use, not for commercial services.

**[Documentation](https://steffenr.github.io/skoda-mate/)** · [Install](https://steffenr.github.io/skoda-mate/getting-started/install) · [Try the demo](https://steffenr.github.io/skoda-mate/getting-started/demo) · [FAQ](https://steffenr.github.io/skoda-mate/help/faq) · [Thanks](https://steffenr.github.io/skoda-mate/about/thanks)

![The Overview page of the demo Enyaq](docs/screenshots/overview.jpg)

Trips, charges and what they cost, battery and fuel, statistics, a map and places, remote control for charging and
climate, up to five cars, Home Assistant over MQTT, webhooks and evcc. What each page shows is in the
[documentation](https://steffenr.github.io/skoda-mate/dashboard/overview). Mate can only do what the official API allows
([what it cannot do](https://steffenr.github.io/skoda-mate/how-it-works/official-api)).

## Support

Škoda Mate is a spare-time project and stays free software. If it is useful to you:

<a href="https://buymeacoffee.com/steffenr"><img
  src="https://camo.githubusercontent.com/c28781810ec561314c0480f2a773391df0006ce9f6fc92c1e36dee408ab2869e/68747470733a2f2f63646e2e6275796d6561636f666665652e636f6d2f627574746f6e732f76322f64656661756c742d79656c6c6f772e706e67"
  alt="Buy Me a Coffee" width="150" height="42"></a>

## Quick start

The image is [`steffenr/skoda-mate`](https://hub.docker.com/r/steffenr/skoda-mate) for `linux/amd64` and `linux/arm64`:

```bash
mkdir -p ~/skoda-mate && cd ~/skoda-mate
curl -LO https://raw.githubusercontent.com/steffenr/skoda-mate/main/docker-compose.yml
docker compose up -d          # http://localhost:8080 → setup form
```

The setup form asks for a dashboard login and an **API key** from the MyŠkoda app
([go.skoda.eu/api-keys](https://go.skoda.eu/api-keys)). Choose all your cars when you create it. A setup
guide then asks for what Škoda does not report, such as the battery size and your prices
([recommended setup](https://steffenr.github.io/skoda-mate/getting-started/after-setup)). On Unraid, install
`skoda-mate` from [Community Applications](https://ca.unraid.net/apps/skoda-mate-182eamj1i7s3dj).

Only looking? This starts a demo with a fictional car and no account:

```bash
docker run --rm -p 8080:8080 -e DEMO=1 steffenr/skoda-mate:latest
```

More: [Unraid](https://steffenr.github.io/skoda-mate/install/unraid), [configuration](https://steffenr.github.io/skoda-mate/running/configuration),
[security](https://steffenr.github.io/skoda-mate/running/security), [reverse proxy](https://steffenr.github.io/skoda-mate/running/reverse-proxy) and
[backup and update](https://steffenr.github.io/skoda-mate/running/backup-and-update).

The people who bought a coffee or contributed are on the [Thanks page](https://steffenr.github.io/skoda-mate/about/thanks).

## Contributing

Developer setup (DDEV, tests, checks), commit rules and releasing are in [CONTRIBUTING.md](CONTRIBUTING.md). Agents read
[AGENTS.md](AGENTS.md).

## License

Copyright (C) 2026 Steffen Rühlmann. Licensed under the [GNU Affero General Public License v3.0](LICENSE)
(`AGPL-3.0-only`): modified versions that are distributed or offered over a network must publish their source under the
same license.

Inspired by [leapmotor-mate](https://github.com/ProtossBlaster/leapmotor-mate), maintained by **Silvio Bressani**. The
two are independent projects, with no shared code and no affiliation.
