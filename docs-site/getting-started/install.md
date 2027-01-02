# Install

Mate is one container with a SQLite database in a data folder. Docker is the recommended way; Unraid has its own
guide. A host install works, but you then look after the process, HTTPS and start-on-boot yourself.

```mermaid
flowchart TD
  X{Look around first,<br/>without an API key?} -- yes --> Demo[Demo mode: DEMO=1,<br/>fictional car]
  X -- no --> B{Unraid server?}
  B -- yes --> U[Unraid: Community Applications]
  B -- no --> C{Docker available?}
  C -- yes --> D[Docker Compose or docker run]
  C -- no --> H[Without Docker: uv and uvicorn]
```

Not sure yet? [Demo mode](/getting-started/demo) runs Mate with a fictional car and two months of made-up history, so
you can click through every page without a Škoda account or an API key.

Before you start, create an **API key** in the MyŠkoda app ([go.skoda.eu/api-keys](https://go.skoda.eu/api-keys)) and
choose every car it should cover. You paste it during [first-run setup](/getting-started/first-run-setup). No Škoda
account password is ever involved.

## Docker

The image is [`steffenr/skoda-mate`](https://hub.docker.com/r/steffenr/skoda-mate), built for `linux/amd64` and
`linux/arm64` and tagged `latest`, `X.Y` and `X.Y.Z`. Nothing is built on your machine.

```bash
mkdir -p ~/skoda-mate && cd ~/skoda-mate
curl -LO https://raw.githubusercontent.com/steffenr/skoda-mate/main/docker-compose.yml
docker compose up -d          # http://localhost:8080 → setup form
docker compose logs -f skoda-mate
```

Without Compose (a NAS, a script):

```bash
docker run -d --name skoda-mate -p 8080:8080 -v "$PWD/data:/data" --restart unless-stopped \
  steffenr/skoda-mate:latest
```

- **Port:** change the left side of `ports: ["8080:8080"]`, or of `-p`. Inside the container Mate always listens on
  8080.
- **Version:** pin one with `image: steffenr/skoda-mate:<version>` instead of `latest`.
- **Settings:** optional variables go in a `.env` file next to `docker-compose.yml`. Compose forwards only the ones it
  lists; see [Configuration](/running/configuration).
- **Health check:** the image checks `/health` by itself; `docker ps` shows `healthy` once Mate answers.
- **From source:** `docker compose up -d --build` builds the checkout you are in. Dependencies stay pinned by `uv.lock`.

Updating and backups: [Backup and update](/running/backup-and-update).

### File permissions

The container runs as uid 10001 and can never regain root (`no-new-privileges`). On start it hands `./data` to that
user, so a folder from an older, root-run version keeps working; new database files are mode 0600.

Where `chown` is not allowed (some NAS and NFS shares), run `sudo chown -R 10001:10001 ./data` once, or set
`user: "10001:10001"` in the compose file. Run commands inside the container as that user, so no root-owned files end
up in `data/`:

```bash
docker compose exec -u 10001 skoda-mate python -m skoda_mate reset-password
```

## Unraid

Mate is listed in [Community Applications](https://ca.unraid.net/apps/skoda-mate-182eamj1i7s3dj): *Apps → search
`skoda-mate` → Install*. The [Unraid guide](/install/unraid) covers the template, Compose Manager, autostart, a reverse
proxy and backups.

## Without Docker

For development or an experiment. You own the virtualenv, the uvicorn process, the data folder, HTTPS and
start-on-boot. `DB_PATH` must point to a writable path you own; its default, `/data/skoda_mate.db`, is the container
path.

```bash
uv venv --python 3.15 && uv pip install -e '.[dev]'
mkdir -p data && DB_PATH=./data/skoda_mate.db .venv/bin/uvicorn --factory skoda_mate.web:app --port 8000
```

Then open `http://localhost:8000/setup`.

Working on the code? The repository ships a DDEV setup; see
[CONTRIBUTING.md](https://github.com/steffenr/skoda-mate/blob/main/CONTRIBUTING.md).

## Next

[First-run setup](/getting-started/first-run-setup) creates the login and stores the API key.
[Recommended setup](/getting-started/after-setup) covers what to set after that, and in which order.
