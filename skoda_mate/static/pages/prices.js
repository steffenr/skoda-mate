// Charge prices: what a kWh costs (home, public AC, public DC). One page, one save bar.
// Data: GET/PUT /api/settings { tariff: { currency, home_kwh, public_ac_kwh, public_dc_kwh } }; the home place is a
// geofence of its own, so GET /api/places feeds the card and POST /api/vehicles/{vid}/home-here moves it.
import { h, mount } from '../lib/dom.js';
import { icon } from '../lib/icons.js';
import { asyncButton, banner, button, card, confirmDialog, field, modal, seg, table, toast } from '../lib/ui.js';
import * as f from '../lib/format.js';
import { isoDay, utcOfLocalDate } from '../lib/dates.js';
import { MAX_FUEL_PRICE } from '../lib/limits.js';
import { t, tn, N_ } from '../i18n.js';

const DEFAULTS = { home: 0.30, ac: 0.55, dc: 0.79 };
const ROWS = [
  { key: 'home', ic: 'home', tone: 'good', title: 'Home', sub: N_('Wallbox or home socket') },
  { key: 'ac', ic: 'plug', tone: 'info', title: N_('Public AC'), sub: N_('Public AC charging stations (up to 22 kW)') },
  { key: 'dc', ic: 'bolt', tone: 'warn', title: N_('Public DC'), sub: N_('DC fast chargers') },
];
// Only while evcc is set up: a solar kWh charged at home costs the feed-in tariff you give up, not the home price.
const FEEDIN = { key: 'feedin', ic: 'sun', tone: 'good', title: N_('Feed-in tariff (home solar)'), sub: N_('What a solar kWh charged at home costs: the feed-in tariff you give up') };
const EXAMPLE_KWH = 30;
const FUEL_LABEL = { diesel: N_('Diesel'), petrol: N_('Gasoline'), cng: N_('Cng'), lpg: N_('Lpg') };
const KIND_LABEL = { home_kwh: N_('Home'), public_ac_kwh: N_('Public AC'), public_dc_kwh: N_('Public DC'), fuel: N_('Fuel'), offpeak: N_('Cheaper home times') };
const num = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Number(v));
const fail = (msg) => { throw new Error(msg); };
const localDateOf = (iso) => isoDay(new Date(iso));

/** The currency symbol for an ISO code in the current language ("€"), or the code itself. */
function symbolOf(code) {
  try { return new Intl.NumberFormat(f.getLocale(), { style: 'currency', currency: code }).formatToParts(0).find((p) => p.type === 'currency')?.value || code; } catch { return code; }
}

