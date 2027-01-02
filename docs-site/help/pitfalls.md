# Pitfalls

The mistakes that cost people time, and how to avoid them.

## No battery capacity set

**Symptom:** trips show no energy, consumption or electric cost; inferred charges have no kWh.

The API does not report the battery size. Enter the usable capacity in the setup guide or under
[Settings → Battery capacity](/dashboard/settings#battery-capacity); [these are the values of common
models](/getting-started/after-setup#battery-capacity). Saving recalculates every trip and charge read off the
battery level, back to the start.

## A plug-in hybrid without its own capacity

**Symptom:** a plug-in hybrid shows no electric energy, although a default capacity is set.

The default is meant for electric cars and is never used for a plug-in hybrid: a 77 kWh default would turn a 15 % drop
into 11.55 kWh. Enter the plug-in hybrid's own capacity for that car. See [Drivetrains](/how-it-works/drivetrains).

## A fuel car without tank size or fuel price

**Symptom:** no fuel consumption, fuel cost "unknown", trip totals marked as partial.

The API reports neither. Set the tank size under [Settings → Fuel](/dashboard/settings#fuel) and the fuel price on
[Prices](/dashboard/prices).

## An API key for one car only

**Symptom:** adding a second car fails with "This API key is not allowed to access that vehicle".

A key covers the cars chosen when it was created. Create a new key in the MyŠkoda app with all your cars, and enter it
on the setup page.

## A reverse proxy without the right forwarded IPs

**Symptom:** everybody is throttled together after a few wrong passwords.

Behind a reverse proxy, Mate sees the proxy's address unless uvicorn trusts its headers. Start it with
`--proxy-headers --forwarded-allow-ips=<proxy network>`. Never use `--forwarded-allow-ips='*'`: anyone could then claim
any address and slip past the per-address limit. How to set it in Docker, with Caddy or nginx examples:
[Reverse proxy](/running/reverse-proxy).

## `data/` that others can read

**Symptom:** none, until someone copies it.

`data/` holds the database, the encrypted API key and S-PIN, and `secret.key`, which decrypts them. Do not put it on a
share other household users can open, and keep backups private.

## A backup without `secret.key`

**Symptom:** after a restore, Settings says "Could not read the stored key", and the S-PIN and MQTT password are gone.

The database alone cannot be decrypted. Back up the whole `data/` folder with Mate stopped, or the database backup from
Settings together with `secret.key`. Without it, enter the key and passwords again; trips and charges are unaffected.
See [Backup and update](/running/backup-and-update).

## Waking the car too often

**Symptom:** the car stops accepting remote requests for a while ("The car declined the request").

Every wake-up keeps the car's electronics awake and draws on its 12 V battery. Too many, and the car blocks remote
access to protect it. Use *Wake up car* when you need a fresh reading, not on a schedule. The automatic wake-up has
its own limits (3 a day, an hour apart). See [Wake up car](/how-it-works/wake-up).

## Polling faster than Škoda allows

**Symptom:** the counter is amber all day, commands say "Škoda's request limit is used up".

Shorter intervals in Settings → Polling read the car more often, but the hour still has a fixed number of requests (the limit shown on System, under Request budget). The card
warns when the schedule would exceed the limit. Keep at least the default reserve for commands.

## Expecting a restart to read the car at once

A restart waits the normal interval since the last request. Use *Refresh now* for an immediate reading; it uses the
command reserve.

## MQTT environment variables that seem ignored

**Symptom:** a changed `MQTT_HOST` in `.env` has no effect.

The `MQTT_*` variables are a fallback for older installs. Once the MQTT card in Settings has been saved, its settings
win. Change the broker there.

## Demo mode looks editable

**Symptom:** webhooks and MQTT can be edited in the demo, but nothing arrives.

The demo sends nothing over the network: no webhook deliveries (**Send test** is refused), no MQTT, no evcc, no
dashboard login. Start without `DEMO=1` to connect a real car.

## Demo data in the real database

Run the demo on a scratch database (`DB_PATH=/tmp/demo.db`). In DDEV, the site opens the real data of the checkout.
