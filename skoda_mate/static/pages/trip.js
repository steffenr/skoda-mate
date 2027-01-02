// Trip detail: stats, start/end map (straight line only), editable note, explanations, charges during the trip, prev/next.
import { h, mount } from '../lib/dom.js';
import { icon } from '../lib/icons.js';
import { asyncButton, banner, button, card, chip, confirmDialog, empty, enableOnChange, field, kv, loading, stat, toast } from '../lib/ui.js';
import { mapView } from '../lib/mapview.js';
import * as f from '../lib/format.js';
import { MAX_FUEL_PRICE } from '../lib/limits.js';
import { t, tn } from '../i18n.js';
import { approxChip, APPROX_TIP } from './trips.js';

/** Where a trip's electricity price came from (#100), short for the cost card or as a sentence for the explanations. */
function electricWhy(basis, short) {
  if (basis === 'manual') return short ? t('At the price you entered') : t('Cost = energy × the price you entered for this trip.');
  if (basis === 'home') return short ? t('Home price plus charging losses') : t('Cost = energy × your home price, plus charging losses: no charge with a known price came before this trip.');
  if (basis === 'charges') return short ? t('What the energy in the battery cost') : t('Cost = energy × what a kWh in the battery cost: the charges before this trip, charging losses included.');
  return null;
}

