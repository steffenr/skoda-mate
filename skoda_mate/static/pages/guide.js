// Setup guide (#/guide): everything worth setting after the login and the API key, in the order it pays off (issue #126).
// Values are entered right here; what needs more room links to its page. Data: `overview.guide` and
// PUT /api/vehicles/{vid}/guide { step, mark } | PUT /api/guide/prices | PUT /api/vehicles/{vid} | POST …/home-here.
import { h, mount } from '../lib/dom.js';
import { icon } from '../lib/icons.js';
import { asyncButton, banner, button, card, chip, field, toast } from '../lib/ui.js';
import { docsLink, GUIDE_STEPS, guideProgress, progressBar } from '../lib/guide.js';
import { MAX_FUEL_PRICE } from '../lib/limits.js';
import * as f from '../lib/format.js';
import { t, tn, N_ } from '../i18n.js';

const GROUPS = [
  [N_('What Škoda does not report'), ['capacity', 'fuel', 'prices', 'home']],
  [N_('Your history'), ['import', 'backup']],
  [N_('Other systems'), ['mqtt', 'evcc', 'webhooks']],
];
const EDIT = { capacity: '#/settings?card=capacity', fuel: '#/settings?card=fuel', prices: '#/prices', home: '#/places', import: '#/import',
  mqtt: '#/settings?card=mqtt', evcc: '#/settings?card=evcc', webhooks: '#/settings?card=webhooks' };
const num = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Number(v));
const fail = (msg) => { throw new Error(msg); };

