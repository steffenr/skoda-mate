# Recommended setup

After the first connection Mate opens its **setup guide**: one page with everything worth setting, in the order below. You
can enter the values right there, skip what you do not want, and come back at any time under Settings → *Setup guide*.
Overview shows the next open step until you finish or hide it.

![The setup guide after a first connection](../../docs/screenshots/setup-guide.jpg)

## The order that works best

| Step | Why | Without it |
|---|---|---|
| 1. [Battery capacity](#battery-capacity) | Turns the battery level into kWh | No energy, consumption or electric cost |
| 2. [Tank size and fuel price](#tank-size-and-fuel-price) | The same for a car that burns fuel | No fuel consumption or cost |
| 3. [Electricity prices](#electricity-prices) | Your own costs | Costs use Mate's example prices |
| 4. [Home place](#home-place) | Tells home from public charging | No split between home and public |
| 5. [Trip import](#import-your-trip-history) | Fills in the months before Mate | The history starts today |
| 6. [Backup](#back-up-the-data-folder) | The API keeps no history | A lost folder is a lost history |
| 7. [Home Assistant](#pass-it-on), evcc, webhooks | Passes the data on | Mate works on its own |

A plug-in hybrid gets both step 1 and step 2; a diesel gets no step about charging. With several cars, switch the car at the
top of the page: capacity, tank size and import are set per car.

## Battery capacity

Škoda's API does not report the battery size. Enter the **usable (net)** capacity: the gross figure in some brochures is
higher and would make every trip look thirstier than it was. Common values in kWh:

| Model | Gross | Usable: enter this |
|---|---|---|
| Elroq 50 | 55 | 52 |
| Elroq 60, Enyaq 60 | 63 | 59 |
| Elroq 85, Enyaq 85 (also 85x) | 82 | 77 |
| Elroq RS | 84 | 79 |
| Octavia iV | 13 | 10.4 |
| Superb iV, Kodiaq iV (current generation) | 25.7 | 19.7 |

Batteries change between model years (a later Elroq 60 has 61 gross and 58 usable, for example), so check the data sheet of
your own car. You can correct the value later: Mate recalculates every trip and charge it worked out from the battery level.

## Tank size and fuel price

Needed for a car with a combustion engine, plug-in hybrids included. Take the tank size from the car's manual. A CNG car
uses kilograms. Keep the fuel price current on [Prices](/dashboard/prices#fuel-price): a new price applies from that day on.

## Electricity prices

One price per kWh each for home, public AC and public DC. Until you save your own, Mate calculates with examples.

- On a new installation the first prices apply from the start, so trips you import afterwards use them too.
- With trips or charges already recorded, new prices apply from now on and past costs stay as they are. Tick **Also use these
  prices for the trips and charges recorded so far** if Mate has calculated with its examples until now.
- Prices you set yourself earlier are never changed for the past.
- A price that was different in the past goes into the [price history](/dashboard/prices#price-history).
- A cheaper night tariff goes under [Cheaper price at certain times](/dashboard/prices#cheaper-price-at-certain-times).
- If you charge for free or at a fixed price somewhere, give that [place](/how-it-works/places) its own price.

## Home place

When the car stands at home, press **Use current parking position**. Otherwise set the home place on the map under
[Places](/how-it-works/places). Charges within its radius count as home charges, back to the start.

## Import your trip history

The MyŠkoda app keeps roughly the last seven months of trips. Export them as CSV and [import](/dashboard/trips#import) the
files: Mate adds the trips and works out the charges between them from the battery levels. Do this soon, because the app drops
its oldest trips. With capacity, prices and home place set first, the imported trips and charges show the right costs at once.

If you use [evcc](/integrations/evcc), connect it after the import. Mate gives evcc's past sessions to the home charges it
already knows, so those get their real cost. evcc adds no charges of its own.

## Back up the data folder

Your history exists only in Mate's data folder. Back up the **whole folder** on a schedule. It also holds `secret.key`:
without that file the stored API key and passwords cannot be decrypted. The download under Settings contains the database
only. Both ways are described in [Backup and update](/running/backup-and-update).

Mate cannot see a copy you make outside it, so tick this step yourself with **I have a backup**.

## Pass it on

Set up only what you use, in this order:

1. **[Home Assistant over MQTT](/integrations/home-assistant)**: the car appears as a device with sensors and commands.
   Start here if you run Home Assistant.
2. **[evcc](/integrations/evcc)**: if evcc runs your wallbox. Home charges then cost what they really cost, with their solar
   share.
3. **[Webhooks](/integrations/webhooks)**: for everything else, such as Node-RED, n8n or your own script.

## When you are done

- Leave [polling](/how-it-works/request-budget) as it is. The defaults fit Škoda's request limit.
- Give Mate a few days. Trips and charges appear as the car reports them.
- Something looks wrong? The [pitfalls](/help/pitfalls) list the usual causes.
