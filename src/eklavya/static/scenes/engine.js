// EkScene: mounts a normalised scene spec (see scene_spec.py) into a container and returns a player.
//   const p = EkScene.mount(el, spec); await p.ready; p.seek(2.5); p.sceneGraph();
// Rendering is a pure function of (spec, params, t): seek(t) always draws the same pixels.
import { makeTimeline } from './timeline.js';
import { View2D } from './view2d.js';
import { View3D } from './view3d.js';

const BASE = new URL('.', import.meta.url);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const fmtTime = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;

const ICONS = {
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>',
  prev: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h2v14H6zM20 5v14L9 12z"/></svg>',
  next: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16 5h2v14h-2zM4 5v14l11-7z"/></svg>',
  replay: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z"/></svg>',
  reset: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z"/></svg>',
};

let assets = null;
function loadAssets() {
  assets ??= new Promise((resolve, reject) => {
    const link = (href) => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href; document.head.append(l); };
    if (!document.querySelector('link[data-ek-scenes]')) {
      const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = new URL('scenes.css', BASE).href; l.dataset.ekScenes = '1';
      document.head.append(l);
    }
    if (window.katex) return resolve(window.katex);
    link(new URL('../katex/katex.min.css', BASE).href);
    const s = document.createElement('script');
    s.src = new URL('../katex/katex.min.js', BASE).href;
    s.onload = () => resolve(window.katex);
    s.onerror = () => reject(new Error('KaTeX failed to load'));
    document.head.append(s);
  });
  return assets;
}

class Player {
  constructor(container, spec, opts = {}) {
    this.container = container;
    this.autoplay = !!opts.autoplay && !reducedMotion();
    this.tweens = {};      // slider glides: name -> {from, to, start}
    this.hot = {};         // params the learner just moved -> when the highlight ends
    this.spec = spec;
    this.ownErrors = [];
    this.t = 0;
    this.overrides = {};
    this.playing = false;
    this.isReady = false;
    this.reduce = reducedMotion();
    this.tl = makeTimeline(spec, this.reduce);
    this.duration = this.tl.total;
    container.classList.add('ek-scene');
    container.dataset.ekScene = spec.kind;
    container.setAttribute('role', 'group');
    container.setAttribute('aria-label', spec.title || 'Interactive scene');
    container.replaceChildren();
    if (!container.hasAttribute('tabindex')) container.tabIndex = 0;
    this.buildChrome();
    this.ready = this.start();
    container.addEventListener('keydown', (e) => this.onKey(e));
    this.resizer = new ResizeObserver(() => { cancelAnimationFrame(this.pending); this.pending = requestAnimationFrame(() => this.render()); });
    this.resizer.observe(container);
  }

  get errors() { return [...this.ownErrors, ...(this.view ? this.view.errors : [])]; }

  async start() {
    try {
      const katex = await loadAssets();
      const View = this.spec.kind === '3d' ? View3D : View2D;
      this.view = new View(this.body, this.spec, katex, this.tl);
      await this.view.ready;
    } catch (e) {
      this.ownErrors.push(String(e.message || e));
      this.body.innerHTML = `<div class="ek-error" role="alert">This scene could not be drawn: ${esc(e.message || e)}</div>`;
      return;
    }
    this.isReady = true;
    if (!this.moved) this.t = this.autoplay ? 0 : this.tl.settleTime();   // a step or seek made while loading stays
    this.render();
    if (this.autoplay && !this.moved) this.armAutoplay();
    this.container.dataset.ekReady = '1';
    this.container.dispatchEvent(new CustomEvent('ekscene:ready', { bubbles: true }));
  }

