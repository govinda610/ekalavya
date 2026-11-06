/* ============================================================================
   Ekalavya · The Pilgrim Trail — pseudo-3D forest road renderer (SVG)
   ----------------------------------------------------------------------------
   A camera dollies up a winding trail toward a temple at the vanishing point.
   Billboards of the forest art library (forest2d_proto.js: window.Forest2D._art /
   ._backdrop) are projected by depth into ONE svg; paint order is fixed once by
   depth so there is no per-frame restacking. Scroll up / ArrowUp walks forward.

   Public API:
     ForestRoad.mount(container, data)  builds the scene inside `container`
     ForestRoad.update(data)            re-applies live progress (no full rebuild)
     ForestRoad.destroy()               tears down listeners, RAF and the scene
   data: { groves: [{name, pct, state:'locked'|'active'|'done'}], progressPct: 0..100 }
   ============================================================================ */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';

  const SAMPLE_GROVES = [
    { name: 'Python & CS Foundations', pct: 100, state: 'done' },
    { name: 'Math, Stats & Econometrics', pct: 100, state: 'done' },
    { name: 'Classical ML & Time-Series', pct: 100, state: 'done' },
    { name: 'Deep Learning', pct: 55, state: 'active' },
    { name: 'NLP & Representations', pct: 0, state: 'locked' },
    { name: 'LLMs & Fine-tuning', pct: 0, state: 'locked' },
    { name: 'RAG & Graph RAG', pct: 0, state: 'locked' },
    { name: 'Agentic AI & Orchestration', pct: 0, state: 'locked' },
  ];

  const CSS = [
    '.fr-stage{position:absolute;inset:0;overflow:hidden;z-index:1;background:linear-gradient(#070a16 0%,#0b1024 30%,#121a33 52%,#1b2442 66%,#2a2d52 100%)}',
    '.fr-stage svg.fr-world{position:absolute;inset:0;z-index:5}',
    '.fr-stage .bb{will-change:transform}',
    '.fr-horizon{position:absolute;left:50%;top:0;transform:translateX(-50%);width:78vw;height:48vh;pointer-events:none;',
    ' background:radial-gradient(50% 60% at 50% 66%,rgba(247,217,138,.22),rgba(231,182,75,.06) 46%,transparent 72%);',
    ' animation:fr-breathe 9s ease-in-out infinite}',
    '@keyframes fr-breathe{0%,100%{opacity:.8}50%{opacity:.95}}',
    '.fr-moon{position:absolute;left:50%;transform:translateX(-50%);pointer-events:none;',
    ' background:radial-gradient(closest-side,rgba(251,243,216,.75),rgba(247,231,197,.32) 48%,transparent 72%);opacity:.55}',
    '.fr-fly{position:absolute;width:4px;height:4px;border-radius:50%;background:#ffe6a8;box-shadow:0 0 10px 3px rgba(255,211,122,.8);',
    ' opacity:0;z-index:40;pointer-events:none;animation:fr-flick 5s ease-in-out infinite}',
    '@keyframes fr-flick{0%,100%{opacity:0}45%{opacity:.9}55%{opacity:.7}}',
    '.fr-petal{position:absolute;top:-4vh;z-index:34;pointer-events:none;opacity:0;animation:fr-fall linear infinite}',
    '@keyframes fr-fall{0%{transform:translateY(-6vh) rotate(0);opacity:0}8%{opacity:.85}92%{opacity:.8}100%{transform:translateY(86vh) translateX(40px) rotate(340deg);opacity:0}}',
    '.fr-mote{position:absolute;width:3px;height:3px;border-radius:50%;background:#ffe6a8;box-shadow:0 0 8px 2px rgba(255,211,122,.7);',
    ' z-index:36;pointer-events:none;opacity:0;animation:fr-rise ease-in infinite}',
    '@keyframes fr-rise{0%{transform:translateY(0) scale(1);opacity:0}25%{opacity:.9}100%{transform:translateY(-24vh) scale(.4);opacity:0}}',
    '.fr-lantern{position:absolute;z-index:37;pointer-events:none;opacity:0;animation:fr-lantrise linear infinite}',
    '@keyframes fr-lantrise{0%{transform:translateY(0) scale(.9);opacity:0}12%{opacity:.92}88%{opacity:.85}100%{transform:translateY(-60vh) scale(1);opacity:0}}',
    '.fr-hint{position:absolute;left:50%;bottom:18px;transform:translateX(-50%);z-index:60;font:12px/1 "JetBrains Mono","SF Mono",ui-monospace,Menlo,monospace;',
    ' letter-spacing:3px;color:#aeb9d6;padding:9px 18px;border:1px solid rgba(255,255,255,.14);border-radius:30px;background:rgba(9,12,24,.55);',
    ' pointer-events:none;transition:opacity .4s;white-space:nowrap}',
    '.fr-arrive{position:absolute;inset:0;z-index:70;display:flex;align-items:center;justify-content:center;pointer-events:none;opacity:0;transition:opacity 1.1s ease;',
    ' background:radial-gradient(62vw 60vh at 50% 42%,rgba(255,211,122,.16),transparent 70%)}',
    '.fr-arrive.show{opacity:1}',
    '.fr-arrive .ttl{font:34px "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;color:#ffd37a;letter-spacing:1px;text-shadow:0 0 32px rgba(255,211,122,.6);text-align:center}',
    '.fr-arrive .sub{font:12px "JetBrains Mono",ui-monospace,monospace;letter-spacing:2px;color:#ecdcb2;margin-top:12px;text-align:center}',
    '.fr-fallback{display:flex;align-items:center;justify-content:center;height:100%;min-height:200px;padding:24px;text-align:center;',
    ' font:14px "Iowan Old Style",Georgia,serif;color:#aeb9d6;background:#0a0d1c}',
    '@media (prefers-reduced-motion:reduce){.fr-horizon,.fr-fly,.fr-petal,.fr-mote,.fr-lantern{animation:none}.fr-petal,.fr-mote,.fr-lantern{display:none}}',
  ].join('\n');

  let S = null;   // the live scene (null when not mounted)

  function E(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function rnd(a, b) { return a + Math.random() * (b - a); }
  function clamp(v, lo, hi) { return Math.min(hi === undefined ? 1 : hi, Math.max(lo === undefined ? 0 : lo, v)); }
  function smooth(t) { return t * t * (3 - 2 * t); }

  function normalize(data) {
    data = data || {};
    const src = Array.isArray(data.groves) && data.groves.length ? data.groves : SAMPLE_GROVES;
    const groves = src.map(function (g) {
      const rec = { name: String(g.name || '?'), pct: clamp(+g.pct || 0, 0, 100),
               state: g.state === 'done' || g.state === 'active' ? g.state : 'locked' };
      // real concept counts when the host supplies them; else the node falls back to a /10 scale
      if (typeof g.total === 'number' && g.total > 0) { rec.total = g.total|0; rec.done = Math.max(0, Math.min(rec.total, g.done|0)); }
      return rec;
    });
    let progressPct = data.progressPct;
    if (typeof progressPct !== 'number' || isNaN(progressPct)) {
      progressPct = groves.reduce(function (a, g) { return a + g.pct; }, 0) / groves.length;
    }
    return { groves: groves, progressPct: clamp(progressPct, 0, 100) };
  }

  // art-library grove record: status words match what groveNode paints
  function artGrove(g, i, groves, activeIdx) {
    const hasReal = typeof g.total === 'number' && g.total > 0;
    const total = hasReal ? g.total : 10;
    const done = hasReal ? g.done : Math.round(g.pct / 100 * total);
    let status = g.state === 'done' ? 'blossoming' : g.state === 'active' ? 'active' : 'locked';
    if (status === 'locked' && i === activeIdx + 1) status = 'unlocked';
    return { pillar: g.name, status: status, done: done, total: total };
  }

  function fallback(container, msg) {
    const d = document.createElement('div');
    d.className = 'fr-fallback';
    d.textContent = msg;
    container.appendChild(d);
    return d;
  }

  /* ========================================================================
     mount
     ======================================================================== */
  function mount(container, data) {
    if (S) destroy();
    injectCss();
    const F = global.Forest2D;
    if (!F || !F._art || !F._backdrop) {
      S = { fallbackEl: fallback(container, 'The pilgrim trail needs the forest art library (forest2d_proto.js) — not loaded.'), container: container, dead: true };
      return;
    }
    const A = F._art, BD = F._backdrop;
    A.setLite(false);

    const RM = !!(global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
    const cfg = normalize(data);
    const GR = cfg.groves;
    const N = GR.length;
    const firstActive = GR.findIndex(function (g) { return g.state === 'active'; });
    const firstOpen = GR.findIndex(function (g) { return g.state !== 'done'; });
    const ACTIVE = firstActive >= 0 ? firstActive : firstOpen;   // -1 when every grove is done

    /* ---- projection + trail constants (world units) ---- */
    const NEAR = 70, Z_FIRST = 185, Z_STEP = 184;
    const Z_TEMPLE = Z_FIRST + N * Z_STEP + 185;
    const CAM_STOP = Z_TEMPLE - 165;
    const CAM_H = 60, REF_D = 320, ROAD_HW = 13, LANE = 66;
    const CURVE_AMP = 50, CURVE_FRQ = 0.0052, TEMPLE_SCALE = 2.5, FAUNA_S = 0.7;
    const TREE_MUL = 0.66;   // trees stay in the background; checkpoints are the stars
    const FAR_TREE = 1500, FAR_FLORA = 1050, FAR_CRIT = 1300, LOD_FULL = 560;
    const SCALE_CAP = { grove: 1.75, crit: 1.15, enemy: 2.6, relic: 1.5, diya: 1.4, flora: 1.3, edge: 1.3, pond: 1.8, tree: 1.5 };
    function pathX(z) {
      const conv = Math.max(0, Math.min(1, (Z_TEMPLE - z) / (Z_TEMPLE * 0.55)));
      return CURVE_AMP * Math.sin(z * CURVE_FRQ) * conv;
    }

    /* ---- DOM scaffold ---- */
    if (getComputedStyle(container).position === 'static') container.style.position = 'relative';
    const stage = document.createElement('div');
    stage.className = 'fr-stage';
    const horizon = document.createElement('div'); horizon.className = 'fr-horizon';
    const moon = document.createElement('div'); moon.className = 'fr-moon';
    stage.appendChild(horizon); stage.appendChild(moon);
    const world = E('svg', { class: 'fr-world', preserveAspectRatio: 'none' });
    stage.appendChild(world);
    const hint = document.createElement('div'); hint.className = 'fr-hint';
    hint.textContent = '↑ SCROLL UP TO WALK THE TRAIL';
    const arrive = document.createElement('div'); arrive.className = 'fr-arrive';
    arrive.innerHTML = '<div><div class="ttl">The Temple of Mastery</div><div class="sub">you have walked the trail</div></div>';
    stage.appendChild(hint); stage.appendChild(arrive);
    container.appendChild(stage);

    BD.defs(world, false);
    BD.injectStyles(world);
    // own defs: warm haze (the library mist is cool blue-teal), ground plane
    const defs = E('defs', null, world);
    const mg = E('radialGradient', { id: 'frMistWarm', cx: '50%', cy: '50%', r: '60%' }, defs);
    E('stop', { offset: '0', 'stop-color': 'rgba(247,217,138,.20)' }, mg);
    E('stop', { offset: '.6', 'stop-color': 'rgba(231,182,75,.08)' }, mg);
    E('stop', { offset: '1', 'stop-color': 'rgba(231,182,75,0)' }, mg);
    const gg = E('linearGradient', { id: 'frGround', x1: '0', y1: '0', x2: '0', y2: '1' }, defs);
    E('stop', { offset: '0', 'stop-color': '#25223f' }, gg);
    E('stop', { offset: '.35', 'stop-color': '#151a30' }, gg);
    E('stop', { offset: '1', 'stop-color': '#0a0d1c' }, gg);
    const gGround = E('rect', { fill: 'url(#frGround)' }, world);
    const gRays = E('g', { opacity: '0.22' }, world);
    const gMist = E('g', null, world);
    const gRoad = E('g', null, world);
    const gBB = E('g', null, world);

    let W = 0, H = 0, HZ = 0, FOC = 0, camZ = 0, camX = 0;

    /* ---------------- billboards ---------------- */
    const ALL = [];
    function billboard(kind, wx, wz, gx, gy, draw, lift, lazy) {
      const g = E('g', { class: 'bb ' + kind });
      const art = E('g', { transform: 'translate(' + (-gx) + ',' + (-gy) + ')' }, g);
      g._art = art; g._draw = draw; g._x = wx; g._z = wz; g._kind = kind.split(' ')[0]; g._lift = lift || 0;
      g._ox = 0; g._oz = 0; g._built = false;
      if (!lazy) { draw(art); g._built = true; }
      ALL.push(g);
      return g;
    }
    function ensureBuilt(g) { if (!g._built) { g._built = true; g._draw(g._art); } }
    function ambient(w, z) { if (!RM && w && w.classList) { w.classList.add('ambient'); w.style.setProperty('--ph', (-(z % 7)) + 's'); } }

    let templeGlow = null;
    function makeTemple() {
      return billboard('temple', pathX(Z_TEMPLE), Z_TEMPLE, 0, 96, function (g) {
        templeGlow = E('circle', { cx: 0, cy: -150, r: 260, fill: 'url(#spiritGold)', opacity: '0' }, g);
        const s = E('g', { transform: 'scale(' + TEMPLE_SCALE + ')' }, g);
        BD.paintTemple(s, { x: 0, y: 0 }, false, GR.map(function (gr, i) { return artGrove(gr, i, GR, ACTIVE); }));
      }, 120);
    }
    function groveDraw(gr, i) {
      return function (art) {
        // checkpoint halo: a warm glow behind the node so groves out-shine the trees around them
        // (brightest on the active grove, faint on locked ones)
        E('circle', { cx: 0, cy: -34, r: gr.state === 'active' ? 120 : 84, fill: 'url(#spiritGold)',
                      opacity: gr.state === 'active' ? '0.85' : gr.state === 'done' ? '0.6' : '0.32' }, art);
        A.groveNode(art, artGrove(gr, i, GR, ACTIVE), { x: 0, y: 0, scale: 1.0 }, { ordinal: i + 1, reduced: RM, isNext: gr.state === 'active' });
      };
    }
    function makeGrove(gr, i) {
      const z = Z_FIRST + i * Z_STEP, x = pathX(z) + (i % 2 === 0 ? -LANE : LANE);
      const b = billboard('grove ' + gr.state, x, z, 0, 30, groveDraw(gr, i));
      b._i = i;
      return b;
    }

    /* tree: lazily-built full art up close, a cheap silhouette beyond LOD_FULL */
    const TKINDS = ['banyan', 'round', 'willow', 'peepal', 'round', 'banyan', 'spire'];
    let tseed = 0;
    function makeTree(x, z, sway, scMul) {
      const seed = tseed++, sc = (1.0 + (seed % 9) / 9 * 1.05) * TREE_MUL * (scMul || 1);
      const tone = Math.max(0.15, Math.min(0.85, 0.82 - z / Z_TEMPLE * 0.55));
      const r = A.rng('tr' + seed + '_' + Math.round(x));
      const g = billboard('tree', x, z, 0, 26 * sc, function (art) {
        A.forestTree(art, sc, tone, TKINDS[seed % TKINDS.length], r, sway && !RM);
      }, 0, true);
      // lite silhouette (sits on the same anchor as the art: base of tree at y = 26*sc after the shift)
      const lite = E('g', { transform: 'translate(0,-' + (26 * sc) + ')' });
      const hue = 140 + (seed % 5) * 6, lum = 12 + tone * 24;
      E('rect', { x: -2.5 * sc, y: 4 * sc, width: 5 * sc, height: 24 * sc, fill: '#241c26' }, lite);
      E('ellipse', { cx: 0, cy: -2 * sc, rx: 25 * sc, ry: 27 * sc, fill: 'hsl(' + hue + ',30%,' + lum.toFixed(0) + '%)' }, lite);
      E('ellipse', { cx: -5 * sc, cy: -9 * sc, rx: 14 * sc, ry: 15 * sc, fill: 'hsl(' + hue + ',32%,' + (lum + 6).toFixed(0) + '%)' }, lite);
      g.appendChild(lite);
      g._lite = lite; g._lod = -1;
      return g;
    }

    /* understorey flora: grass blades, fern, warm wildflowers, the odd mushroom */
    function makeFlora(x, z) {
      return billboard('flora', x, z, 0, 0, function (g) {
        const r = A.rng('fl' + Math.round(x) + '_' + Math.round(z)), Sg = E('g', { transform: 'scale(0.74)' }, g);
        for (let i = 0; i < 7; i++) {
          const lx = (r() - 0.5) * 30, h = 7 + r() * 15, lean = (r() - 0.5) * 7;
          E('path', { d: 'M' + lx.toFixed(0) + ',0 q' + lean.toFixed(0) + ',' + (-h * 0.6).toFixed(0) + ' ' + (lean * 1.4).toFixed(0) + ',' + (-h).toFixed(0),
            stroke: r() > 0.5 ? '#2b5a3e' : '#1f4230', 'stroke-width': '1.6', fill: 'none', 'stroke-linecap': 'round', opacity: '0.8' }, Sg);
        }
        const fg = E('g', { transform: 'translate(' + ((r() - 0.5) * 12).toFixed(0) + ',-2) scale(0.8)' }, Sg);
        for (let k = -3; k <= 3; k++) {
          const a = k * 20, len = 15 + r() * 8;
          E('path', { d: 'M0,0 q' + (Math.sin(a * Math.PI / 180) * len * 0.5).toFixed(0) + ',' + (-len * 0.7).toFixed(0) + ' ' + (Math.sin(a * Math.PI / 180) * len).toFixed(0) + ',' + (-len).toFixed(0),
            stroke: '#2b5a3e', 'stroke-width': '1.3', fill: 'none', 'stroke-linecap': 'round', opacity: '0.6' }, fg);
        }
        for (let i = 0; i < 4; i++) {
          E('circle', { cx: ((r() - 0.5) * 26).toFixed(0), cy: (-6 - r() * 12).toFixed(0), r: (1 + r() * 1.3).toFixed(1),
            fill: ['#ffd37a', '#e7b64b', '#f0a640', '#f6e3b0'][(r() * 4) | 0], opacity: '0.9' }, Sg);
        }
        if (r() > 0.55) {
          const m = E('g', { transform: 'translate(' + ((r() - 0.5) * 20).toFixed(0) + ',0)' }, Sg);
          E('rect', { x: -1.4, y: -6, width: 2.8, height: 6, fill: '#3a4038', opacity: '0.8' }, m);
          E('ellipse', { cx: 0, cy: -6, rx: 5, ry: 3, fill: r() > 0.5 ? '#b8623c' : '#c9a35a', opacity: '0.7' }, m);
        }
      }, 0, true);
    }
    function makeGrass(x, z) {
      return billboard('flora', x, z, 0, 0, function (g) {
        const r = A.rng('gr' + Math.round(x) + '_' + Math.round(z)), n = 4 + ((r() * 4) | 0);
        for (let i = 0; i < n; i++) {
          const lx = (r() - 0.5) * 22, h = 6 + r() * 11, lean = (r() - 0.5) * 5;
          E('path', { d: 'M' + lx.toFixed(0) + ',0 q' + lean.toFixed(0) + ',' + (-h * 0.6).toFixed(0) + ' ' + (lean * 1.5).toFixed(0) + ',' + (-h).toFixed(0),
            stroke: r() > 0.55 ? '#2f6a46' : (r() > 0.3 ? '#244f36' : '#3a7a4e'), 'stroke-width': '1.4', fill: 'none', 'stroke-linecap': 'round', opacity: (0.55 + r() * 0.35).toFixed(2) }, g);
        }
      }, 0, true);
    }
    /* trailside daisies: warm, always fully opaque, lining both verges all the way to the temple */
    function makeDaisy(x, z) {
      return billboard('edge', x, z, 0, 0, function (g) {
        const r = A.rng('dz' + Math.round(x) + '_' + Math.round(z)), n = 3 + ((r() * 2) | 0);
        for (let i = 0; i < n; i++) {
          const fx = (r() - 0.5) * 26, h = 11 + r() * 12, lean = (r() - 0.5) * 5, hx = fx + lean * 1.4;
          E('path', { d: 'M' + fx.toFixed(0) + ',0 q' + lean.toFixed(0) + ',' + (-h * 0.6).toFixed(0) + ' ' + (lean * 1.4).toFixed(0) + ',' + (-h).toFixed(0),
            stroke: '#5a5a2c', 'stroke-width': '1.5', fill: 'none', 'stroke-linecap': 'round' }, g);
          const warm = r() > 0.5;
          E('circle', { cx: hx.toFixed(1), cy: (-h).toFixed(1), r: '2.6', fill: warm ? '#f0a640' : '#e7b64b',
            stroke: warm ? '#ffd37a' : '#fff1cc', 'stroke-width': '3.6', 'stroke-dasharray': '1.7 1.9' }, g);
          E('circle', { cx: hx.toFixed(1), cy: (-h).toFixed(1), r: '1.5', fill: '#b9731f' }, g);
        }
      }, 0, true);
    }

    /* ---------------- fauna ---------------- */
    // per-species behaviour: speed (world u/s), walk/idle durations (s), step bob (px, Hz), range (u)
    const PROFILE = {
      deer:     { speed: 11, range: 60, walk: [2.5, 5],   idle: [4, 9],   bob: [1.3, 2.2], graze: true },
      peacock:  { speed: 6,  range: 34, walk: [2, 4],     idle: [3, 8],   bob: [0.9, 1.8] },
      rabbit:   { speed: 20, range: 36, walk: [0.5, 1.2], idle: [2, 6],   bob: [7, 3.4], hop: true },
      heron:    { speed: 3,  range: 20, walk: [3, 6],     idle: [6, 12],  bob: [0.6, 1.0] },
      owl:      { speed: 0,  range: 0,  walk: [1, 2],     idle: [4, 9],   bob: [0, 1], sway: 2.2 },
      monkey:   { speed: 17, range: 44, walk: [1.5, 3],   idle: [2, 5],   bob: [2.6, 2.8] },
      elephant: { speed: 5,  range: 36, walk: [4, 8],     idle: [5, 10],  bob: [1.1, 1.0] },
      tiger:    { speed: 14, range: 60, walk: [3, 6],     idle: [4, 9],   bob: [1.4, 1.6] },
      naga:     { speed: 9,  range: 44, walk: [3, 6],     idle: [3, 7],   bob: [0.5, 1.2], slither: true },
    };
    const FAUNA = [];
    const MAX_ANIMATED = 36;

    function makeCrit(kind, x, z, opt) {
      opt = opt || {};
      const dir = x < pathX(z) ? 1 : -1;
      const cs = (opt.s || 1.3) * FAUNA_S * (kind === 'peacock' ? 0.78 : 1);
      const gy = (kind === 'peacock' ? 14 : kind === 'heron' ? 16 : kind === 'tiger' ? 10 : kind === 'naga' ? 6 : kind === 'elephant' ? 9 : 7) * cs;
      const b = billboard('crit', x, z, 0, gy, function (art) {
        const mv = E('g', null, art);
        let w;
        if (kind === 'peacock') w = A.peacock(mv, 0, 0, cs, dir, RM, opt.fanned !== false, opt.spirit);
        else if (kind === 'deer') w = A.deer(mv, 0, 0, cs, dir, opt.spirit, RM);
        else if (kind === 'elephant') w = A.elephant(mv, 0, 0, cs, dir, opt.spirit, RM);
        else if (kind === 'monkey') w = A.monkey(mv, 0, 0, cs, dir, opt.swing && !RM);
        else if (kind === 'rabbit') w = A.rabbit(mv, 0, 0, cs, dir, RM);
        else if (kind === 'heron') w = A.heron(mv, 0, 0, cs, dir, RM);
        else if (kind === 'owl') w = A.owl(mv, 0, 0, cs, dir, RM);
        else if (kind === 'tiger') w = A.tiger(mv, 0, 0, cs, dir, false, RM);
        else if (kind === 'naga') w = A.naga(mv, 0, 0, cs, dir, opt.spirit, RM, false);
        ambient(w, z);
        art._mv = mv;
      });
      const p = PROFILE[kind];
      if (p && !RM && opt.wander !== 0) {
        b._f = { p: p, dir: dir, kind: kind, hx: x, hz: z, ox: 0, oz: 0, tx: 0, tz: 0,
                 mode: 'idle', t: rnd(0, p.idle[1]), ph: rnd(0, 6.28), flip: dir, face: dir, moved: 0 };
        FAUNA.push(b);
      }
      return b;
    }
    function makePerched(x, z, s) {
      return billboard('crit', x, z, 0, 0, function (g) { A.perchedBird(g, 0, 0, s || 1.1, 'pb' + Math.round(x) + Math.round(z)); });
    }

    // choose a fresh short walk target near home, staying off the trail and out of clearings
    function pickTarget(g) {
      const f = g._f;
      for (let tries = 0; tries < 6; tries++) {
        const ox = rnd(-f.p.range, f.p.range), oz = rnd(-f.p.range * 0.35, f.p.range * 0.35);
        const x = f.hx + ox, z = f.hz + oz;
        if (Math.abs(x - pathX(z)) < ROAD_HW + 14 || nearGrove(x, z)) continue;
        f.tx = ox; f.tz = oz; return true;
      }
      return false;
    }
    function stepFauna(g, dt, now) {
      const f = g._f, p = f.p;
      f.t -= dt;
      if (f.mode === 'idle') {
        if (f.t <= 0 && p.speed > 0 && pickTarget(g)) {
          f.mode = 'walk'; f.t = rnd(p.walk[0], p.walk[1]);
          f.face = (f.tx - f.ox) >= 0 ? 1 : -1;
          // art is drawn facing `dir`; flip to match direction of travel
          f.flipT = f.face === f.dir ? 1 : -1;
        } else if (f.t <= 0) f.t = rnd(p.idle[0], p.idle[1]);
      } else {
        const dx = f.tx - f.ox, dz = f.tz - f.oz, dist = Math.hypot(dx, dz);
        if (f.t <= 0 || dist < 1.5) { f.mode = 'idle'; f.t = rnd(p.idle[0], p.idle[1]); }
        else {
          // ease in/out of each stride so the start and stop are soft
          const ramp = Math.min(1, dist / 12, (f.walkAge = (f.walkAge || 0) + dt) / 0.6);
          const step = p.speed * dt * Math.max(0.15, ramp);
          f.ox += dx / dist * step; f.oz += dz / dist * step;
        }
        if (f.mode === 'idle') f.walkAge = 0;
      }
      if (f.flipT !== undefined) f.flip += (f.flipT - f.flip) * Math.min(1, dt * 7);
      g._ox = f.ox; g._oz = f.oz;
      // body language on the inner wrapper (feet stay on the ground plane)
      const T = now / 1000 + f.ph;
      let bobY = 0, rot = 0, sy = 1 + Math.sin(T * 1.7) * 0.012;
      if (f.mode === 'walk') {
        const amp = p.bob[0], hz = p.bob[1];
        const s = Math.sin(T * hz * 6.283);
        bobY = p.hop ? -Math.abs(s) * amp : -Math.abs(s) * amp * 0.5 - Math.abs(Math.sin(T * hz * 3.1)) * 0.3;
        rot = p.slither ? Math.sin(T * 3.0) * 4 : s * (p.hop ? 0 : 0.9);
      } else {
        rot = Math.sin(T * 0.55) * (p.sway || 0.9);
        if (p.graze) {
          // slow head-down graze cycle: ease in, hold, ease out
          const c = (T * 0.13) % 1, k = c < 0.5 ? smooth(Math.min(1, c / 0.12)) * (1 - smooth(Math.max(0, (c - 0.38) / 0.12))) : 0;
          rot += k * 5.5; sy -= k * 0.025;
        }
      }
      g._art._mv.setAttribute('transform', 'translate(0,' + bobY.toFixed(2) + ') rotate(' + rot.toFixed(2) + ') scale(' + f.flip.toFixed(3) + ',' + sy.toFixed(3) + ')');
    }

    /* ---------------- trials, diyas, relics ---------------- */
    function makeEnemy(kind, x, z, name, opt) {
      opt = opt || {};
      const dir = x < pathX(z) ? 1 : -1, cs = opt.s || 1.7;
      const gy = (kind === 'crocodile' ? 8 : kind === 'naga' ? 22 : 28) * cs * 0.5;
      return billboard('enemy', x, z, 0, gy, function (g) {
        E('circle', { cx: 0, cy: -10, r: 46, fill: '#4a0f0c', opacity: '0.34' }, g);
        if (!RM) {
          const halo = E('circle', { cx: 0, cy: -10, r: 40, fill: '#e2574a', opacity: '0' }, g);
          E('animate', { attributeName: 'opacity', values: '0.30;0.12;0.30', dur: '2.4s', repeatCount: 'indefinite' }, halo);
          const core = E('circle', { cx: 0, cy: -10, r: 22, fill: '#ff6a52', opacity: '0' }, g);
          E('animate', { attributeName: 'opacity', values: '0.42;0.18;0.42', dur: '2.4s', repeatCount: 'indefinite' }, core);
          const r1 = E('circle', { cx: 0, cy: -10, r: 44, fill: 'none', stroke: '#ff5a46', 'stroke-width': '2.6', 'stroke-dasharray': '3 11', opacity: '0.85' }, g);
          E('animateTransform', { attributeName: 'transform', type: 'rotate', from: '0 0 -10', to: '360 0 -10', dur: '11s', repeatCount: 'indefinite' }, r1);
          const r2 = E('circle', { cx: 0, cy: -10, r: 35, fill: 'none', stroke: '#e2574a', 'stroke-width': '1.6', 'stroke-dasharray': '9 6', opacity: '0.6' }, g);
          E('animateTransform', { attributeName: 'transform', type: 'rotate', from: '360 0 -10', to: '0 0 -10', dur: '8s', repeatCount: 'indefinite' }, r2);
          for (let i = 0; i < 4; i++) {
            const du = rnd(2, 3.6).toFixed(1) + 's', dl = (-Math.random() * 2).toFixed(1) + 's';
            const em = E('circle', { cx: ((Math.random() - 0.5) * 52).toFixed(0), cy: '8', r: rnd(1, 2.3).toFixed(1), fill: '#ff8a3a', opacity: '0' }, g);
            E('animate', { attributeName: 'cy', values: '8;-40', dur: du, begin: dl, repeatCount: 'indefinite' }, em);
            E('animate', { attributeName: 'opacity', values: '0;0.95;0', dur: du, begin: dl, repeatCount: 'indefinite' }, em);
          }
        } else {
          E('circle', { cx: 0, cy: -10, r: 36, fill: '#e2574a', opacity: '0.18' }, g);
        }
        let w;
        if (kind === 'naga') w = A.naga(g, 0, 0, cs, dir, null, RM, true);
        else if (kind === 'tiger') w = A.tiger(g, 0, 0, cs, dir, true, RM);
        else if (kind === 'panther') w = A.panther(g, 0, 0, cs, dir, true, RM);
        else if (kind === 'crocodile') w = A.crocodile(g, 0, 0, cs, dir, true, RM);
        else if (kind === 'boar') w = A.boar(g, 0, 0, cs, dir, true, RM);
        ambient(w, z);
        const blades = E('g', { transform: 'translate(0,-' + (cs * 28 + 10).toFixed(0) + ')', opacity: '0.92' }, g);
        E('path', { d: 'M-9,7 L7,-9 M9,7 L-7,-9', stroke: '#ff7a6a', 'stroke-width': '2.2', 'stroke-linecap': 'round', fill: 'none' }, blades);
        const pl = E('g', { transform: 'translate(0,-' + (cs * 28 + 26).toFixed(0) + ')' }, g);
        E('rect', { x: -58, y: -13, width: 116, height: 27, rx: 6, fill: '#2a0a09', stroke: '#e2574a', 'stroke-width': '1.4', opacity: '0.96' }, pl);
        const t1 = E('text', { x: 0, y: -1, 'text-anchor': 'middle', 'font-family': 'JetBrains Mono, monospace', 'font-size': '9.5', fill: '#ff7a6a', 'letter-spacing': '1.5', 'font-weight': '700' }, pl);
        t1.textContent = '⚔ ' + name;
        const t2 = E('text', { x: 0, y: 9, 'text-anchor': 'middle', 'font-family': 'JetBrains Mono, monospace', 'font-size': '6.5', fill: '#d98b84', 'letter-spacing': '1.5' }, pl);
        t2.textContent = 'RAKSHASA · DEFEAT TO UNLOCK';
      });
    }

    // a diya has a lit and an unlit state; update() flips them as progress moves
    function makeDiya(x, z) {
      const g = billboard('diya', x, z, 0, 0, function (art) {
        const lit = E('g', null, art); A.diya(lit, 0, 0, 1.15, RM, 'd' + Math.round(x) + Math.round(z));
        const unlit = E('g', { transform: 'scale(1.15)' }, art);
        E('path', { d: 'M-7,-3 Q0,6 7,-3 Z', fill: '#7a5a2a' }, unlit);
        E('ellipse', { cx: 0, cy: -3, rx: 7, ry: 1.8, fill: '#a07a38' }, unlit);
        E('circle', { cx: 0, cy: -5, r: 1, fill: '#2a1f12' }, unlit);
        art._lit = lit; art._unlit = unlit;
      });
      return g;
    }
    function makeRelic(x, z, lift, label) {
      return billboard('relic', x, z, 0, 0, function (g) {
        const bob = E('g', null, g);
        if (!RM) E('animateTransform', { attributeName: 'transform', type: 'translate', values: '0 0;0 -7;0 0', dur: '3.6s', repeatCount: 'indefinite' }, bob);
        E('circle', { cx: 0, cy: 0, r: 15, fill: 'url(#spiritGold)', opacity: '0.8' }, bob);
        const ring = E('circle', { cx: 0, cy: 0, r: 11, fill: 'none', stroke: '#ffd37a', 'stroke-width': '1.4', opacity: '0.7' }, bob);
        if (!RM) {
          E('animate', { attributeName: 'opacity', values: '0.8;0.3;0.8', dur: '2.8s', repeatCount: 'indefinite' }, ring);
          E('animate', { attributeName: 'r', values: '10;13;10', dur: '2.8s', repeatCount: 'indefinite' }, ring);
        }
        E('path', { d: 'M0,-7 L2,0 L0,7 L-2,0 Z', fill: '#fff3cf' }, bob);
        E('path', { d: 'M-7,0 L0,2 L7,0 L0,-2 Z', fill: '#ffd37a', opacity: '0.9' }, bob);
        E('circle', { cx: 0, cy: 0, r: 2, fill: '#fff8e6' }, bob);
        if (label) { const t = E('text', { x: 0, y: 24, 'text-anchor': 'middle', 'font-family': 'JetBrains Mono, monospace', 'font-size': '9', fill: '#ffd37a', 'letter-spacing': '1' }, g); t.textContent = label; }
      }, lift);
    }

    /* ---------------- populate ---------------- */
    const temple = makeTemple();
    const nodes = GR.map(makeGrove);
    const activeZ = ACTIVE >= 0 ? nodes[ACTIVE]._z : Z_TEMPLE - 165;

    // guardian trials bar the locked gates beyond the next one (up to four), on the opposite verge
    const TRIAL_KINDS = [['naga', 'NAGA'], ['tiger', 'VYAGHRA'], ['boar', 'VARAHA'], ['panther', 'SHARDULA']];
    const trialIdx = [];
    for (let i = Math.max(ACTIVE + 2, 0); i < N; i++) if (GR[i].state === 'locked') trialIdx.push(i);
    const enemyPts = trialIdx.slice(-4).map(function (i, k) {
      const gz = Z_FIRST + i * Z_STEP, z = gz - Z_STEP * 0.24, side = (i % 2 === 0 ? 1 : -1);
      const t = TRIAL_KINDS[k % TRIAL_KINDS.length];
      return { kind: t[0], x: pathX(z) + side * (LANE + 8), z: z, name: t[1], opt: { s: 1.75 } };
    });
    const crocPt = N >= 6 ? { kind: 'crocodile', x: pathX(Z_FIRST + Z_STEP * 4.0) - (ROAD_HW + 70), z: Z_FIRST + Z_STEP * 4.0, name: 'MAKARA', opt: { s: 1.6 } } : null;

    const clearSpots = nodes.map(function (n) { return { x: n._x, z: n._z, rx: 60, rz: 50, rn: 74 }; })
      .concat(enemyPts.map(function (e) { return { x: e.x, z: e.z, rx: 50, rz: 50, rn: 80 }; }))
      .concat(crocPt ? [{ x: crocPt.x, z: crocPt.z, rx: 50, rz: 50, rn: 80 }] : []);
    function nearGrove(x, z) {
      for (let i = 0; i < clearSpots.length; i++) { const s = clearSpots[i]; if (z - s.z < s.rz && s.z - z < s.rn && Math.abs(x - s.x) < s.rx) return true; }
      return false;
    }

    // FOREST — stratified across the full width in every depth row, so no gaps open up between
    // groves or on the flanks. Stratification (one tree per lateral bin, jittered) is what removes
    // bare patches; the pow bias keeps it thickest at the trail edge.
    const DEEP = 560;
    for (let z = NEAR + 12; z < Z_TEMPLE - 20; z += 17) {
      const base = pathX(z);
      for (const side of [-1, 1]) {
        const n = 7;
        for (let j = 0; j < n; j++) {
          const u = (j + Math.random()) / n;
          const x = base + side * (ROAD_HW + 16 + Math.pow(u, 1.45) * DEEP);
          const zz = z + Math.random() * 17;
          if (nearGrove(x, zz)) continue;
          makeTree(x, zz, Math.random() < 0.2);
        }
      }
    }
    // trail-hugging hedge: smaller trees right on the verge so the edge reads as wall, not bare ground
    for (let z = NEAR + 8; z < Z_TEMPLE - 20; z += 22) {
      const base = pathX(z);
      for (const side of [-1, 1]) {
        const x = base + side * (ROAD_HW + 22 + Math.random() * 38), zz = z + Math.random() * 14;
        if (!nearGrove(x, zz)) makeTree(x, zz, false, 0.8);
      }
    }
    // near-field infill + two big foreground trees framing the mouth of the trail
    makeTree(pathX(NEAR + 26) - (ROAD_HW + 44), NEAR + 26, true);
    makeTree(pathX(NEAR + 40) + (ROAD_HW + 56), NEAR + 40, true);
    for (let z = NEAR + 6; z < Z_FIRST + Z_STEP * 2.4; z += 12) {
      const base = pathX(z);
      for (const side of [-1, 1]) {
        for (let j = 0; j < 3; j++) {
          const x = base + side * (ROAD_HW + 20 + (j + Math.random()) / 3 * 330);
          if (!nearGrove(x, z)) makeTree(x, z + Math.random() * 12, Math.random() < 0.25);
        }
      }
    }
    const treeCount = tseed;

    // understorey groundcover + grass carpet
    for (let z = NEAR + 22; z < Z_TEMPLE - 40; z += 28) {
      const base = pathX(z);
      for (const side of [-1, 1]) {
        for (let j = 0; j < 2; j++) {
          const x = base + side * (ROAD_HW + 10 + Math.random() * 490);
          makeFlora(x, z + Math.random() * 22);
        }
      }
    }
    for (let i = 0; i < 260; i++) {
      const z = NEAR + 24 + Math.random() * (Z_TEMPLE - NEAR - 170), side = Math.random() < 0.5 ? -1 : 1;
      const x = pathX(z) + side * (ROAD_HW + 1 + Math.random() * 48);
      makeGrass(x, z);
    }
    for (let i = 0; i < 260; i++) {
      const z = NEAR + 24 + Math.random() * (Z_TEMPLE - NEAR - 170), side = Math.random() < 0.5 ? -1 : 1;
      const x = pathX(z) + side * (ROAD_HW + 44 + Math.random() * 470);
      makeGrass(x, z);
    }
    // trailside daisies, evenly spaced along both verges from the camera to the temple
    for (let z = NEAR + 10; z < Z_TEMPLE - 60; z += 26) {
      makeDaisy(pathX(z) - (ROAD_HW + 5 + Math.random() * 12), z + Math.random() * 10);
      makeDaisy(pathX(z) + (ROAD_HW + 5 + Math.random() * 12), z + 13 + Math.random() * 10);
    }

    // ponds
    const PONDS = [[-(ROAD_HW + 60), 0.9, 0], [(ROAD_HW + 150), 2.4, 1], [-(ROAD_HW + 240), 4.1, 2], [(ROAD_HW + 80), 5.8, 0],
                   [-(ROAD_HW + 180), 7.2, 1], [(ROAD_HW + 300), 3.3, 2], [-(ROAD_HW + 120), 1.6, 1], [(ROAD_HW + 360), 6.6, 0],
                   [-(ROAD_HW + 340), 3.9, 2], [(ROAD_HW + 200), 0.4, 1], [-(ROAD_HW + 90), 8.1, 0]];
    PONDS.forEach(function (p) {
      const z = Z_FIRST + Z_STEP * p[1] * (N / 9);
      if (z > Z_TEMPLE - 120) return;
      billboard('pond', pathX(z) + p[0], z, 0, 0, function (g) { A.paintPond(g, RM, { x: 0, y: 0 }, p[2]); });
    });

    // hero creatures near the path, then scattered wildlife across the whole wood
    const heroScale = N / 9;
    [['peacock', -(ROAD_HW + 42), 0.45, { fanned: true, s: 1.6 }], ['deer', (ROAD_HW + 40), 1.2, { s: 1.4 }],
     ['elephant', (ROAD_HW + 56), 2.75, { s: 1.5 }], ['deer', -(ROAD_HW + 42), 3.2, { spirit: 'gold', s: 1.35 }],
     ['tiger', -(ROAD_HW + 78), 1.85, { s: 1.45 }], ['peacock', (ROAD_HW + 46), 4.4, { fanned: true, spirit: 'teal', s: 1.4 }],
     ['naga', (ROAD_HW + 50), 3.65, { spirit: 'teal', s: 1.4 }], ['monkey', (ROAD_HW + 36), 5.4, { swing: true, s: 1.25 }],
     ['elephant', -(ROAD_HW + 70), 6.3, { spirit: 'gold', s: 1.5 }]].forEach(function (c) {
      const z = Z_FIRST + Z_STEP * c[2] * heroScale;
      if (z < Z_TEMPLE - 200) makeCrit(c[0], pathX(z) + c[1], z, c[3]);
    });
    const SPECIES = [['rabbit', 1.1], ['peacock', 1.45], ['deer', 1.3], ['heron', 1.2], ['owl', 1.1],
                     ['monkey', 1.2], ['elephant', 1.4], ['tiger', 1.35], ['naga', 1.25], ['deer', 1.3]];
    for (let i = 0; i < 52; i++) {
      const z = NEAR + 50 + Math.random() * (Z_TEMPLE - NEAR - 220), side = Math.random() < 0.5 ? -1 : 1;
      const x = pathX(z) + side * (ROAD_HW + 30 + Math.random() * (i < 22 ? 160 : 490));
      if (nearGrove(x, z)) continue;
      const sp = SPECIES[(Math.random() * SPECIES.length) | 0];
      makeCrit(sp[0], x, z, { s: sp[1] * rnd(0.85, 1.3), fanned: true, spirit: Math.random() < 0.16 ? (Math.random() < 0.5 ? 'gold' : 'teal') : null, swing: Math.random() < 0.4 });
    }
    for (let i = 0; i < 18; i++) {
      const z = NEAR + 60 + Math.random() * (Z_TEMPLE - NEAR - 240), side = Math.random() < 0.5 ? -1 : 1;
      makePerched(pathX(z) + side * (ROAD_HW + 40 + Math.random() * 440), z, rnd(1.0, 1.4));
    }
    const critCount = ALL.filter(function (g) { return g._kind === 'crit'; }).length;

    // trials
    enemyPts.forEach(function (e) { makeEnemy(e.kind, e.x, e.z, e.name, e.opt); });
    if (crocPt) makeEnemy(crocPt.kind, crocPt.x, crocPt.z, crocPt.name, crocPt.opt);

    // diyas line the whole trail on both verges; update() lights those behind the walked frontier
    const DIYA_Z0 = Z_FIRST - 40, DIYA_Z1 = Z_TEMPLE - 110;
    const diyas = [];
    for (let z = DIYA_Z0; z < DIYA_Z1; z += 46) {
      diyas.push(makeDiya(pathX(z) - (ROAD_HW + 6), z));
      diyas.push(makeDiya(pathX(z + 22) + (ROAD_HW + 6), z + 22));
    }
    // relics hover by each mastered grove, one lure beyond the active grove
    nodes.forEach(function (n, i) {
      if (GR[i].state === 'done') makeRelic(pathX(n._z + 40) + (i % 2 === 0 ? ROAD_HW + 22 : -(ROAD_HW + 26)), n._z + 40, 150 + (i % 3) * 14, i % 2 ? 'RELIC' : '+XP');
    });
    if (ACTIVE >= 0) {
      makeRelic(pathX(activeZ + 70), activeZ + 70, 190, 'NEXT');
      billboard('crit', pathX(activeZ - 18) + (ACTIVE % 2 === 0 ? LANE - 6 : -(LANE - 6)), activeZ - 18, 0, 8, function (g) { A.guru(g, 0, 0, 1.25, RM); });
    }
    [[1.3, 0, 150], [2.8, 60, 195], [4.4, -50, 165], [6.0, 40, 180], [0.7, -40, 160], [7.2, 50, 185], [3.6, -30, 190]].forEach(function (f) {
      const z = Z_FIRST + Z_STEP * f[0] * heroScale;
      if (z < Z_TEMPLE - 150) billboard('flock', pathX(z) + f[1], z, 0, 0, function (g) { A.flock(g, 0, 0, 1.6, 'fl' + Math.round(z), RM); }, f[2]);
    });

    // paint order fixed once by depth: farther first (behind); milestones get a forward bias
    const BIASZ = { pond: 16, flora: 12, tree: 8, edge: 6, flock: -24, relic: -30, diya: 2, crit: -4, enemy: -100, grove: -80, temple: 0 };
    const key = function (g) { return g._z + (BIASZ[g._kind] || 0); };
    ALL.sort(function (a, b) { return key(b) - key(a); });
    ALL.forEach(function (g) { gBB.appendChild(g); });

    // process-sets: waypoints/trail furniture every frame; everything else through a depth window
    const ALWAYS = [], WIN = [];
    ALL.forEach(function (g) { (g._kind === 'temple' || g._kind === 'grove' || g._kind === 'enemy' || g._kind === 'relic' || g._kind === 'diya' || g._kind === 'edge' ? ALWAYS : WIN).push(g); });
    WIN.sort(function (a, b) { return a._z - b._z; });   // ascending z, for the window scan
    let winLo = 0, winHi = -1;

    // ambient overlays (cheap DOM layers; CSS hides them under reduced motion)
    for (let i = 0; i < 18; i++) { const f = document.createElement('div'); f.className = 'fr-fly';
      f.style.left = rnd(10, 90) + 'vw'; f.style.top = rnd(40, 86) + 'vh'; f.style.animationDelay = (-Math.random() * 5) + 's'; stage.appendChild(f); }
    const PCOL = ['#ffd9a0', '#ffcf6a', '#f0a640', '#ffe6b0', '#e8a0c0'];
    for (let i = 0; i < 10; i++) { const p = document.createElement('div'); p.className = 'fr-petal';
      const s = rnd(6, 13); p.style.width = p.style.height = s + 'px'; p.style.background = PCOL[(Math.random() * PCOL.length) | 0];
      p.style.borderRadius = '60% 0 60% 0'; p.style.left = rnd(0, 100) + 'vw';
      p.style.animationDuration = rnd(10, 20) + 's'; p.style.animationDelay = (-Math.random() * 14) + 's'; stage.appendChild(p); }
    for (let i = 0; i < 10; i++) { const m = document.createElement('div'); m.className = 'fr-mote';
      m.style.left = rnd(34, 66) + 'vw'; m.style.top = rnd(24, 44) + 'vh';
      m.style.animationDuration = rnd(5, 10) + 's'; m.style.animationDelay = (-Math.random() * 6) + 's'; stage.appendChild(m); }
    for (let i = 0; i < 3; i++) { const l = document.createElement('div'); l.className = 'fr-lantern';
      const s = rnd(11, 20);
      l.style.left = rnd(32, 68) + 'vw'; l.style.top = rnd(50, 66) + 'vh';
      l.style.animationDuration = rnd(16, 28) + 's'; l.style.animationDelay = (-Math.random() * 18) + 's';
      l.innerHTML = '<svg width="' + (s * 1.7).toFixed(0) + '" height="' + (s * 2).toFixed(0) + '" viewBox="-14 -16 28 34">' +
        '<ellipse cx="0" cy="-2" rx="13" ry="13" fill="#ffb84a" opacity="0.26"/><path d="M-5,-7 Q0,-9 5,-7 L6,6 Q0,8 -6,6 Z" fill="#ffd37a" opacity="0.95"/>' +
        '<circle cx="0" cy="-1" r="2.6" fill="#fff3cf"/></svg>';
      stage.appendChild(l); }

    /* ---------------- per-frame projection ---------------- */
    function placeG(g) {
      const d = g._z + g._oz - camZ, kind = g._kind;
      const far = kind === 'tree' ? FAR_TREE : kind === 'flora' ? FAR_FLORA : FAR_CRIT;
      const always = kind === 'temple' || kind === 'grove' || kind === 'enemy' || kind === 'relic' || kind === 'diya' || kind === 'edge';
      if (d < NEAR || (d > far && !always) || d > Z_TEMPLE + 40) { if (g._shown !== false) { g.style.display = 'none'; g._shown = false; } return; }
      const k = FOC / d;
      let scale = REF_D / d; const cap = SCALE_CAP[kind]; if (cap && scale > cap) scale = cap;
      const sx = W / 2 + (g._x + g._ox - camX) * k;
      let liftPx = g._lift * k; if (kind === 'temple') liftPx = Math.min(liftPx, 185);
      const sy = HZ + CAM_H * k - liftPx;
      if (g._shown !== true) { g.style.display = ''; g._shown = true; }
      if (kind === 'tree') {
        const full = d < LOD_FULL;
        if (full) ensureBuilt(g);
        const lod = full ? 1 : 0;
        if (g._lod !== lod) { g._art.style.display = full ? '' : 'none'; g._lite.style.display = full ? 'none' : ''; g._lod = lod; }
      } else if (!g._built) ensureBuilt(g);
      g.setAttribute('transform', 'translate(' + sx.toFixed(1) + ',' + sy.toFixed(1) + ') scale(' + scale.toFixed(3) + ')');
      // opacity: trail furniture, waypoints and diyas never fade; trees fade only in their last 15%;
      // flora/fauna thin out near their cull distance. Nothing on the path itself is ever see-through.
      let op = 1;
      if (kind === 'tree') op = clamp((far - d) / (far * 0.15));
      else if (kind === 'flora') op = clamp((far - d) / (far * 0.25));
      else if (kind === 'crit' || kind === 'pond' || kind === 'flock') op = clamp((far - d) / (far * 0.3));
      if (g._op !== op) { g.setAttribute('opacity', op.toFixed(2)); g._op = op; }
    }

    // lit frontier: z up to which the trail has been walked (driven by progressPct)
    let litZ = 0;
    function applyProgress(cfgNow) {
      litZ = DIYA_Z0 + (cfgNow.progressPct / 100) * (DIYA_Z1 - DIYA_Z0);
      if (ACTIVE < 0) litZ = DIYA_Z1 + 100;
      diyas.forEach(function (g) {
        const lit = g._z <= litZ;
        if (g._litNow !== lit) { g._litNow = lit; ensureBuilt(g); g._art._lit.style.display = lit ? '' : 'none'; g._art._unlit.style.display = lit ? 'none' : ''; }
      });
      const p = cfgNow.progressPct / 100;
      if (templeGlow) templeGlow.setAttribute('opacity', (0.12 + 0.75 * p).toFixed(2));
      horizon.style.setProperty('filter', 'brightness(' + (0.85 + 0.6 * p).toFixed(2) + ')');
    }

    function drawRays() {
      const cx = W / 2, top = HZ - H * 0.04; let s = '';
      for (let i = -3; i <= 3; i++) {
        const apex = cx + i * 9, spread = i * 85;
        s += '<polygon points="' + (apex - 18) + ',' + top + ' ' + (spread + cx - 120) + ',' + H + ' ' + (spread + cx + 120) + ',' + H + ' ' + (apex + 18) + ',' + top + '" fill="url(#rayG)"/>';
      }
      gRays.innerHTML = s;
    }
    function drawMist() {
      let s = '';
      for (let i = 0; i < 4; i++) {
        const y = HZ + 10 + i * 34, w = W * (0.3 + i * 0.08), x = (i % 2 ? W * 0.36 : W * 0.64);
        s += '<ellipse cx="' + x + '" cy="' + y + '" rx="' + w + '" ry="36" fill="url(#frMistWarm)" opacity="0.45">' +
          (RM ? '' : '<animate attributeName="cx" values="' + x + ';' + (x + (i % 2 ? 40 : -40)) + ';' + x + '" dur="' + (26 + i * 6) + 's" repeatCount="indefinite"/>') + '</ellipse>';
      }
      gMist.innerHTML = s;
    }

    // the trail: ONE opaque warm ribbon from the camera to the temple's foot. The walked part is a
    // touch brighter gold; ahead stays the same warm earth — no translucency, no hue change.
    function drawRoad() {
      const steps = 44, zN = camZ + NEAR, zF = Z_TEMPLE - 20;
      const L = [], R = [], Cc = []; let splitAt = steps;
      for (let i = 0; i <= steps; i++) {
        const t = Math.pow(i / steps, 1.8), z = zN + (zF - zN) * t, d = z - camZ, k = FOC / d;
        const cx = W / 2 + (pathX(z) - camX) * k, cy = HZ + CAM_H * k, hw = Math.max(0.8, ROAD_HW * k);
        Cc.push(cx.toFixed(1) + ',' + cy.toFixed(1)); L.push((cx - hw).toFixed(1) + ',' + cy.toFixed(1)); R.push((cx + hw).toFixed(1) + ',' + cy.toFixed(1));
        if (z >= litZ && i < splitAt) splitAt = i;
      }
      const poly = function (a, b) { return a.join(' ') + ' ' + b.slice().reverse().join(' '); };
      gRoad.innerHTML =
        '<polygon points="' + poly(L, R) + '" fill="#c8963f"/>' +
        '<polygon points="' + poly(L.slice(0, splitAt + 1), R.slice(0, splitAt + 1)) + '" fill="#d9a647"/>' +
        '<polyline points="' + L.join(' ') + '" fill="none" stroke="#f0c46a" stroke-width="2"/>' +
        '<polyline points="' + R.join(' ') + '" fill="none" stroke="#f0c46a" stroke-width="2"/>' +
        '<polyline points="' + Cc.join(' ') + '" fill="none" stroke="#ffe3a0" stroke-width="2" stroke-dasharray="5 9"/>';
    }

    function render() {
      camX = pathX(camZ);
      drawRoad();
      // depth window over WIN (ascending z): everything between camera and the farthest cull
      const lo = lowerBound(WIN, camZ + NEAR - 60), hi = lowerBound(WIN, camZ + FAR_TREE + 60) - 1;
      for (let i = winLo; i <= winHi; i++) if ((i < lo || i > hi) && WIN[i]._shown !== false) { WIN[i].style.display = 'none'; WIN[i]._shown = false; }
      for (let i = lo; i <= hi; i++) placeG(WIN[i]);
      winLo = lo; winHi = hi;
      for (let i = 0; i < ALWAYS.length; i++) placeG(ALWAYS[i]);
      const prog = camZ / CAM_STOP;
      hint.style.opacity = prog > 0.9 ? 0 : 0.9;
      arrive.classList.toggle('show', prog > 0.965);
    }
    function lowerBound(arr, z) {
      let a = 0, b = arr.length;
      while (a < b) { const m = (a + b) >> 1; if (arr[m]._z + arr[m]._oz < z) a = m + 1; else b = m; }
      return a;
    }

    function resize() {
      W = stage.clientWidth || container.clientWidth || innerWidth;
      H = stage.clientHeight || container.clientHeight || innerHeight;
      HZ = H * 0.30; FOC = H * 0.92;
      world.setAttribute('viewBox', '0 0 ' + W + ' ' + H); world.setAttribute('width', W); world.setAttribute('height', H);
      gGround.setAttribute('x', 0); gGround.setAttribute('y', HZ); gGround.setAttribute('width', W); gGround.setAttribute('height', H - HZ + 2);
      moon.style.width = moon.style.height = (H * 0.17) + 'px';
      moon.style.top = (HZ - H * 0.23) + 'px';
      drawRays(); drawMist();
    }

    /* ---- camera: eased target-follow; scroll UP walks forward ---- */
    const LEAD = 160, EASE = 0.16, WHEEL_K = 0.00022, STEP = 0.085, SETTLE_BAND = 0.045;
    const ANCHOR_Z = nodes.map(function (n) { return n._z; }).concat(enemyPts.map(function (e) { return e.z; })).concat(crocPt ? [crocPt.z] : []).sort(function (a, b) { return a - b; });
    const ANCHORS = [];
    ANCHOR_Z.forEach(function (z) { const p = clamp((z - LEAD) / CAM_STOP); if (!ANCHORS.length || Math.abs(p - ANCHORS[ANCHORS.length - 1]) > 0.02) ANCHORS.push(p); });
    const startP = function () { return ACTIVE >= 0 ? clamp(Math.max(0, activeZ - LEAD) / CAM_STOP) : 1; };
    let curP = startP(), targetP = curP, raf = null, settleTimer = null, dead = false;
    function kick() { if (!raf && !dead) raf = requestAnimationFrame(loop); }
    function loop() {
      if (RM) curP = targetP; else curP += (targetP - curP) * EASE;
      if (Math.abs(targetP - curP) < 0.0004) { curP = targetP; camZ = curP * CAM_STOP; render(); raf = null; return; }
      camZ = curP * CAM_STOP; render();
      raf = requestAnimationFrame(loop);
    }
    function settle() {
      let b = -1, bd = 1e9;
      for (let i = 0; i < ANCHORS.length; i++) { const dd = Math.abs(ANCHORS[i] - targetP); if (dd < bd) { bd = dd; b = i; } }
      if (b >= 0 && bd < SETTLE_BAND && targetP > 0.001 && targetP < 0.999) { targetP = ANCHORS[b]; kick(); }
    }
    function onWheel(e) {
      e.preventDefault();
      targetP = clamp(targetP + (-e.deltaY) * WHEEL_K);
      clearTimeout(settleTimer); settleTimer = setTimeout(settle, 170);
      kick();
    }
    function onKey(e) {
      if (!stage.isConnected || !stage.offsetParent) return;
      const tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (e.target && e.target.isContentEditable)) return;
      if (e.key === 'ArrowUp' || e.key === 'PageUp') { targetP = clamp(targetP + STEP); kick(); e.preventDefault(); }
      if (e.key === 'ArrowDown' || e.key === 'PageDown') { targetP = clamp(targetP - STEP); kick(); e.preventDefault(); }
    }
    stage.addEventListener('wheel', onWheel, { passive: false });
    global.addEventListener('keydown', onKey);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(function () { resize(); render(); }) : null;
    if (ro) ro.observe(stage); else global.addEventListener('resize', resize);

    /* ---- fauna loop: bounded set of nearby wanderers, one RAF, paused when hidden ---- */
    let fRaf = null, lastT = 0, nearSet = [], nearAt = 0;
    function fTick(now) {
      if (dead) return;
      fRaf = requestAnimationFrame(fTick);
      if (document.hidden) { lastT = now; return; }
      const dt = Math.min(0.1, (now - (lastT || now)) / 1000); lastT = now;
      if (now - nearAt > 400) {   // re-pick the closest visible wanderers a few times a second
        nearAt = now;
        nearSet = FAUNA.filter(function (g) { const d = g._z - camZ; return d > NEAR && d < 800; })
          .sort(function (a, b) { return a._z - b._z; }).slice(0, MAX_ANIMATED);
      }
      for (let i = 0; i < nearSet.length; i++) { stepFauna(nearSet[i], dt, now); placeG(nearSet[i]); }
    }
    if (!RM && FAUNA.length) fRaf = requestAnimationFrame(fTick);

    /* ---- go ---- */
    resize();
    applyProgress(cfg);
    camZ = curP * CAM_STOP;
    render();

    const sig = N + '|' + enemyPts.length + '|' + (crocPt ? 1 : 0) + '|' + ACTIVE + '|' + GR.map(function (g) { return g.state; }).join(',');

    S = {
      container: container, stage: stage, cfg: cfg, sig: sig, counts: { trees: treeCount, fauna: critCount, animated: FAUNA.length, billboards: ALL.length },
      update: function (next) {
        const nc = normalize(next);
        const nFirstActive = nc.groves.findIndex(function (g) { return g.state === 'active'; });
        const nActive = nFirstActive >= 0 ? nFirstActive : nc.groves.findIndex(function (g) { return g.state !== 'done'; });
        const nsig = nc.groves.length + '|' + enemyPts.length + '|' + (crocPt ? 1 : 0) + '|' + nActive + '|' + nc.groves.map(function (g) { return g.state; }).join(',');
        const structural = nc.groves.length !== N || nc.groves.some(function (g, i) { return g.name !== GR[i].name; });
        if (structural || nActive !== ACTIVE) {   // trail layout changes: rebuild once
          const c = container; destroy(); mount(c, next); return;
        }
        nc.groves.forEach(function (g, i) {
          if (g.state !== GR[i].state || g.pct !== GR[i].pct) {
            GR[i].state = g.state; GR[i].pct = g.pct;
            const b = nodes[i]; b._art.textContent = ''; b._draw(b._art);
          }
        });
        S.cfg = nc; applyProgress(nc); render();
        targetP = startP(); kick();
      },
      destroy: function () {
        dead = true;
        if (raf) cancelAnimationFrame(raf);
        if (fRaf) cancelAnimationFrame(fRaf);
        clearTimeout(settleTimer);
        stage.removeEventListener('wheel', onWheel);
        global.removeEventListener('keydown', onKey);
        if (ro) ro.disconnect(); else global.removeEventListener('resize', resize);
        if (stage.parentNode) stage.parentNode.removeChild(stage);   // drops the SMIL with the nodes
      },
      // test hook: jump the camera to 0..1 along the trail
      _seek: function (p) { curP = targetP = clamp(p); camZ = curP * CAM_STOP; render(); },
    };
  }

  function injectCss() {
    if (document.getElementById('fr-style')) return;
    const st = document.createElement('style'); st.id = 'fr-style'; st.textContent = CSS;
    document.head.appendChild(st);
  }
  function update(data) { if (S && S.update) S.update(data); }
  function destroy() {
    if (!S) return;
    if (S.fallbackEl && S.fallbackEl.parentNode) S.fallbackEl.parentNode.removeChild(S.fallbackEl);
    if (S.destroy) S.destroy();
    S = null;
  }

  global.ForestRoad = { mount: mount, update: update, destroy: destroy,
    _debug: function () { return S && S.counts; }, _seek: function (p) { if (S && S._seek) S._seek(p); } };
})(window);
