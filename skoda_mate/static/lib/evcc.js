// evcc (optional module): the connection card for Settings. It prices home charges with evcc's metered sessions.
// Data: GET/PUT /api/evcc, POST /api/evcc/sync.
import { h, mount } from './dom.js';
import { asyncButton, banner, card, chip, field, toast } from './ui.js';
import * as f from './format.js';
import { t, tn, tx, N_ } from '../i18n.js';

/** Settings card: address, on/off, vehicle filter, sync status. */
export async function evccSettingsCard(ctx) {
  const title = t('Solar charging (evcc)');
  let E;
  try { E = await ctx.api.get('/api/evcc'); } catch (e) { return card(title, banner('bad', `${t('Could not load the evcc settings')}: ${e.message}`), { ic: 'sun' }); }
  const box = h('div');
  const draw = () => {
    const c = E.config, st = E.status, cars = E.cars || [];
    // which evcc vehicle is which car: one row per car in Mate (a household with two cars, a fleet with ten)
    const savedMap = Object.fromEntries(cars.map((car) => [String(car.id), E.map?.[String(car.id)] || '']));
    const d = { enabled: c.enabled, url: c.url, map: { ...savedMap } };
    const dirty = () => d.enabled !== c.enabled || d.url !== c.url || JSON.stringify(d.map) !== JSON.stringify(savedMap);
    const kinds = { ok: [N_('Connected'), 'good'], error: [N_('Error'), 'bad'], waiting: [N_('Waiting'), 'warn'], disabled: [N_('Off'), ''] };
    const [label, kind] = kinds[st.state] || kinds.disabled;
    const text = (key, props) => h('input', { ...props, value: d[key] || '', oninput: (e) => { d[key] = e.target.value; saveBtn.disabled = !dirty(); } });
    // The vehicles come from evcc itself, so the choice is only possible once Mate has reached evcc (after saving the address)
    const known = st.vehicles || [];
    const selects = {};
    const pick = (id) => (e) => {
      d.map[id] = e.target.value;
      for (const other of Object.keys(d.map)) {  // an evcc vehicle belongs to one car: taking it unlinks the other
        if (other !== id && d.map[other] && d.map[other] === d.map[id]) { d.map[other] = ''; selects[other].value = ''; }
      }
      saveBtn.disabled = !dirty();
    };
    const mapRow = (car) => {
      const id = String(car.id), cur = d.map[id];
      const opts = [...known, ...(cur && !known.includes(cur) ? [cur] : [])];
      selects[id] = h('select', { disabled: !known.length && !cur, onchange: pick(id), 'aria-label': t('evcc vehicle for {car}', { car: car.name || car.vin }) },
        h('option', { value: '', selected: !cur }, known.length ? t('Not linked') : t('Save the evcc address first')),
        ...opts.map((v) => h('option', { value: v, selected: v === cur }, known.includes(v) ? v : t('{vehicle} (not found in evcc)', { vehicle: v }))));
      return h('div', { class: 'ev-map-row' }, h('div', { class: 'ev-map-car' }, h('strong', null, car.name || car.vin), car.name ? h('div', { class: 'tiny muted' }, car.vin) : null), selects[id]);
    };
    const enabled = h('input', { type: 'checkbox', checked: !!d.enabled, onchange: (e) => { d.enabled = e.target.checked; saveBtn.disabled = !dirty(); } });
    const after = async (res, msg) => { E = res; draw(); await ctx.refresh(); toast(msg, E.status.state === 'error' ? 'bad' : 'good'); };
    const saveBtn = asyncButton(t('Save'), async () => after(await ctx.api.put('/api/evcc', { enabled: d.enabled, url: d.url.trim(), vehicles: d.map }), t('Saved the evcc settings')),
      { ic: 'check', kind: 'primary', disabled: !dirty() });
    const syncBtn = c.enabled ? asyncButton(t('Sync now'), async () => after(await ctx.api.post('/api/evcc/sync'), t('Synced with evcc')), { ic: 'refresh' }) : null;
    const lastSync = st.last_ok
      ? tn('Last sync {ago}: {n} charge priced (evcc sessions: {sessions})', 'Last sync {ago}: {n} charges priced (evcc sessions: {sessions})', st.matched ?? 0,
        { ago: f.ago(new Date(st.last_ok * 1000).toISOString()), n: f.num(st.matched ?? 0), sessions: f.num(st.sessions ?? 0) })
      : null;
    mount(box, h('div', { class: 'stack' },
      h('div', { class: 'small muted' }, t('Connects Mate to evcc on your network. Home charges then cost what they really cost (evcc meters each wallbox session and knows its solar share), and the Control page can switch evcc’s charge mode.')),
      h('div', { class: 'row' }, chip(t(label), kind, 'sun'),
        // who answered: evcc's version and site name (not translated, evcc reports them)
        st.state === 'ok' && st.version ? h('span', { class: 'small' }, ['evcc ' + st.version, st.site].filter(Boolean).join(' · ')) : null,
        lastSync ? h('span', { class: 'small muted' }, lastSync) : null),
      st.state === 'error' && st.error ? banner('bad', `${t('Could not read evcc')}: ${tx(st)}`) : null,
      h('label', { class: 'b-check' }, enabled, h('span', null, t('Enabled'))),
      field(t('Address of evcc'), text('url', { type: 'url', placeholder: 'http://192.168.1.10:7070', autocomplete: 'off', spellcheck: 'false', inputmode: 'url' }),
        t('The IP address of evcc in your network, with its port (usually 7070).')),
      h('div', { class: 'stack tight' },
        h('div', { class: 'ev-map-head' }, h('span', { class: 'a-label' }, t('Car in Mate')), h('span', { class: 'a-label' }, t('Vehicle in evcc'))),
        ...cars.map(mapRow)),
      c.enabled ? h('div', { class: 'tiny muted' }, t('The feed-in tariff is set on the Charge prices page, under Home.')) : null,
      h('div', { class: 'row' }, saveBtn, syncBtn)));
  };
  draw();
  return card(title, box, { ic: 'sun' });
}