  // ---- DOM chrome: title, stage, caption, transport, sliders ---------------------------------
  buildChrome() {
    const c = this.container, spec = this.spec;
    c.insertAdjacentHTML('beforeend', `
      ${this.autoplay ? '<div class="ek-hint" hidden></div>' : ''}
      ${spec.title ? `<div class="ek-title">${esc(spec.title)}</div>` : ''}
      <div class="ek-bodywrap"><div class="ek-body"></div></div>
      <div class="ek-caprow"><div class="ek-caption" aria-live="polite"></div><button type="button" class="ek-editbtn" aria-label="Ask for a change to this step" title="Ask the tutor to change this step" hidden>&#9998; Change</button></div>
      <form class="ek-edit" hidden><input type="text" class="ek-editin" maxlength="300" placeholder="what should change in this step?" aria-label="Requested change"><button type="submit" class="ek-editsend">Send</button><button type="button" class="ek-editcancel">Cancel</button></form>
      <div class="ek-controls">
        <div class="ek-transport">
          <button type="button" class="ek-btn" data-act="prev" aria-label="Previous step" title="Previous step (left arrow)">${ICONS.prev}</button>
          <button type="button" class="ek-btn ek-play" data-act="play" aria-label="Play" title="Play / pause (space)">${ICONS.play}</button>
          <button type="button" class="ek-btn" data-act="next" aria-label="Next step" title="Next step (right arrow)">${ICONS.next}</button>
          <input type="range" class="ek-scrub" min="0" max="${this.duration}" step="${+(this.duration / 50).toFixed(3) || 0.01}" value="0" aria-label="Timeline position">
          <span class="ek-time"></span>
          <button type="button" class="ek-btn ek-resetview" data-act="resetview" aria-label="Reset view" title="Reset 3D view" hidden>${ICONS.reset}</button>
        </div>
        <div class="ek-sliders"></div>
      </div>`);
    this.body = c.querySelector('.ek-body');
    this.captionEl = c.querySelector('.ek-caption');
    this.editBtn = c.querySelector('.ek-editbtn');
    this.editForm = c.querySelector('.ek-edit');
    this.editIn = c.querySelector('.ek-editin');
    this.editBtn.addEventListener('click', () => this.openEdit());
    this.editForm.addEventListener('submit', (e) => { e.preventDefault(); this.sendEdit(); });
    this.editForm.querySelector('.ek-editcancel').addEventListener('click', () => this.closeEdit());
    this.editIn.addEventListener('keydown', (e) => { if (e.key === 'Escape') this.closeEdit(); e.stopPropagation(); });   // typing must not trigger the player's shortcuts
    this.playBtn = c.querySelector('[data-act=play]');
    this.scrub = c.querySelector('.ek-scrub');
    this.timeEl = c.querySelector('.ek-time');
    this.resetView = c.querySelector('[data-act=resetview]');
    this.transport = c.querySelector('.ek-transport');
    this.hintEl = c.querySelector('.ek-hint');
    for (const ev of ['pointerdown', 'keydown', 'input']) c.addEventListener(ev, () => this.dismissHint(), { once: false });
    if (!this.duration) {   // nothing to play: only the sliders (and the 3D reset) are interactive
      for (const node of c.querySelectorAll('[data-act=prev], [data-act=play], [data-act=next], .ek-scrub, .ek-time')) node.hidden = true;
    }
    c.querySelector('.ek-transport').addEventListener('click', (e) => {
      const act = e.target.closest('button')?.dataset.act;
      if (act === 'prev') this.glideStep(-1);
      if (act === 'next') this.glideStep(1);
      if (act === 'play') this.playing ? this.pause() : this.play();
      if (act === 'resetview') this.view.resetCamera?.();
    });
    this.scrub.addEventListener('input', () => { this.pause(); this.clearAnimatedOverrides(); this.seek(+this.scrub.value); });
    const sliders = c.querySelector('.ek-sliders');
    sliders.hidden = !Object.keys(spec.params).length;
    this.sliderEls = {};
    for (const [name, p] of Object.entries(spec.params)) {
      const row = document.createElement('label');
      row.className = 'ek-slider';
      row.innerHTML = `<span class="ek-sname">${esc(p.label)}</span><input type="range" min="${p.min}" max="${p.max}" step="any" value="${p.value}" aria-label="${esc(p.label)}"><input type="number" class="ek-sval" min="${p.min}" max="${p.max}" step="any" inputmode="decimal" aria-label="${esc(p.label)} value">`;
      const input = row.querySelector('input[type=range]');
      const out = row.querySelector('.ek-sval');
      input.addEventListener('input', () => this.tweenParam(name, +input.value));
      const commit = () => {   // a typed value is clamped to the slider's range, then glides like a drag
        const typed = parseFloat(out.value);
        const to = Number.isFinite(typed) ? Math.min(p.max, Math.max(p.min, typed)) : (this.state?.params[name] ?? p.value);
        if (Number.isFinite(typed)) { this.pause(); this.tweenParam(name, to); }
        out.value = String(+to.toFixed(2));
      };
      out.addEventListener('change', commit);
      out.addEventListener('keydown', (e) => { if (e.key === 'Enter') { commit(); out.blur(); } e.stopPropagation(); });
      sliders.append(row);
      this.sliderEls[name] = { input, out };
    }
  }

