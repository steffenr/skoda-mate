// Place detail: the geofence on the map, its visits and charges, and the shared edit form.
import { h, mount } from '../lib/dom.js';
import { icon } from '../lib/icons.js';
import { asyncButton, banner, button, card, chip, confirmDialog, empty, field, loading, modal, stat, table, toast } from '../lib/ui.js';
import { mapView } from '../lib/mapview.js';
import * as f from '../lib/format.js';
import { isoDay, utcOfLocalDate } from '../lib/dates.js';
import { t, N_ } from '../i18n.js';
import { placeForm } from './places.js';
import { placeChip } from './charges.js';

const KIND_LABEL = { home: 'Home', work: N_('Work'), place: 'Place' };
const KIND_TONE = { home: 'good', work: 'info', place: '' };
const KIND_ICON = { home: 'home', work: 'building', place: 'pin' };
const kindName = (kind) => t(KIND_LABEL[kind] || 'Place');
// Date and time on two short lines: on a phone a full date-time wraps into four lines and pushes the table off screen.
// The full f.dateTime stays in the tooltip (and the charge link's aria-label).
const when = (iso) => h('span', { class: 'pd-when', title: f.dateTime(iso) }, f.date(iso), h('br'), h('span', { class: 'tiny muted' }, f.time(iso)));
const num = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Number(v));
const RATE_FIELDS = [
  ['price_kwh', N_('Price per kWh'), 1000, N_('Price per kWh must be between 0 and 1000.')],
  ['price_minute', N_('Price per minute'), 1000, N_('Price per minute must be between 0 and 1000.')],
  ['session_fee', N_('Session fee'), 10000, N_('Session fee must be between 0 and 10000.')],
];

