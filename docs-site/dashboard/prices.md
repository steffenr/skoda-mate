# Prices

What each kWh and each litre costs you. The API reports no prices, so every cost in Mate starts here. How the prices
are applied is explained in [Costs and prices](/how-it-works/costs).

![Prices page of the demo Enyaq: the home price and cheaper times](../../docs/screenshots/prices.jpg)

## Prices per kWh

| Field | Used for |
|---|---|
| Home | Home charges, and the price of the energy in the battery before the first priced charge |
| Public AC | Public charges that are not DC |
| Public DC | Public DC charges |
| Currency | A short code such as EUR |

Prices must be between 0 and 1000 per kWh, which covers every supported currency. **Save prices** sets them from now
on. Earlier trips and charges keep the price of their date.

## Fuel price

Per litre, or per kilogram for CNG, and per car, between 0 and 1000. Without it, fuel cost and trip totals show as
unknown.

## Cheaper price at certain times

A night or weekend rate at home. Each window has a start, an end and a price per kWh; with **Different times per
weekday** each window gets its own days. All windows share one time zone.

- A window that ends before it starts runs past midnight. The same start and end mean the whole day.
- Windows may not overlap.
- **Applies from** dates the change. Charges from that date on use the new times, earlier ones keep theirs.
- A home charge is split by how much of its time fell in a window; the rest costs the home price.
- Charges whose charging time Mate does not know keep the home price: inferred charges and charges with a guessed end.
- A home place with its own price (on [Places](/how-it-works/places)) keeps that price.

With evcc set up, evcc's price wins for the charges it metered and follows evcc's own time-based or dynamic tariff. Set
a night rate in evcc then, not here: these times apply only to home charges evcc has no price for, such as at a socket.

## evcc

With [evcc](/integrations/evcc) connected, the page shows the grid price and feed-in tariff from evcc. **Override
feed-in tariff** exists for the rare case evcc cannot provide one; otherwise leave it, because a second value here can
drift apart from evcc's.

## Price history

Every price has a history, newest first. A price applies from its date until the next change.

- **Add a price change** fills in the past: a price change from last spring, say, so trips since then are priced right.
- **Edit** changes a point's date or price. **Delete** removes it; trips and charges at that date then use the point
  before it. The last price of a kind cannot be deleted.

## Home place

Charges within the radius of the home position count as home charges. **Use current parking position** sets it from
where the car stands now. The home place is a [place](/how-it-works/places) like any other, so it can also carry its
own price.
