# Costs and prices

The API reports no prices and no costs. Every cost in Mate comes from prices you enter on the **Prices** page, from the
price of a [place](/how-it-works/places), from [evcc](/integrations/evcc) for home charges, or from a total you type on
a charge or trip. Costs are estimates unless you enter the real total.

Costs are computed when a page is shown, from the charges and prices as they are now. Nothing is stored, so correcting
a price or a charge changes every figure that depends on it.

## Quick answers

| Question | Answer |
|---|---|
| Why does a cost say "unknown" instead of 0? | An input is missing: energy, a price, or the battery capacity. Unknown is never shown as 0. |
| Why does a trip cost more after a DC stop? | A trip costs what the energy in the battery cost, and the DC stop raised that price. |
| I changed my home price. Do old charges change? | No. Prices have a history; each charge and trip uses the price of its own date. |
| How do I enter a night rate? | Add cheaper times of the week on the Prices page. Home charges are split by when they ran. |
| Why don't Trips and Charges add up to the same amount? | They measure different things. The Trips page shows the [balance](#trips-against-charges) between them. |

## The prices you set

| Price | Used for |
|---|---|
| Home, per kWh | Charges at home, and the battery's starting price |
| Public AC, per kWh | Public charges that are not DC |
| Public DC, per kWh | Public DC charges |
| Fuel, per litre or kilogram | Fuel used on trips; set per car |
| Currency | 1 to 4 letters, EUR by default |

Each price has a **history**. A new price applies from the date you give it; earlier charges and trips keep the price of
their own date. Before the first entry of a series, that first entry applies, so an upgrade never changes old figures.
You can edit or delete history entries on the Prices page.

### Cheaper times at home

A cheaper home price at set times of the week (night rate, weekend rate) is up to seven windows, each with its weekdays,
start, end and price, in one time zone. A window that ends at or before its start runs past midnight; one whose start
equals its end lasts a whole day. Windows may not overlap, so every moment has exactly one price.

A home charge priced at the home rate is split by the share of its time inside each window, assuming constant power.
Only charges Mate watched from start to end are split. An inferred charge, a charge from a trip export, or one with an
estimated end keeps the plain home price: spreading its energy over a guessed span would be a guess shown as a number.

## What a charge costs

Mate goes down this list and takes the first that applies:

| Order | Source | Detail |
|---|---|---|
| 1 | Your total | A total typed on the charge wins over everything. |
| 2 | Your price per kWh | Typed on the charge; the place's minute price and session fee are still added. |
| 3 | evcc | A home charge evcc metered costs what evcc says, with its solar share. |
| 4 | The place's rate | Price per kWh, per minute and a session fee, or Free, as they were on the charge's date. |
| 5 | Your prices | Home, public AC or public DC, by where the charge happened, split by cheaper times at home. |

A charge without energy has an unknown cost under 2, 4 and 5.

### Home or public

The price kind follows from where the charge happened. Mate takes the first of these that applies:

1. Your choice on the charge.
2. The place it is linked to: a home place is home, any other place is public.
3. An evcc session: home.
4. DC charging: public.
5. The distance to the home position on the Prices page: within its radius is home.

If none applies, the home price is used and the cost is marked as a guess.

## What a trip costs

**A trip costs what the energy in its battery cost.** Not today's home price, but the mix of every charge before it:

```
new price = (level before × old price + level added × rate of the charge) ÷ level after
rate of the charge = what the charge cost ÷ kWh that reached the battery
```

So a DC stop raises the price of the trips after it, a solar charge lowers it, and a night-rate charge counts at the
night rate. Charging losses are inside the price: you pay per kWh from the wall and use per kWh in the battery. Driving
never moves the price. A charge with unknown cost leaves it as it is; a free charge moves it, because 0 is a price.

Before the first priced charge, the battery holds energy at the home price of that moment plus charging losses, so
imported trip history keeps a cost.

On a car with a fuel tank, a trip that ends with more charge than it started with adds that rise at 0: the engine or
recuperation made it, and the fuel already paid for it.

A trip's cost is then:

| Part | How |
|---|---|
| Electric | Energy used × the price of the energy in the battery at the trip's start, or the price you typed on the trip |
| Fuel | Fuel used × the fuel price of the trip's date, or the price you typed on the trip |
| Total | The sum of the known parts. A part that applies but cannot be priced marks the total as partial. |

A total typed on the trip (or imported from the MyŠkoda CSV) stays as it is. Mate only splits it into electric and fuel
where the amounts allow.

## Trips against charges

The Charges total and the Trips total for the same days are rarely equal, and they should not be. The Trips page shows
how they relate:

```
charged = used on trips + lost while parked + change in the value of the battery + the rest
```

- **Used on trips**: the electric cost of the trips.
- **Lost while parked**: the battery drain while standing, priced (see [Parked loss](/dashboard/activity#parked-loss)).
- **Change in the value of the battery**: level × capacity × the price of its energy, at the end minus at the start. A
  full battery at the end of the month is money not yet driven.
- **The rest**: what no charge Mate knows the price of paid for: a rise Mate did not see, a charge without a cost, a
  plug-in hybrid's own energy, and rounding of the battery level (1 % is about 0.6 to 0.8 kWh).

A large rest is a hint to look for charges without a cost or price.

## Cost per 100 km

**Statistics → Overview** divides what the trips cost by the distance of the same trips:

```
cost per 100 km = cost of the trips ÷ distance of those trips × 100
```

The charges of the period are not in it. They can cover other days than the trips (after an import of trip history, for
example), and part of what was charged is still in the battery or was lost while parked. Charging losses are in the
figure, because they are in the price of a trip.

A trip without a known cost is left out with its distance, and so is one where only part of the cost is known, such as
a plug-in hybrid's trip without a fuel price. The tile then says "{n} of {total} trips with a known cost". If no trip
has one, it shows "–".

## What every cost needs

| Missing | Effect |
|---|---|
| Battery capacity (Settings) | No energy on trips or inferred charges, so no electric cost |
| Tank size (Settings) | No fuel use on trips |
| Fuel price (Prices) | Fuel cost and the total unknown, never 0 |
| Energy on a charge | Its cost unknown, unless you type a total |

A plug-in hybrid needs its own battery capacity: the global default in Settings is meant for electric cars and is not
used for it. See [Drivetrains](/how-it-works/drivetrains).
