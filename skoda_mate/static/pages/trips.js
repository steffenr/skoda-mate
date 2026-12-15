// Trips: derived trips grouped by day, filters kept in the URL hash, month calendar, totals for the filtered set, CSV export.
import { h, mount, debounce } from '../lib/dom.js';
import { icon } from '../lib/icons.js';
import { banner, button, card, chip, empty, field, loading, seg, stat } from '../lib/ui.js';
import * as f from '../lib/format.js';
import { isoDay } from '../lib/dates.js';
import { t, tn, N_ } from '../i18n.js';

const PAGE = 40;
export const APPROX_TIP = N_('Found through an odometer jump; times are estimated.');

/** Replace the query part of the current hash without adding a history entry or re-rendering the page. */
export function setQuery(path, params) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== '' && v != null) qs.set(k, v);
  const s = qs.toString();
  try { window.history.replaceState(null, '', `#/${path}${s ? `?${s}` : ''}`); } catch { /* keep working without URL sync */ }
}

const pad = (n) => String(n).padStart(2, '0');
const sum = (items, key) => items.reduce((a, x) => a + (+x[key] || 0), 0);
const monthBounds = (ym) => {
  const [y, m] = ym.split('-').map(Number);
  return { from: `${ym}-01`, to: isoDay(new Date(y, m, 0)) };
};
const shiftMonth = (ym, d) => { const [y, m] = ym.split('-').map(Number); const x = new Date(y, m - 1 + d, 1); return `${x.getFullYear()}-${pad(x.getMonth() + 1)}`; };

export function groupByDay(items, key) {
  const days = [];
  const idx = new Map();
  for (const it of items) {
    const d = f.localDay(it[key]) || '?';
    if (!idx.has(d)) { idx.set(d, { day: d, iso: it[key], items: [] }); days.push(idx.get(d)); }
    idx.get(d).items.push(it);
  }
  return days;
}

export function approxChip() {
  return h('span', { class: 'chip warn a-approx', title: t(APPROX_TIP) }, '≈ ', t('approx'), h('span', { class: 'sr' }, ` ${t(APPROX_TIP)}`));
}