export default async function guidePage(root, ctx) {
  ctx.setTitle(t('Setup guide'));
  const car = ctx.overview.vehicle, tariff = ctx.overview.tariff;
  // What is typed survives a redraw: saving one step must not empty the fields of another.
  const d = { capacity: '', tank: car.tank_capacity ?? '', unit: ctx.overview.profile?.fuel_unit || 'l', fuel: car.fuel_price ?? '',
    currency: tariff.currency, home_kwh: tariff.home_kwh, public_ac_kwh: tariff.public_ac_kwh, public_dc_kwh: tariff.public_dc_kwh, past: false };
  const name = car.name || car.vin;

  /** After a save: read the state again, draw, and take the keyboard to the next open step instead of losing its place. */
  async function saved(message) {
    await ctx.refresh();
    draw();
    toast(message, 'good');
    const next = root.querySelector('.gd-step.open .gd-title') || root.querySelector('h1');
    next.focus({ preventScroll: true });
    next.scrollIntoView({ block: 'nearest' });
  }
  const mark = async (step, value, message) => { await ctx.api.put(`/api/vehicles/${ctx.vid}/guide`, { step, mark: value }); await saved(message); };

  const number = (key, props) => h('input', { type: 'number', inputmode: 'decimal', value: d[key], ...props, oninput: (e) => { d[key] = e.target.value; } });
  /** A row of fields with their Save button; Enter saves as well. */
  const form = (fields, label, save) => {
    const btn = asyncButton(label, save, { ic: 'check', kind: 'primary' });
    return h('div', { class: 'form-row', onkeydown: (e) => { if (e.key === 'Enter' && e.target.matches('input')) { e.preventDefault(); btn.click(); } } }, ...fields, btn);
  };

  const FORMS = {
    capacity: () => [
      form([field(`${t('Usable capacity in kWh')} · ${name}`, number('capacity', { min: 10, max: 200, step: 0.1 }))], t('Save'), async () => {
        if (!(num(d.capacity) >= 10 && num(d.capacity) <= 200)) fail(t('Capacity must be between 10 and 200 kWh.'));
        const res = await ctx.api.put(`/api/vehicles/${ctx.vid}`, { battery_kwh: num(d.capacity) });
        await saved(res?.recalculated
          ? tn('Saved. {n} charge recalculated with this capacity.', 'Saved. {n} charges recalculated with this capacity.', res.recalculated, { n: f.num(res.recalculated) })
          : t('Saved'));
      }),
      h('div', { class: 'small muted' }, t('Enter the usable (net) capacity, not the gross one. An Enyaq 85 has 77 kWh and an Octavia iV 10.4 kWh, for example; “Read more” lists other models.'))],
    fuel: () => [
      form([
        field(`${t('Tank capacity')} · ${name}`, number('tank', { min: 10, max: 200, step: 0.1 })),
        field(t('Units'), h('select', { onchange: (e) => { d.unit = e.target.value; } }, ...['l', 'kg', 'm3'].map((u) => h('option', { value: u, selected: d.unit === u }, f.fuelUnit(u))))),
        field(`${t('Fuel price')} (${tariff.currency})`, number('fuel', { min: 0, max: MAX_FUEL_PRICE, step: 0.001 })),
      ], t('Save'), async () => {
        if (num(d.tank) == null || num(d.fuel) == null) fail(t('Enter both the tank size and the fuel price.'));
        await ctx.api.put(`/api/vehicles/${ctx.vid}`, { tank_capacity: num(d.tank), fuel_unit: d.unit, fuel_price: num(d.fuel) });
        await saved(t('Saved'));
      })],
    prices: () => [
      form([
        ...[['home_kwh', t('Home')], ['public_ac_kwh', t('Public AC')], ['public_dc_kwh', t('Public DC')]].map(([k, label]) => field(label, number(k, { min: 0, max: 1000, step: 0.001 }))),
        field(t('Currency'), h('input', { type: 'text', maxlength: 4, autocomplete: 'off', value: d.currency, oninput: (e) => { d.currency = e.target.value; } })),
        // Costs the owner has already seen change only when asked for: the example prices may be what they really pay.
        ctx.overview.guide.has_past ? h('label', { class: 'gd-check small' }, h('input', { type: 'checkbox', checked: d.past, onchange: (e) => { d.past = e.target.checked; } }),
          h('span', null, t('Also use these prices for the trips and charges recorded so far. Otherwise they apply from now on.'))) : null,
      ], t('Save prices'), async () => {
        if (!/^[A-Za-z]{1,4}$/.test(String(d.currency).trim())) fail(t('Currency must be a short code such as EUR.'));
        const body = { currency: d.currency.trim().toUpperCase(), past: d.past };
        for (const k of ['home_kwh', 'public_ac_kwh', 'public_dc_kwh']) {
          if (!(num(d[k]) >= 0 && num(d[k]) <= 1000)) fail(t('Prices must be between 0 and 1000 per kWh.'));
          body[k] = num(d[k]);
        }
        await ctx.api.put('/api/guide/prices', body);
        await saved(t('Prices saved'));
      }),
      h('div', { class: 'small muted' }, t('Prices per kWh. If a price was different in the past, or is lower at night, add that on the Prices page.'))],
    home: () => {
      const pos = ctx.overview.sections?.position;
      const here = pos?.lat != null;
      return [
        h('div', { class: 'small' }, here ? [t('The car is parked here: {place}', { place: f.shortPlace(pos.address) }), ' · ', t('Is that your home?')] : t('The car’s position is not known right now. Set your home on the map instead.')),
        h('div', { class: 'row' },
          here ? asyncButton(t('Use current parking position'), async () => {
            await ctx.api.post(`/api/vehicles/${ctx.vid}/home-here`);
            await saved(t('Home position saved'));
          }, { ic: 'pin', kind: 'primary' }) : null,
          h('a', { class: 'btn', href: '#/places' }, icon('map', { size: 16 }), t('Set it on the map')))];
    },
    backup: () => [
      h('div', { class: 'small muted' }, t('The download holds the database only. Keep a copy of secret.key with it.')),
      h('div', { class: 'row' }, h('a', { class: 'btn', href: '/api/backup' }, icon('download', { size: 16 }), t('Download backup')),
        asyncButton(t('I have a backup'), () => mark('backup', 'done', t('Saved')), { ic: 'check', kind: 'primary' }))],
    evcc: () => [
      h('div', { class: 'small muted' }, t('Past evcc sessions count too: import your trips first, and the home charges Mate derives from them get their real cost.'))],
  };
  /** Steps that are set up on a page of their own: the way there, on one line with "Read more" and "Skip". */
  const LINKS = { import: ['upload', N_('Import trips')], mqtt: ['settings', N_('Set up in Settings')], evcc: ['settings', N_('Set up in Settings')], webhooks: ['settings', N_('Set up in Settings')] };
  const wayThere = (key) => (LINKS[key] ? h('a', { class: 'btn', href: EDIT[key], 'aria-label': `${t(LINKS[key][1])}: ${t(GUIDE_STEPS[key].title)}` }, icon(LINKS[key][0], { size: 16 }), t(LINKS[key][1])) : null);

  /** What a finished step is set to, so the guide also reads as a summary. */
  const value = (key) => {
    const o = ctx.overview, money = (v) => f.money(v, o.tariff.currency);
    if (key === 'capacity') return f.kwh(o.vehicle.capacity_kwh);
    if (key === 'fuel') return `${f.fuel(o.vehicle.tank_capacity, o.profile.fuel_unit, 0)} · ${money(o.vehicle.fuel_price)} / ${f.fuelUnit(o.profile.fuel_unit)}`;
    if (key === 'prices') return `${[['Home', o.tariff.home_kwh], ['Public AC', o.tariff.public_ac_kwh], ['Public DC', o.tariff.public_dc_kwh]].map(([label, v]) => `${t(label)} ${money(v)}`).join(' · ')} / kWh`;
    return null;
  };

  function stepRow({ key, status }) {
    const s = GUIDE_STEPS[key], open = status === 'open', done = status === 'done';
    const tag = done ? chip(t('Done'), 'good', 'check') : status === 'skipped' ? chip(t('Skipped')) : s.needed ? chip(t('Needed'), 'warn', 'alert') : chip(t(s.recommended ? N_('Recommended') : N_('Optional')));
    const undo = status === 'skipped' || (done && key === 'backup');
    return h('li', { class: ['gd-step', status], dataset: { step: key } },
      h('span', { class: 'gd-ic' }, icon(done ? 'check' : s.ic, { size: 20 })),
      h('div', { class: 'gd-body' },
        h('div', { class: 'gd-head' }, h('h3', { class: 'gd-title', tabindex: '-1' }, t(s.title)), tag,
          undo ? asyncButton(t('Undo'), () => mark(key, null, t('Saved')), { size: 'sm', kind: 'ghost' })
            : done && EDIT[key] ? h('a', { class: 'btn sm ghost', href: EDIT[key], 'aria-label': `${t('Edit')}: ${t(s.title)}` }, t('Edit')) : null),
        done && value(key) ? h('div', { class: 'small muted' }, value(key)) : null,
        open ? h('div', { class: 'stack' }, h('p', { class: 'small gd-why' }, t(s.why)), ...(FORMS[key]?.() || []),
          h('div', { class: 'row gd-foot' }, wayThere(key), docsLink(s), s.needed || key === 'backup' ? null
            : button(t('Skip this step'), { size: 'sm', kind: 'ghost', onClick: () => mark(key, 'skipped', t('Skipped')).catch((e) => toast(e.message, 'bad')) }))) : null));
  }

  function draw() {
    const guide = ctx.overview.guide, { open } = guideProgress(guide);
    const byKey = Object.fromEntries(guide.steps.map((s) => [s.key, s]));
    mount(root, h('div', { class: 'gd' },
      h('div', { class: 'stack' }, h('h1', { tabindex: '-1' }, t('Setup guide')),
        h('p', { class: 'muted' }, t('Mate reads your car. These steps add what Škoda does not report and show what Mate can connect to. You can change all of it later.')),
        progressBar(guide)),
      open.length ? null : banner('info', t('Everything is set up.'), ' ', h('a', { href: '#/' }, t('Open the Overview'))),
      ...GROUPS.map(([title, keys]) => [title, keys.filter((k) => byKey[k])]).filter(([, keys]) => keys.length)
        .map(([title, keys]) => card(t(title), h('ul', { class: 'gd-steps' }, ...keys.map((k) => stepRow(byKey[k])))))));
  }
  draw();
}
