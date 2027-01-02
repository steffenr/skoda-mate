# How trips and charges are derived

The official API has no trip log and no charging history. It answers each request with one reading of the car as it is
now (see [The official API](/how-it-works/official-api)). Every trip and every charge in Mate is therefore **derived**
from a series of such readings, taken every 5 to 20 minutes.

That works well, but it has limits, and Mate marks them instead of hiding them. This page explains the rules, so you
can tell what a figure is based on.

## Quick answers

| Symptom | Why |
|---|---|
| A trip starts a few minutes before the first reading that saw the car moving | Mate places the start back by the distance already driven. |
| A trip is marked **≈** | Mate only saw the odometer jump between two parked readings, not the drive itself. |
| A trip has no route line | The car reports no position while driving. Mate knows only where it stood before and after. |
| A short trip is missing | Drives under 0.5 km are treated as noise. A drive that starts and ends between two readings shows up only as an odometer jump. |
| A trip shows no energy | No battery capacity is set (Settings), the battery level did not drop, or it rose by a charge Mate has no record of. |
| A charge's end is marked **≈** | Mate had no reading when it ended, so the end is estimated. |
| A charge appears that Mate never saw | The battery level rose while nobody watched: an *inferred* charge. |
| One solar charge shows up as two | The car was silent for hours between two "charging" reports. See [Sleeping cars](#sleeping-cars-and-repeated-reports). |

## Trips

Two values drive trip detection: the parking state (`IN_MOTION` or `PARKED`) and the odometer.

### A drive Mate sees

1. **Start.** The first reading that says `IN_MOTION` opens a trip. That reading usually comes mid-drive, so if the
   odometer is already ahead of the last parked reading, Mate places the start that far back, at a typical 45 km/h, but
   never before that parked reading. Start position, battery level and fuel level come from the last parked reading.
2. **During.** Each reading updates the battery level at the end.
3. **End.** A reading that definitely says `PARKED` ends the trip. A reading without a position part does not: an
   unknown state never ends a drive. A trip still open after 6 hours is closed with what is known. The end time is the
   car's own timestamp for the parking position when it is plausible, else the time of the reading.

A trip whose odometer moved less than 0.5 km is dropped: the car moved, but not far enough to be a drive.

### A drive Mate missed

A short drive can start and end between two readings. Mate then sees only that the odometer moved while the car was
parked both times. It records a trip marked **≈**, placed before the second reading at 45 km/h. If the jump implies
more than 250 km/h on average, it is no trip (the odometer source changed, or readings were lost for long) and Mate
leaves an `odometer_jump` entry in Activity.

### What a trip carries

| Value | How |
|---|---|
| Distance | Odometer at the end minus odometer at the start |
| Duration, average speed | From the start and end times |
| Electric energy | (Battery level drop + level charged on the way) × battery capacity. Needs the capacity in Settings, because the API does not report it. |
| Fuel | Fuel level drop × tank size, for trips of 2 km or more. A rise (refuelling) is never negative consumption. |
| Consumption per 100 km | Only for trips of 2 km or more; shorter ones round to nonsense. |
| Route | Two points: where the car stood before and after. |
| Places | The [places](/how-it-works/places) the start and end positions fall into. |
| Cost | See [Costs and prices](/how-it-works/costs). |

On a car with a fuel tank, an unchanged battery level means "no electric energy", not "0 kWh": a petrol-only stretch of a
plug-in hybrid is not stored as an electric trip.

### Charging during a trip

A charging stop can fall inside one trip, for example when the car did not report that it was parked. Mate then adds
the level charged during the trip to the drop between start and end. From 36 % to 49 % with a charge from 27 % to 80 %
on the way, the trip used 40 points of the battery.

This needs the charge in Mate's charge list. Without it the trip shows no energy if the level rose, and too little if
it fell. The trip export from the MyŠkoda app has the car's own figure
([CSV import](/dashboard/trips)).

### Merging and splitting

A short stop (fuel, a bakery) splits one journey into two trips. **Merge with the next trip**, on a trip's page, joins
it with the next one if they are at most 6 hours apart, up to 12 parts. Distance and energy are added. When the energy
of one part is unknown, Mate takes the battery levels at both ends plus the charges in between. If no charge was recorded
next to that part, the merged trip shows no energy and no consumption, because a partial sum spread over the whole
distance would be too low. The first trip
keeps its id, note and links. The original rows are stored, so you can undo the merge, and a later CSV import does not
bring the parts back.

## Charges

A charge is detected from the charging state (`CHARGING`) and the charging power the car reports.

### Start

The first reading that says `CHARGING` opens a charge with its position, place, type (AC/DC) and charge limit. When the
reading before it was less than 30 minutes earlier and said "not charging", its battery level is used as the start
level (if the car was moving then, only when it is the lower of the two), since that is closer to the real start.

### Energy

Between two reports of the same charge, the energy is the average of the two power readings times the time between
them. Across a hole of more than an hour, the power readings say nothing (the charge may have stopped in it), so Mate
uses the rise in battery level instead: rise × capacity ÷ charging efficiency.

The **charging efficiency** (battery energy per kWh from the wall) is measured over the car's own charges that Mate
watched and that added at least 20 points. Until there are such charges, and when the measurement is below 60 % or not
below 100 %, Mate assumes 90 %.

Each charge also stores the energy that reached the battery (level rise × capacity). When no usable power reading came
in at all, that figure is used for the charge too. Such a charge does not count towards the charging efficiency or the
[capacity estimate](/dashboard/battery#the-capacity-estimate-is-not-battery-health), because nothing was measured at the
wall. On a car that never reports its charging power, the efficiency stays at the assumed 90 %.

### End

A charge ends on a definite reading: one with a charging state that is not `CHARGING`, or with the plug disconnected. A
reading without a charging part is unknown, not "ended", which matters shortly after a drive, when that part is often
missing. A charge with no "charging" report for 3 hours is closed as well.

When the reading that saw the charge over came more than an hour after the last "charging" report, the real end lies
somewhere in between. Mate estimates it from the last charging power and the remaining rise in battery level, or from
the car's own "time to full", and marks the end **≈**. The estimate is never later than the reading that saw the charge
over.

### Sleeping cars and repeated reports

A car that falls asleep keeps its last report, and Škoda returns it at every request. Mate looks at the car's own report
time and counts each report once:

- A repeated "charging" report adds no energy. Its power is not counted again at every poll.
- A charge ends after its last real "charging" report, not when the car next wakes up.
- Hours of silence between two real "charging" reports, while Mate kept asking, make **two charges**. That is what an
  energy manager does when it pauses at sunset and resumes the next morning.

Charges recorded before these rules existed were replayed over the stored readings once, on upgrade.

### Inferred charges

Mate sees a charge only while it polls during it. A charge at a public charger on a long trip, or one during a quiet
night, can slip through. So Mate also looks for **rises in battery level with no driving in between**: every trip stores
its start and end level, so a trip that starts higher than the previous one ended proves a charge.

Such a rise of at least 3 points becomes an *inferred* charge:

- Its time is only "somewhere between the two moments".
- Its energy is the rise × capacity, divided by the efficiency for the wall figure.
- Its type (AC/DC) is unknown.
- A live-detected charge that overlaps it always wins; the inferred row is dropped.
- Your edits (note, place, cost) keep it.

Inferred charges cover the last 45 days at every new rise, and the whole history at start and after a CSV import.
Saving the battery capacity recalculates the energy of all of them, and of the trips Mate recorded itself.

## Markers

| Marker | Meaning |
|---|---|
| **≈** on a trip | Seen only as an odometer jump, merged with such a part, or closed by a data-quality fix |
| **≈** on a charge end | End estimated, no reading when the charge stopped |
| *Inferred* | Read off a rise in battery level, not watched live |
| Unknown (–) | Missing input, never shown as 0 |

The data-quality card counts these, and fixes what can be fixed safely; see
[Data quality](/dashboard/activity#data-quality).
