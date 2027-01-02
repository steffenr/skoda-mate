# Battery

The battery level over time, the car's charging settings, and an estimate of the battery's capacity. The page appears
for cars with a battery: electric cars, plug-in hybrids and hybrids.

![Battery page of the demo Enyaq](../../docs/screenshots/battery.jpg)

## What you see

| Card | Content |
|---|---|
| Battery history | Battery level and charging power over the chosen period |
| Charging settings | Charge limit, battery care limit and mode, preferred charge mode, maximum current, unlock plug when charged, as the car reports them |
| Charging profiles | The car's saved charging locations, with their targets, minimum charge, time windows and timers. Edit them on [Control](/dashboard/control#charging-profiles). |
| Battery capacity estimate | Wall energy per 100 % of charge, over time |
| Projected range | The range at 100 %, from the car's own range figures. See [Projected range](/dashboard/statistics#projected-range). |

## The capacity estimate is not battery health

Škoda does not report battery health (SoH). Mate shows the energy drawn from the wall for 100 % of charge instead. It
includes charging losses, so it is higher than the usable capacity, and it moves with temperature and charging speed.

It needs AC charges of at least 30 % that Mate saw from start to end and for which the car reported its charging power,
and the battery capacity from [Settings](/dashboard/settings#battery-capacity). Until there are such charges, the card
says "No qualifying charges yet"; on a car that never reports its charging power, it stays that way.

Next to the estimate, the page shows the nominal capacity you entered and the measured charging efficiency. The
efficiency needs charges of at least 20 points for which the car reported its charging power.