/** One point of the place's rate as a short line: "0,40 € per kWh · 1,00 € session fee", "Free", or the tariff. */
function rateText(r, currency) {
  if (r.free) return t('Free');
  const parts = [
    r.price_kwh != null ? t('{price} per kWh', { price: f.money(r.price_kwh, currency) }) : null,
    r.price_minute != null ? t('{price} per minute', { price: f.money(r.price_minute, currency) }) : null,
    r.session_fee != null ? t('{price} session fee', { price: f.money(r.session_fee, currency) }) : null,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : t('No price: the tariff applies');
}

export default async function place(root, ctx) {
  const id = Number(ctx.params?.[0]);
  const state = { place: null, homeExists: false };

  const backLink = () => h('a', { class: 'a-back', href: '#/places' }, icon('left', { size: 16 }), t('Back to places'));

  function notFound() {
    ctx.setTitle(t('Place not found.'));
    mount(root, h('div', { class: 'stack' }, backLink(), empty(t('Place not found.'), t('The place may have been removed.'), 'pin')));
  }

  async function load() {
    const tz = new Date().getTimezoneOffset();
    const [place, list] = await Promise.all([
      // The server computes day_count and visit minutes in the viewer's local day, so both reads need the offset.
      ctx.api.get(`/api/places/${id}?tz_offset=${tz}`),
      // Only for `homeExists`: the form offers the Home kind only while no other place owns it.
      ctx.api.get(`/api/places?tz_offset=${tz}`).catch(() => null),
    ]);
    state.place = place;
    state.homeExists = (list?.items || []).some((p) => p.kind === 'home' && p.id !== id);
  }

  async function onSaved(result) {
    if (result?.ok) { ctx.nav('places'); return; }  // deleted: the shared form already confirmed and toasted
    try { await load(); draw(); } catch (e) { toast(e.message || String(e), 'bad'); }
  }

  function openForm({ remove = false } = {}) {
    placeForm({ place: state.place, homeExists: state.homeExists, onSaved });
    // Delete stays in the shared form (same confirmation, German text and API call). Opening it and starting that
    // action is the only way to reuse it without a second delete path; cancelling leaves the edit form open.
    if (remove) document.querySelector('.scrim .modal .btn.danger')?.click();
  }

  function draw() {
    const p = state.place;
    const name = f.placeName(p);
    ctx.setTitle(name);

    const head = h('div', { class: 'pl-head' },
      h('div', { class: 'pd-title' },
        h('h1', null, name),
        h('div', { class: 'pd-meta' }, chip(kindName(p.kind), KIND_TONE[p.kind] || '', KIND_ICON[p.kind] || 'pin'))),
      h('div', { class: 'row tight' },
        button(t('Edit place'), { ic: 'edit', onClick: () => openForm() }),
        p.kind === 'home' ? null : button(t('Delete place'), { kind: 'danger', ic: 'trash', onClick: () => openForm({ remove: true }) })));

    const mapCard = card(t('Position'), mapView({
      height: 'short',
      markers: [{ lat: p.lat, lon: p.lon, label: name }],
      // No id: the circle is a passive hint, not a second click target.
      circles: [{ lat: p.lat, lon: p.lon, radius: p.radius_m, color: p.color, label: name }],
    }), { ic: 'map' });

    const stats = h('div', { class: 'grid auto pd-stats' },
      card(null, stat(t('Visits'), f.num(p.visit_count), { ic: 'pin' })),
      card(null, stat(t('Days'), f.num(p.day_count), { ic: 'calendar' })),
      card(null, stat(t('Parked time'), f.duration(p.parked_minutes), { ic: 'clock' })),
      card(null, stat(t('Charged'), f.kwh(p.charged_kwh), { ic: 'bolt' })),
      card(null, stat(t('Cost'), f.money(p.cost, p.currency || ctx.currency), { ic: 'coin' })));

    const visits = table([
      { label: t('Arrival'), render: (v) => when(v.arrived_at) },
      { label: t('Departure'), render: (v) => (v.left_at ? when(v.left_at) : '–') },
      { label: t('Duration'), num: true, render: (v) => f.duration(v.minutes) },
      { label: t('Status'), render: (v) => chip(t(v.open ? N_('Open now') : 'Closed'), v.open ? 'good' : '') },
    ], p.visits || [], { label: t('Recent visits'), emptyNode: empty(t('No visits yet'), null, 'pin') });

    const charges = table([
      { label: t('Date'), render: (c) => h('a', { class: 'pd-date', href: `#/charges/${c.id}`, 'aria-label': `${t('Charge')} ${f.dateTime(c.started_at)}` },
        when(c.started_at), icon('right', { size: 14 })) },
      { label: t('Energy'), num: true, render: (c) => f.kwh(c.energy_kwh) },
      { label: t('Cost'), num: true, render: (c) => h('div', { class: 'pd-cost' },
        h('strong', null, `${c.cost_basis === 'tariff-guess' ? '≈ ' : ''}${f.money(c.cost, p.currency || ctx.currency)}`),
        h('div', { class: 'row tight pd-basis' }, placeChip(c),
          c.cost_basis === 'manual' ? h('span', { class: 'chip', title: t('Cost entered by you') }, icon('edit', { size: 12 }), t('manual')) : null)) },
    ], p.charges || [], { label: t('Recent charges'), emptyNode: empty(t('No charges yet'), null, 'plug') });

    mount(root, h('div', { class: 'stack' },
      backLink(),
      head,
      mapCard,
      stats,
      priceCard(p),
      card(t('Recent visits'), h('div', { class: 'pd-visits' }, visits), { ic: 'clock' }),
      card(t('Recent charges'), charges, { ic: 'plug' })));
  }

  // ---- the place's own rate over time: a change applies from its date, so older charges keep their price
  async function reloadPrices(message) {
    toast(message, 'good');
    try { await load(); draw(); } catch (e) { toast(e.message || String(e), 'bad'); }
  }

  function pointDialog(p, row) {
    const editing = !!row;
    const draft = { free: !!row?.free };
    const inputs = {};
    for (const [key, label] of RATE_FIELDS) {
      inputs[key] = h('input', { type: 'number', inputmode: 'decimal', min: 0, step: '0.001', value: row?.[key] ?? '',
        'aria-label': t(label), disabled: draft.free });
    }
    const freeBox = h('input', { type: 'checkbox', checked: draft.free, onchange: (e) => {
      draft.free = e.target.checked;
      for (const [key] of RATE_FIELDS) { inputs[key].disabled = draft.free; if (draft.free) inputs[key].value = ''; }
    } });
    const dateIn = h('input', { type: 'date', min: '2000-01-01', max: isoDay(new Date(Date.now() + 730 * 864e5)),
      value: isoDay(new Date(row?.valid_from || Date.now())) });
    const body = h('div', { class: 'stack' },
      field(t('Date'), dateIn),
      h('div', { class: 'grid g3' }, ...RATE_FIELDS.map(([key, label]) => field(t(label), inputs[key]))),
      h('label', { class: 'pl-check' }, freeBox, h('span', null, t('Free'))));
    modal(editing ? t('Edit a price change') : t('Add a price change'), body, (close) => [
      button(t('Cancel'), { onClick: close }),
      asyncButton(t('Save price'), async () => {
        const rate = { free: draft.free, price_kwh: null, price_minute: null, session_fee: null };
        if (!draft.free) {
          for (const [key, , max, message] of RATE_FIELDS) {
            const value = num(inputs[key].value);
            if (value != null && !(value >= 0 && value <= max)) throw new Error(t(message));
            rate[key] = value;
          }
        }
        if (!dateIn.value) throw new Error(t('Choose the date the new price applies from.'));
        // An untouched date keeps the stored instant: the 1970 seed stays as it is.
        const sameDay = editing && dateIn.value === isoDay(new Date(row.valid_from));
        const payload = sameDay ? rate : { ...rate, valid_from: utcOfLocalDate(dateIn.value) };
        if (editing) await ctx.api.put(`/api/places/${p.id}/prices/${row.id}`, payload);
        else await ctx.api.post(`/api/places/${p.id}/prices`, payload);
        close();
        await reloadPrices(t('Price saved'));
      }, { kind: 'primary', ic: 'check' }),
    ]);
  }

  function priceCard(p) {
    const history = p.price_history || [];
    const currency = p.currency || ctx.currency;
    const only = history.length <= 1;
    const remove = (r) => asyncButton('', async () => {
      if (!await confirmDialog(t('Delete this price change?'),
        t('Charges at this place from that date recalculate with the price before it.'),
        { confirmLabel: t('Delete'), danger: true })) return;
      await ctx.api.del(`/api/places/${p.id}/prices/${r.id}`);
      await reloadPrices(t('Price change deleted'));
    }, { ic: 'trash', size: 'sm', disabled: only,
      title: only ? t('The last price of a place cannot be deleted.') : t('Delete') });
    return card(t('Price history'), h('div', { class: 'stack' },
      h('div', { class: 'row between' },
        h('div', { class: 'small muted' }, t('Newest first. A price applies from its date until the next change.')),
        button(t('Add a price change'), { ic: 'plus', onClick: () => pointDialog(p, null) })),
      table([
        { label: t('Date'), render: (r) => f.date(r.valid_from) },
        { label: t('Price'), render: (r) => rateText(r, currency) },
        { label: '', cls: 'actions', render: (r) => h('div', { class: 'row tight' },
          button('', { ic: 'edit', size: 'sm', title: t('Edit'), onClick: () => pointDialog(p, r) }), remove(r)) },
      ], history, { label: t('Price history') })), { ic: 'coin' });
  }

  async function start() {
    ctx.setTitle(t('Place'));
    mount(root, loading());
    if (!Number.isFinite(id) || id <= 0) { notFound(); return; }
    try {
      await load();
    } catch (e) {
      if (e.status === 404) { notFound(); return; }
      mount(root, h('div', { class: 'stack' }, backLink(),
        banner('bad', `${t('Could not load this place')}: ${e.message || String(e)}`),
        button(t('Try again'), { onClick: start, ic: 'refresh' })));
      return;
    }
    draw();
  }

  await start();
}
