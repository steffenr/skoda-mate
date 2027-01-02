// The setup guide's texts and counts, shared by its page, the card on Overview and the card in Settings. What is done is
// the server's answer (skoda_mate/guide.py, `overview.guide`); nothing here decides it.
import { h } from './dom.js';
import { icon } from './icons.js';
import { asyncButton, card, toast } from './ui.js';
import { t, tn, N_ } from '../i18n.js';

const DOCS = 'https://steffenr.github.io/skoda-mate';

export const GUIDE_STEPS = {
  capacity: { ic: 'battery', title: 'Battery capacity', needed: true, docs: '/getting-started/after-setup#battery-capacity',
    why: N_('Škoda does not report the battery size. Mate needs it to turn the change in charge level into kWh, consumption and cost.') },
  fuel: { ic: 'fuel', title: N_('Tank size and fuel price'), needed: true, docs: '/getting-started/after-setup#tank-size-and-fuel-price',
    why: N_('Škoda does not report the tank size or the fuel price. Mate needs both to turn the fuel level into consumption and cost.') },
  prices: { ic: 'coin', title: N_('Electricity prices'), recommended: true, docs: '/getting-started/after-setup#electricity-prices',
    why: N_('Until you enter your own prices, Mate calculates with the examples below.') },
  home: { ic: 'home', title: 'Home place', recommended: true, docs: '/getting-started/after-setup#home-place',
    why: N_('Mate needs it to tell charging at home from public charging, and to give each charge the right price.') },
  import: { ic: 'upload', title: 'Import trip history', docs: '/getting-started/after-setup#import-your-trip-history',
    why: N_('Add trips from before Mate started with the trip export of the MyŠkoda app.') },
  backup: { ic: 'shield', title: N_('Back up your data'), recommended: true, docs: '/getting-started/after-setup#back-up-the-data-folder',
    why: N_('Your history exists only in Mate’s data folder. Back up the whole folder regularly: it also holds the file secret.key, and without it the stored API key and passwords cannot be read.') },
  mqtt: { ic: 'plug', title: N_('Home Assistant (MQTT)'), docs: '/integrations/home-assistant', settings: 'mqtt',
    why: N_('Makes the car available in Home Assistant as native entities (sensors and commands) through MQTT discovery.') },
  evcc: { ic: 'sun', title: 'Solar charging (evcc)', docs: '/integrations/evcc', settings: 'evcc',
    why: N_('Connects Mate to evcc on your network. Home charges then cost what they really cost (evcc meters each wallbox session and knows its solar share), and the Control page can switch evcc’s charge mode.') },
  webhooks: { ic: 'signal', title: 'Webhooks', docs: '/integrations/webhooks', settings: 'webhooks',
    why: N_('Mate sends signed JSON to your own address when something happens, for example to Home Assistant, Node-RED or n8n.') },
};

/** The counts behind "3 of 8 steps done". A skipped step is not wanted, so it is neither done nor missing. */
export function guideProgress(guide) {
  const steps = (guide?.steps || []).filter((s) => GUIDE_STEPS[s.key]);
  const wanted = steps.filter((s) => s.status !== 'skipped');
  const open = wanted.filter((s) => s.status === 'open').map((s) => s.key);
  return { total: wanted.length, done: wanted.length - open.length, open, needed: open.filter((k) => GUIDE_STEPS[k].needed) };
}

/** The bar and its text, e.g. "3 of 8 steps done". */
export function progressBar(guide) {
  const { total, done } = guideProgress(guide);
  const text = tn('{done} of {n} step done', '{done} of {n} steps done', total, { done });
  return h('div', { class: 'gd-progress' },
    h('div', { class: 'bar', role: 'img', 'aria-label': text }, h('i', { style: { width: `${total ? (100 * done) / total : 100}%` } })),
    h('span', { class: 'small muted', 'aria-hidden': 'true' }, text));
}

/** Is the card on Overview shown? The shell asks too: its battery banner would say the same thing twice there. */
export const guideCardShown = (overview) => !!overview?.guide && !overview.guide.hidden && guideProgress(overview.guide).open.length > 0;

/** The card on Overview: what comes next, and a way to be left alone. `onHide` redraws the page. */
export function guideCard(ctx, onHide) {
  const { open, needed } = guideProgress(ctx.overview.guide);
  const next = GUIDE_STEPS[open[0]];
  const hide = asyncButton(t('Hide'), async () => {
    await ctx.api.put(`/api/vehicles/${ctx.vid}/guide`, { hidden: true });
    await ctx.refresh();
    toast(t('Hidden. The setup guide stays in Settings.'), 'info');
    onHide();
  }, { kind: 'ghost' });
  return card(t(needed.length ? N_('Finish setting up Mate') : N_('Mate can do more')), h('div', { class: 'stack' },
    progressBar(ctx.overview.guide),
    h('div', { class: 'gd-next' }, h('span', { class: 'gd-ic' }, icon(next.ic, { size: 20 })),
      h('div', null, h('div', { class: 'tiny muted' }, t('Next step')), h('strong', null, t(next.title)), h('div', { class: 'small muted' }, t(next.why)))),
    h('div', { class: 'row' }, h('a', { class: 'btn primary', href: '#/guide' }, t('Open the setup guide')), hide)), { ic: 'list', cls: 'gd-card' });
}

export const docsLink = (step) => h('a', { class: 'small', href: DOCS + step.docs, target: '_blank', rel: 'noopener',
  'aria-label': `${t('Read more')}: ${t(step.title)}` }, icon('external', { size: 14 }), ' ', t('Read more'));