export default async function prices(root, ctx) {
  ctx.setTitle(t('Prices'));
  let S, placeList, P;
  try {
    [S, placeList, P] = await Promise.all([
      ctx.api.get('/api/settings'),
      ctx.api.get(`/api/places?tz_offset=${new Date().getTimezoneOffset()}`),
      ctx.api.get(`/api/prices?vid=${ctx.vid}`),
    ]);
  } catch (e) { mount(root, banner('bad', `${t('Could not load the prices')}: ${e.message}`)); return; }
  let history = P?.history || [];
  const tf = S.tariff || {};
  const p = ctx.overview?.profile || {};
  const unknown = !p.drivetrain || p.drivetrain === 'unknown';
  const canCharge = unknown || !!p.can_charge;
  const hasFuel = unknown || !!p.has_fuel;
  const fuelUnit = f.fuelUnit(p.fuel_unit);
  const fuelLabel = FUEL_LABEL[p.fuel_type] || t('Fuel price');
  let E = null;  // evcc module settings; the feed-in row exists only while evcc is set up
  try { E = await ctx.api.get('/api/evcc'); } catch { /* the evcc card shows the error */ }
  const evccOn = (e) => !!(e?.config?.enabled && e?.config?.url);
  const fromTariff = (x, e) => ({ currency: x.currency || 'EUR', home: x.home_kwh ?? '', ac: x.public_ac_kwh ?? '', dc: x.public_dc_kwh ?? '',
    feedinOn: e?.config?.feedin_kwh != null, feedin: e?.config?.feedin_kwh ?? e?.status?.feedin_kwh ?? '' });
  const fuelPrice = ctx.overview?.vehicle?.fuel_price ?? '';
  let saved = { ...fromTariff(tf, E), fuel: fuelPrice };
  const d = { ...saved };
  const els = {};

  // Cheaper home times: the form state (`op`) against what is saved. The config sent to the server is what counts.
  const ALL_DAYS = [0, 1, 2, 3, 4, 5, 6];  // Monday first, as the server counts
  const dayName = (i) => new Intl.DateTimeFormat(f.getLocale(), { weekday: 'long' }).format(new Date(2024, 0, 1 + i));  // 2024-01-01 was a Monday
  const OP_DEFAULT = { from: '23:00', to: '06:00', price: '' };
  // The zone the windows are in: the saved one, so a save from a browser elsewhere (or one that reports UTC) never
  // shifts them; the browser's own only for the first setup.
  const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const opFrom = (conf) => {
    const ws = conf?.windows || [];
    const daily = ws.length === 1 && ws[0].days.length === 7;
    const win = (w) => ({ from: w.from, to: w.to, price: String(w.price) });
    return { on: ws.length > 0, perDay: ws.length > 0 && !daily, all: daily ? win(ws[0]) : { ...OP_DEFAULT },
      days: ALL_DAYS.map((i) => { const w = ws.find((x) => x.days.includes(i)); return w ? { on: true, ...win(w) } : { on: false, ...OP_DEFAULT }; }),
      since: isoDay(new Date()), tz: conf?.tz || browserTz };
  };
  const opConfig = (o) => {
    if (!o.on) return null;
    const win = (w, days) => ({ days, from: w.from, to: w.to, price: num(w.price) ?? w.price });
    const windows = o.perDay ? o.days.flatMap((w, i) => (w.on ? [win(w, [i])] : [])) : [win(o.all, ALL_DAYS)];
    return { tz: o.tz, windows };
  };
  // The form sets the times from its date on; a date before the newest change would be hidden by it at once, so the
  // date starts there at the earliest (its day in the zone it was saved for, as the server reads it: an "off" change
  // in the zone of the times it ended).
  const opHistory = P?.offpeak?.history || [];  // newest first
  const newestOp = opHistory[0];
  const newestTz = opHistory.find((p) => p.config)?.config.tz || 'UTC';
  // A change dated ahead is what the form edits (saving its day again updates it), so the form shows it, not today's.
  const pendingOp = newestOp && new Date(newestOp.valid_from) > new Date() ? newestOp : null;
  let savedOp = opFrom(pendingOp ? pendingOp.config : P?.offpeak?.current);
  const dayIn = (iso, tz) => { try { return new Intl.DateTimeFormat('en-CA', { timeZone: tz }).format(new Date(iso)); } catch { return isoDay(new Date(iso)); } };
  const opMin = newestOp ? dayIn(newestOp.valid_from, newestTz) : null;
  if (opMin && (pendingOp || opMin > savedOp.since)) savedOp.since = opMin;
  const op = structuredClone(savedOp);
  const opDirty = () => JSON.stringify(opConfig(op)) !== JSON.stringify(opConfig(savedOp))
    || (op.since !== savedOp.since && (op.on || savedOp.on));

  // ---- save bar (a single place to save and discard; disabled while there is nothing to save)
  const dirty = () => JSON.stringify(d) !== JSON.stringify(saved) || (canCharge && opDirty());
  const status = h('span', { class: 'pr-status' });
  let saveBtn, discardBtn;
  const syncBar = () => {
    const isDirty = dirty();
    status.className = `pr-status ${isDirty ? 'dirty' : ''}`;
    mount(status, h('i', { class: ['dot', isDirty ? 'warn' : 'good'] }), t(isDirty ? N_('Unsaved changes') : N_('All changes saved')));
    if (saveBtn) saveBtn.disabled = !isDirty;
    if (discardBtn) discardBtn.disabled = !isDirty;
  };

  // ---- price rows
  const examples = {};
  const sym = () => symbolOf(String(d.currency).trim().toUpperCase() || 'EUR');
  const money = (v) => f.money(v, String(d.currency).trim().toUpperCase() || 'EUR');
  const effective = (k) => (num(d[k]) != null ? num(d[k]) : DEFAULTS[k]);
  const syncExamples = () => {
    for (const r of ROWS) {
      if (!examples[r.key]) continue;
      examples[r.key].textContent = `${t('Example')}: ${EXAMPLE_KWH} kWh = ${money(EXAMPLE_KWH * effective(r.key))}${num(d[r.key]) == null ? ` · ${t('Empty uses the default price')}` : ''}`;
    }
    if (examples.feedin) syncFeedin();
    document.querySelectorAll('.pr-sym').forEach((e) => { e.textContent = sym(); });
  };
  const priceRow = (r) => {
    els[r.key] = h('input', { type: 'number', min: 0, max: 1000, step: 0.01, inputmode: 'decimal', placeholder: f.num(DEFAULTS[r.key], 2), value: d[r.key], 'aria-label': `${t(r.title)} — ${t('Prices per kWh')}`,
      oninput: (e) => { d[r.key] = e.target.value; syncExamples(); syncBar(); } });
    examples[r.key] = h('div', { class: 'tiny muted pr-example' });
    return h('div', { class: `pr-row ${r.tone}` },
      h('div', { class: 'pr-ic' }, icon(r.ic, { size: 22 })),
      h('div', { class: 'pr-text' }, h('strong', null, t(r.title)), h('div', { class: 'small muted' }, t(r.sub)), examples[r.key]),
      h('label', { class: 'pr-input' }, h('span', { class: 'pr-sym' }, sym()), els[r.key], h('span', { class: 'pr-unit' }, `/ kWh`)));
  };
  els.currency = h('input', { type: 'text', maxlength: 4, autocomplete: 'off', value: d.currency, oninput: (e) => { d.currency = e.target.value; syncExamples(); syncBar(); } });

  // ---- feed-in tariff (evcc module): read from evcc and read-only, unless the user overrides it on purpose
  const evccFeedin = () => E?.status?.feedin_kwh ?? null;
  const feedinCheck = h('input', { type: 'checkbox', onchange: (e) => {
    d.feedinOn = e.target.checked;
    if (!d.feedinOn) d.feedin = evccFeedin() ?? '';  // back to evcc's value
    els.feedin.value = d.feedin; syncFeedin(); syncBar();
  } });
  const feedinWarn = h('div', { class: 'tiny pr-example', role: 'note' });
  function syncFeedin() {
    feedinCheck.checked = d.feedinOn;
    els.feedin.readOnly = !d.feedinOn;
    els.feedin.value = d.feedin;
    const ev = evccFeedin();
    examples.feedin.textContent = d.feedinOn
      ? (num(d.feedin) != null ? t('Example: {kwh} kWh with 80 % solar = {amount}', { kwh: EXAMPLE_KWH, amount: money(EXAMPLE_KWH * (0.8 * num(d.feedin) + 0.2 * effective('home'))) }) : '')
      : ev != null ? t('From evcc. Mate uses the prices evcc calculates with it.') : t('Without a feed-in tariff from evcc, Mate uses evcc’s own session prices.');
    feedinWarn.textContent = d.feedinOn ? t('Better not: evcc already knows its feed-in tariff, and a second value here can drift apart from it. Override only if evcc cannot provide one.') : '';
  }
  const feedinRow = priceRow(FEEDIN);
  els.feedin.placeholder = '–';
  feedinRow.querySelector('.pr-text').append(
    h('label', { class: 'b-check', style: { marginTop: '6px' } }, feedinCheck, h('span', { class: 'small' }, t('Override feed-in tariff'))), feedinWarn);
  feedinRow.hidden = !evccOn(E);  // part of the evcc module: only while evcc is set up (Settings)

  // ---- evcc's grid price (evcc module): read-only, display only. evcc prices what it metered at the price of the time
  // the charge ran; the fixed home price above is only for the home charges it did not meter. No link to evcc: Mate
  // only knows an address it can reach itself, which the browser may not (a Docker-internal host name).
  const gridKwh = E?.status?.grid_kwh;
  const gridRow = h('div', { class: 'pr-row info', 'data-evcc-grid': '' },
    h('div', { class: 'pr-ic' }, icon('bolt', { size: 22 })),
    h('div', { class: 'pr-text' }, h('strong', null, t('Grid price in evcc')),
      h('div', { class: 'small muted' }, t('Set in evcc. Home charges evcc metered use the price of the time they ran, not this one.'))),
    h('div', { class: 'pr-input' }, gridKwh != null
      ? [h('span', { class: 'pr-value' }, f.money(gridKwh, String(d.currency).trim().toUpperCase() || 'EUR', 3)), h('span', { class: 'pr-unit' }, t('/ kWh now'))]
      : h('span', { class: 'small' }, t('No grid price from evcc'))));
  gridRow.hidden = !evccOn(E);
  const homeRow = priceRow(ROWS[0]);
  if (evccOn(E)) homeRow.querySelector('.pr-text').append(h('div', { class: 'small', role: 'note' }, t('Used for home charges evcc did not meter (a socket, charges before evcc).')));

  // ---- cheaper home price at set times (offpeak.py): one window every day, or one per weekday. Saved as one change
  // with its date, like a price; charges before that date keep their price.
  const opBox = h('div', { class: 'pr-op' });
  // A box redraws the section; the ticked box keeps the keyboard focus across that redraw.
  const opCheck = (key, checked, set) => h('input', { type: 'checkbox', checked, 'data-op': key,
    onchange: (e) => { set(e.target.checked); drawOp(key); syncBar(); } });
  function drawOp(focusKey) {
    const parts = [h('label', { class: 'b-check' }, opCheck('on', op.on, (v) => { op.on = v; }), h('strong', null, t('Cheaper price at certain times')))];
    // evcc prices the charges it meters itself (time-based tariffs included); these times are only the fallback
    if (evccOn(E)) parts.push(h('div', { class: 'tiny muted', role: 'note' }, t('With evcc set up, its price wins for the charges it metered, and it follows evcc’s own time-based or dynamic tariff: set a night rate in evcc, not here. These times apply only to home charges evcc has no price for, such as at a socket.')));
    // a change dated ahead: the form shows it, and until its day the times before it stay in effect
    if (pendingOp) parts.push(h('div', { class: 'tiny muted', role: 'note' }, t('This is a change from {date}. Until then the times before it stay in effect.', { date: f.date(`${opMin}T12:00:00`) })));
    if (op.on) {
      parts.push(h('div', { class: 'small muted' }, t('Home charges are split by how much of their time fell in a window; the rest costs the home price. A window that ends before it starts runs past midnight; the same start and end mean the whole day.')),
        h('div', { class: 'small muted' }, t('Charges whose charging time Mate does not know keep the home price: those worked out from the battery level and those whose end it had to guess.')),
        // the price order: a rate set on the home place (Places) comes before the home price, so it is not split
        h('div', { class: 'small muted' }, t('A home place with its own price (Places) keeps that price; these times apply only to the home price here.')),
        h('label', { class: 'b-check' }, opCheck('perDay', op.perDay, (v) => {
          // the first switch to weekdays starts every day with the daily window, rather than empty
          if (v && !op.days.some((x) => x.on)) op.days = ALL_DAYS.map(() => ({ on: true, ...op.all }));
          op.perDay = v;
        }), h('span', { class: 'small' }, t('Different times per weekday'))));
      if (op.perDay) {
        op.days.forEach((x, i) => {
          parts.push(h('fieldset', { class: 'pr-op-day' }, h('legend', null, h('label', { class: 'b-check' }, opCheck(`day${i}`, x.on, (v) => { x.on = v; }), h('span', null, dayName(i)))), x.on ? windowRow(x) : null));
        });
      } else parts.push(windowRow(op.all));
      const sinceIn = h('input', { type: 'date', min: opMin || '2000-01-01', max: localDateOf(new Date(Date.now() + 730 * 864e5).toISOString()), value: op.since, required: true,
        oninput: (e) => { op.since = e.target.value; syncBar(); } });
      // The saved zone stays (a browser elsewhere must not shift the windows), but it can be corrected here.
      const zones = [...new Set([op.tz, ...(Intl.supportedValuesOf?.('timeZone') || [])])].sort();
      const tzIn = h('select', { onchange: (e) => { op.tz = e.target.value; syncBar(); } },
        ...zones.map((z) => h('option', { value: z, selected: z === op.tz }, z)));
      parts.push(h('div', { class: 'pr-op-since' }, field(t('Applies from'), sinceIn, t('Charges from this date on use these times. Earlier charges keep their price.')),
        field(t('Time zone'), tzIn)));
    }
    mount(opBox, ...parts);
    if (focusKey) opBox.querySelector(`[data-op="${focusKey}"]`)?.focus();
  }
  function windowRow(w) {
    const edit = (key) => (e) => { w[key] = e.target.value; syncBar(); };
    return h('div', { class: 'pr-op-win' },
      field(t('From'), h('input', { type: 'time', value: w.from, required: true, oninput: edit('from') })),
      field(t('Until'), h('input', { type: 'time', value: w.to, required: true, oninput: edit('to') })),
      field(t('Price per kWh'), h('span', { class: 'pr-op-price' }, h('span', { class: 'pr-sym' }, sym()),
        h('input', { type: 'number', min: 0, max: 1000, step: 0.001, inputmode: 'decimal', value: w.price, oninput: edit('price') }))));
  }
  const pricesCard = card(t('Prices per kWh'), h('div', { class: 'stack' },
    h('div', { class: 'pr-currency' }, field(t('Currency'), els.currency)),
    h('div', { class: 'pr-rows' }, homeRow, opBox, gridRow, feedinRow, ...ROWS.slice(1).map(priceRow))), { ic: 'coin' });

  // A car that burns fuel needs one price per litre/kilogram, not a wallbox tariff. A PHEV needs both cards.
  const fuelRow = hasFuel ? (() => {
    els.fuel = h('input', { type: 'number', min: 0, max: MAX_FUEL_PRICE, step: 0.01, inputmode: 'decimal', value: d.fuel,
      'aria-label': `${t('Fuel price')} — ${fuelUnit}`, oninput: (e) => { d.fuel = e.target.value; syncBar(); } });
    return h('div', { class: 'pr-row warn' },
      h('div', { class: 'pr-ic' }, icon('fuel', { size: 22 })),
      h('div', { class: 'pr-text' }, h('strong', null, t('Fuel price')), h('div', { class: 'small muted' }, fuelLabel)),
      h('label', { class: 'pr-input' }, h('span', { class: 'pr-sym' }, sym()), els.fuel, h('span', { class: 'pr-unit' }, `/ ${fuelUnit}`)));
  })() : null;
  const fuelCard = hasFuel ? card(t('Fuel'), h('div', { class: 'stack' },
    ...(canCharge ? [] : [h('div', { class: 'pr-currency' }, field(t('Currency'), els.currency))]),
    fuelRow), { ic: 'fuel' }) : null;

  // ---- the timeline: which price applied when. Newest first; a change applies from its date until the next.
  const tableMoney = (v, digits) => f.money(v, String(tf.currency || 'EUR'), digits);
  // A change of the cheaper home times shows its one window, or how many there are; "Off" ends them.
  const opSummary = (conf) => !conf ? t('Off') : conf.windows.length === 1 && conf.windows[0].days.length === 7
    ? t('{from}–{to}: {price} per kWh', { from: conf.windows[0].from, to: conf.windows[0].to, price: tableMoney(conf.windows[0].price, 3) })
    : tn('{n} time window', '{n} time windows', conf.windows.length, { n: f.num(conf.windows.length) });
  const perUnit = (r) => r.kind === 'offpeak' ? opSummary(r.config) : r.price == null ? '–' : r.kind === 'fuel'
    ? t('{price} per {unit}', { price: tableMoney(r.price), unit: fuelUnit })
    : t('{price} per kWh', { price: tableMoney(r.price) });
  const onlyPoint = (r) => r.kind !== 'offpeak' && history.filter((x) => x.kind === r.kind).length <= 1;
  function pointDialog(row) {
    const editing = !!row;
    let kind = row?.kind || (canCharge ? 'home_kwh' : 'fuel');
    const priceIn = h('input', { type: 'number', min: '0', max: kind === 'fuel' ? String(MAX_FUEL_PRICE) : '1000', step: '0.001', inputmode: 'decimal', value: row?.price != null ? String(row.price) : '' });
    const dateIn = h('input', { type: 'date', min: '2000-01-01', max: localDateOf(new Date(Date.now() + 730 * 864e5).toISOString()), value: localDateOf(row?.valid_from || new Date().toISOString()) });
    const options = canCharge ? [['home_kwh', t('Home')], ['public_ac_kwh', t('Public AC')], ['public_dc_kwh', t('Public DC')]] : [];
    if (hasFuel) options.push(['fuel', t('Fuel')]);
    const kindField = editing ? field(t('What'), h('div', null, t(KIND_LABEL[kind]))) : field(t('What'), seg(options, kind, (v) => { kind = v; priceIn.max = v === 'fuel' ? String(MAX_FUEL_PRICE) : '1000'; }, t('What')));
    const closeDialog = modal(editing ? t('Edit a price change') : t('Add a price change'),
      h('div', { class: 'stack' }, kindField, field(t('Date'), dateIn), field(t('Price'), priceIn)),
      (close) => [button(t('Cancel'), { onClick: close }), asyncButton(t('Save price'), async () => {
        const price = priceIn.value === '' ? null : num(priceIn.value);
        // An untouched date keeps the stored instant: the 1970 seed (and a point saved with a time) stays as it is.
        const sameDay = editing && dateIn.value === localDateOf(row.valid_from);
        const body = sameDay ? { price } : { price, valid_from: utcOfLocalDate(dateIn.value) };
        if (editing) await ctx.api.put(`/api/prices/history/${row.id}`, body);
        else await ctx.api.post('/api/prices/history', { ...body, kind, vehicle_id: kind === 'fuel' ? ctx.vid : null });
        close();
        toast(t('Price saved'), 'good');
        await ctx.refresh();
        prices(root, ctx);
      }, { kind: 'primary', ic: 'check' })]);
    return closeDialog;
  }
  const editPoint = (r) => r.kind === 'offpeak' ? null : button('', { ic: 'edit', size: 'sm', title: t('Edit'), onClick: () => pointDialog(r) });
  const deletePoint = (r) => asyncButton('', async () => {
    if (!await confirmDialog(t('Delete this price change?'), t('Past trips and charges at this date recalculate with the point before it.'), { confirmLabel: t('Delete'), danger: true })) return;
    await ctx.api.del(r.kind === 'offpeak' ? `/api/prices/offpeak/${r.id}` : `/api/prices/history/${r.id}`);
    toast(t('Price change deleted'), 'good');
    await ctx.refresh();
    prices(root, ctx);
  }, { ic: 'trash', size: 'sm', title: onlyPoint(r) ? t('The last price of a kind cannot be deleted.') : t('Delete'), disabled: onlyPoint(r) });
  const historyCard = (canCharge || hasFuel) ? card(t('Price history'), h('div', { class: 'stack' },
    h('div', { class: 'row between' },
      h('div', { class: 'small muted' }, t('Newest first. A price applies from its date until the next change.')),
      button(t('Add a price change'), { ic: 'plus', onClick: () => pointDialog(null) })),
    table([
      { label: t('Date'), render: (r) => f.date(r.valid_from) },
      { label: t('What'), render: (r) => t(KIND_LABEL[r.kind]) },
      { label: t('Price'), render: perUnit, num: true },
      { label: '', cls: 'actions', render: (r) => h('div', { class: 'row tight' }, editPoint(r), deletePoint(r)) },
    ], canCharge ? [...history, ...(P?.offpeak?.history || []).map((r) => ({ ...r, kind: 'offpeak' }))]
      .sort((a, b) => (a.valid_from < b.valid_from ? 1 : a.valid_from > b.valid_from ? -1 : 0)) : history,
    { label: t('Price history') })), { ic: 'clock' }) : null;

  // ---- home place: edited on its own page, so this card only summarizes it and links there
  let home = (placeList?.items || []).find((p) => p.kind === 'home') || null;
  const homeBox = h('div');
  const homeName = () => (home.name === 'Home' ? t('Home') : home.name);
  const radiusText = (m) => { const metres = m ?? 150; return f.km(metres / 1000, metres < 1000 ? 2 : 1); };
  function drawHome() {
    if (!home) {
      mount(homeBox, h('div', { class: 'stack' },
        h('div', { class: 'small muted' }, t('No home place yet.')),
        h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/places' }, icon('plus', { size: 16 }), t('Add home place')))));
      return;
    }
    mount(homeBox, h('div', { class: 'row between' },
      h('div', null,
        h('strong', null, homeName()),
        h('div', { class: 'small muted' }, `${radiusText(home.radius_m)} · ${tn('{n} Visit', '{n} Visits', home.visit_count ?? 0, { n: f.num(home.visit_count ?? 0) })}`)),
      h('a', { class: 'btn sm', href: `#/places/${home.id}` }, icon('edit', { size: 16 }), t('Edit home place'))));
  }
  async function loadHome() {
    const list = await ctx.api.get(`/api/places?tz_offset=${new Date().getTimezoneOffset()}`);
    home = (list?.items || []).find((p) => p.kind === 'home') || null;
  }
  const placeCard = card(t('Home place'), h('div', { class: 'stack' },
    h('div', { class: 'small muted' }, t('Charges within the radius of this position count as home charges.')),
    homeBox,
    h('div', { class: 'row' }, asyncButton(t('Use current parking position'), async () => {
      await ctx.api.post(`/api/vehicles/${ctx.vid}/home-here`);
      await loadHome();
      drawHome();
      await ctx.refresh();
      toast(t('Home position saved'), 'good');
    }, { ic: 'pin' }))), { ic: 'home' });

  // ---- save / discard
  async function save() {
    if (!/^[A-Za-z]{1,4}$/.test(String(d.currency).trim())) fail(t('Currency must be a short code such as EUR.'));
    if (canCharge) for (const k of ['home', 'ac', 'dc']) if (d[k] !== '' && !(num(d[k]) >= 0 && num(d[k]) <= 1000)) fail(t('Prices must be between 0 and 1000 per kWh.'));
    if (canCharge && evccOn(E) && d.feedinOn && !(d.feedin !== '' && num(d.feedin) >= 0 && num(d.feedin) <= 1000)) fail(t('Enter a feed-in tariff between 0 and 1000 per kWh, or untick the override.'));
    // The cheaper times go first: the server checks them, so a refusal leaves everything else unsaved too.
    const opChanged = canCharge && opDirty();
    if (opChanged) {
      if (op.on && op.perDay && !op.days.some((x) => x.on)) fail(t('Tick at least one day, or untick “Different times per weekday”.'));
      if (!op.since) fail(t('Choose the date these times apply from.'));
      if (opMin && op.since < opMin) fail(t('A newer change of the cheaper times already exists. Choose its date or a later one, or delete that change in the price history first.'));
      // a plain day: the server takes its midnight in the windows' zone, not the browser's
      await ctx.api.put('/api/prices/offpeak', { config: opConfig(op), valid_from: op.since });
      savedOp = structuredClone(op);  // saved: a failure below must not send it again or call it unsaved
    }
    try {
      await saveRest();
    } catch (e) {
      if (opChanged) toast(t('The cheaper times were saved; the other prices were not.'), 'bad');
      throw e;
    }
    toast(t('Prices saved'), 'good');
    if (opChanged) prices(root, ctx);  // the price history lists the new change
  }
  async function saveRest() {
    // No home keys: the home place belongs to the Places page, and a prices save must leave it untouched.
    const res = await ctx.api.put('/api/settings', { tariff: { currency: String(d.currency).trim().toUpperCase(), home_kwh: d.home, public_ac_kwh: d.ac, public_dc_kwh: d.dc } });
    if (hasFuel) await ctx.api.put(`/api/vehicles/${ctx.vid}`, { fuel_price: d.fuel });
    // the feed-in tariff belongs to the evcc module: saved with evcc's settings, and only while evcc is set up
    if (canCharge && evccOn(E) && (d.feedinOn !== saved.feedinOn || (d.feedinOn && String(d.feedin) !== String(saved.feedin)))) {
      try { E = await ctx.api.put('/api/evcc', { feedin_kwh: d.feedinOn ? num(d.feedin) : '' }); } catch (e) { throw new Error(e.message); }
    }
    saved = { ...fromTariff(res.tariff || {}, E), fuel: d.fuel }; Object.assign(d, saved);
    for (const k of Object.keys(els)) if (els[k] && k in d) els[k].value = d[k];
    syncExamples(); syncBar();
    await ctx.refresh();
  }
  function discard() {
    Object.assign(d, saved);
    for (const k of Object.keys(els)) if (els[k] && k in d) els[k].value = d[k];
    Object.assign(op, structuredClone(savedOp));
    if (canCharge) drawOp();
    syncExamples(); syncBar();
    toast(t('Changes discarded'), 'info');
  }
  saveBtn = asyncButton(t('Save prices'), save, { ic: 'check', kind: 'primary', disabled: true });
  discardBtn = button(t('Discard'), { ic: 'x', disabled: true, onClick: discard });
  const bar = h('div', { class: 'pr-bar' }, status, h('div', { class: 'row tight' }, discardBtn, saveBtn));

  ctx.setTitle(t('Prices'));
  mount(root,
    h('div', { class: 'stack' }, h('h1', null, t('Prices')),
      canCharge ? h('p', { class: 'muted' }, t('Set what each kWh costs, so Mate can price your charges.')) : null),
    canCharge ? banner('info', t('Saving here sets the price from now on. Earlier trips and charges keep the price of their date; add a change below to fill in the past.'), ' ',
      h('a', { href: '#/prices', onclick: (e) => { e.preventDefault(); historyCard?.scrollIntoView({ behavior: 'smooth', block: 'start' }); } }, t('Price history'))) : null,
    canCharge ? pricesCard : null, fuelCard, historyCard, canCharge ? placeCard : null, bar);
  if (canCharge) { drawHome(); drawOp(); }
  syncExamples(); syncBar();
}
