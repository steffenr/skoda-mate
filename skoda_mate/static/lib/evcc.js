// evcc (optional module): the connection section for Settings and the charge-mode switch for Overview and Control.
// Everything here appears only while evcc is set up. Data: GET/PUT /api/evcc, POST /api/evcc/sync,
// GET /api/evcc/loadpoint, POST /api/evcc/loadpoint/mode { mode: off | smart | now },
// POST /api/evcc/loadpoint/soc { kind: limit | min, soc }.
import { h, mount } from './dom.js';
import { asyncButton, banner, button, chip, field, toast } from './ui.js';
import * as f from './format.js';
import { t, tn, tx, N_ } from '../i18n.js';

const MODE_LABELS = { off: N_('Off'), smart: N_('Smart'), now: N_('Fast') };
const MODE_ICONS = { off: 'stop', smart: 'sun', now: 'bolt' };
const SOC_RANGE = { limit: [20, 100], min: [0, 100] };  // as evcc.SOC_RANGE

/** Settings section inside the Energy manager (EMS) card: address, on/off, vehicle filter, sync status. */
export async function evccSettingsSection(ctx) {
  const title = h('strong', null, t('Solar charging (evcc)'));
  let E;
  try { E = await ctx.api.get('/api/evcc'); } catch (e) { return h('div', { class: 'stack' }, title, banner('bad', `${t('Could not load the evcc settings')}: ${e.message}`)); }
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
  return h('div', { class: 'stack' }, title, box);
}

/** evcc's three charge modes (Off / Smart / Fast) at the wallbox this car is at, the active one marked. With `soc` (the
 * Control page) also Target SoC and Min SoC as sliders in 5 % steps, sent to evcc as soon as they settle. null while
 * evcc is not set up, or for a car not linked to an evcc vehicle while others are. */