  onKey(e) {
    const tag = e.target.tagName;
    if (e.target.classList.contains('ek-3d')) return;
    if (e.key === ' ' && tag !== 'BUTTON' && tag !== 'INPUT') { e.preventDefault(); this.playing ? this.pause() : this.play(); }
    else if (e.key === 'ArrowRight' && tag !== 'INPUT') { e.preventDefault(); this.glideStep(1); }
    else if (e.key === 'ArrowLeft' && tag !== 'INPUT') { e.preventDefault(); this.glideStep(-1); }
    else if (e.key === 'Home' && tag !== 'INPUT') { e.preventDefault(); this.seek(0); }
    else if (e.key === 'End' && tag !== 'INPUT') { e.preventDefault(); this.seek(this.duration); }
  }

  // ---- contract: seek / play / pause / setParam / step / sceneGraph -------------------------
  stopSpin() {   // the idle spin is only for the unattended first view; any explicit control snaps back to the canonical camera
    cancelAnimationFrame(this.spinRaf);
    this.spinning = false;
    if (this.view?.spinBy) this.view.spin = 0;
  }
  seek(t) {
    this.moved = true;
    this.stopSpin();
    for (const [name, tw] of Object.entries(this.tweens)) this.overrides[name] = tw.to;   // a slider glide in flight lands, its highlight ends: the frame depends only on (t, params)
    this.tweens = {};
    this.hot = {};
    this.clearAnimatedOverrides();   // the timeline owns the params it animates: seeking to t shows t, whatever a slider did before
    this.t = Math.min(this.duration, Math.max(0, +t || 0));
    this.render();
    return this;
  }
  play() {
    if (!this.duration) return this;
    if (this.t >= this.duration - 1e-6) this.t = 0;
    this.clearAnimatedOverrides();
    this.playing = true;
    this.last = performance.now();
    this.loop();
    this.syncTransport();
    return this;
  }
  pause() {
    this.playing = false;
    this.glide = null;
    cancelAnimationFrame(this.raf);
    this.syncTransport();
    return this;
  }
  loop() {
    cancelAnimationFrame(this.raf);
    this.raf = requestAnimationFrame((now) => {
      const dt = Math.min(0.1, (now - this.last) / 1000);
      this.last = now;
      if (this.glide) {
        const g = this.glide;
        const p = Math.min(1, (now - g.start) / g.ms);
        this.t = g.from + (g.to - g.from) * (p * p * (3 - 2 * p));
        if (p >= 1) { this.t = g.to; this.glide = null; }
      } else this.t += dt;
      if (this.t >= this.duration) { this.t = this.duration; this.playing = false; this.glide = null; }
      this.render();
      if (this.playing || this.glide) this.loop(); else this.syncTransport();
    });
  }
  setParam(name, value) {
    const p = this.spec.params[name];
    if (!p || !Number.isFinite(+value)) { this.ownErrors.push(`setParam: unknown param '${name}'`); return this; }
    delete this.tweens[name]; delete this.hot[name];   // an explicit value ends any slider glide on this param, or the glide would keep overwriting it
    this.overrides[name] = Math.min(p.max, Math.max(p.min, +value));
    this.render();
    return this;
  }
  step(n = 1) {
    const last = this.tl.steps.length - 1;
    if (last < 0) return -1;
    const idx = Math.min(last, Math.max(0, this.tl.stepIndexAt(this.t) + n));
    this.clearAnimatedOverrides();
    this.seek(this.tl.restTime(idx));
    return idx;
  }
  glideStep(n) {   // the buttons: same destination as step(n), eased in time
    const last = this.tl.steps.length - 1;
    if (last < 0) return;
    const idx = Math.min(last, Math.max(0, this.tl.stepIndexAt(this.t) + n));
    this.clearAnimatedOverrides();
    if (this.reduce) { this.seek(this.tl.restTime(idx)); return; }
    this.moved = true;
    this.glide = { from: this.t, to: this.tl.restTime(idx), start: performance.now(), ms: 650 };
    this.last = performance.now();
    this.loop();
  }
  clearAnimatedOverrides() { for (const n of this.tl.animatedParams) { delete this.overrides[n]; delete this.tweens[n]; delete this.hot[n]; } }

