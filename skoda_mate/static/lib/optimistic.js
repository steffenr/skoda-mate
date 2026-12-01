// Start/Stop as ONE toggle. The car confirms a command only with its next reading (~45 s), so right after a command is
// accepted the toggle already shows the state it is heading for, instead of an unchanged, tempting-to-press-again button
// (a second press sends the command again and spends a request). The guess ends when the car reports that state, or
// after 75 s when it never does. No DOM, so node can check it (scripts/dom-smoke/unit.mjs); `now` is the clock.

export const OPTIMISTIC_MS = 75000;

export function optimistic(now = () => Date.now()) {
  const opt = {};
  /** The command for `key` was accepted and heads for `on`. */
  const set = (key, on) => { opt[key] = { on, until: now() + OPTIMISTIC_MS }; };
  /** What the toggle shows: the state it heads for until the car reports it (or the guess expires), then the car's. */
  const isOn = (key, actual) => {
    const o = opt[key];
    if (!o) return !!actual;
    if (o.on === !!actual || now() >= o.until) { delete opt[key]; return !!actual; }
    return o.on;
  };
  /** Whether `key` still waits for the car to confirm. Ask after isOn(), which drops a confirmed or expired guess. */
  const pending = (key) => !!opt[key];
  return { set, isOn, pending };
}
