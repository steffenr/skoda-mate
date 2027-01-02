# First-run setup

The first time you open Mate, it shows the setup form. Until a login exists, the form and its two requests are all
that is reachable.

## 1. The dashboard login

An e-mail address and a password of at least 8 characters. Mate stores only a salted PBKDF2 hash of the password.
There is one login per installation.

### The setup code

From this machine or a private address (127/8, 10/8, 172.16/12, 192.168/16, link-local, IPv6 ULA) the form creates the
login directly. From a public address, or through a proxy that forwards a public client, it also asks for a one-time
**setup code**. Mate writes it to the log and to `setup-code.txt` in the data folder (mode 0600, deleted once the login
exists):

```text
First run: open /setup to create the dashboard login. From outside your network it asks for this setup code …
```

Set your own with `SETUP_CODE` (then no file is written), or create the login on the command line with
`reset-password --email` (below).

## 2. The API key

Create the key in the MyŠkoda app ([go.skoda.eu/api-keys](https://go.skoda.eu/api-keys)) and choose **every car** it
should cover. Paste it together with the VIN of each car, up to five. Mate tests the key against Škoda for every VIN
and stores only a combination that works; a VIN the key does not cover is not added. See
[Several cars](/how-it-works/several-cars).

Optionally enter the 4-digit **S-PIN**. Only starting the auxiliary heater needs it.

The key and the S-PIN are encrypted with a per-install key, `data/secret.key` (mode 0600). A stolen database alone is
useless, so **keep the data folder private as a whole**; see [Security](/running/security).

The key expires. Mate shows the date under Settings and warns two weeks ahead; paste a new key there.

## 3. After setup

Mate reads each car once and then follows the [request budget](/how-it-works/request-budget). The **setup guide** opens: it
asks for what the API does not report (battery capacity, tank size, prices, home place) and shows what else Mate can do,
from the trip import to Home Assistant. Energy and costs need the battery capacity or the tank size, so start there.

[Recommended setup](/getting-started/after-setup) explains each step, with the usable battery capacity of common models.

## Forgot the password?

Reset it on the command line. The password is read twice at a hidden prompt, never from an argument. The running app
notices at once and signs every old session out.

```bash
docker compose exec -u 10001 skoda-mate python -m skoda_mate reset-password  # Docker
ddev exec uv run --python 3.15 python -m skoda_mate reset-password           # DDEV
.venv/bin/python -m skoda_mate reset-password                                # host install, same DB_PATH
```

Add `--email you@example.com` to change the address, or to create the login when there is none. The Škoda API key is
not affected.