  // ---- liveliness: autoplay once when seen, slider glides, idle 3D spin, hints ------------------
  armAutoplay() {
    const start = () => { this.seek(0); this.play(); this.startSpin(); this.hintSoon(); };
    if (!('IntersectionObserver' in window)) return start();
    this.watcher = new IntersectionObserver((entries) => {
      this.visible = entries.some((e) => e.isIntersecting);
      if (this.visible && !this.autoplayed) { this.autoplayed = true; start(); }
    }, { threshold: 0.35 });
    this.watcher.observe(this.container);
  }
  hintText() {
    if (this.spec.kind === '3d') return 'drag to rotate';
    if (Object.keys(this.spec.params).length) return 'drag a slider';
    return this.tl.steps.length > 1 ? 'press play, or use the arrow keys' : '';
  }
  hintSoon() {
    const text = this.hintText();
    if (!this.hintEl || !text) return;
    this.hintEl.textContent = text;
    setTimeout(() => { if (this.hintEl && !this.touched) this.hintEl.hidden = false; }, this.duration * 1000 + 300);
  }
  dismissHint() { this.touched = true; if (this.hintEl) this.hintEl.hidden = true; }
  startSpin() {   // 3D: slow idle rotation until the learner grabs the scene
    if (!this.view?.spinBy || this.spinning) return;
    this.spinning = true;
    let last = performance.now();
    const tick = (now) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      if (this.view.userCamera) { this.spinning = false; return; }
      if (this.visible !== false && !document.hidden) { this.view.spinBy(dt * 0.18); this.render(); }
      this.spinRaf = requestAnimationFrame(tick);
    };
    this.spinRaf = requestAnimationFrame(tick);
  }
  tweenParam(name, value) {   // slider input: glide to the new value and light up what it drives
    const p = this.spec.params[name];
    if (!p) return;
    const to = Math.min(p.max, Math.max(p.min, value));
    if (this.reduce) { this.setParam(name, to); return; }
    const from = this.overrides[name] ?? this.state?.params[name] ?? to;
    this.tweens[name] = { from, to, start: performance.now() };
    this.hot[name] = Infinity;
    this.tweenLoop();
  }
  tweenLoop() {
    if (this.tweenRaf) return;
    const step = (now) => {
      this.tweenRaf = 0;
      let busy = false;
      for (const [name, tw] of Object.entries(this.tweens)) {
        const p = Math.min(1, (now - tw.start) / 260);
        this.overrides[name] = tw.from + (tw.to - tw.from) * (p * p * (3 - 2 * p));
        if (p >= 1) { delete this.tweens[name]; this.hot[name] = now + 450; } else busy = true;
      }
      for (const [name, until] of Object.entries(this.hot)) if (until <= now) delete this.hot[name]; else busy = true;
      this.render();
      if (busy) this.tweenRaf = requestAnimationFrame(step);
    };
    this.tweenRaf = requestAnimationFrame(step);
  }
  // objects whose numbers depend on a param the learner is moving get the same emphasis as a step focus
  addHighlights(state) {
    const names = Object.keys(this.hot);
    if (!names.length) return;
    this.mentions ??= Object.fromEntries(this.spec.objects.map((o) => {
      const { id, type, label, text, ...rest } = o;
      return [id, o.type === 'text' ? '' : JSON.stringify(rest)];
    }));
    for (const o of this.spec.objects) {
      if (names.some((n) => new RegExp(`(?<![A-Za-z_])${n}(?![A-Za-z_(])`).test(this.mentions[o.id]))) state.focus[o.id] = Math.max(state.focus[o.id] || 0, 0.9);
    }
  }

  sceneGraph() {
    if (!this.isReady) return [];
    const root = this.container.getBoundingClientRect();
    const alpha = this.state.alpha;
    const boxes = [];
    const spec = this.spec;
    const zOf = (el, id) => (el.dataset.ekZ !== undefined ? +el.dataset.ekZ : spec.objects.findIndex((o) => o.id === id.split('.')[0]));
    for (const el of this.body.querySelectorAll('[data-ek-id]')) {
      const r = el.getBoundingClientRect();
      const id = el.dataset.ekId;
      const base = id.split('.')[0];
      const hidden = getComputedStyle(el).visibility === 'hidden';
      boxes.push({ id, kind: el.dataset.ekKind, text: el.dataset.ekText || undefined, z: zOf(el, id),
        visible: !hidden && r.width > 0 && r.height > 0 && (alpha[base] ?? 1) > 0.05,
        box: { x: +(r.left - root.left).toFixed(1), y: +(r.top - root.top).toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1) } });
    }
    for (const b of this.view.objectBoxes?.() ?? []) {
      boxes.push({ id: b.id, kind: b.kind, z: b.z, visible: b.visible && (alpha[b.id] ?? 1) > 0.05,
        box: { x: +(b.left - root.left).toFixed(1), y: +(b.top - root.top).toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1) } });
    }
    return boxes.map((b) => (b.text === undefined ? (delete b.text, b) : b)).sort((a, b) => a.z - b.z);
  }

  // ---- drawing -----------------------------------------------------------------------------------
  render() {
    if (!this.isReady) return;
    try {
      this.state = this.tl.stateAt(this.t, this.overrides);
      this.addHighlights(this.state);
      this.view.render(this.state, this.container.clientWidth || 640);
    } catch (e) { this.ownErrors.push(String(e.message || e)); }
    this.updateChrome();
  }
  updateChrome() {
    const s = this.state, steps = this.tl.steps;
    this.container.dataset.ekT = this.t.toFixed(3);
    const total = steps.length;
    this.captionEl.hidden = !s.caption;
    this.captionEl.innerHTML = s.caption ? `<span class="ek-stepno">${s.stepIndex + 1}/${total}</span> ${esc(s.caption)}` : '';
    this.editBtn.hidden = !s.caption || typeof window.EkScene?.onEditRequest !== 'function';
    this.scrub.value = this.t;
    this.timeEl.textContent = this.duration ? `${fmtTime(this.t)} / ${fmtTime(this.duration)}` : '';
    for (const [name, el] of Object.entries(this.sliderEls)) {
      const v = s.params[name];
      if (document.activeElement !== el.input) el.input.value = v;
      if (document.activeElement !== el.out) el.out.value = String(+v.toFixed(2));
    }
    if (this.resetView) this.resetView.hidden = !(this.view.userCamera);
    // slider-only scenes have nothing timed to scrub, so the whole bar goes (it returns for the 3D reset button)
    if (this.transport) this.transport.hidden = !this.spec.steps.length && !this.view.userCamera;
    this.syncTransport();
  }
  // ---- "highlight and ask": only offered when the host page registered EkScene.onEditRequest ----
  openEdit() {
    this.pause();
    this.editStep = this.state.stepIndex;
    this.editForm.hidden = false;
    this.editIn.focus();
  }
  closeEdit() {
    this.editForm.hidden = true;
    this.editIn.value = '';
    this.editBtn.focus();
  }
  sendEdit() {
    const request = this.editIn.value.trim();
    if (!request) return;
    const step = this.tl.steps[this.editStep];
    window.EkScene.onEditRequest({ spec: this.spec, stepIndex: this.editStep, stepCaption: step?.caption || '', request });
    this.closeEdit();
  }
  syncTransport() {
    if (!this.playBtn) return;
    const done = !this.playing && this.duration > 0 && this.t >= this.duration - 1e-6;
    this.playBtn.innerHTML = this.playing ? ICONS.pause : done ? ICONS.replay : ICONS.play;
    this.playBtn.setAttribute('aria-label', this.playing ? 'Pause' : done ? 'Replay' : 'Play');
    if (this.resetView && this.view) this.resetView.hidden = !this.view.userCamera;
  }

  destroy() {
    this.pause();
    this.watcher?.disconnect();
    cancelAnimationFrame(this.spinRaf); cancelAnimationFrame(this.tweenRaf);
    this.resizer.disconnect();
    this.view?.scene?.dispose?.();
    this.container.replaceChildren();
  }
}