export default async function trips(root, ctx) {
  ctx.setTitle(t('Trips'));
  const q0 = ctx.query;
  const S = {
    q: q0.get('q') || '', from: q0.get('from') || '', to: q0.get('to') || '', min: q0.get('min_km') || '',
    view: q0.get('view') === 'month' ? 'month' : 'list',
    month: /^\d{4}-\d{2}$/.test(q0.get('month') || '') ? q0.get('month') : f.localDay(new Date().toISOString()).slice(0, 7),
    shown: PAGE, items: [], total: 0, error: null, loaded: false,
  };
  let seq = 0;
  const body = h('div', { class: 'stack' });

  const sync = () => setQuery('trips', { q: S.q, from: S.from, to: S.to, min_km: S.min, view: S.view === 'month' ? 'month' : '', month: S.view === 'month' ? S.month : '' });

  async function load() {
    const my = ++seq;
    S.error = null; S.loaded = false; paintBody();
    const range = S.view === 'month' ? monthBounds(S.month) : { from: S.from, to: S.to };
    const p = new URLSearchParams({ limit: '500' });
    if (range.from) p.set('from', range.from);
    if (range.to) p.set('to', range.to);
    if (S.q) p.set('q', S.q);
    if (S.min) p.set('min_km', S.min);
    try {
      const r = await ctx.api.get(`/api/vehicles/${ctx.vid}/trips?${p}`);
      if (my !== seq) return;
      S.items = r.items; S.total = r.total; S.balance = r.balance;
    } catch (e) { if (my !== seq) return; S.error = e.message || String(e); }
    S.loaded = true; S.shown = PAGE;
    paintBody();
  }

  // ---- filter bar
  const search = h('input', { type: 'search', value: S.q, placeholder: t('Search places and notes'), maxlength: 80, oninput: debounce((e) => { S.q = e.target.value.trim(); sync(); load(); }, 300) });
  const from = h('input', { type: 'date', value: S.from, onchange: (e) => { S.from = e.target.value; sync(); load(); } });
  const to = h('input', { type: 'date', value: S.to, onchange: (e) => { S.to = e.target.value; sync(); load(); } });
  const min = h('input', { type: 'number', min: 0, step: 1, inputmode: 'decimal', value: S.min, placeholder: f.distUnit(),
    oninput: debounce((e) => { const v = parseFloat(e.target.value); S.min = Number.isFinite(v) && v > 0 ? String(f.getUnits() === 'mi' ? +(v / 0.621371).toFixed(2) : v) : ''; sync(); load(); }, 300) });
  if (S.min) min.value = f.getUnits() === 'mi' ? String(+(S.min * 0.621371).toFixed(1)) : S.min;
  const reset = () => { Object.assign(S, { q: '', from: '', to: '', min: '' }); search.value = ''; from.value = ''; to.value = ''; min.value = ''; sync(); load(); };
  const onView = (v) => { S.view = v; sync(); load(); };
  const segBox = h('div');
  const drawSeg = () => mount(segBox, seg([['list', t('List')], ['month', t('Month')]], S.view, onView));
  drawSeg();
  // The MyŠkoda layout, so the file can be imported again; its times are local and it is named after the VIN (the
  // empty download attribute lets the server's file name win and keeps the page if the server answers with an error).
  const csv = h('a', { class: 'btn', href: `/api/vehicles/${ctx.vid}/export/trips.csv?tz=${encodeURIComponent(f.timeZone())}`, download: true }, icon('download', { size: 16 }), h('span', null, t('Export CSV')));

  const filters = card(null, h('div', { class: 'a-filters' },
    field(t('Trip search'), search), field(t('From'), from), field(t('To'), to), field(`${t('Min. distance')} (${f.distUnit()})`, min),
    h('div', { class: 'a-filter-actions' }, button(t('Reset filters'), { onClick: reset, ic: 'x', size: 'sm' }))), { cls: 'flat' });

  // ---- parts
  function totals(items) {
    const withE = items.filter((x) => x.energy_kwh != null && x.distance_km > 0);
    const withF = items.filter((x) => x.fuel_l != null && x.distance_km > 0);
    const kwh = sum(items, 'energy_kwh');
    const eKm = sum(withE, 'distance_km');
    const cons = eKm > 0 ? (sum(withE, 'energy_kwh') / eKm) * 100 : null;
    const fuel = sum(items, 'fuel_l');
    const fKm = sum(withF, 'distance_km');
    const fCons = fKm > 0 ? (fuel / fKm) * 100 : null;
    const fuelUnit = f.fuelUnit(ctx.overview?.profile?.fuel_unit);
    return h('div', { class: 'grid auto a-totals' },
      card(null, stat(t('Trips found'), f.num(S.total), { ic: 'route', sub: S.total > items.length ? t('of {total}', { total: f.num(S.total) }) : null })),
      card(null, stat(t('Total distance'), f.num(f.toDist(sum(items, 'distance_km')), 0), { unit: f.distUnit(), ic: 'gauge' })),
      card(null, stat(t('Total duration'), f.duration(sum(items, 'duration_min')), { ic: 'clock' })),
      withE.length ? card(null, stat(t('Total energy'), f.num(kwh, 1), { unit: 'kWh', ic: 'bolt', sub: withE.length < items.length ? t('{n} of {total} with energy', { n: withE.length, total: items.length }) : null })) : null,
      withF.length ? card(null, stat(t('Total fuel'), f.num(fuel, 1), { unit: fuelUnit, ic: 'fuel', sub: withF.length < items.length ? t('{n} of {total} with fuel', { n: withF.length, total: items.length }) : null })) : null,
      cons != null ? card(null, stat(t('Average consumption'), f.num(f.getUnits() === 'mi' ? cons / 0.621371 : cons, 1), { unit: f.consUnit(), ic: 'gauge' })) : null,
      fCons != null ? card(null, stat(t('Average fuel use'), f.num(f.per100(fCons), 1), { unit: f.fuelConsUnit(ctx.overview?.profile?.fuel_unit), ic: 'fuel' })) : null,
      withE.length || withF.length ? card(null, stat(t('Total cost'), f.money(sum(items, 'cost'), ctx.currency), { ic: 'coin',
        sub: costNote(items) })) : null);
  }

  // What the trips total is, and how it relates to the Charges page (#100): trips cost what the energy in the battery
  // cost, so their total is not the charged total. Compared only for the same days and every trip of them.
  function costNote(items) {
    const withE = items.some((x) => x.energy_kwh != null && x.distance_km > 0), withF = items.some((x) => x.fuel_l != null && x.distance_km > 0);
    const what = withE && withF ? t('Electricity costs what the energy in the battery cost, fuel your fuel price.')
      : withF ? t('Cost = fuel × your fuel price.') : t('Each trip costs what the energy in the battery cost: your charges before it, charging losses included.');
    const comparable = withE && S.balance && !S.q && !S.min && S.total === items.length;
    return comparable ? h('span', null, what, ' ', t('Charged on these days: {charged}. Used on trips: {trips}. Lost while parked: {parked}. Change in the battery: {battery}. Not explained: {rest} (energy that no charge Mate knows paid for, rounding).', Object.fromEntries(['charged', 'trips', 'parked', 'battery', 'rest'].map((k) => [k, f.money(S.balance[k], ctx.currency)])))) : what;
  }

  const row = (x) => h('a', { class: ['a-row', x.approx ? 'approx' : ''], href: `#/trips/${x.id}` },
    h('div', { class: 'a-time' }, f.time(x.started_at), x.approx ? approxChip() : null),
    h('div', { class: 'a-route' }, h('strong', null, `${f.shortPlace(x.start_place)} → ${f.shortPlace(x.end_place)}`),
      x.note ? h('div', { class: 'tiny muted a-note' }, x.note) : null),
    h('dl', { class: 'a-metrics' },
      metric(t('Distance'), f.km(x.distance_km, 1)), metric(t('Duration'), f.duration(x.duration_min)),
      x.energy_kwh != null ? metric(t('Energy'), f.kwh(x.energy_kwh)) : null,
      x.avg_kwh_100km != null ? metric(t('Consumption'), f.cons(x.avg_kwh_100km)) : null,
      x.fuel_l != null ? metric(t('Fuel'), f.fuel(x.fuel_l, ctx.overview?.profile?.fuel_unit)) : null,
      metric(t('Cost'), x.cost != null ? f.money(x.cost, ctx.currency) : '–')),
    icon('right', { size: 16 }));
  const metric = (k, v) => h('div', null, h('dt', null, k), h('dd', null, v));

  function listView() {
    const visible = S.items.slice(0, S.shown);
    const groups = groupByDay(visible, 'started_at');
    return h('div', { class: 'stack' },
      ...groups.map((g) => {
        // totals over the whole day, even when "load more" cut the day in half
        const whole = S.items.filter((x) => f.localDay(x.started_at) === g.day);
        const kwh = sum(whole, 'energy_kwh');
        return h('section', { class: 'a-day', 'aria-label': f.date(g.iso, { dateStyle: 'full' }) },
          h('header', { class: 'a-dayhead' }, h('h2', null, f.dayLabel(g.iso), h('span', { class: 'muted' }, /\d/.test(f.dayLabel(g.iso)) ? ` · ${f.date(g.iso, { year: 'numeric' })}` : ` · ${f.date(g.iso)}`)),
            h('span', { class: 'small muted' }, [f.km(sum(whole, 'distance_km'), 1), whole.some((x) => x.energy_kwh != null) ? f.kwh(kwh) : null, tn('{n} trip', '{n} trips', whole.length)].filter(Boolean).join(' · '))),
          h('div', { class: 'card a-rows' }, ...g.items.map(row)));
      }),
      S.shown < S.items.length ? h('div', { class: 'center' }, button(`${t('Load more')} (${S.items.length - S.shown})`, { onClick: () => { S.shown += PAGE; paintBody(); } })) : null);
  }

  function monthView() {
    const [y, m] = S.month.split('-').map(Number);
    const byDay = new Map();
    for (const x of S.items) { const d = f.localDay(x.started_at); const e = byDay.get(d) || { n: 0, km: 0 }; e.n += 1; e.km += x.distance_km || 0; byDay.set(d, e); }
    const first = new Date(y, m - 1, 1);
    const lead = (first.getDay() + 6) % 7;  // Monday first
    const days = new Date(y, m, 0).getDate();
    const maxKm = Math.max(1, ...[...byDay.values()].map((e) => e.km));
    const lang = f.getLocale();
    const cells = [];
    for (let i = 0; i < lead; i++) cells.push(h('div', { class: 'a-cell blank', 'aria-hidden': 'true' }));
    for (let d = 1; d <= days; d++) {
      const key = `${S.month}-${pad(d)}`, e = byDay.get(key);
      const label = new Date(y, m - 1, d).toLocaleDateString(lang, { dateStyle: 'medium' });
      if (!e) { cells.push(h('div', { class: 'a-cell' }, h('span', { class: 'a-dnum' }, d))); continue; }
      cells.push(h('button', { type: 'button', class: 'a-cell has', style: { '--a-level': String(Math.max(0.18, e.km / maxKm)) }, title: t('Show this day'),
        'aria-label': `${label}: ${tn('{n} trip', '{n} trips', e.n)}, ${f.km(e.km, 0)}`,
        onclick: () => { S.view = 'list'; S.from = key; S.to = key; from.value = key; to.value = key; drawSeg(); sync(); load(); } },
      h('span', { class: 'a-dnum' }, d), h('span', { class: 'a-km' }, f.num(f.toDist(e.km), 0)), h('span', { class: 'a-unit' }, f.distUnit())));
    }
    const wd = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(lang, { weekday: 'short' }));
    return card(null, h('div', { class: 'stack' },
      h('div', { class: 'row between' },
        button('', { ic: 'left', onClick: () => { S.month = shiftMonth(S.month, -1); sync(); load(); }, title: t('Previous month'), size: 'sm' }),
        h('strong', { 'aria-live': 'polite' }, first.toLocaleDateString(lang, { month: 'long', year: 'numeric' })),
        button('', { ic: 'right', onClick: () => { S.month = shiftMonth(S.month, 1); sync(); load(); }, title: t('Next month'), size: 'sm' })),
      h('div', { class: 'a-cal', role: 'group', 'aria-label': t('Trip calendar') }, ...wd.map((x) => h('div', { class: 'a-wd', 'aria-hidden': 'true' }, x)), ...cells)));
  }

  function paintBody() {
    if (S.error) { mount(body, banner('bad', `${t('Could not load trips')}: ${S.error}`), h('div', null, button(t('Try again'), { onClick: load, ic: 'refresh' }))); return; }
    if (!S.loaded) { mount(body, loading()); return; }
    const cap = S.total > S.items.length ? banner('info', tn('Showing the newest {shown} of {n} trip. Narrow the filters to see the rest.', 'Showing the newest {shown} of {n} trips. Narrow the filters to see the rest.', S.total, { shown: S.items.length }), ' ', t('Totals cover only the loaded trips.')) : null;
    if (!S.items.length) {
      mount(body, S.view === 'month' ? monthView() : null, empty(t('No trips found'), S.q || S.from || S.to || S.min ? t('Try other filters, or wait for the next drive.') : t('Mate derives trips from the odometer and the car’s parked/driving state.'), 'route'));
      return;
    }
    mount(body, totals(S.items), cap, S.view === 'month' ? monthView() : null, S.view === 'month' ? null : listView(),
      S.view === 'month' ? h('div', { class: 'tiny muted' }, t('Energy is only counted for trips where it is known.')) : null);
  }

  mount(root, h('div', { class: 'row between' }, h('h1', null, t('Trips')), h('div', { class: 'row' }, segBox,
    h('a', { class: 'btn', href: '#/import' }, icon('upload', { size: 16 }), h('span', null, t('Import trips'))), csv)), filters, body);
  await load();
}
