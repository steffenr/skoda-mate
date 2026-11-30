// Fuel: level and range history, tank and price, and the fuel use Mate derives from them.
import { h, mount } from '../lib/dom.js';
import { banner, button, card, empty, fuelNeeds, loading, seg, stat } from '../lib/ui.js';
import { lineChart } from '../lib/charts.js';
import * as f from '../lib/format.js';
import { t, N_ } from '../i18n.js';

const RANGES = [[24, N_('24 h')], [168, N_('7 d')], [720, N_('30 d')], [8760, N_('1 y')]];
const FUEL_LABEL = { diesel: N_('Diesel'), petrol: N_('Gasoline'), cng: N_('Cng'), lpg: N_('Lpg') };

export default async function fuel(root, ctx) {
  ctx.setTitle(t('Fuel'));
  const base = `/api/vehicles/${ctx.vid}`;
  let hours = +(sessionStorage.getItem('b-fuel-hours') || 168);
  if (!RANGES.some(([v]) => v === hours)) hours = 168;
  let data = null, seq = 0;
  const chartBox = h('div', null, loading());
  const unit = () => (ctx.overview?.profile?.fuel_unit === 'kg' ? 'kg' : 'l');

  const failure = (e, retry) => mount(root, h('div', { class: 'card' }, banner('bad', `${t('Could not load')}: ${e.message}`),
    h('div', { style: { marginTop: '12px' } }, button(t('Try again'), { onClick: retry, ic: 'refresh' }))));

  function historyChart() {
    const hist = data.history || [];
    if (hist.length < 2) { mount(chartBox, empty(t('Not enough readings yet'), t('The chart fills in as Mate reads the car.'), 'trend')); return; }
    mount(chartBox, lineChart({
      height: 240, yLeft: { min: 0, max: 100, fmt: (v) => `${v}%` }, yRight: { min: 0, fmt: (v) => `${f.num(v, 0)} km` },
      series: [{ name: t('Fuel level'), data: hist.map((p) => ({ x: p.t, y: p.fuel_pct })), area: true, fmt: (v) => f.pct(v) },
        { name: t('Range##distance'), data: hist.map((p) => ({ x: p.t, y: p.fuel_range_km })), axis: 'right', color: 'var(--chart-3)', fmt: (v) => f.km(v) }],
    }));
  }

  function draw() {
    const range = seg(RANGES.map(([v, l]) => [v, t(l)]), hours, (v) => { hours = v; try { sessionStorage.setItem('b-fuel-hours', v); } catch { /* optional */ } reload(true); });
    range.setAttribute('aria-labelledby', 'b-fuel-range');
    const fuel = data.fuel_pct != null ? f.pct(data.fuel_pct) : '–';
    const rangeKm = data.fuel_range_km != null ? f.km(data.fuel_range_km) : '–';
    const tank = data.tank_capacity != null ? `${f.num(data.tank_capacity, 1)} ${unit()}` : t('Not set');
    const price = data.fuel_price != null ? f.money(data.fuel_price, ctx.currency) : t('Not set');
    mount(root,
      h('div', { class: 'grid auto' },
        card(null, stat(t('Fuel level'), fuel, { ic: 'fuel', sub: data.fuel_type && FUEL_LABEL[data.fuel_type] ? t(FUEL_LABEL[data.fuel_type]) : null })),
        card(null, stat(t('Range##distance'), rangeKm, { ic: 'route', sub: data.total_range_km != null ? t('{distance} total', { distance: f.km(data.total_range_km) }) : null })),
        card(null, stat(t('Tank capacity'), tank, { ic: 'gauge' })),
        card(null, stat(t('Fuel price'), price, { ic: 'coin' }))),
      fuelNeeds(ctx.overview),
      card(t('Fuel history'), h('div', { class: 'stack' },
        h('div', { class: 'row between' }, h('span', { class: 'small muted', id: 'b-fuel-range' }, t('Range##period')), range),
        chartBox), { ic: 'trend' }),
      card(t('How these numbers are made'), h('ul', { class: 'b-notes small' },
        h('li', null, t('The fuel level and the fuel range come from the car. Mate never estimates them from the battery.')),
        h('li', null, t('Fuel use is the drop in fuel level multiplied by the tank capacity you entered. A refuel is not counted as negative use.')),
        h('li', null, t('The total range is the car’s own figure. Electric range and fuel range are not added up by Mate.'))), { ic: 'info' }));
    historyChart();
  }

  async function reload(chartOnly = false) {
    const mine = ++seq;
    if (chartOnly) mount(chartBox, loading());
    try {
      const d = await ctx.api.get(`${base}/fuel?hours=${hours}`);
      if (mine !== seq) return;
      data = d;
      if (chartOnly && root.firstChild) historyChart(); else draw();
    } catch (e) {
      if (mine !== seq) return;
      if (data && !chartOnly) return;
      if (chartOnly && data) mount(chartBox, banner('bad', `${t('Could not load')}: ${e.message}`));
      else failure(e, () => { mount(root, loading()); reload(); });
    }
  }

  mount(root, loading());
  await reload();
  ctx.onTick((changed) => { if (changed) reload(false); });
}