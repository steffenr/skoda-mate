# Data, storage and privacy

**Scope** — SQLite storage, derived trips and charges, prices, secrets and backups.

**Related knowledge** — [Entry point](../../AGENTS.md) · [Škoda API](api.md) · [Backend](backend.md) · [Trips and charges](../../docs-site/how-it-works/trips-and-charges.md) · [Costs](../../docs-site/how-it-works/costs.md) · [Backup and update](../../docs-site/running/backup-and-update.md) · [Security](../../docs-site/running/security.md)

## Rules and decisions

### Storage

- [schema.py](../../skoda_mate/schema.py) owns the SQLite schema. `migrate()` is additive and idempotent: new tables
  with `CREATE IF NOT EXISTS`, new columns through `EXTRA_COLUMNS`. A database from an older version upgrades in
  place and nothing is ever dropped.
- [store.py](../../skoda_mate/store.py) holds the key/value settings, the latest copy of each API section and the
  request ledger. Several writes that belong together go through `transaction()`.
- **Real data.** `data/` holds the live database and `secret.key`. Run demos and experiments on a scratch database
  (`DB_PATH=…`), never on the live one.

### Secrets

- The Škoda credentials are encrypted at rest with Fernet through [SecretBox](../../skoda_mate/secrets_store.py); the
  key is `secret.key` beside the database (mode 0600). The dashboard password is only ever a salted hash
  ([auth.py](../../skoda_mate/auth.py)).
- Logins come from the setup form, never from environment variables. Keep secrets out of logs, API responses, MQTT and
  webhook payloads, and Git.

### Derived trips and charges

- The official API has no history: [recorder.py](../../skoda_mate/recorder.py) derives trips and charges from
  snapshots (odometer, parked/driving state, charging power). Times are accurate to the poll interval; trips found
  only through an odometer jump carry `approx=1`. Energy needs the battery capacity the user enters.
- Costs are computed on read from the price in effect at the event: a manual override first, then a place's rate of
  that date ([pricing.py](../../skoda_mate/pricing.py)), then evcc's metered cost, then the price timeline.
  [costs.py](../../skoda_mate/costs.py) owns the rules; every figure says where it came from. Unknown is never zero.
- Trips and parked loss cost what the energy in the battery cost ([blend.py](../../skoda_mate/blend.py),
  [balance.py](../../skoda_mate/balance.py)); the home-price split by off-peak times is
  [offpeak.py](../../skoda_mate/offpeak.py). The rules and their reasoning are in [DASHBOARD.md](../DASHBOARD.md) and
  the user guides.

## Pitfalls

- Two threads editing the same rows without `transaction()` can lose a write.
- A migration that drops or renames something breaks existing installs; keep it additive.
- A missing price is unknown, not 0; a zero would make the statistics lie.
- A copy of the database alone leaks nothing usable, but a leaked `secret.key` next to it does; keep both out of Git
  and backups you share.

## Verification

Run [test_recorder.py](../../tests/test_recorder.py), [test_pricing.py](../../tests/test_pricing.py),
[test_costs.py](../../tests/test_costs.py), [test_blend.py](../../tests/test_blend.py),
[test_offpeak.py](../../tests/test_offpeak.py), [test_merge.py](../../tests/test_merge.py) and
[test_importer.py](../../tests/test_importer.py). Exercise a backup and restore on a scratch database before changing
the schema.