export default async function trip(root, ctx) {
  const id = +ctx.params[0];
  ctx.setTitle(`${t('Trip')} #${id}`);
  mount(root, loading());
  let x, siblings = [];
  try {
    [x, siblings] = await Promise.all([
      ctx.api.get(`/api/vehicles/${ctx.vid}/trips/${id}`),
      ctx.api.get(`/api/vehicles/${ctx.vid}/trips?limit=500`).then((r) => r.items).catch(() => []),
    ]);
  } catch (e) {
    mount(root, h('div', null, backLink()), e.status === 404 ? empty(t('This trip does not exist'), t('It may have been removed.##trip'), 'route')
      : banner('bad', `${t('Could not load this trip')}: ${e.message}`), e.status === 404 ? null : button(t('Try again'), { onClick: () => trip(root, ctx), ic: 'refresh' }));
    return;
  }

  function backLink() { return h('a', { class: 'a-back', href: '#/trips' }, icon('left', { size: 16 }), t('Back to trips')); }
  const i = siblings.findIndex((s) => s.id === id);
  const newer = i > 0 ? siblings[i - 1] : null, older = i >= 0 ? siblings[i + 1] : null;
  const navBtn = (s, label, ic, right) => s ? h('a', { class: 'btn sm', href: `#/trips/${s.id}`, title: `${label}: ${f.dayLabel(s.started_at)} ${f.time(s.started_at)}` },
    right ? [label, icon(ic, { size: 15 })] : [icon(ic, { size: 15 }), label]) : h('span', { class: 'btn sm a-disabled', 'aria-disabled': 'true' }, right ? [label, icon(ic, { size: 15 })] : [icon(ic, { size: 15 }), label]);

  const approx = !!x.approx;
  const speedBad = x.avg_speed_kmh != null && x.avg_speed_kmh > 250;
  const tilde = approx ? '≈ ' : '';
  const place = (p) => (p ? f.shortPlace(p) : t('Unknown place'));

  // ---- merge: a short stop can split one drive in two; merging is reversible
  const gapH = newer ? (new Date(newer.started_at) - new Date(x.ended_at)) / 36e5 : null;
  const canMerge = newer && x.ended_at && gapH != null && gapH >= -0.05 && gapH <= 6;
  const mergeBox = (canMerge || x.merged_parts > 0) ? h('div', { class: 'row tight' },
    canMerge ? asyncButton(t('Merge with the next trip'), async () => {
      if (!await confirmDialog(t('Merge these trips?'), h('div', null, h('p', null, `${f.shortPlace(x.start_place)} → ${f.shortPlace(x.end_place)} + ${f.shortPlace(newer.start_place)} → ${f.shortPlace(newer.end_place)}`), h('p', null, t('Distance and energy are added up. You can undo this.'))), { confirmLabel: t('Merge') })) return;
      await ctx.api.post(`/api/vehicles/${ctx.vid}/trips/merge`, { ids: [x.id, newer.id] });
      toast(t('Trips merged'), 'good'); trip(root, ctx);
    }, { ic: 'route', size: 'sm' }) : null,
    x.merged_parts > 0 ? asyncButton(`${t('Undo merge')} (${x.merged_parts})`, async () => {
      await ctx.api.post(`/api/vehicles/${ctx.vid}/trips/${x.id}/unmerge`);
      toast(t('Merge undone'), 'good'); trip(root, ctx);
    }, { ic: 'refresh', size: 'sm' }) : null) : null;

  // ---- header
  const head = h('div', { class: 'stack' },
    h('div', { class: 'row between' }, backLink(), h('div', { class: 'row tight' }, navBtn(older, t('Older trip'), 'left', false), navBtn(newer, t('Newer trip'), 'right', true))),
    mergeBox,
    h('div', { class: 'a-title' }, h('h1', null, `${place(x.start_place)} → ${place(x.end_place)}`),
      h('div', { class: 'muted' }, `${f.date(x.started_at, { dateStyle: "full" })} · ${tilde}${f.time(x.started_at)} – ${tilde}${f.time(x.ended_at)}`,
        x.open ? ' ' : null, x.open ? chip(t('Driving now'), 'info', 'route') : null, approx ? ' ' : null, approx ? approxChip() : null)));

  // ---- stats
  const cap = ctx.overview?.needs_capacity;
  const p = ctx.overview?.profile || {};
  const fuelUnit = f.fuelUnit(p.fuel_unit);
  // the level rose during the drive: a refuel, so this trip has no fuel use rather than a negative one
  const refuelled = x.start_fuel_pct != null && x.end_fuel_pct != null && x.end_fuel_pct > x.start_fuel_pct;
  const stats = h('div', { class: 'grid auto' },
    card(null, stat(t('Distance'), f.num(f.toDist(x.distance_km), 1), { unit: f.distUnit(), ic: 'route', sub: x.odo_start != null && x.odo_end != null ? `${t('Odometer')} ${f.num(f.toDist(x.odo_start), 0)} → ${f.num(f.toDist(x.odo_end), 0)}` : null })),
    card(null, stat(t('Duration'), tilde + f.duration(x.duration_min), { ic: 'clock', sub: approx ? t('estimated') : null })),
    card(null, stat(t('Average speed'), x.avg_speed_kmh != null ? tilde + f.num(f.toDist(x.avg_speed_kmh), 0) : '–', { unit: x.avg_speed_kmh != null ? (f.getUnits() === 'mi' ? 'mph' : 'km/h') : null, ic: 'gauge', sub: speedBad ? t('looks implausible') : null })),
    x.energy_kwh != null ? card(null, stat(t('Energy'), f.num(x.energy_kwh, 1), { unit: 'kWh', ic: 'bolt', sub: x.energy_basis === 'mixed' ? t('battery and fuel') : t('estimated from battery level') })) : null,
    x.avg_kwh_100km != null ? card(null, stat(t('Consumption'), f.num(f.getUnits() === 'mi' ? x.avg_kwh_100km / 0.621371 : x.avg_kwh_100km, 1), { unit: f.consUnit(), ic: 'leaf' })) : null,
    x.fuel_l != null ? card(null, stat(t('Fuel'), f.num(x.fuel_l, 1), { unit: fuelUnit, ic: 'fuel', sub: x.fuel_l_100km != null ? f.fuelCons(x.fuel_l_100km, p.fuel_unit) : null }))
      : refuelled ? card(null, stat(t('Fuel'), '–', { ic: 'fuel', sub: t('Refuelled during this trip, so its fuel use is not counted.') })) : null,
    card(null, stat(t('Cost'), x.cost != null ? f.money(x.cost, ctx.currency) : '–', { ic: 'coin',
      sub: x.cost_partial ? t('some prices missing')
        : x.electric_cost != null && x.fuel_cost != null ? `${t('Electric')} ${f.money(x.electric_cost, ctx.currency)} · ${t('Fuel')} ${f.money(x.fuel_cost, ctx.currency)}`
          : x.cost != null && x.fuel_cost == null ? electricWhy(x.price_basis?.electric, true) : null })),
    x.start_soc != null || x.end_soc != null ? card(null, stat(t('Battery start → end'), `${f.pct(x.start_soc)} → ${f.pct(x.end_soc)}`, { ic: 'battery' })) : null);

  // ---- map
  const hasStart = x.start_lat != null && x.start_lon != null, hasEnd = x.end_lat != null && x.end_lon != null;
  const markers = [];
  if (hasStart) markers.push({ lat: x.start_lat, lon: x.start_lon, label: `${t('Start')}: ${x.start_place || ''}`.trim() });
  if (hasEnd) markers.push({ lat: x.end_lat, lon: x.end_lon, kind: 'b', label: `${t('End')}: ${x.end_place || ''}`.trim() });
  // Round trip: the car came back to where it started. Škoda reports only where the car is parked, never the road, so there is nothing to draw.
  const rad = (d) => (d * Math.PI) / 180;
  const gapKm = hasStart && hasEnd ? 6371 * 2 * Math.asin(Math.sqrt(Math.sin(rad(x.end_lat - x.start_lat) / 2) ** 2
    + Math.cos(rad(x.start_lat)) * Math.cos(rad(x.end_lat)) * Math.sin(rad(x.end_lon - x.start_lon) / 2) ** 2)) : null;
  const roundTrip = gapKm != null && gapKm < 0.3 && (x.distance_km ?? 0) >= 1;
  const mapCard = card(t('Route'), markers.length ? h('div', { class: 'stack' },
    roundTrip ? banner('info', h('b', null, t('Round trip')), ': ', t('The trip ended where it started, so the line between start and end is just a point. Škoda only tells Mate where the car is parked, not which roads it took, so the route and any stops on the way cannot be shown. Distance and duration come from the odometer and the parked readings, energy from the change in battery level.')) : null,
    mapView({ height: '', markers, lines: hasStart && hasEnd && !roundTrip ? [[[x.start_lat, x.start_lon], [x.end_lat, x.end_lon]]] : [], dashed: true }),
    h('div', { class: 'small muted a-legend' }, h('span', { class: 'a-key start' }), t('Start'), h('span', { class: 'a-key end' }), t('End'), roundTrip ? null : [' · ', t('Straight line, the car’s route is not available'), '.']))
    : empty(t('No coordinates were recorded for this trip.'), null, 'map'), { ic: 'map' });

  // ---- note
  const ta = h('textarea', { rows: 3, maxlength: 500, placeholder: t('Add a note') }, '');
  ta.value = x.note || '';
  const noteBtn = asyncButton(t('Save note'), async () => { await ctx.api.put(`/api/trips/${id}/note`, { note: ta.value }); x.note = ta.value; resetNote(ta.value); toast(t('Note saved'), 'good'); }, { kind: 'primary', ic: 'check' });
  const resetNote = enableOnChange(noteBtn, ta, ta.value);
  const noteCard = card(t('Note'), h('div', { class: 'stack' }, field(t('Note'), ta),
    noteBtn), { ic: 'edit' });

  // ---- explanations
  const why = [];
  if (approx) why.push(banner('warn', h('b', null, t('Estimated trip')), ': ', t('Mate did not see this trip start or end. It noticed that the odometer had grown between two parked readings, so the start and end times are estimated, and the distance is the odometer difference.')));
  // The idle interval is a setting: say the one in use, and where to change it.
  const idleS = ctx.overview?.poller?.interval?.idle ?? ctx.settings?.poll_idle_s;
  const idleMin = idleS ? Math.max(1, Math.round(idleS / 60)) : null;
  if (roundTrip && (x.distance_km ?? 0) >= 2) why.push(banner('warn', h('b', null, t('May be two trips')), ': ',
    idleMin ? tn('Mate reads a parked car about every {n} minute.', 'Mate reads a parked car about every {n} minutes.', idleMin) : t('Mate reads a parked car only every few minutes.'), ' ',
    t('A drive to a place and back that fits between two readings is recorded as one trip, with its start estimated from the odometer. The real trip may be two shorter ones, each about half the distance.'), ' ',
    t('A shorter idle interval catches more of these drives, but every reading uses one of the about 20 requests per hour per car.'), ' ',
    h('a', { href: '#/settings' }, t('Change the polling interval'))));
  if (speedBad || (approx && x.distance_km > 1500)) why.push(banner('warn', t('This value looks implausible. Several drives may have been merged, or the odometer jumped.')));
  if (x.energy_kwh == null && x.fuel_l == null) {
    why.push(cap ? banner('info', t('Energy is unknown because Škoda does not report the battery size. Enter it in Settings to get energy, consumption and costs.'), ' ', h('a', { href: '#/settings?card=capacity' }, t('Set battery capacity')))
      : !p.has_fuel && x.start_soc != null && x.end_soc != null ? banner('info', t('Energy is unknown because the battery level rose on the way and Mate has no record of the charge. Importing the trip export from the MyŠkoda app fills it in; undo a merge first.'))
      : banner('info', p.has_fuel ? t('Fuel use is unknown because the tank size was not reported. Enter it in Settings to get fuel consumption and costs.') : t('Energy is unknown because the battery level was not reported at the start or end of this trip.')));
  } else {
    if (x.energy_kwh != null) why.push(banner('info', x.energy_basis === 'mixed' ? t('Energy is estimated from the battery level and, for the fuel part, from the fuel level. It is not measured.') : t('Energy is estimated from the change in battery level and your battery capacity. It is not measured.'), ' ', electricWhy(x.price_basis?.electric, false)));
    if (x.fuel_l != null) why.push(banner('info', t('Fuel use is estimated from the fuel level and the tank size. It is not measured.'), ' ', t('Cost = fuel × your fuel price.')));
  }
  const whyCard = why.length ? card(t('About these numbers'), h('div', { class: 'stack' }, ...why), { ic: 'info' }) : null;

  // ---- this trip's own price: a rate typed here wins over the calculated price for this drive only
  const basis = x.price_basis || {};
  const priceHint = (kind, from) => {
    if (basis[kind] === 'manual') return t('Using the price you entered.');
    if (kind === 'electric' && basis.electric === 'charges' && from) return t('What the energy in the battery cost after the charge of {date}.', { date: f.date(from) });
    if (kind === 'electric' && basis.electric === 'home' && from) return t('Your home price from {date}, plus charging losses.', { date: f.date(from) });
    if (kind === 'fuel' && basis.fuel === 'history' && from) return t('Using the fuel price that applied from {date}.', { date: f.date(from) });
    if (basis[kind] === 'none') return t('No price is known for this date.');
    return null;
  };
  const priceInput = (value, max) => {
    const input = h('input', { type: 'number', min: '0', max: String(max), step: '0.001', inputmode: 'decimal' });
    input.value = value ?? '';
    return input;
  };
  const eIn = x.energy_kwh != null ? priceInput(x.electric_price, 1000) : null;
  const fIn = x.fuel_l != null ? priceInput(x.fuel_price, MAX_FUEL_PRICE) : null;
  const savePrice = asyncButton(t('Save price'), async () => {
    const body = {};
    if (eIn) body.electric_price = eIn.value === '' ? null : +eIn.value;
    if (fIn) body.fuel_price = fIn.value === '' ? null : +fIn.value;
    await ctx.api.put(`/api/trips/${id}/price`, body);
    toast(t('Price saved'), 'good');
    trip(root, ctx);
  }, { kind: 'primary', ic: 'check' });
  const useDated = asyncButton(t('Use the calculated price'), async () => {
    await ctx.api.put(`/api/trips/${id}/price`, { clear: true });
    toast(t('Price saved'), 'good');
    trip(root, ctx);
  }, { ic: 'refresh', size: 'sm' });
  const priceCard = eIn || fIn ? card(t('Price override for this trip'), h('div', { class: 'stack' },
    eIn ? field(t('Price per kWh'), eIn, priceHint('electric', x.electric_price_from)) : null,
    fIn ? field(t('Fuel price per {unit}', { unit: fuelUnit }), fIn, priceHint('fuel', x.fuel_price_from)) : null,
    h('div', { class: 'row tight' }, savePrice, basis.electric === 'manual' || basis.fuel === 'manual' ? useDated : null)),
  { ic: 'coin', actions: h('a', { class: 'btn sm', href: '#/prices' }, t('Price history')) }) : null;

  // ---- charges during the trip
  const during = x.charge_during || [];
  const chargeCard = during.length ? card(t('Charging during this trip'), h('div', { class: 'stack' }, ...during.map((c) =>
    h('a', { class: 'a-linkrow', href: `#/charges/${c.id}` }, icon('plug', { size: 16 }), h('span', null, `${t('Charge')} · ${f.dateTime(c.started_at)}`), h('strong', null, f.kwh(c.energy_kwh)), icon('right', { size: 15 })))), { ic: 'plug' }) : null;

  mount(root, head, stats, priceCard, h('div', { class: 'grid split' }, mapCard, h('div', { class: 'stack' }, noteCard, whyCard)), chargeCard);
}
