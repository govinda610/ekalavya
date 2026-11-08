// Test double for the window.EkScene contract (see docs/SCENE_VERIFY.md).
// Renders a small DOM scene from a JSON spec so the verifier can be tested without the real engine.
// Spec: {width,height,duration,theme,label,params,steps,objects,camera,debug}. Object props can be driven by
// a time track ({prop:[[t,v],...]}) and by sliders ({bind:[{param,prop,scale}]}).
(function () {
  const lerp = (kf, t) => {
    if (t <= kf[0][0]) return kf[0][1];
    for (let i = 1; i < kf.length; i++) {
      if (t <= kf[i][0]) { const [t0, v0] = kf[i - 1], [t1, v1] = kf[i]; return v0 + (v1 - v0) * (t - t0) / (t1 - t0); }
    }
    return kf[kf.length - 1][1];
  };

  function mount(container, spec, opts) {
    const dbg = spec.debug || {};
    const errors = [];
    const guard = (fn) => (...a) => { try { return fn(...a); } catch (e) { errors.push(String(e)); console.error(e); } };
    if (dbg.throwOnLoad) { console.error('mock: load failure'); throw new Error('mock load failure'); }
    if (dbg.fetchExternal) fetch('https://example.invalid/data.json').catch(() => {});

    const specW = spec.width || 640, specH = spec.height || 360;
    const W = container.clientWidth || specW;
    const scale = Math.min(1, W / specW);
    const fontScale = Math.max(scale, 0.7);
    const stageW = Math.min(W, specW), stageH = specH * scale;
    const theme = spec.theme || { bg: '#0b0e14', fg: '#e6edf3' };
    container.setAttribute('data-ek-scene', '');
    container.style.cssText += `max-width:${specW}px;position:relative;font-family:sans-serif;`;
    if (spec.label && !dbg.noSceneLabel) { container.setAttribute('role', 'group'); container.setAttribute('aria-label', spec.label); }

    const stage = document.createElement('div');
    stage.setAttribute('data-ek-stage', '');
    stage.style.cssText = `position:relative;width:${stageW}px;height:${stageH}px;background:${theme.bg};overflow:hidden;`;
    container.appendChild(stage);

    const state = { t: 0, params: {}, stepIndex: 0, theta: 0 };
    for (const [k, p] of Object.entries(spec.params || {})) state.params[k] = p.value;
    const steps = spec.steps || [];
    const camera = spec.camera || { z: 8, f: 300 };

    const isText = (o) => o.kind === 'text' || o.kind === 'tick';
    const els = {};
    for (const o of spec.objects) {
      const el = document.createElement('div');
      el.setAttribute('data-ek-id', o.id);
      el.style.position = 'absolute';
      if (isText(o)) { el.textContent = o.text; el.style.whiteSpace = 'nowrap'; el.style.color = o.color || theme.fg; el.style.lineHeight = '1.2'; if (dbg.clipText && o.id === dbg.clipText) el.style.overflow = 'hidden'; }
      if (o.bg) el.style.background = o.bg;
      if (o.kind === 'dot') el.style.borderRadius = '50%';
      stage.appendChild(el); els[o.id] = el;
    }

    const live = document.createElement('div');
    live.setAttribute('aria-live', 'polite');
    live.style.cssText = 'font-size:14px;min-height:20px;';
    if (dbg.noLiveRegion) live.removeAttribute('aria-live');
    container.appendChild(live);

    const ctl = document.createElement('div');
    ctl.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;align-items:center;';
    container.appendChild(ctl);
    const ctlSize = dbg.tinyControls ? 14 : 32;
    const focusCss = dbg.noFocusRing ? 'outline:none;' : '';
    const ctlStyle = `height:${ctlSize}px;${focusCss}`;
    const sliders = {};
    for (const [k, p] of Object.entries(spec.params || {})) {
      const inp = document.createElement('input');
      inp.type = 'range'; inp.min = p.min; inp.max = p.max; inp.step = (p.max - p.min) / 100; inp.value = p.value;
      if (!dbg.noControlLabel) inp.setAttribute('aria-label', p.label || k);
      inp.style.cssText = ctlStyle + 'min-width:120px;';
      inp.oninput = guard(() => player.setParam(k, +inp.value));
      ctl.appendChild(inp); sliders[k] = inp;
    }
    if (steps.length) {
      for (const [name, dir] of [['Previous step', -1], ['Next step', 1]]) {
        const b = document.createElement('button');
        b.textContent = dir < 0 ? 'Prev' : 'Next'; b.setAttribute('aria-label', name);
        b.style.cssText = ctlStyle + `padding:0 ${dbg.tinyControls ? 2 : 12}px;min-width:${ctlSize}px;`;
        b.onclick = guard(() => player.step(dir));
        ctl.appendChild(b);
      }
    }

    function propsAt(o, t) {
      const p = { x: o.x || 0, y: o.y || 0, w: o.w || 0, h: o.h || 0, opacity: 1 };
      for (const [k, kf] of Object.entries(o.track || {})) p[k] = lerp(kf, t);
      for (const b of o.bind || []) p[b.prop] = (p[b.prop] || 0) + (state.params[b.param] - (spec.params[b.param].value)) * (b.scale || 1);
      return p;
    }
    function visibleAt(o, t) {
      if (o.showFrom !== undefined && t < o.showFrom) return false;
      if (o.showUntil !== undefined && t > o.showUntil) return false;
      if (o.flicker && Math.floor(t / o.flicker) % 2 === 1) return false;
      return true;
    }
    function project(o, p) {  // tiny pinhole camera orbiting around the y axis
      const c = Math.cos(state.theta), s = Math.sin(state.theta);
      const X = o.x3 * c + o.z3 * s, Z = -o.x3 * s + o.z3 * c, Y = o.y3 || 0;
      const depth = camera.z - Z;
      if (depth <= 0.1) return { behind: true, x: 0, y: 0, k: 1 };
      const k = camera.f / depth;
      return { behind: false, x: stageW / 2 + X * k * scale - p.w * scale / 2, y: stageH / 2 - Y * k * scale - p.h * scale / 2, k };
    }
    function render() {
      const t = state.t;
      let narr = '';
      for (const s of steps) if (s.t <= t + 1e-9) narr = s.narration || '';
      live.textContent = dbg.staticLive ? 'Scene' : narr;
      for (const o of spec.objects) {
        const el = els[o.id], p = propsAt(o, t);
        const fs = (o.fontSize || 16) * fontScale;
        const k = o.fixed ? 1 : scale;
        let x = p.x * k, y = p.y * k, w = p.w * k, h = p.h * k;
        el._behind = false;
        if (o.kind === 'mesh3d') {
          const pr = project(o, p); x = pr.x; y = pr.y; w = p.w * scale * pr.k; h = p.h * scale * pr.k; el._behind = pr.behind;
        }
        if (isText(o)) h = Math.max(h, fs * 1.25);
        el.style.left = x + 'px'; el.style.top = y + 'px'; el.style.width = w + 'px'; el.style.height = h + 'px';
        el.style.zIndex = o.z || 0; el.style.opacity = p.opacity;
        if (isText(o)) el.style.fontSize = fs + 'px';
        el.style.display = visibleAt(o, t) ? 'block' : 'none';
      }
      for (const [k, inp] of Object.entries(sliders)) inp.value = state.params[k];
    }

    let timer = null;
    const player = {
      errors,
      get duration() { return spec.duration || 0; },
      get t() { return state.t; },
      seek: guard((t) => {
        if (dbg.busyMs) { const e = performance.now() + dbg.busyMs; while (performance.now() < e); }
        if (dbg.throwOnSeek && t > 1) throw new Error('mock seek failure');
        state.t = Math.max(0, Math.min(t, spec.duration || 0)); render();
      }),
      play: guard(() => {
        if (timer || !spec.duration) return;
        if (state.t >= spec.duration) state.t = 0;
        timer = setInterval(() => {
          state.t = Math.min(spec.duration, state.t + 0.05); render();
          if (state.t >= spec.duration) player.pause();
        }, 50);
      }),
      pause: guard(() => { clearInterval(timer); timer = null; }),
      setParam: guard((name, value) => {
        if (dbg.throwOnParam) throw new Error('mock setParam failure');
        if (!dbg.deadParam || name !== dbg.deadParam) state.params[name] = value;
        else state.params[name] = state.params[name];
        render();
      }),
      step: guard((n) => {
        if (dbg.brokenPrev && n < 0) return;
        const i = Math.max(0, Math.min(steps.length - 1, state.stepIndex + n));
        state.stepIndex = i; state.t = steps[i].t; render();
      }),
      sceneGraph() {
        const cr = container.getBoundingClientRect();
        return spec.objects.map((o) => {
          const el = els[o.id], r = el.getBoundingClientRect();
          return {
            id: o.id, kind: o.kind, text: isText(o) ? o.text : undefined,
            box: { x: r.left - cr.left, y: r.top - cr.top, w: r.width, h: r.height },
            z: o.z || 0, visible: el.style.display !== 'none',
            behindCamera: el._behind || undefined,
            fontSize: isText(o) ? parseFloat(el.style.fontSize) : undefined,
          };
        });
      },
    };
    if (spec.kind === '3d') {  // drag on the stage orbits the camera
      let down = null;
      stage.addEventListener('pointerdown', (e) => { down = e.clientX; });
      window.addEventListener('pointerup', () => { down = null; });
      stage.addEventListener('pointermove', (e) => { if (down !== null && !dbg.deadOrbit) { state.theta += (e.clientX - down) * 0.01; down = e.clientX; render(); } });
    }
    render();
    if (spec.duration && opts && opts.autoplay && !dbg.noAutoplay && !matchMedia('(prefers-reduced-motion: reduce)').matches) player.play();
    return player;
  }
  window.EkScene = { mount };
})();
