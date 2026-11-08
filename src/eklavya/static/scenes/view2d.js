// 2D stage: a CSS-grid layout of panels (text, equations, tables, code, bars, graphs) around one
// SVG data frame (plots, vectors, points, shapes, lines). Authors never give pixel positions:
// the frame fits its own view, panels flow into side/top/bottom/stage regions.
// Everything drawn is a pure function of (spec, state): no CSS transitions, no timers.
import { compile, evalNum } from './expr.js';

const FRAME_TYPES = new Set(['plot', 'vector', 'point', 'shape', 'line']);
const WORLD_TYPES = new Set(['surface3d', 'arrows3d', 'points3d', 'descent']);   // drawn by View3D
const SVGNS = 'http://www.w3.org/2000/svg';
const GOLD = '#e7b64b';

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = (n) => (Number.isFinite(n) ? +n.toFixed(2) : 0);
const plain = (s) => String(s).replace(/\$|\\[a-zA-Z]+|[{}]/g, '').trim();   // SVG labels carry no TeX
const safeColor = (c) => (/^#[0-9a-fA-F]{3,6}$/.test(c) ? c : '#8b93a7');
// text on the dark stage must reach 4.5:1 whatever colour the author picked (a colour-blind-safe blue like #0072B2 does not): lighten it until it does
function legible(hex) {
  let h = hex.slice(1);
  if (h.length === 3) h = [...h].map((c) => c + c).join('');
  if (h.length !== 6) return hex;
  const rgb = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  for (let k = 0; k <= 1; k += 0.1) {
    const c = rgb.map((v) => Math.round(v + (255 - v) * k));
    if ((lum(c) + 0.05) / (0.0055 + 0.05) >= 6) return `#${c.map((v) => v.toString(16).padStart(2, '0')).join('')}`;
  }
  return '#ffffff';
}
const fmt = (n) => (Math.abs(n) >= 1000 || (Math.abs(n) < 0.01 && n !== 0) ? n.toExponential(1) : String(+n.toFixed(2)));

const clamp01 = (p) => Math.min(1, Math.max(0, p));
const smooth = (p) => { p = clamp01(p); return p * p * (3 - 2 * p); };
// the k-th of K things starts a little after the previous one while the intro plays
const stagger = (intro, k, K) => smooth((intro - (0.5 * k) / Math.max(1, K)) / 0.5);

function niceStep(range, target) {
  const raw = range / Math.max(1, target);
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / pow;
  return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * pow;
}
function ticks(lo, hi, target) {
  const step = niceStep(hi - lo, target);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

export class View2D {
  constructor(root, spec, katex, timeline) {
    this.spec = spec; this.katex = katex; this.errors = [];
    this.paramNames = Object.keys(spec.params);
    this.hasPlot = spec.objects.some((o) => o.type === 'plot');
    this.hasFrame = spec.objects.some((o) => FRAME_TYPES.has(o.type) || (o.type === 'text' && o.at));
    this.view = spec.view || this.autoView();
    this.stage = document.createElement('div');
    this.stage.className = 'ek-stage';
    this.regions = {};
    for (const name of ['top', 'main', 'side', 'bottom']) {
      const r = document.createElement('div');
      r.className = `ek-region ek-${name}`;
      this.regions[name] = r;
      this.stage.append(r);
    }
    this.blocks = new Map();   // object id -> element
    if (this.hasFrame) {
      this.frame = document.createElementNS(SVGNS, 'svg');
      this.frame.setAttribute('class', 'ek-frame');
      this.frame.setAttribute('role', 'img');
      this.frame.setAttribute('aria-label', spec.title || 'diagram');
      this.regions.main.append(this.frame);
    }
    for (const o of spec.objects) {
      if (FRAME_TYPES.has(o.type) || WORLD_TYPES.has(o.type) || (o.type === 'text' && o.at)) continue;
      const el = document.createElement('div');
      el.className = `ek-block ek-${o.type}`;
      el.dataset.ekId = o.id; el.dataset.ekKind = o.type;
      const region = o.place === 'stage' ? 'main' : o.place;
      this.regions[region].append(el);
      this.blocks.set(o.id, el);
      if (o.type === 'table') this.buildTable(o, el);
      if (o.type === 'code') this.buildCode(o, el);
      if (o.type === 'bars' || o.type === 'graph') {
        el.classList.add('ek-svgblock');
        el.innerHTML = `<svg class="ek-svg" role="img" aria-label="${esc(o.type)}"></svg>`;
      }
    }
    for (const [name, r] of Object.entries(this.regions)) if (!r.children.length) r.hidden = true;
    root.append(this.stage);
    this.timeline = timeline;
  }

  // ---- view fitting (computed once from the spec, so sliders never make the axes jump) ----------
  paramSamples() {
    const base = Object.fromEntries(this.paramNames.map((n) => [n, this.spec.params[n].value]));
    const out = [base];
    for (const n of this.paramNames) {
      out.push({ ...base, [n]: this.spec.params[n].min });
      out.push({ ...base, [n]: this.spec.params[n].max });
    }
    return out;
  }
  tryEval(v, scope) {
    try { const n = evalNum(v, scope); return Number.isFinite(n) ? n : null; } catch { return null; }
  }
  autoView() {
    let gx = [], gy = [], py = [], px = [];
    for (const scope of this.paramSamples()) {
      for (const o of this.spec.objects) {
        const pts = [];
        if (o.type === 'vector') pts.push(o.from, o.to);
        if (o.type === 'point') pts.push(o.at);
        if (o.type === 'line') pts.push(...o.points);
        if (o.type === 'shape') {
          if (o.points) pts.push(...o.points);
          else {
            const [cx, cy] = o.at.map((v) => this.tryEval(v, scope) ?? 0);
            const rx = o.r !== undefined ? this.tryEval(o.r, scope) ?? 1 : (this.tryEval(o.w, scope) ?? 2) / 2;
            const ry = o.r !== undefined ? rx : (this.tryEval(o.h, scope) ?? 1) / 2;
            pts.push([cx - rx, cy - ry], [cx + rx, cy + ry]);
          }
        }
        for (const p of pts) {
          const x = this.tryEval(p[0], scope), y = this.tryEval(p[1], scope);
          if (x !== null && y !== null) { gx.push(x); gy.push(y); }
        }
        if (o.type === 'plot' && o.points) {   // a point series sets its own range
          for (const p of o.points) {
            const x = this.tryEval(p[0], scope), y = this.tryEval(p[1], scope);
            if (x !== null && y !== null) { px.push(x); py.push(y); }
          }
        } else if (o.type === 'plot') {
          const [a, b] = this.plotRange(o, null);
          px.push(a, b);
          for (const [, y] of this.samplePlot(o, scope, a, b, 200)) if (y !== null) py.push(y);
        }
      }
    }
    if (!this.hasPlot) { px = []; }
    const xs = [...gx, ...px], ys = [...gy];
    py.sort((a, b) => a - b);
    if (py.length) {
      const lo = py[Math.floor(py.length * 0.02)], hi = py[Math.ceil(py.length * 0.98) - 1];
      const spread = hi - lo, top = py[py.length - 1], bottom = py[0];
      // a narrow peak is real data and stays in view; an asymptote (tan, 1/x) is thousands of spreads away and is dropped
      ys.push(bottom >= lo - 3 * spread ? bottom : lo, top <= hi + 3 * spread ? top : hi);
    }
    let [x0, x1] = xs.length ? [Math.min(...xs), Math.max(...xs)] : [-5, 5];
    let [y0, y1] = ys.length ? [Math.min(...ys), Math.max(...ys)] : [-4, 4];
    if (this.spec.axes) { x0 = Math.min(x0, 0); x1 = Math.max(x1, 0); y0 = Math.min(y0, 0); y1 = Math.max(y1, 0); }
    if (x1 - x0 < 1e-6) { x0 -= 1; x1 += 1; }
    if (y1 - y0 < 1e-6) { y0 -= 1; y1 += 1; }
    const px_ = (x1 - x0) * 0.08, py_ = (y1 - y0) * 0.1;
    return [x0 - px_, x1 + px_, y0 - py_, y1 + py_];
  }
  plotRange(o, view) {
    const lo = o.xmin ?? (view ? view[0] : -5), hi = o.xmax ?? (view ? view[1] : 5);
    return [lo, hi];
  }
  samplePlot(o, scope, a, b, n) {
    const out = [];
    if (o.points) return o.points.map((p) => [this.tryEval(p[0], scope), this.tryEval(p[1], scope)]);
    const f = this.compiled(o.expr, ['x', ...this.paramNames]);
    for (let i = 0; i <= n; i++) {
      const x = a + ((b - a) * i) / n;
      let y = null;
      try { y = f({ ...scope, x }); } catch (e) { this.report(`${o.id}: ${e.message}`); }
      out.push([x, Number.isFinite(y) ? y : null]);
    }
    return out;
  }
  compiled(expr, names) {
    try { return compile(expr, names); } catch (e) { this.report(`${expr}: ${e.message}`); return () => NaN; }
  }
  report(msg) { if (!this.errors.includes(msg)) this.errors.push(msg); }

  // ---- layout + render ---------------------------------------------------------------------------
  layout(width) {
    const wide = width >= 620;
    this.stage.classList.toggle('ek-wide', wide);
    this.stage.classList.toggle('ek-hasside', !this.regions.side.hidden);
    const tall = this.spec.kind === '3d';   // a 3D cube is height-limited, so it gets a taller stage to fill
    const mainH = Math.min(tall ? 640 : 460, Math.max(260, Math.round(width * (wide ? (tall ? 0.68 : 0.5) : 0.82))));
    const main = this.regions.main;
    const kids = main.children.length;
    main.style.flexDirection = wide ? 'row' : 'column';
    for (const kid of main.children) {
      kid.style.height = `${mainH}px`;
      kid.style.flex = wide ? '' : `0 0 ${mainH}px`;   // stacked panels keep their height; a zero flex-basis would collapse an svg
    }
    if (kids === 1) main.style.height = `${mainH}px`;
    else main.style.height = '';
    for (const el of main.querySelectorAll(':scope > .ek-table')) this.fitTable(el);
  }
  placeSide(width) {   // a side panel much shorter than the figure drops below it instead of leaving a tall empty column
    const stage = this.stage;
    if (!stage.classList.contains('ek-wide') || this.regions.side.hidden) return;
    const cls = this.sideClass || 'ek-sidebelow';
    const was = stage.classList.contains(cls);
    stage.classList.remove(cls);
    const short = this.regions.side.offsetHeight < this.regions.main.offsetHeight * 0.45;
    stage.classList.toggle(cls, short);
    if (short !== was) this.render(this.state, width);   // the figure's width changed: redraw it
  }

  render(state, width) {
    this.layout(width);
    this.state = state;
    if (this.frame) this.drawFrame(state);
    for (const o of this.spec.objects) {
      const el = this.blocks.get(o.id);
      if (!el) continue;
      el.style.opacity = state.alpha[o.id];   // text blocks never fade with the intro: that would break their contrast at t=0
      el.style.visibility = state.alpha[o.id] < 0.01 ? 'hidden' : 'visible';
      try {
        if (o.type === 'text') this.fillRich(el, o.text, state.params, false, o);
        if (o.type === 'equation') this.fillRich(el, o.tex, state.params, true, o);
        if (o.type === 'table') this.updateTable(o, el, state);
        if (o.type === 'code') this.updateCode(o, el, state);
        if (o.type === 'bars') this.drawBars(o, el, state);
        if (o.type === 'graph') this.drawGraph(o, el, state);
      } catch (e) { this.report(`${o.id}: ${e.message}`); }
    }
    const fitAll = () => { for (const span of this.stage.querySelectorAll('.ek-math')) this.fitMath(span); };
    if (width !== this.mathWidth) { this.mathWidth = width; fitAll(); }
    if (!this.mathFonts && document.fonts) { this.mathFonts = true; document.fonts.ready.then(fitAll); }   // KaTeX fonts change the width once they load
    if (width !== this.sideWidth || (this.sideRuns = (this.sideRuns || 0) + 1) <= 3) { this.sideWidth = width; this.placeSide(width); }
  }

  // ---- rich text and equations (KaTeX) -----------------------------------------------------------
  interpolate(text, params) {
    const show = (name) => (name in params ? fmt(params[name]) : null);
    return text
      .replace(/\{\{(\w+)\}\}/g, (m, n) => show(n) ?? m)
      .replace(/(?<![A-Za-z}])\{(\w+)\}/g, (m, n) => show(n) ?? m);
  }
  fitMath(span) {   // a wide equation shrinks to fit its panel instead of scrolling or being cut off
    span.style.fontSize = '';
    if (span.clientWidth && span.scrollWidth > span.clientWidth + 1) span.style.fontSize = `${Math.max(0.55, 1.12 * span.clientWidth / span.scrollWidth).toFixed(2)}em`;
  }
  fillRich(el, src, params, display, o) {
    const text = this.interpolate(src, params);
    const key = `${display ? 'D' : 'T'}|${o.size || ''}|${text}`;
    if (el.dataset.ekSrc === key) return;
    el.dataset.ekSrc = key;
    el.dataset.ekText = plain(text);
    el.textContent = '';
    if (o.type === 'text') { el.classList.add(`ek-size-${o.size || 'm'}`); if (o.color) el.style.color = safeColor(o.color); }
    if (display) {
      const span = document.createElement('div');
      span.className = 'ek-math';
      span.innerHTML = this.tex(text, true);
      el.append(span);
      this.fitMath(span);
      return;
    }
    text.split(/(\$[^$]+\$)/).forEach((part) => {
      if (part.length > 2 && part.startsWith('$') && part.endsWith('$')) {
        const span = document.createElement('span');
        span.className = 'ek-inline-math';
        span.innerHTML = this.tex(part.slice(1, -1), false);
        el.append(span);
      } else el.append(document.createTextNode(part));
    });
  }
  tex(src, displayMode) {
    try {
      return this.katex.renderToString(src, { displayMode, throwOnError: false, trust: false, strict: 'ignore', output: 'html' });
    } catch (e) { this.report(`katex: ${e.message}`); return esc(src); }
  }

  // ---- tables, code ------------------------------------------------------------------------------
  buildTable(o, el) {
    const rows = o.rows.flat().filter((v) => typeof v === 'number');
    const lo = Math.min(...rows), hi = Math.max(...rows);
    const cell = (v) => (typeof v === 'number' ? fmt(v) : esc(v));
    let html = '<table class="ek-table">';
    if (o.header.length) html += '<thead><tr>' + (o.rowlabels.length ? '<th></th>' : '') + o.header.map((h, c) => `<th data-c="${c + 1}">${esc(h)}</th>`).join('') + '</tr></thead>';
    html += '<tbody>' + o.rows.map((r, ri) => `<tr data-r="${ri + 1}">` + (o.rowlabels.length ? `<th scope="row">${esc(o.rowlabels[ri] ?? '')}</th>` : '')
      + r.map((v, c) => `<td data-r="${ri + 1}" data-c="${c + 1}" data-v="${typeof v === 'number' ? v : ''}">${cell(v)}</td>`).join('') + '</tr>').join('') + '</tbody></table>';
    el.innerHTML = html;
    el.dataset.ekText = o.header.join(' ');
    el.dataset.lo = lo; el.dataset.hi = hi;
    el.dataset.rows = o.rows.length; el.dataset.cols = Math.max(...o.rows.map((r) => r.length));
    if (o.heat) el.insertAdjacentHTML('beforeend', `<div class="ek-legend"><span>${fmt(lo)}</span><i></i><span>${fmt(hi)}</span></div>`);
  }
  fitTable(el) {   // in the main stage: cells as large as the space allows
    const rows = +el.dataset.rows, cols = +el.dataset.cols;
    const w = el.clientWidth - 24 - 90, h = el.clientHeight - 24 - 34 - 24;   // padding, row labels, header, legend
    const cw = Math.round(Math.max(28, Math.min(150, (w - 2 * (cols + 1)) / cols))), ch = Math.round(Math.max(28, Math.min(84, (h - 2 * (rows + 1)) / rows)));   // wide cells fill a wide stage
    el.style.setProperty('--cellw', `${cw}px`);
    el.style.setProperty('--cellh', `${ch}px`);
    el.style.setProperty('--cell', `${Math.min(cw, ch)}px`);   // text size follows the smaller side
  }
  updateTable(o, el, state) {
    const lo = +el.dataset.lo, hi = +el.dataset.hi;
    const f = (suffix) => state.focus[`${o.id}.${suffix}`] || 0;
    const whole = state.focus[o.id] || 0;
    el.querySelectorAll('td').forEach((td) => {
      const r = td.dataset.r, c = td.dataset.c;
      const amount = Math.max(whole, f(`r${r}`), f(`c${c}`), f(`${r},${c}`));
      let bg = '';
      let fg = '';
      if (o.heat && td.dataset.v !== '') {
        const p = hi > lo ? (+td.dataset.v - lo) / (hi - lo) : 0.5;
        const k = Math.pow(p, 0.8) * stagger(state.intro, (+r - 1) * (o.rows[0]?.length || 1) + +c - 1, o.rows.length * (o.rows[0]?.length || 1));
        const rgb = [26 + k * (231 - 26), 32 + k * (182 - 32), 64 + k * (75 - 64)];
        bg = `rgb(${rgb.map(Math.round).join(',')})`;
        const lin = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
        const lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
        fg = lum > 0.179 ? '#000' : '#fff';   // black or white, whichever reads better (crossover 0.179 gives 4.58:1)
      }
      td.style.background = bg;
      td.style.color = fg;
      td.style.boxShadow = amount > 0.01 ? `inset 0 0 0 ${(1 + amount * 1.5).toFixed(2)}px rgba(247,217,138,${amount.toFixed(2)})` : '';
      if (!o.heat) td.style.background = amount > 0.01 ? `rgba(231,182,75,${(amount * 0.28).toFixed(2)})` : '';
    });
  }
  buildCode(o, el) {
    el.innerHTML = '<pre class="ek-codebox"></pre>';
    const pre = el.firstChild;
    o.lines.forEach((line, i) => {
      const row = document.createElement('div');
      row.className = 'ek-codeline';
      row.dataset.n = i + 1;
      const n = document.createElement('span'); n.className = 'ek-ln'; n.textContent = i + 1;
      const c = document.createElement('code'); c.textContent = line || ' ';
      row.append(n, c);
      pre.append(row);
    });
    el.dataset.ekText = o.lines.join(' ').slice(0, 80);
  }
  updateCode(o, el, state) {
    el.querySelectorAll('.ek-codeline').forEach((row) => {
      const amount = Math.max(state.focus[o.id] || 0, state.focus[`${o.id}.${row.dataset.n}`] || 0);
      row.style.background = amount > 0.01 ? `rgba(231,182,75,${(amount * 0.28).toFixed(2)})` : '';
      row.style.boxShadow = amount > 0.01 ? `inset 3px 0 0 rgba(247,217,138,${amount.toFixed(2)})` : '';
    });
  }

  // ---- frame (plots, vectors, points, shapes, lines) ---------------------------------------------
  drawFrame(state) {
    const svg = this.frame;
    const W = Math.max(120, svg.clientWidth || 600), H = Math.max(120, svg.clientHeight || 360);
    const axes = this.spec.axes;
    const m = axes ? { l: 44, r: 14, t: 18, b: 40 } : { l: 14, r: 14, t: 14, b: 14 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;
    let [x0, x1, y0, y1] = this.view;
    if (!this.hasPlot) {   // geometry keeps true proportions
      const k = Math.max((x1 - x0) / pw, (y1 - y0) / ph);
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      x0 = cx - (k * pw) / 2; x1 = cx + (k * pw) / 2; y0 = cy - (k * ph) / 2; y1 = cy + (k * ph) / 2;
    }
    const X = (x) => m.l + ((x - x0) / (x1 - x0)) * pw;
    const Y = (y) => m.t + (1 - (y - y0) / (y1 - y0)) * ph;
    this.map = { X, Y, x0, x1, y0, y1 };
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    let out = `<defs><clipPath id="ek-clip"><rect x="${m.l}" y="${m.t}" width="${pw}" height="${ph}"/></clipPath></defs>`;
    if (axes) out += this.axesSvg(X, Y, x0, x1, y0, y1, m, pw, ph);
    out += '<g clip-path="url(#ek-clip)">';
    const labels = [], marks = [];   // marks: boxes labels must not cover
    const drawn = this.spec.objects.filter((o) => FRAME_TYPES.has(o.type) || (o.type === 'text' && o.at));
    this.spec.objects.forEach((o, z) => {
      if (!drawn.includes(o)) return;
      const alpha = state.alpha[o.id];
      if (alpha < 0.01) return;
      const a = alpha * stagger(state.intro, drawn.indexOf(o), drawn.length);   // intro growth, 1 afterwards
      const focus = state.focus[o.id] || 0;
      try {
        const { shape, label, mark, curve } = this.drawObject(o, state, X, Y, a, focus, pw, ph);
        if (mark) marks.push(mark);
        if (curve) marks.push(...curve);
        out += `<g data-ek-id="${esc(o.id)}" data-ek-kind="${o.type}" data-ek-z="${z}" opacity="${num(alpha)}">${shape}</g>`;
        if (label) labels.push({ o, z, a: alpha, ...label });
      } catch (e) { this.report(`${o.id}: ${e.message}`); }
    });
    out += '</g>';
    // labels sit above the clip so they are never cut off. Each takes the first spot that keeps off other labels, the
    // marks/curves, and the edges of other objects (straddling an edge reads as a collision; sitting wholly inside or outside does not)
    svg.innerHTML = out;
    const boxes = [...svg.querySelectorAll('g[data-ek-id]')].map((g) => {
      const r = g.getBBox();
      return { id: g.getAttribute('data-ek-id'), box: [r.x, r.y, r.x + r.width, r.y + r.height] };
    }).filter((b) => b.box[2] > b.box[0] && b.box[3] > b.box[1]);
    labels.sort((p, q) => p.y - q.y);
    const placed = [];   // one per label, in order: { l, text, full, box, x, y, anchor }
    const hits = (b, c) => b[0] < c[2] && b[2] > c[0] && b[1] < c[3] && b[3] > c[1];
    const inside = (b, c) => b[0] >= c[0] && b[1] >= c[1] && b[2] <= c[2] && b[3] <= c[3];
    const clashOf = (box, l, self) => placed.filter((p) => p !== self && hits(box, p.box)).length * 3 + marks.filter((k) => hits(box, k)).length
      + boxes.filter((o) => o.id !== l.o.id && hits(box, o.box) && !inside(box, o.box)).length * 2;
    for (const l of labels) {
      const full = plain(l.text), text = full.length > 28 ? `${full.slice(0, 27)}…` : full;   // long labels are cut; the full text stays in the tooltip
      const w = text.length * 7.2 + 8, h = 16;
      const side = l.anchor === 'end' ? -1 : 1;
      const spots = [[0, 0, 0], [0, -17, 0], [0, 17, 0], [-18 * side, 0, 1], [-18 * side, -17, 1], [-18 * side, 17, 1]];
      for (const r of [34, 51, 80, 120]) for (const [ux, uy] of [[0, -1], [0, 1], [1, 0], [-1, 0], [1, -1], [-1, -1], [1, 1], [-1, 1]]) spots.push([ux * r, uy * r, 0]);
      let best = null;
      for (const [dx, dy, flip] of spots) {
        const anchor = flip ? (l.anchor === 'end' ? 'start' : 'end') : l.anchor;
        let x = l.x + dx, y = l.y + dy;
        x = Math.min(Math.max(x, m.l + 2 + (anchor === 'end' ? w : 0)), W - 4 - (anchor === 'end' ? 0 : w));
        y = Math.min(Math.max(y, m.t + 12), H - m.b - 4);
        const left = anchor === 'end' ? x - w : anchor === 'middle' ? x - w / 2 : x;
        const box = [left, y - h, left + w, y];
        const clash = clashOf(box, l, null) + (Math.abs(dx) + Math.abs(dy)) / 400;
        if (!best || clash < best.clash) best = { x, y, anchor, box, clash };
        if (clash < 0.5) break;
      }
      placed.push({ l, text, full, h, ...best });
    }
    for (const a of placed) for (const b of placed) {   // labels a few px off one baseline read as misaligned: share it when nothing is in the way
      const dy = a.y - b.y;
      if (a === b || dy === 0 || Math.abs(dy) > 6) continue;
      const box = [b.box[0], b.box[1] + dy, b.box[2], b.box[3] + dy];
      if (clashOf(box, b.l, b) < 0.5) { b.y = a.y; b.box = box; }
    }
    let labelsOut = '';
    for (const p of placed) {
      labelsOut += `<text class="ek-label" data-ek-id="${esc(p.l.o.id)}.label" data-ek-kind="label" data-ek-z="${p.l.z}" data-ek-text="${esc(p.text)}" `
        + `x="${num(p.x)}" y="${num(p.y)}" text-anchor="${p.anchor}" fill="${legible(p.l.color)}" opacity="${num(p.l.a)}">${p.text === p.full ? '' : `<title>${esc(p.full)}</title>`}${esc(p.text)}</text>`;
    }
    svg.insertAdjacentHTML('beforeend', labelsOut);
  }
  axesSvg(X, Y, x0, x1, y0, y1, m, pw, ph) {
    let out = '';
    const xt = ticks(x0, x1, Math.max(3, Math.floor(pw / 80))), yt = ticks(y0, y1, Math.max(3, Math.floor(ph / 55)));
    const ax = Math.min(Math.max(0, y0), y1), ay = Math.min(Math.max(0, x0), x1);
    for (const v of xt) out += `<line class="ek-grid" x1="${num(X(v))}" y1="${m.t}" x2="${num(X(v))}" y2="${m.t + ph}"/>`;
    for (const v of yt) out += `<line class="ek-grid" x1="${m.l}" y1="${num(Y(v))}" x2="${m.l + pw}" y2="${num(Y(v))}"/>`;
    out += `<line class="ek-axis" x1="${m.l}" y1="${num(Y(ax))}" x2="${m.l + pw}" y2="${num(Y(ax))}"/>`
      + `<line class="ek-axis" x1="${num(X(ay))}" y1="${m.t}" x2="${num(X(ay))}" y2="${m.t + ph}"/>`;
    for (const v of xt) if (Math.abs(v) > 1e-9 || ay > x0) out += `<text class="ek-tick" x="${num(X(v))}" y="${m.t + ph + 16}" text-anchor="middle">${fmt(v)}</text>`;
    for (const v of yt) if (Math.abs(v) > 1e-9 || ax > y0) out += `<text class="ek-tick" x="${m.l - 6}" y="${num(Y(v)) + 4}" text-anchor="end">${fmt(v)}</text>`;
    out += `<text class="ek-axistitle" x="${m.l + pw}" y="${m.t + ph + 34}" text-anchor="end">${esc(plain(this.spec.xlabel || 'x'))}</text>`
      + `<text class="ek-axistitle" x="${m.l}" y="${m.t - 6}" text-anchor="start">${esc(plain(this.spec.ylabel || 'y'))}</text>`;
    return out;
  }
  pt(p, scope, X, Y) {
    return [X(evalNum(p[0], scope)), Y(evalNum(p[1], scope))];
  }
  drawObject(o, state, X, Y, a, focus, pw, ph) {
    const scope = state.params;
    const color = safeColor(o.color || '#8b93a7');
    const sw = 2.4 + focus * 1.6;
    if (o.type === 'plot') {
      const [lo, hi] = [o.xmin ?? this.map.x0, o.xmax ?? this.map.x1];
      const pts = this.samplePlot(o, scope, Math.max(lo, this.map.x0), Math.min(hi, this.map.x1), o.points ? 0 : Math.max(60, Math.round(pw / 2)));
      let d = '', pen = false, last = null;
      const limit = (this.map.y1 - this.map.y0) * 3;
      for (const [x, y] of pts) {
        if (y === null || Math.abs(y) > limit + Math.max(Math.abs(this.map.y0), Math.abs(this.map.y1))) { pen = false; continue; }
        d += `${pen ? 'L' : 'M'}${num(X(x))} ${num(Y(y))}`; pen = true; last = [x, y];
      }
      let shape = `<path d="${d}" fill="none" stroke="${color}" stroke-width="${num(sw)}" stroke-linecap="round" stroke-linejoin="round" `
        + (o.dashed ? 'stroke-dasharray="7 6"/>' : `pathLength="1" stroke-dasharray="${num(a)} 1.01"/>`);
      if (o.points) shape += pts.filter((p) => p[1] !== null).map(([x, y]) => `<circle cx="${num(X(x))}" cy="${num(Y(y))}" r="3.5" fill="${color}"/>`).join('');
      const visible = pts.filter(([x, y]) => y !== null && Math.abs(Y(y) - ph / 2) < ph);
      const end = last && visible.length ? visible[visible.length - 1] : null;
      const curve = [];   // boxes along the line so labels keep off it
      const sp = pts.filter((p) => p[1] !== null).map(([x, y]) => [X(x), Y(y)]);
      for (let i = 1; i < sp.length && curve.length < 400; i++) {
        const steps = Math.max(1, Math.ceil(Math.hypot(sp[i][0] - sp[i - 1][0], sp[i][1] - sp[i - 1][1]) / 8));
        for (let k = 0; k <= steps; k++) {
          const cx = sp[i - 1][0] + ((sp[i][0] - sp[i - 1][0]) * k) / steps, cy = sp[i - 1][1] + ((sp[i][1] - sp[i - 1][1]) * k) / steps;
          curve.push([cx - 3, cy - 3, cx + 3, cy + 3]);
        }
      }
      return { shape, curve, label: o.label && end ? { text: o.label, x: X(end[0]) - 6, y: Y(end[1]) - 9, anchor: 'end', color } : null };
    }
    if (o.type === 'vector') {
      const [fx, fy] = this.pt(o.from, scope, X, Y), [fullX, fullY] = this.pt(o.to, scope, X, Y);
      const grow = Math.min(1, a), tx = fx + (fullX - fx) * grow, ty = fy + (fullY - fy) * grow;   // the arrow grows out of its tail
      const len = Math.hypot(tx - fx, ty - fy);
      if (len < 1) return { shape: `<circle cx="${num(fx)}" cy="${num(fy)}" r="3" fill="${color}"/>`, label: null };
      const ux = (tx - fx) / len, uy = (ty - fy) / len, head = Math.min(12, len * 0.4);
      const bx = tx - ux * head, by = ty - uy * head;
      const shape = `<line x1="${num(fx)}" y1="${num(fy)}" x2="${num(bx)}" y2="${num(by)}" stroke="${color}" stroke-width="${num(sw)}" stroke-linecap="round"/>`
        + `<polygon points="${num(tx)},${num(ty)} ${num(bx - uy * head * 0.45)},${num(by + ux * head * 0.45)} ${num(bx + uy * head * 0.45)},${num(by - ux * head * 0.45)}" fill="${color}"/>`;
      return { shape, label: o.label ? { text: o.label, x: tx + (ux >= 0 ? 8 : -8) - uy * 4, y: ty + (uy > 0 ? 16 : -8), anchor: ux >= 0 ? 'start' : 'end', color } : null, mark: [tx - 6, ty - 6, tx + 6, ty + 6] };
    }
    if (o.type === 'point') {
      const [x, y] = this.pt(o.at, scope, X, Y);
      const r = (5 + focus * 2) * Math.min(1, a);
      return { shape: `<circle cx="${num(x)}" cy="${num(y)}" r="${r}" fill="${color}" stroke="#0b0f17" stroke-width="1.5"/>`, label: o.label ? { text: o.label, x: x + 9, y: y - 8, anchor: 'start', color } : null, mark: [x - 7, y - 7, x + 7, y + 7] };
    }
    if (o.type === 'line') {
      const pts = o.points.map((p) => this.pt(p, scope, X, Y));
      const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${num(x)} ${num(y)}`).join('');
      const shape = `<path d="${d}" fill="none" stroke="${color}" stroke-width="${num(sw * 0.75)}" stroke-linecap="round" ${o.dashed ? 'stroke-dasharray="7 6"' : `pathLength="1" stroke-dasharray="${num(a)} 1.01"`}/>`;
      const mid = pts[Math.floor(pts.length / 2)];
      return { shape, label: o.label ? { text: o.label, x: mid[0] + 8, y: mid[1] - 8, anchor: 'start', color } : null };
    }
    if (o.type === 'shape') {
      const fill = `fill="${color}" fill-opacity="${0.16 + focus * 0.2}" stroke="${color}" stroke-width="${num(sw * 0.7)}" stroke-linejoin="round"`;
      let shape, cx, cy, top;
      if (o.shape === 'polygon') {
        const pts = o.points.map((p) => this.pt(p, scope, X, Y));
        shape = `<polygon points="${pts.map((p) => p.map(num).join(',')).join(' ')}" ${fill}/>`;
        cx = pts.reduce((s, p) => s + p[0], 0) / pts.length; cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
        top = Math.min(...pts.map((p) => p[1]));
      } else {
        const [ax, ay] = this.pt(o.at, scope, X, Y);
        const sx = Math.abs(X(1) - X(0)), sy = Math.abs(Y(1) - Y(0));
        if (o.shape === 'circle') {
          const r = evalNum(o.r, scope);
          shape = `<ellipse cx="${num(ax)}" cy="${num(ay)}" rx="${num(r * sx)}" ry="${num(r * sy)}" ${fill}/>`;
          top = ay - r * sy;
        } else {
          const w = evalNum(o.w, scope), h = evalNum(o.h, scope);
          shape = o.shape === 'ellipse'
            ? `<ellipse cx="${num(ax)}" cy="${num(ay)}" rx="${num((w * sx) / 2)}" ry="${num((h * sy) / 2)}" ${fill}/>`
            : `<rect x="${num(ax - (w * sx) / 2)}" y="${num(ay - (h * sy) / 2)}" width="${num(w * sx)}" height="${num(h * sy)}" rx="3" ${fill}/>`;
          top = ay - (h * sy) / 2;
        }
        cx = ax; cy = ay;
      }
      if (a < 1) shape = `<g transform="translate(${num(cx)} ${num(cy)}) scale(${num(Math.max(0.001, a))}) translate(${num(-cx)} ${num(-cy)})">${shape}</g>`;
      return { shape, label: o.label ? { text: o.label, x: cx, y: top - 6, anchor: 'middle', color } : null };
    }
    if (o.type === 'text') {   // text pinned to a data coordinate
      const [x, y] = this.pt(o.at, scope, X, Y);
      return { shape: '', label: { text: this.interpolate(o.text, scope), x, y, anchor: 'middle', color: safeColor(o.color) } };
    }
    return { shape: '', label: null };
  }

  // ---- bars ----------------------------------------------------------------------------------------
  // where each bar of frame `from` ends up in frame `to` when the frame is just a reordering (a swap)
  barMoves(from, to) {
    if (from === to || from.length !== to.length) return null;
    const used = new Set(), dest = [];
    for (let i = 0; i < from.length; i++) {
      let j = to[i] === from[i] && !used.has(i) ? i : to.findIndex((v, k) => v === from[i] && !used.has(k));
      if (j < 0) return null;
      used.add(j); dest.push(j);
    }
    return dest;
  }
  drawBars(o, el, state) {
    const svg = el.querySelector('svg');
    const W = Math.max(160, el.clientWidth || 400), H = Math.max(140, el.clientHeight || 260);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const frames = o.frames || [o.values];
    const a = frames[Math.min(state.frame.from, frames.length - 1)], b = frames[Math.min(state.frame.to, frames.length - 1)];
    const moves = state.frame.p < 1 ? this.barMoves(a, b) : null;   // swaps glide sideways, other changes grow or shrink
    const p = state.frame.p;
    const values = o.values.map((_, i) => (moves ? a[i] : (a[i] ?? 0) + ((b[i] ?? 0) - (a[i] ?? 0)) * p));
    const max = Math.max(1e-9, ...frames.flat());
    const min = Math.min(0, ...frames.flat());
    const n = values.length, left = 12, right = 12, top = 36, bottom = 30;
    const slot = (W - left - right) / n, bw = Math.min(64, slot * 0.7);
    const color = safeColor(o.color);
    let out = `<line class="ek-axis" x1="${left}" y1="${H - bottom}" x2="${W - right}" y2="${H - bottom}"/>`;
    let bars = '';
    values.forEach((v, i) => {
      const grow = stagger(state.intro, i, n);
      const h = ((v - min) / (max - min)) * (H - bottom - top) * grow;
      const pos = moves ? i + (moves[i] - i) * p : i, land = moves ? moves[i] : i;
      const lift = moves && moves[i] > i ? Math.sin(Math.PI * p) * 22 : 0;   // the bar moving right hops over its partner
      const x = left + slot * pos + (slot - bw) / 2, y = H - bottom - h - lift;
      const f = Math.max(state.focus[o.id] || 0, state.focus[`${o.id}.${land + 1}`] || 0);
      const fill = f > 0.5 ? GOLD : color;
      bars += `<g data-ek-id="${esc(o.id)}.bar${land + 1}" data-ek-kind="bar" data-ek-z="${this.spec.objects.indexOf(o)}">`
        + `<rect x="${num(x)}" y="${num(y)}" width="${num(bw)}" height="${num(Math.max(1, h))}" rx="3" fill="${fill}" fill-opacity="${num(0.7 + f * 0.3)}" stroke="${f > 0.01 ? '#f7d98a' : 'none'}" stroke-width="${num(f * 2)}"/></g>`
        + `<text class="ek-val" x="${num(x + bw / 2)}" y="${num(y - 6)}" text-anchor="middle" opacity="${num(grow)}">${fmt(v)}${esc(o.unit)}</text>`;
      out += `<text class="ek-tick" x="${num(left + slot * i + slot / 2)}" y="${H - bottom + 17}" text-anchor="middle">${esc(plain(o.labels[i] ?? ''))}</text>`;
    });
    out += bars + `<text class="ek-axistitle" x="${left}" y="14" text-anchor="start">${esc(plain(o.ylabel || 'value'))}${o.unit ? ` (${esc(o.unit)})` : ''}</text>`;
    svg.innerHTML = out;
    el.dataset.ekText = o.labels.join(' ');
  }

  // ---- node-link graphs ------------------------------------------------------------------------------
  graphLayout(o, W, H, padX) {   // padX keeps the widest node (a pill, for long labels) inside the stage
    const nodes = o.nodes, n = nodes.length, pos = {};
    const mx = Math.max(W * 0.08, padX), span = W - 2 * mx;
    const cx = W / 2, cy = H / 2;
    if (o.layout === 'layers' || o.layout === 'tree') {
      const depth = {};
      if (o.layout === 'tree' || !nodes.some((nd) => 'layer' in nd)) {
        nodes.forEach((nd) => { depth[nd.id] = 'layer' in nd ? nd.layer : null; });
        const queue = [nodes[0].id]; depth[nodes[0].id] = 0;
        while (queue.length) {
          const cur = queue.shift();
          for (const e of o.edges) {
            const nxt = e.from === cur ? e.to : !o.directed && e.to === cur ? e.from : null;
            if (nxt && depth[nxt] == null) { depth[nxt] = depth[cur] + 1; queue.push(nxt); }
          }
        }
        nodes.forEach((nd) => { if (depth[nd.id] == null) depth[nd.id] = 0; });
      } else nodes.forEach((nd) => { depth[nd.id] = nd.layer ?? 0; });
      const levels = [...new Set(Object.values(depth))].sort((a, b) => a - b);
      const horizontal = o.layout === 'layers';
      const [top, vspan] = o.layer_labels?.length ? [0.07, 0.76] : [0.1, 0.8];   // room for the layer names underneath
      levels.forEach((lv, li) => {
        const row = nodes.filter((nd) => depth[nd.id] === lv);
        row.forEach((nd, i) => {
          const along = levels.length === 1 ? 0.5 : li / (levels.length - 1), across = (i + 0.5) / row.length;
          pos[nd.id] = horizontal ? [mx + span * along, H * top + H * vspan * across]
            : [mx + span * across, H * 0.1 + H * 0.8 * along];
        });
      });
    } else if (o.layout === 'line') {
      nodes.forEach((nd, i) => { pos[nd.id] = [mx + span * (n === 1 ? 0.5 : i / (n - 1)), cy]; });
    } else if (o.layout === 'grid') {
      const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
      nodes.forEach((nd, i) => { pos[nd.id] = [mx + span * ((i % cols) + 0.5) / cols, H * (0.1 + 0.8 * (Math.floor(i / cols) + 0.5) / rows)]; });
    } else {
      const rx = Math.min(W * 0.38, W / 2 - mx), ry = H * 0.38;   // an ellipse, so the ring fills a wide stage instead of floating in the middle
      nodes.forEach((nd, i) => { const ang = -Math.PI / 2 + (2 * Math.PI * i) / n; pos[nd.id] = [cx + rx * Math.cos(ang), cy + ry * Math.sin(ang)]; });
    }
    return pos;
  }
  drawGraph(o, el, state) {
    const svg = el.querySelector('svg');
    const W = Math.max(200, el.clientWidth || 400), H = Math.max(160, el.clientHeight || 300);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const labelled = o.nodes.some((nd) => nd.label);
    const r = labelled ? 19 : Math.max(8, Math.min(15, (H * 0.8) / (2.4 * Math.max(...Object.values(o.nodes.reduce((c, nd) => { c[nd.layer ?? 0] = (c[nd.layer ?? 0] || 0) + 1; return c; }, {}))))));
    const nodeText = Object.fromEntries(o.nodes.map((nd) => [nd.id, nd.label && plain(nd.label).length > 16 ? `${plain(nd.label).slice(0, 15)}…` : plain(nd.label || '')]));
    const half = (id) => Math.max(r, nodeText[id].length * 3.8 + 10);   // a label wider than the circle makes the node a pill that holds it
    const reach = (id, ux, uy) => Math.min(half(id) / (Math.abs(ux) || 1e-6), r / (Math.abs(uy) || 1e-6));   // centre to the node's edge along an edge
    const pos = this.graphLayout(o, W, H, Math.max(...o.nodes.map((nd) => half(nd.id))) + 6);
    for (let pass = 0; pass < 40; pass++) {   // nodes whose pills touch push apart along the axis they overlap least, staying inside the stage
      let moved = false;
      for (const [i, a] of o.nodes.entries()) for (const b of o.nodes.slice(i + 1)) {
        const [pa, pb] = [pos[a.id], pos[b.id]];
        const ox = half(a.id) + half(b.id) + 8 - Math.abs(pa[0] - pb[0]), oy = 2 * r + 8 - Math.abs(pa[1] - pb[1]);
        if (ox <= 0 || oy <= 0) continue;
        const axis = ox < oy ? 0 : 1, shift = (axis ? oy : ox) / 2 + 0.5, dir = pa[axis] <= pb[axis] ? -1 : 1;
        pa[axis] += dir * shift; pb[axis] -= dir * shift; moved = true;
      }
      for (const nd of o.nodes) {
        pos[nd.id][0] = Math.min(W - half(nd.id) - 4, Math.max(half(nd.id) + 4, pos[nd.id][0]));
        pos[nd.id][1] = Math.min(H - r - 4, Math.max(r + 4, pos[nd.id][1]));
      }
      if (!moved) break;
    }
    const focusOf = (id) => Math.max(state.focus[o.id] || 0, state.focus[`${o.id}.${id}`] || 0);
    let out = '<defs><marker id="ek-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#8b93a7"/></marker></defs>';
    const order = Object.fromEntries(o.nodes.map((nd, i) => [nd.id, i]));
    const popOf = (id) => stagger(state.intro, order[id], o.nodes.length);
    let pulses = '';
    for (const e of o.edges) {
      const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
      const d = Math.hypot(x2 - x1, y2 - y1) || 1, ux = (x2 - x1) / d, uy = (y2 - y1) / d;
      const lit = Math.min(focusOf(e.from), focusOf(e.to));
      const draw = popOf(e.to);                       // edges reach out to their target while the intro plays
      const g1 = half(e.from) > r ? reach(e.from, ux, uy) : r, g2 = (half(e.to) > r ? reach(e.to, ux, uy) : r) + (o.directed ? 2 : 0);
      const sx = x1 + ux * g1, sy = y1 + uy * g1, ex = x2 - ux * g2, ey = y2 - uy * g2;
      const weighted = e.strength !== undefined;
      const stroke = weighted ? (e.strength >= 0 ? '#7fd7c4' : '#ff9f68') : lit > 0.5 ? GOLD : '#8b93a7';
      const width = weighted ? 0.5 + 3.2 * Math.abs(e.strength) : labelled ? 1.8 : 1;
      const opacity = weighted ? 0.18 + 0.5 * Math.abs(e.strength) + 0.3 * lit : lit > 0.5 ? 0.9 : o.nodes.length > 16 ? 0.28 : 0.55;
      out += `<line x1="${num(sx)}" y1="${num(sy)}" x2="${num(sx + (ex - sx) * draw)}" y2="${num(sy + (ey - sy) * draw)}" `
        + `stroke="${stroke}" stroke-opacity="${num(Math.min(1, opacity))}" stroke-width="${num(width)}"${o.directed && labelled ? ' marker-end="url(#ek-arrow)"' : ''}/>`;
      const sent = focusOf(e.to);                     // a signal travels along the edge while its target layer lights up
      if (weighted && focusOf(e.from) > 0.99 && sent > 0.02 && sent < 0.98) {
        pulses += `<circle cx="${num(sx + (ex - sx) * sent)}" cy="${num(sy + (ey - sy) * sent)}" r="${num(2 + 2 * Math.abs(e.strength))}" fill="#fff2c4" opacity="0.9"/>`;
      }
      if (e.label) out += `<text class="ek-tick" x="${num((x1 + x2) / 2)}" y="${num((y1 + y2) / 2 - 5)}" text-anchor="middle">${esc(plain(e.label))}</text>`;
    }
    out += pulses;
    const layerX = {};
    o.nodes.forEach((nd) => {
      const [x, y] = pos[nd.id], f = focusOf(nd.id), pop = popOf(nd.id);
      if (nd.layer !== undefined) layerX[nd.layer] = x;
      const lit = f > 0.5;
      const glow = nd.activation !== undefined ? nd.activation * Math.max(0.15, f) : null;   // how strongly this unit fires
      const fill = glow !== null ? `rgb(${Math.round(27 + glow * (127 - 27))},${Math.round(35 + glow * (215 - 35))},${Math.round(66 + glow * (196 - 66))})` : lit ? GOLD : '#1b2342';
      out += `<g data-ek-id="${esc(o.id)}.${esc(nd.id)}" data-ek-kind="node" data-ek-z="${this.spec.objects.indexOf(o)}">`
        + (half(nd.id) > r
          ? `<rect x="${num(x - (half(nd.id) + f * 2) * pop)}" y="${num(y - (r + f * 2) * pop)}" width="${num(2 * (half(nd.id) + f * 2) * pop)}" height="${num(2 * (r + f * 2) * pop)}" rx="${num((r + f * 2) * pop)}" fill="${fill}" stroke="${lit ? '#f7d98a' : '#6aa7ff'}" stroke-width="2"/>`
          : `<circle cx="${num(x)}" cy="${num(y)}" r="${num((r + f * 2) * pop)}" fill="${fill}" stroke="${lit ? '#f7d98a' : '#6aa7ff'}" stroke-width="2"/>`)
        + (nd.label ? `<text x="${num(x)}" y="${num(y + 4.5)}" text-anchor="middle" class="ek-nodelabel" fill="${lit && glow === null ? '#1c1407' : '#e8dcc0'}">${nodeText[nd.id] === plain(nd.label) ? '' : `<title>${esc(plain(nd.label))}</title>`}${esc(nodeText[nd.id])}</text>` : '')
        + '</g>';
    });
    (o.layer_labels || []).forEach((text, li) => {
      if (layerX[li] !== undefined) out += `<text class="ek-tick" x="${num(layerX[li])}" y="${H - 6}" text-anchor="middle">${esc(plain(text))}</text>`;
    });
    svg.innerHTML = out;
    el.dataset.ekText = o.nodes.map((nd) => nd.label).join(' ');
  }
}