function mount(container, spec, opts) {
  return new Player(container, spec, opts);
}

// Chat/artifact path: raw JSON text from a ```scene fence -> server normaliser -> player.
async function mountRaw(container, rawText) {
  container.classList.add('ek-scene');
  container.textContent = '';
  let answer;
  try {
    const r = await fetch('/api/scenes/normalise', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: rawText });
    answer = await r.json();
  } catch (e) {
    answer = { errors: [`could not reach the server: ${e.message}`] };
  }
  if (!answer.spec) {
    const list = (answer.errors || ['invalid scene']).map((m) => `<li>${esc(m)}</li>`).join('');
    container.innerHTML = `<div class="ek-error" role="alert">This scene has problems:<ul>${list}</ul></div>`;
    return null;
  }
  return mount(container, answer.spec, { autoplay: true });
}

// Replace every <pre><code class="language-scene"> under `root` with a live scene.
function hydrate(root) {
  const players = [];
  for (const code of root.querySelectorAll('pre > code.language-scene')) {
    const host = document.createElement('div');
    host.className = 'ek-scene-host';
    const raw = code.textContent;
    host.dataset.raw = raw;   // the chat looks this up to link the scene to its saved library copy
    code.closest('pre').replaceWith(host);
    players.push(mountRaw(host, raw));
  }
  return Promise.all(players);
}

window.EkScene = { mount, mountRaw, hydrate, loadAssets };
window.dispatchEvent(new Event('ekscene:loaded'));
