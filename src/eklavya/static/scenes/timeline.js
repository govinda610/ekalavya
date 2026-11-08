// The scene state is a pure function of (spec, params, t). Nothing here keeps history.
export const ease = (p) => { p = Math.min(1, Math.max(0, p)); return p * p * (3 - 2 * p); };
const lerp = (a, b, p) => a + (b - a) * p;

export const INTRO = 1.6;   // seconds: curves draw on, vectors grow, bars rise, nodes pop (runs alongside step 1)

export function makeTimeline(spec, reduceMotion) {
  const intro = reduceMotion ? 0.001 : INTRO;
  const tween = reduceMotion ? 0.001 : 0.8;
  const fade = reduceMotion ? 0.001 : 0.5;
  const steps = spec.steps || [];
  const starts = [];
  let total = 0;
  for (const s of steps) { starts.push(total); total += s.dur; }
  total = Math.max(total, intro);
  const hiddenAtStart = new Set();     // objects some step reveals stay hidden until then
  for (const s of steps) for (const id of s.show) hiddenAtStart.add(id);
  const defaults = Object.fromEntries(Object.entries(spec.params || {}).map(([k, p]) => [k, p.value]));

  const stepIndexAt = (t) => {
    let idx = -1;
    for (let i = 0; i < steps.length; i++) if (starts[i] <= t + 1e-9) idx = i;
    return idx;
  };
  // time at which step i has finished its entrance tween
  const restTime = (i) => starts[i] + Math.min(tween + 0.05, steps[i].dur);
  // where a scene that is not autoplayed sits: step 1 entered and the intro finished
  const settleTime = () => Math.min(Math.max(steps.length ? restTime(0) : 0, intro), ((starts[1] ?? total + 0.01) - 0.01));

  function stateAt(t, overrides = {}) {
    const params = { ...defaults };
    const alpha = {};
    for (const o of spec.objects) alpha[o.id] = hiddenAtStart.has(o.id) ? 0 : 1;
    let frame = { from: 0, to: 0, p: 1 };
    const cam = { ...(spec.camera || {}) };
    const idx = stepIndexAt(t);
    let prevFocus = [], focus = [];
    for (let i = 0; i <= idx; i++) {
      const s = steps[i];
      const p = ease((t - starts[i]) / tween);
      const pf = ease((t - starts[i]) / fade);
      for (const [name, to] of Object.entries(s.set)) params[name] = lerp(params[name], to, p);
      for (const id of s.show) alpha[id] = lerp(alpha[id], 1, pf);
      for (const id of s.hide) alpha[id] = lerp(alpha[id], 0, pf);
      if (s.frame !== undefined) frame = { from: frame.to, to: s.frame, p };
      if (s.camera) for (const [k, to] of Object.entries(s.camera)) cam[k] = lerp(cam[k], to, p);
      if (i === idx) { prevFocus = i > 0 ? steps[i - 1].focus : []; focus = s.focus; }
    }
    // focus amount per reference: eases in when newly focused, out when dropped
    const focusAmount = {};
    const pf = idx >= 0 ? ease((t - starts[idx]) / fade) : 1;
    for (const r of prevFocus) focusAmount[r] = 1 - pf;
    for (const r of focus) focusAmount[r] = prevFocus.includes(r) ? 1 : pf;
    Object.assign(params, overrides);
    return { t, intro: ease(t / intro), params, alpha, focus: focusAmount, frame, camera: cam, stepIndex: idx,
             caption: idx >= 0 ? steps[idx].caption : '' };
  }
  const animatedParams = new Set(steps.flatMap((s) => Object.keys(s.set)));
  return { steps, starts, total, tween, stepIndexAt, restTime, settleTime, stateAt, animatedParams, defaults };
}
