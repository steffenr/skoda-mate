// The car's charge state as Overview and Control show it, with one exception: a pause by an energy manager.
// Since Škoda API 1.2.0 the car reports a long pause of the wallbox as CHARGING_ERROR with the reason
// ERROR_CHARGING_SYSTEM. evcc's Smart pause Mate recognises itself (lib/evcc.js); for any other energy manager the
// user can say so in Settings (ems_pauses). Every other charging error stays red.
import { h } from './dom.js';
import { chip } from './ui.js';
import { t, tEnum } from '../i18n.js';
import { evccPausedAt } from './evcc.js';

/** The error reasons an energy manager's pause produces. Others (plug lock, no grid voltage) are faults. */
export const PAUSE_REASONS = ['ERROR_CHARGING_SYSTEM'];

/** What to show, pure for the unit checks. show: 'evcc' (evcc's pause instead of the error), 'ems' (the error shown as
 * an interruption, as the user asked) or 'car' (the car's state as reported). evccMin: the Min SoC evcc pauses at, or
 * null. hint: a pause-like error nobody explained, so the note asks about an energy manager. */
export function chargeStateView(s, lp, ems) {
  const pauseLike = s?.charge_state === 'CHARGING_ERROR' && PAUSE_REASONS.includes(s.charge_error_reason);
  const evccMin = evccPausedAt(lp, s);
  if (pauseLike && evccMin != null) return { show: 'evcc', evccMin, hint: false };
  if (pauseLike && ems) return { show: 'ems', evccMin: null, hint: false };
  return { show: 'car', evccMin, hint: pauseLike && !lp };  // with evcc set up for this car, evcc would have known
}

const pauseChip = () => chip(t('Paused by evcc'), 'info', 'sun');

/** The chips for the charge state. states: the page's table of state → [label, kind]. */
export function chargeStateChips(s, lp, ems, states) {
  const v = chargeStateView(s, lp, ems);
  if (v.show === 'evcc') return [pauseChip()];
  const cs = states[v.show === 'ems' ? 'CHARGING_INTERRUPTED' : s.charge_state];
  return [cs ? chip(t(cs[0]), cs[1], s.charging ? 'bolt' : 'plug') : chip(t('Unknown'), '', 'plug'),
    v.show === 'car' && s.charge_state === 'CHARGING_ERROR' && s.charge_error_reason ? chip(tEnum(s.charge_error_reason), 'bad') : null,
    v.evccMin != null ? pauseChip() : null];
}

/** The line under the chips: why evcc pauses, or the question about an energy manager. */
export function chargeStateNote(s, lp, ems) {
  const v = chargeStateView(s, lp, ems);
  if (v.evccMin != null) {
    return h('div', { class: 'tiny muted', role: 'note' },
      t('Charge mode in evcc is Smart: it charges at full power up to the Min SoC of {min} %, above that only with solar surplus.', { min: v.evccMin }));
  }
  if (!v.hint) return null;
  return h('div', { class: 'small muted', role: 'note' },
    t('Do you charge with an energy manager (EMS) for solar surplus? It may pause charging until there is enough sun, and the car reports such a pause as this error.'),
    ' ', h('a', { href: '#/settings' }, t('You can hide this error under Settings → Energy manager (EMS): connect your EMS there (currently we only support evcc), or suppress the error with the option for other energy managers in the same section.')));
}
