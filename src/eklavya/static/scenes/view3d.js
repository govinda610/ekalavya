// 3D stage: manim-web (three.js) draws surfaces, arrows, points and the descent path; panels
// (text, equations, tables, code) reuse the 2D layout. The camera follows the step timeline until
// the learner orbits; labels are DOM overlays projected from world space, so text stays crisp.
import { View2D } from './view2d.js';
import { compile, evalNum, mentionedNames } from './expr.js';

const fmt = (n) => (Math.abs(n) >= 1000 ? n.toExponential(1) : String(+n.toFixed(2)));

let libPromise = null;
const loadLib = () => (libPromise ??= import('./vendor/manim-web.browser.js'));

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const safeColor = (c) => (/^#[0-9a-fA-F]{3,6}$/.test(c) ? c : '#8b93a7');

export class View3D extends View2D {
  constructor(root, spec, katex, timeline) {
    super(root, spec, katex, timeline);
    this.host = document.createElement('div');
    this.host.className = 'ek-3d';
    this.host.tabIndex = 0;
    this.host.setAttribute('role', 'img');
    this.host.setAttribute('aria-label', `${spec.title || '3D scene'}. Drag or use arrow keys to rotate, plus and minus to zoom.`);
    this.overlay = document.createElement('div');
    this.overlay.className = 'ek-3dlabels';
    this.host.append(this.overlay);
    this.regions.main.prepend(this.host);
    this.regions.main.hidden = false;
    this.userCamera = false;
    this.sideClass = 'ek-sideover';   // a short side panel floats over the figure instead of dropping below it
    this.spin = 0;   // idle rotation (radians); stays 0 unless the player is autoplaying
    this.live = new Map();     // id -> { key, items: [mobject] }
    this.deps = new Map(spec.objects.map((o) => [o.id, mentionedNames(o, this.paramNames)]));
    this.frame3 = this.worldFrame();
    this.surface = spec.objects.some((o) => o.type === 'surface3d');
    this.ready = this.init();
  }

  async init() {
    this.M = await loadLib();
    const w = Math.max(240, this.host.clientWidth), h = Math.max(220, this.host.clientHeight);
    const cam = this.spec.camera;
    this.scene = new this.M.ThreeDScene(this.host, {
      width: w, height: h, backgroundColor: '#0a0d1c', autoRender: false, preserveDrawingBuffer: true,
      phi: cam.phi, theta: cam.theta, distance: cam.distance, enableOrbitControls: true,
    });
    // no panning: the scene is framed around the origin, and a panned shape would leave its DOM labels behind.
    // Every camera change (drag, wheel, damping) re-projects the labels so they always follow the shapes.
    const orbit = this.scene.orbitControls?.getControls?.();
    if (orbit) {
      orbit.enablePan = false;
      orbit.enableDamping = false;   // damping keeps nudging the camera after a seek, so identical times would render a few pixels apart
      orbit.addEventListener('change', () => this.updateLabels());
    }
    this.axes = new this.M.ThreeDAxes({ xRange: [-this.frame3.ext, this.frame3.ext, 1], yRange: [-this.frame3.ext, this.frame3.ext, 1], zRange: [-this.frame3.zext / 2, this.frame3.zext / 2, 1], xLength: 2 * this.frame3.ext, yLength: 2 * this.frame3.ext, zLength: this.frame3.zext, showLabels: false, axisColor: '#8b93a7' });
    this.host.addEventListener('pointerdown', () => { this.dragging = true; });
    addEventListener('pointerup', () => { this.dragging = false; });
    this.host.addEventListener('pointermove', () => { if (this.dragging) this.userCamera = true; });
    this.host.addEventListener('wheel', () => { this.userCamera = true; }, { passive: true });
    this.host.addEventListener('keydown', (e) => this.onKey(e));
    this.size = [w, h];
  }

  onKey(e) {
    const step = { ArrowLeft: [0, -0.12, 0], ArrowRight: [0, 0.12, 0], ArrowUp: [-0.1, 0, 0], ArrowDown: [0.1, 0, 0], '+': [0, 0, -1], '=': [0, 0, -1], '-': [0, 0, 1] }[e.key];
    if (!step) return;
    e.preventDefault(); e.stopPropagation();
    const c = this.scene.getCameraOrientation();
    this.scene.setCameraOrientation(Math.min(3.0, Math.max(0.15, c.phi + step[0])), c.theta + step[1], Math.max(5, c.distance + step[2]));
    this.userCamera = true;
    this.scene.render();
    this.updateLabels();
  }
  // the camera distance that makes the footprint fill ~90% of the stage at every azimuth, so spinning never zooms
  fitDistance(phi) {
    const key = `${this.size}|${phi}`;
    if (this.fitKey === key) return this.fit;
    const hz = this.frame3.zext / 2 + 0.4, corners = [];
    // a surface fills its whole footprint box; bare axes only reach their six tips
    const e = this.frame3.ext + (this.surface ? 0.6 : 0.5);   // bare axes: right up to the titles' anchors
    if (this.surface) { for (const x of [-e, e]) for (const y of [-e, e]) for (const z of [-hz, hz]) corners.push([x, y, z]); }
    else corners.push([-e, 0, 0], [e, 0, 0], [0, -e, 0], [0, e, 0], [0, 0, -hz], [0, 0, hz]);
    const w = this.host.clientWidth, h = this.host.clientHeight;
    let dist = 12;
    for (let pass = 0; pass < 2; pass++) {
      let need = 0;
      // bare axes: height is fitted at the authored view, width also over the intro swing; labels stay clamped when orbited
      const thetas = this.surface ? [0, 0.4, 0.8, 1.2, Math.PI / 2] : [0, 0.45, 0.9].map((swing) => this.spec.camera.theta - swing);
      for (const [i, theta] of thetas.entries()) {
        this.scene.setCameraOrientation(phi, theta, dist);
        const px = corners.map((p) => this.project(p));
        const xs = px.map((p) => p[0]), ys = px.map((p) => p[1]);
        need = Math.max(need, (Math.max(...xs) - Math.min(...xs)) / (this.surface ? w : 0.9 * w), this.surface || i === 0 ? (Math.max(...ys) - Math.min(...ys)) / h : 0);
      }
      dist *= need / (this.surface ? 0.92 : 0.97);
    }
    this.fitKey = key; this.fit = dist;
    return dist;
  }
  resetCamera() { this.userCamera = false; if (this.lastState) this.render(this.lastState, this.lastWidth); }

  // ---- data -> world mapping: the first surface decides the frame, else a +-3 cube --------------
  worldFrame() {
    const surf = this.spec.objects.find((o) => o.type === 'surface3d');
    const fr = { cx: 0, cy: 0, sx: 1, sy: 1, sz: 1, zc: 0, zext: 5, ext: 3 };
    if (!surf) {
      // arrows and points: the axes are a cube just big enough for the data (whole units plus a margin), so the figure fills the frame
      const reach = this.dataReach();
      if (reach > 0) { fr.ext = Math.min(10, Math.max(1.5, Math.ceil(reach) + 0.5)); fr.zext = 2 * fr.ext; }
      return fr;
    }
    const [x0, x1] = surf.xrange, [y0, y1] = surf.yrange;
    fr.cx = (x0 + x1) / 2; fr.cy = (y0 + y1) / 2;
    fr.sx = 6 / (x1 - x0); fr.sy = 6 / (y1 - y0);
    const scope = Object.fromEntries(this.paramNames.map((n) => [n, this.spec.params[n].value]));
    const f = this.compiled(surf.expr, ['x', 'y', ...this.paramNames]);
    const heights = (sc) => {
      let lo = Infinity, hi = -Infinity;
      for (let i = 0; i <= 20; i++) for (let j = 0; j <= 20; j++) {
        const z = f({ ...sc, x: x0 + ((x1 - x0) * i) / 20, y: y0 + ((y1 - y0) * j) / 20 });
        if (Number.isFinite(z)) { lo = Math.min(lo, z); hi = Math.max(hi, z); }
      }
      return [lo, hi];
    };
    let [lo, hi] = heights(scope);
    // sliders at their ends must stay inside the frame too, but a runaway end may not flatten the default view
    const [dlo, dhi] = [lo, hi];
    for (const n of this.paramNames) for (const end of [this.spec.params[n].min, this.spec.params[n].max]) {
      const [l, h] = heights({ ...scope, [n]: end });
      lo = Math.max(Math.min(lo, l), dlo - 1.5 * (dhi - dlo)); hi = Math.min(Math.max(hi, h), dhi + 1.5 * (dhi - dlo));
    }
    if (!Number.isFinite(lo) || hi - lo < 1e-9) { lo = -1; hi = 1; }
    fr.zext = 3.3;   // a landscape, not a tower: the height is about 60% of the footprint
    fr.zc = (lo + hi) / 2; fr.sz = fr.zext / (hi - lo);
    return fr;
  }
  // the largest |coordinate| any arrow tip or point takes, over the default params and each slider's two ends
  dataReach() {
    const scopes = [Object.fromEntries(this.paramNames.map((n) => [n, this.spec.params[n].value]))];
    for (const n of this.paramNames) for (const end of [this.spec.params[n].min, this.spec.params[n].max]) scopes.push({ ...scopes[0], [n]: end });
    let reach = 0;
    for (const o of this.spec.objects) {
      const vs = o.type === 'arrows3d' ? o.vectors : o.type === 'points3d' ? o.points : [];
      for (const v of vs) for (const sc of scopes) { try { reach = Math.max(reach, ...this.scopeVec(v, sc).map(Math.abs).filter(Number.isFinite)); } catch { /* reported when drawn */ } }
    }
    return reach;
  }
  world(p) {
    const f = this.frame3;
    return [(p[0] - f.cx) * f.sx, (p[1] - f.cy) * f.sy, (p[2] - f.zc) * f.sz];
  }
  scopeVec(p, scope) { return p.map((c) => evalNum(c, scope)); }

  // ---- building one object (pure function of the object and the params it mentions) --------------
  surfaceFn(o) {
    const f = this.compiled(o.expr, ['x', 'y', ...this.paramNames]);
    return (scope, x, y) => f({ ...scope, x, y });
  }
  build(o, scope) {
    const { M } = this;
    const color = safeColor(o.color);
    if (o.type === 'surface3d') {
      const f = this.surfaceFn(o);
      const surface = new M.Surface3D({
        func: (u, v) => { const z = f(scope, u, v); return this.world([u, v, Number.isFinite(z) ? z : 0]); },
        uRange: o.xrange, vRange: o.yrange, uResolution: 56, vResolution: 56, color, opacity: 0.92,
        checkerboardColors: [color, color],   // switches on per-vertex colour; rampColors() then paints the height gradient
      });
      this.rampColors(surface);
      return [surface, ...this.surfaceFrame(o, f, scope)];
    }
    if (o.type === 'arrows3d') {
      return o.vectors.map((v) => new M.Arrow3D({ start: this.world([0, 0, 0]), end: this.world(this.scopeVec(v, scope)), color }));
    }
    if (o.type === 'points3d') {
      return o.points.map((p) => new M.Dot3D({ point: this.world(this.scopeVec(p, scope)), radius: 0.12, color }));
    }
    if (o.type === 'descent') return this.buildDescent(o, scope, color);
    return [];
  }
  // a floor grid under the surface plus a thin rim along its edge, so the domain reads as a clean rectangle
  surfaceFrame(o, f, scope) {
    const { M } = this;
    const floor = -this.frame3.zext / 2 - 0.02;
    const [x0, x1] = o.xrange, [y0, y1] = o.yrange;
    const lines = [];
    const seg = (a, b, color, lineWidth) => lines.push(new M.Line3D({ start: a, end: b, color, lineWidth }));
    for (let i = 0; i <= 4; i++) {
      const x = x0 + ((x1 - x0) * i) / 4, y = y0 + ((y1 - y0) * i) / 4;
      const edge = i === 0 || i === 4;
      seg(this.world([x, y0, 0]).map((c, k) => (k === 2 ? floor : c)), this.world([x, y1, 0]).map((c, k) => (k === 2 ? floor : c)), edge ? '#6b7390' : '#2a3150', edge ? 2 : 1);
      seg(this.world([x0, y, 0]).map((c, k) => (k === 2 ? floor : c)), this.world([x1, y, 0]).map((c, k) => (k === 2 ? floor : c)), edge ? '#6b7390' : '#2a3150', edge ? 2 : 1);
    }
    const rim = (point) => {
      const n = 20, pts = [];
      for (let i = 0; i <= n; i++) pts.push(point(i / n));
      for (let i = 1; i < pts.length; i++) seg(pts[i - 1], pts[i], '#d9b45a', 2);
    };
    const at = (x, y) => { const z = f(scope, x, y); return this.world([x, y, Number.isFinite(z) ? z : 0]); };
    rim((t) => at(x0 + (x1 - x0) * t, y0)); rim((t) => at(x0 + (x1 - x0) * t, y1));
    rim((t) => at(x0, y0 + (y1 - y0) * t)); rim((t) => at(x1, y0 + (y1 - y0) * t));
    return lines;
  }
  // smooth height colouring: low = deep blue, middle = teal, high = gold
  rampColors(surface) {
    const { Color } = this.M.THREE;
    const stops = ['#23307a', '#3f9fb0', '#f3c25b'].map((h) => new Color(h));
    const geo = surface.getThreeObject().geometry;
    const pos = geo.getAttribute('position'), col = geo.getAttribute('color');
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < pos.count; i++) { lo = Math.min(lo, pos.getZ(i)); hi = Math.max(hi, pos.getZ(i)); }
    const c = new Color();
    for (let i = 0; i < pos.count; i++) {
      const t = hi > lo ? (pos.getZ(i) - lo) / (hi - lo) : 0.5;
      c.copy(stops[t < 0.5 ? 0 : 1]).lerp(stops[t < 0.5 ? 1 : 2], t < 0.5 ? t * 2 : t * 2 - 1);
      col.setXYZ(i, c.r, c.g, c.b);
    }
    col.needsUpdate = true;
  }
  spinBy(radians) { this.spin += radians; }
  descentPath(o, scope) {
    const surf = this.spec.objects.find((s) => s.id === o.on);
    const f = this.surfaceFn(surf);
    const lr = evalNum(o.lr, scope), iter = Math.min(o.n, Math.max(0, evalNum(o.iter, scope)));
    const h = 1e-3, pts = [];
    let [x, y] = o.start;
    const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v));
    for (let i = 0; i <= Math.ceil(iter); i++) {
      pts.push([x, y, f(scope, x, y)]);
      const gx = (f(scope, x + h, y) - f(scope, x - h, y)) / (2 * h), gy = (f(scope, x, y + h) - f(scope, x, y - h)) / (2 * h);
      x = clamp(x - lr * gx, surf.xrange); y = clamp(y - lr * gy, surf.yrange);
    }
    const whole = Math.floor(iter), frac = iter - whole;
    if (frac > 0 && pts.length > whole + 1) {   // end between two steps
      const a = pts[whole], b = pts[whole + 1];
      pts[whole + 1] = a.map((v, k) => v + (b[k] - v) * frac);
    }
    return pts.slice(0, Math.ceil(iter) + 1);
  }
  buildDescent(o, scope, color) {
    const { M } = this;
    // lifted above the surface so the path is never buried in it
    const pts = this.descentPath(o, scope).map((p) => this.world([p[0], p[1], p[2]]).map((c, k) => (k === 2 ? c + 0.3 : c)));
    const items = [];
    for (let i = 1; i < pts.length; i++) items.push(new M.Line3D({ start: pts[i - 1], end: pts[i], color, lineWidth: 5 }));
    for (const p of pts.slice(0, -1)) items.push(new M.Dot3D({ point: p, radius: 0.1, color }));
    items.push(new M.Dot3D({ point: pts[pts.length - 1], radius: 0.2, color }));
    return items;
  }

  // the path must stay readable even where the surface curls in front of it
  drawOnTop(items) {
    for (const item of items) item.getThreeObject().traverse((node) => {
      if (!node.material) return;
      node.material.depthTest = false;
      node.material.transparent = true;   // opaque objects are drawn before the translucent surface
      node.renderOrder = 10;
    });
  }

  // ---- render ---------------------------------------------------------------------------------------
  render(state, width) {
    super.render(state, width);
    this.lastState = state; this.lastWidth = width;
    if (!this.scene) return;
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (w > 0 && h > 0 && (w !== this.size[0] || h !== this.size[1])) { this.scene.resize(w, h); this.size = [w, h]; }
    if (!this.userCamera) {
      const c = state.camera;
      // the intro swings the camera in from the side; the idle spin adds on top until the learner grabs the scene
      const zoom = this.fitDistance(c.phi) / this.spec.camera.distance;
      // rounded so floating-point drift in the camera cannot flip edge pixels between visits to the same time
      const q = (v) => Math.round(v * 1e6) / 1e6;
      this.scene.setCameraOrientation(q(c.phi), q(c.theta - 0.9 * (1 - state.intro) + this.spin), q(c.distance * zoom));
    }
    // rebuild what changed, then re-add everything in spec order (draw order must not depend on history)
    let changed = !this.axesAdded;
    for (const o of this.spec.objects) {
      if (!['surface3d', 'arrows3d', 'points3d', 'descent'].includes(o.type)) continue;
      const names = o.type === 'descent' ? [...this.deps.get(o.id), ...(this.deps.get(o.on) || [])] : this.deps.get(o.id);
      const key = JSON.stringify(names.map((n) => +state.params[n].toFixed(6)));
      const cur = this.live.get(o.id);
      if (cur && cur.key === key) continue;
      try {
        this.live.set(o.id, { key, items: this.build(o, state.params), shown: false });
      } catch (e) { this.report(`${o.id}: ${e.message}`); this.live.set(o.id, { key, items: [], shown: false }); }
      if (cur) this.scene.remove(...cur.items);
      changed = true;
    }
    if (changed) {
      for (const entry of this.live.values()) { if (entry.shown) this.scene.remove(...entry.items); entry.shown = false; }
      if (this.axesAdded) this.scene.remove(this.axes);
      this.scene.add(this.axes); this.axesAdded = true;
    }
    for (const o of this.spec.objects) {
      const entry = this.live.get(o.id);
      if (!entry) continue;
      const want = state.alpha[o.id] > 0.02;
      if (want && !entry.shown) {
        this.scene.add(...entry.items); entry.shown = true;
        if (o.type === 'descent') this.drawOnTop(entry.items);
      }
      if (!want && entry.shown) { this.scene.remove(...entry.items); entry.shown = false; }
      if (want) for (const m of entry.items) m.setOpacity?.(state.alpha[o.id] * (o.type === 'surface3d' ? 0.88 : 1));
    }
    this.scene.render();
    this.updateLabels();
  }

  project(p) {
    const cam = this.scene.camera3D.getCamera();
    cam.updateMatrixWorld(true); cam.updateProjectionMatrix();
    const v = new this.M.THREE.Vector3(...p).project(cam);
    return [(v.x * 0.5 + 0.5) * this.host.clientWidth, (1 - (v.y * 0.5 + 0.5)) * this.host.clientHeight, v.z];
  }
  updateLabels() {
    const state = this.lastState;
    const items = [];
    const axisLabel = (text, p) => items.push({ id: `axis_${text}`, kind: 'axis', text, p, color: '#dfe3ef', z: -1 });
    const f = this.frame3;
    const at = this.surface ? 4.1 : f.ext + 0.5;   // titles sit just past the axis tips
    axisLabel(this.spec.xlabel || 'x', [at, 0, 0]); axisLabel(this.spec.ylabel || 'y', [0, at, 0]); axisLabel(this.spec.zlabel || 'z', [0, 0, f.zext / 2 + (this.surface ? 0.7 : 0.4)]);
    const tick = (text, p, n) => items.push({ id: `tick_${n}`, kind: 'tick', text, p, color: '#dfe3ef', z: -1 });
    for (const w of [-f.ext, f.ext]) {   // only the axis ends are numbered, offset from the axes; the numbers are data values, not world units
      tick(fmt(w / f.sx + f.cx), [w, -0.4, -0.3], `x${w}`);
      tick(fmt(w / f.sy + f.cy), [-0.4, w, -0.3], `y${w}`);
    }
    for (const w of [-f.zext / 2 + 0.2, f.zext / 2 - 0.2]) tick(fmt(w / f.sz + f.zc), [-0.4, 0.5, w], `z${w}`);
    this.spec.objects.forEach((o, z) => {
      if (state.alpha[o.id] < 0.05) return;
      const scope = state.params;
      try {
        if (o.type === 'arrows3d') o.vectors.forEach((v, i) => { if (o.labels[i]) items.push({ id: `${o.id}.label${i + 1}`, kind: 'label', text: o.labels[i], p: this.world(this.scopeVec(v, scope)).map((c, k) => (k === 2 ? c + 0.3 : c)), color: safeColor(o.color), z }); });
        if (o.type === 'points3d') o.points.forEach((v, i) => { if (o.labels[i]) items.push({ id: `${o.id}.label${i + 1}`, kind: 'label', text: o.labels[i], p: this.world(this.scopeVec(v, scope)).map((c, k) => (k === 2 ? c + 0.3 : c)), color: safeColor(o.color), z }); });
      } catch (e) { this.report(`${o.id}: ${e.message}`); }
    });
    const spots = items.map((it) => this.project(it.p));
    this.overlay.innerHTML = items.map((it) => `<span class="ek-3dlabel" data-ek-id="${esc(it.id)}" data-ek-kind="${it.kind}" data-ek-z="${it.z}" data-ek-text="${esc(it.text)}" style="color:${it.color}">${esc(it.text)}</span>`).join('');
    // centre each label on its anchor with whole-pixel coordinates: fractional offsets rasterise differently from paint to paint
    this.overlay.querySelectorAll('.ek-3dlabel').forEach((el, i) => {
      const room = [this.host.clientWidth - el.offsetWidth, this.host.clientHeight - el.offsetHeight];   // labels stay inside the figure
      el.style.left = `${Math.max(0, Math.min(room[0], Math.round(spots[i][0] - el.offsetWidth / 2)))}px`;
      el.style.top = `${Math.max(0, Math.min(room[1], Math.round(spots[i][1] - el.offsetHeight / 2)))}px`;
    });
    // labels that land on each other (e.g. the z axis collapses to a point seen from above, or two ends cross mid-swing)
    // are pushed apart vertically; the axis titles and vector labels stay where they are, the end numbers give way
    const all = [...this.overlay.querySelectorAll('.ek-3dlabel')];
    for (const el of all) {
      if (el.dataset.ekKind !== 'tick') continue;
      for (const other of all) {
        if (other === el) continue;
        const a = other.getBoundingClientRect(), b = el.getBoundingClientRect();
        if (a.left >= b.right || b.left >= a.right || a.top >= b.bottom || b.top >= a.bottom) continue;
        el.style.top = `${el.offsetTop + (b.top < a.top ? a.top - b.bottom - 2 : a.bottom - b.top + 2)}px`;
      }
    }
  }

  // projected AABBs of the 3D mobjects, in the same shape the DOM walk produces (viewport px)
  objectBoxes() {
    if (!this.scene) return [];
    const host = this.host.getBoundingClientRect();
    const out = [];
    this.spec.objects.forEach((o, z) => {
      const entry = this.live.get(o.id);
      if (!entry) return;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const m of entry.items) {
        let b;
        try { b = m.getBounds(); } catch { continue; }
        for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const zz of [b.min.z, b.max.z]) {
          const [px, py] = this.project([x, y, zz]);
          x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
        }
      }
      if (x0 === Infinity) return;
      out.push({ id: o.id, kind: o.type, z, visible: entry.shown, left: host.left + x0, top: host.top + y0, width: x1 - x0, height: y1 - y0 });
    });
    return out;
  }
}
