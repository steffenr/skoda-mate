# Overview

The first page: the car as it was at the last reading, plus the latest trip and charge.

![Overview of the demo Enyaq](../../docs/screenshots/overview.jpg)

## What you see

| Card | Content |
|---|---|
| Finish setting up Mate | The next open step of the [setup guide](/getting-started/after-setup) and how many are done. *Hide* removes the card; the guide stays in Settings. |
| Header | Car picture and name, the last reading, the [request counter](/how-it-works/request-budget#the-counter), *Refresh now* and [Wake up car](/how-it-works/wake-up). With two or more cars, the car switcher. |
| Battery | Battery level, electric range, charge limit. While charging: power, the level it charges to, time left and when it is done. |
| Fuel | Fuel level and fuel range, for cars with a tank. |
| Total range, odometer | The car's own figures. Mate never adds electric and fuel range up itself. |
| Climate | On or off, target temperature, when it is ready. |
| Plug | Connected or not, cable locked or unlocked. With [evcc](/integrations/evcc), what evcc says about the wallbox. |
| Position | A map of where the car is parked and when that was reported. While driving: "the position is not reported while moving". |
| Last trip | Distance, duration, energy or fuel, consumption. "Driving now" while a trip is open. |
| Last charge | Energy, maximum power, cost. "Charging now" during a charge. |
| Parked, last 7 days | The battery lost while standing. See [Parked loss](/dashboard/activity#parked-loss). |
| Battery, last 48 hours | Battery level and charging power, or the fuel level for a car without a battery. |
| Quick controls | Start and stop charging, climate and ventilation, if the car offers them. |

Cards that do not apply to the car are left out: a diesel has no battery card, an electric car no fuel card (see
[Drivetrains](/how-it-works/drivetrains)).

## Reading the state

- The header says when the car last reported. A charging, climate or driving state older than 30 minutes is marked as
  **probably asleep**: the state may be out of date. See [Sleeping cars](/how-it-works/request-budget#sleeping-cars).
- Before the first reading, the page says "Mate is asking Škoda for the first time".
- Doors, windows and the lock state are read-only. The API cannot lock or unlock.

## Quick controls

A command is sent at once and costs one request. Škoda confirms only that it accepted the request, so the button shows
"Waiting for the car to confirm …" until the next reading, about 45 seconds later. **Start charging** needs the cable
plugged in. Everything else is on [Control](/dashboard/control).

## On a phone

The dashboard fits a phone screen. The sidebar becomes a tab bar at the bottom with Overview, Trips, Charges (for cars
that charge), Control and *More* for the other pages; the header keeps *Refresh now*, *Wake up car* and the theme switch as icons.

<div class="phone">

![The Overview on a phone: the car picture, battery level and the tab bar at the bottom](../../docs/screenshots/overview-mobile.jpg)

</div>
