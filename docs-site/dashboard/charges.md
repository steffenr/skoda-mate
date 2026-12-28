# Charges

Every charging session: the ones Mate watched live, the ones it inferred from a rise in battery level, and public
charges read off an imported trip. How they are detected is explained in
[How trips and charges are derived](/how-it-works/trips-and-charges#charges). The page appears for electric cars and
plug-in hybrids.

![Charges page of the demo Enyaq](../../docs/screenshots/charges.jpg)

## The list

- **Filters**: Home or Public, and a date range. **Export CSV** downloads the filtered list.
- **Totals**: sessions, energy charged, total cost, the split **Home vs public** and **AC vs DC**.
- Each row shows the time, place, energy, battery levels, duration, average power and cost, with markers:

| Marker | Meaning |
|---|---|
| Home / Public | Where the charge happened, which decides its price |
| *guess* | The place is unknown, so the home price was used |
| *inferred* | Not measured live, read off the battery level between two moments |
| *manual* | Cost entered by you |
| Solar share | Measured by [evcc](/integrations/evcc) |
| Charging now | The session is still open |

Costs are estimates based on your prices unless you enter the real total.

## A charge's page

![A DC charge's page: 12.6 kWh from 65 to 80 %, up to 78 kW, with its charging curve](../../docs/screenshots/charge.jpg)

- **Delivered energy**, **battery start → end**, charge target, duration, average and maximum power.
- **Delivered vs into the battery**: energy from the grid against energy that reached the battery, and the difference
  as charging efficiency. 5 to 15 % loss is normal. Both are estimates.
- **Charging curve** from the readings during the session. Shaded parts had no readings; short peaks can be missing.
  "end estimated" marks an end Mate did not see.
- **Cost** and how it was calculated: your manual total, evcc's real price with its solar share, the place's price,
  your tariff, or the split by cheaper times. See [What a charge costs](/how-it-works/costs#what-a-charge-costs).
- **Where was this charged?** Auto, Home or Public. **This is where home is** sets the home position from this charge.
- **Set cost** enters the real total, up to 1 000 000; **Set price per kWh** a price for this charge only. Both can be
  cleared again.
- **Note** and **Location** on a map.

An inferred charge, or one read from a trip export, explains which values are missing and why: the API reports the
charge type and power only while the car is charging, and has no history to ask afterwards.
