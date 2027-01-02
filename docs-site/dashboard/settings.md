# Settings

Everything you set once: display, what the API does not report about your car, polling, the API key, integrations and
your data.

## Setup guide

How many steps of the [recommended setup](/getting-started/after-setup) are done, and the way back to the guide. It is also
where to go after hiding its card on Overview.

## Display

Language (fifteen languages), units (kilometres or miles) and theme (automatic, light or dark). Automatic follows the
system setting.

## Battery capacity

Škoda does not report the battery size. Mate needs the usable capacity in kWh to turn a change in battery level into
energy, consumption and cost.

- **Per car**: 10 to 200 kWh. A plug-in hybrid or hybrid needs its own value here.
- **Default for new vehicles**: used for electric cars without their own value, never for a plug-in hybrid (see
  [Drivetrains](/how-it-works/drivetrains#what-each-drivetrain-needs-in-settings)).

Saving recalculates the energy of every trip and charge Mate worked out from the battery level, back to the start. Trips
from the MyŠkoda app's export keep the car's own figures.

## Fuel

Tank capacity per car (10 to 200), and the unit: litre, or kilogram for CNG. Together with the fuel price on
[Prices](/dashboard/prices), this turns the fuel level into consumption and cost.

## Energy manager (EMS)

- **evcc**: connect your [evcc](/integrations/evcc) to price home charges with their real cost and solar share.
- **Other energy manager**: an energy manager that charges with solar surplus pauses charging when there is too little
  sun, and the car reports that as an error. Tick **I charge with an energy manager** to show such pauses as "Charging
  interrupted" instead. Other charging errors still show. With evcc connected, Mate tells evcc's pauses from real errors
  by itself.

## Polling

| Setting | Range | Default |
|---|---|---|
| Idle interval | 180 to 21600 seconds | 1200 (20 minutes) |
| Active interval | 180 to 3600 seconds | 300 (5 minutes) |
| Command reserve | 0 to 10 requests per hour | 4 |

The card adds them up as requests per hour and warns when the schedule would exceed Škoda's limit. See
[Request budget and polling](/how-it-works/request-budget).

**Wake up the car automatically** wakes a car stuck in "charging" after a set time, 15 minutes to 4 hours. See
[Wake up car](/how-it-works/wake-up#automatic-wake-up-after-charging).

## MyŠkoda API key

- The connection state of each car, when the key expires, and the last successful reading. Mate warns two weeks before
  the key expires.
- **Add another car** by VIN, up to 5. The stored key must cover it. **Remove this car** stops reading it; its history
  stays. See [Several cars](/how-it-works/several-cars).
- **Replace the API key** opens the setup page: the key is entered there, never on this dashboard.
- **S-PIN**: 4 digits, needed only to start the auxiliary heater. Stored encrypted and never shown again.
- **Disconnect from Škoda** stops reading and deletes the stored key and S-PIN. Trips, charges and settings stay.

## Automation

Signed webhooks to your own URL when a trip or charge starts or ends, the charge limit is reached, the battery runs
low, the car arrives at or leaves a place, and more. See [Webhooks](/integrations/webhooks).

## MQTT → Home Assistant

Broker, port, user, password, topic prefix, discovery, **Test connection**. Settings here replace the `MQTT_*`
environment variables. **Allow commands from Home Assistant** adds buttons and a charge-limit slider. The card has a
step-by-step guide; the full reference is the [Home Assistant guide](/integrations/home-assistant).

## Data

- **Export CSV**: trips, charges, events and readings.
- **Import trip history** from the MyŠkoda app's trip export (see [Import](/dashboard/trips#import)).
- **Database backup**: a consistent copy of the whole SQLite database. Keep it private: it holds positions and, encrypted,
  your API key. It cannot be decrypted without `secret.key` from the data folder.

## Dashboard login

The signed-in account and **Change the dashboard login**, which asks for the current password even in a signed-in
browser.