export async function evccModeControl(ctx, { soc = false } = {}) {
  let lp;
  try { lp = await ctx.api.get(`/api/evcc/loadpoint?vehicle_id=${ctx.vid}`); } catch { return null; }
  if (!lp?.available) return null;
  const box = h('div', { class: 'stack tight' });
  const draw = () => {
    if (!lp.error && lp.at_wallbox === false) {  // linked, but at none of evcc's wallboxes: no buttons, so no other car is switched
      mount(box, h('div', { class: 'a-label' }, t('Charge mode in evcc')), h('div', { class: 'tiny muted' }, t('This car is not at an evcc wallbox.')));
      return;
    }
    const state = lp.charging ? t('Car at the wallbox, charging') : lp.connected ? t('Car connected to the wallbox') : t('No car at the wallbox');
    const status = lp.error ? banner('bad', `${t('Could not read evcc')}: ${tx(lp)}`)
      : h('div', { class: 'tiny muted' }, [lp.title, state].filter(Boolean).join(' · '));  // the loadpoint's name comes from evcc
    const pick = (mode) => async () => {
      if (mode === lp.mode) return;
      try {
        lp = await ctx.api.post('/api/evcc/loadpoint/mode', { mode, vehicle_id: ctx.vid });
        toast(t('Charge mode set in evcc: {mode}', { mode: t(MODE_LABELS[mode]) }), 'good');
      } catch (e) { toast(`${t('Could not switch evcc')}: ${e.message}`, 'bad'); }
      draw();
    };
    // like the Start charging button: full-size buttons, the active mode in the primary (light green) style
    const buttons = lp.modes.map((m) => {
      const b = asyncButton(t(MODE_LABELS[m] || m), pick(m), { ic: MODE_ICONS[m], kind: m === lp.mode ? 'primary' : '' });
      b.setAttribute('aria-pressed', String(m === lp.mode));
      return b;
    });
    mount(box, h('div', { class: 'a-label' }, t('Charge mode in evcc')),
      h('div', { class: 'row', role: 'group', 'aria-label': t('Charge mode in evcc') }, ...buttons), status,
      soc && !lp.error ? socSlider('limit') : null, soc && !lp.error ? socSlider('min') : null);
  };
  // Target SoC / Min SoC: no "set" button. Dragging, the keyboard or +/- move the value; it goes to evcc once it has
  // settled for a moment, so a few quick clicks on + send one request.
  const timers = {};
  let dragging = false;  // a slider held: a tick must not redraw it under the user's finger
  const socSlider = (kind) => {
    const [lo, hi] = SOC_RANGE[kind];
    const label = kind === 'limit' ? t('Target SoC') : t('Min SoC');
    const noCar = kind === 'min' && !lp.vehicle_name;  // the minimum belongs to the evcc vehicle evcc sees at the wallbox
    let val = lp[`${kind}_soc`] ?? (kind === 'limit' ? 100 : 0);
    const out = h('output', { class: 'b-big' }, `${val} %`);
    const send = async () => {
      timers[kind] = null;
      try {
        lp = await ctx.api.post('/api/evcc/loadpoint/soc', { kind, soc: val, vehicle_id: ctx.vid });
        toast(kind === 'limit' ? t('Target SoC set in evcc: {value} %', { value: val }) : t('Min SoC set in evcc: {value} %', { value: val }), 'good');
      } catch (e) { toast(`${t('Could not set it in evcc')}: ${e.message}`, 'bad'); }
      draw();
    };
    const set = (v) => {
      val = Math.max(lo, Math.min(hi, Math.round(v / 5) * 5));
      slider.value = val; out.textContent = `${val} %`;
      clearTimeout(timers[kind]);
      timers[kind] = setTimeout(send, 700);
    };
    const slider = h('input', { type: 'range', min: lo, max: hi, step: 5, value: val, disabled: noCar, 'aria-label': label,
      oninput: (e) => { dragging = true; val = +e.target.value; out.textContent = `${val} %`; },
      onchange: (e) => { dragging = false; set(+e.target.value); } });
    return h('div', { class: 'stack tight' },
      h('div', { class: 'row between' }, h('span', { class: 'a-label' }, label),
        h('span', { class: 'tiny muted' }, kind === 'limit' ? t('Charges up to this level.') : t('Up to this level evcc charges at full power, solar or not.'))),
      h('div', { class: 'b-stepper' },
        button('', { ic: 'minus', onClick: () => set(val - 5), title: t('Decrease'), size: 'sm', disabled: noCar }), slider,
        button('', { ic: 'plus', onClick: () => set(val + 5), title: t('Increase'), size: 'sm', disabled: noCar }), out),
      noCar ? h('div', { class: 'tiny muted' }, t('No vehicle recognised by evcc at this wallbox.')) : null);
  };
  draw();
  box.loadpoint = () => lp;  // the page reads it for the pause label and note below
  /** Read evcc again and redraw in place (the page's tick), unless a slider is held or about to be sent. -> false once
   * evcc control is no longer available here (the page then drops the box); a failed read keeps what is shown. */
  box.refresh = async () => {
    if (dragging || Object.values(timers).some(Boolean)) return true;
    let next;
    try { next = await ctx.api.get(`/api/evcc/loadpoint?vehicle_id=${ctx.vid}`); } catch { return true; }
    if (!next?.available) return false;
    if (dragging || Object.values(timers).some(Boolean)) return true;  // the user started while evcc answered
    lp = next;
    draw();
    return true;
  };
  return box;
}

// ------------------------------------------------------------------ evcc's Smart pause, as the car pages show it
// In Smart mode evcc charges at full power up to the Min SoC and above it only with solar surplus; without surplus the
// car stands plugged in and not charging. Since Škoda API 1.2.0 the car reports such a long pause as CHARGING_ERROR
// ("error in the charging system"). lib/chargestate.js shows the pause instead of that error.

/** The Min SoC evcc is pausing at: Smart, car connected but not charging, level from the Min SoC up to (not including)
 * the target. Else null: without evcc, in Fast or Off, below the Min SoC, at the target, or with evcc unreadable.
 * Pure, for the unit checks. */
export function evccPausedAt(lp, s) {
  if (!lp?.at_wallbox || lp.error || !lp.connected || lp.charging || lp.mode !== 'smart') return null;
  if (s?.soc == null || lp.min_soc == null || s.soc < lp.min_soc) return null;  // below the minimum evcc charges at full power
  if (lp.limit_soc != null && s.soc >= lp.limit_soc) return null;  // at the target it is done, not paused
  return lp.min_soc;
}
