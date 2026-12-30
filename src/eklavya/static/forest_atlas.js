/* Forest Atlas: the default Forest of Mastery map.

   Tracks (pillars) are drawn as grove cards in stages: a track sits one stage below its
   deepest prerequisite, so tracks that do not depend on each other share a stage and can be
   worked on in parallel. Gold arrows are prerequisites, dashed teal curves are cross-track
   bridges. Everything comes from GET /api/forest (the `atlas`, `bridges`, `practised_only`
   and `totals` fields). One SVG, a few hundred elements, pan/zoom by a single transform.

   API: ForestAtlas.mount(host, data, opts) · .update(data) · .select(pillar) · .fit() ·
        .locate() · .zoomBy(f) · .destroy()
   opts: {reduced, onSelect(pillar|null), onHover(pillar|null)} */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var W = 236, H = 84, GAP_X = 34, GAP_Y = 92, LOOSE_GAP = 70;
  var S = null;  // the mounted instance

  function el(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function txt(tag, attrs, s, parent) { var n = el(tag, attrs, parent); n.textContent = s; return n; }

  // "Foundations D: Calculus, from rules…" → tag "Foundations D", title "Calculus, from rules…"
  function splitName(name) {
    var m = /^(.{2,18}?):\s+(.+)$/.exec(name);
    return m ? { tag: m[1], title: m[2] } : { tag: '', title: name };
  }

  // grove → one of mastered | progress | open | locked (plus paused as an overlay)
  // share of the track the ring shows: concepts learned (level >= 2) when known, else mastered
  function ringShare(g) {
    if (!g.total) return 0;
    return (typeof g.learned === 'number' ? g.learned : g.done) / g.total;
  }

  function stateOf(g) {
    if (g.loose) return 'progress';
    if (g.status === 'blossoming' || (g.total && g.done === g.total)) return 'mastered';
    if (g.status === 'locked') return 'locked';
    if (g.done > 0 || g.practice) return 'progress';
    return 'open';
  }
  /* Every user-facing string on the map, in one place, so the atlas can be translated.
     Rule: plain English first. A Sanskrit word only ever appears as a secondary flourish
     (a tooltip or a quiet aria-hidden ornament), never as the only way to read a state. */
  var T = {
    state: { mastered: 'Mastered', progress: 'Learning', open: 'Ready to start', locked: 'Locked' },
    practised: 'Practised',
    concept: { done: 'Mastered', avail: 'Ready', lock: 'Locked' },
    priority: { now: 'Now', next: 'Next', later: 'Later', paused: 'Paused', none: 'None' },
    stage: 'Stage', startAnywhere: 'start anywhere', loose: 'Practised outside a track',
    youAreHere: 'You are here',
    meta: { left: 'left', learned: 'learned', mastered: 'mastered', rating: 'rating', reps: 'tries' },
    aria: { map: 'Forest atlas: your tracks by stage, with prerequisites and bridges',
            looseLeft: 'practised, no track map yet', conceptsLeft: 'concepts left',
            learned: 'concepts learned', priority: 'priority' },
    bridge: 'Bridge', bridgeKind: 'bridge',
    // concept mastery levels 0-5: English name first; `sa` is the Sanskrit flourish for tooltips
    level: {
      en: ['Not started', 'Student', 'Practitioner', 'Archer', 'Marksman', 'Master'],
      sa: ['', 'Śiṣya', 'Abhyāsī', 'Dhanurdhara', 'Lakṣyavedhī', 'Siddha'],
      meaning: ['', 'disciple', 'one who practises', 'bow-bearer', 'one who hits the mark', 'one who has attained'],
      title: 'Mastery level', of: 'of', sanskrit: 'Sanskrit'
    },
    legend: {
      title: 'Legend',
      mastered: 'Mastered: every concept done; the grove blossoms gold',
      progress: 'Learning: practised; the ring shows the share learned',
      open: 'Ready to start: you can begin it now',
      locked: 'Locked: needs a prerequisite first; shown in mist',
      now: 'Now priority: glows like a lamp',
      here: 'You are here: the lamp marks your current track',
      prereq: 'Prerequisite: an arrow from the track to learn first',
      bridge: 'Bridge: one exercise that links two tracks',
      levels: 'Concept mastery (in a grove\'s panel)',
      levelsHint: 'Each notch is one level. Hover a badge for its Sanskrit name.',
      hint: 'Same stage = can run in parallel. Drag to pan, pinch or Ctrl + scroll to zoom.'
    }
  };
  var STATE_WORD = T.state;

  var measureCtx = null;
  function wrap(s, font, maxW, maxLines) {
    if (!measureCtx) measureCtx = document.createElement('canvas').getContext('2d');
    measureCtx.font = font;
    var words = s.split(/\s+/), lines = [], cur = '';
    for (var i = 0; i < words.length; i++) {
      var t = cur ? cur + ' ' + words[i] : words[i];
      if (measureCtx.measureText(t).width <= maxW || !cur) { cur = t; continue; }
      lines.push(cur); cur = words[i];
      if (lines.length === maxLines) { cur = ''; break; }
    }
    if (cur) lines.push(cur);
    if (lines.length > maxLines) lines.length = maxLines;
    var used = lines.join(' ').split(/\s+/).length;
    if (used < words.length) {   // truncated: ellipsise the last line to fit
      var last = lines[lines.length - 1] + '…';
      while (measureCtx.measureText(last).width > maxW && last.length > 2) last = last.slice(0, -2) + '…';
      lines[lines.length - 1] = last;
    }
    // one word wider than the card: cut it there
    return lines.map(function (ln) {
      if (measureCtx.measureText(ln).width <= maxW) return ln;
      while (measureCtx.measureText(ln + '…').width > maxW && ln.length > 2) ln = ln.slice(0, -1);
      return ln + '…';
    });
  }

  /* ---------- layout ---------- */
  function layout(data) {
    var groves = {}, nodes = [], rows = (data.atlas && data.atlas.rows) || [];
    (data.groves || []).forEach(function (g) { groves[g.pillar] = g; });
    var loose = (data.practised_only || []).map(function (p) {
      return { pillar: p.pillar, loose: true, total: 0, done: 0, concepts: [], priority: p.priority,
               practice: p, last_practiced: p.last_practiced, status: 'loose' };
    });
    var y0 = loose.length ? H + LOOSE_GAP : 0;
    function place(list, y, stage) {
      var n = list.length, span = n * W + (n - 1) * GAP_X;
      list.forEach(function (g, i) {
        nodes.push({ g: g, x: -span / 2 + i * (W + GAP_X) + W / 2, y: y, stage: stage });
      });
      return span;
    }
    var maxSpan = 0;
    if (loose.length) maxSpan = place(loose, 0, -1);
    rows.forEach(function (r, i) {
      var list = r.map(function (p) { return groves[p]; }).filter(Boolean);
      maxSpan = Math.max(maxSpan, place(list, y0 + i * (H + GAP_Y), i));
    });
    var byP = {};
    nodes.forEach(function (n) { byP[n.g.pillar] = n; });
    var bottom = y0 + Math.max(0, rows.length - 1) * (H + GAP_Y);
    return { nodes: nodes, byP: byP, rows: rows, y0: y0, hasLoose: !!loose.length,
             box: { x: -maxSpan / 2 - 110, y: -H / 2 - 40, w: maxSpan + 140, h: bottom + H + 80 } };
  }

  /* ---------- drawing ---------- */
  function defs(svg) {
    var d = el('defs', {}, svg);
    var rg = el('radialGradient', { id: 'atl-now', cx: '50%', cy: '50%', r: '50%' }, d);
    el('stop', { offset: '0%', 'stop-color': '#f7d98a', 'stop-opacity': '.55' }, rg);
    el('stop', { offset: '55%', 'stop-color': '#e7b64b', 'stop-opacity': '.16' }, rg);
    el('stop', { offset: '100%', 'stop-color': '#e7b64b', 'stop-opacity': '0' }, rg);
    var bg = el('radialGradient', { id: 'atl-ground', cx: '50%', cy: '30%', r: '75%' }, d);
    el('stop', { offset: '0%', 'stop-color': '#18203d' }, bg);
    el('stop', { offset: '100%', 'stop-color': '#0a0d1c' }, bg);
    // night-sky vignette over the painted ground
    var vg = el('radialGradient', { id: 'atl-vignette', cx: '50%', cy: '42%', r: '72%' }, d);
    el('stop', { offset: '55%', 'stop-color': '#05070f', 'stop-opacity': '0' }, vg);
    el('stop', { offset: '100%', 'stop-color': '#05070f', 'stop-opacity': '.62' }, vg);
    // a sparse, static star-field tile (screen space: it does not move while panning)
    var sp = el('pattern', { id: 'atl-stars', width: 230, height: 190, patternUnits: 'userSpaceOnUse' }, d);
    [[18, 22, .9, .5], [96, 61, .6, .35], [171, 14, .7, .4], [207, 118, 1.1, .45], [52, 141, .6, .3],
     [133, 172, .8, .38], [149, 96, .5, .28], [11, 98, .5, .25], [83, 7, .45, .3]].forEach(function (st) {
      el('circle', { cx: st[0], cy: st[1], r: st[2], fill: '#f3e6c4', 'fill-opacity': st[3] }, sp);
    });
    // a soft band of mist behind each stage
    var mist = el('radialGradient', { id: 'atl-mist', cx: '50%', cy: '50%', r: '50%' }, d);
    el('stop', { offset: '0%', 'stop-color': '#7cc3cc', 'stop-opacity': '.075' }, mist);
    el('stop', { offset: '70%', 'stop-color': '#7cc3cc', 'stop-opacity': '.03' }, mist);
    el('stop', { offset: '100%', 'stop-color': '#7cc3cc', 'stop-opacity': '0' }, mist);
    // grove cards: lit from above, like a lamp over a manuscript page
    [['atl-c-open', '#17203f', '#0f152b'], ['atl-c-prog', '#231f36', '#15152a'],
     ['atl-c-mast', '#3d3117', '#211a0e'], ['atl-c-lock', '#121831', '#0c1022']].forEach(function (c) {
      var lg = el('linearGradient', { id: c[0], x1: '0', y1: '0', x2: '0', y2: '1' }, d);
      el('stop', { offset: '0%', 'stop-color': c[1] }, lg);
      el('stop', { offset: '100%', 'stop-color': c[2] }, lg);
    });
    var hg = el('radialGradient', { id: 'atl-here-glow', cx: '50%', cy: '50%', r: '50%' }, d);
    el('stop', { offset: '0%', 'stop-color': '#ffd37a', 'stop-opacity': '.3' }, hg);
    el('stop', { offset: '100%', 'stop-color': '#ffd37a', 'stop-opacity': '0' }, hg);
    // prerequisite arrows: a slim arrowhead at the target, fletching at the source (an archer's arrow)
    [['atl-arrow', '#c9a14e'], ['atl-arrow-hi', '#f7d98a'], ['atl-arrow-out', '#57d3ce']].forEach(function (m) {
      var mk = el('marker', { id: m[0], viewBox: '0 0 10 10', refX: '8.6', refY: '5', markerWidth: '7.5',
                              markerHeight: '7.5', orient: 'auto' }, d);
      el('path', { d: 'M0.6 1.6 L9 5 L0.6 8.4 L2.8 5z', fill: m[1] }, mk);
      var fl = el('marker', { id: m[0] + '-f', viewBox: '0 0 12 10', refX: '1', refY: '5', markerWidth: '9',
                              markerHeight: '7.5', orient: 'auto' }, d);
      el('path', { d: 'M5 5 L1.4 1.4 M5 5 L1.4 8.6 M9 5 L5.4 1.4 M9 5 L5.4 8.6', fill: 'none', stroke: m[1],
                   'stroke-width': '1.3', 'stroke-linecap': 'round', opacity: '.85' }, fl);
    });
  }

  // a small canopy of three crowns peeking over a grove card's top edge
  var CROWN = 'M14 2 a9 8 0 0 1 12 -9 a10 10 0 0 1 19 -2 a9 8 0 0 1 13 9 a5 4 0 0 1 2 2z';

  function edgePath(a, b) {
    var x1 = a.x, y1 = a.y + H / 2, x2 = b.x, y2 = b.y - H / 2 - 3;
    var dy = Math.max(40, (y2 - y1) * 0.5);
    return 'M' + x1 + ' ' + y1 + ' C' + x1 + ' ' + (y1 + dy) + ' ' + x2 + ' ' + (y2 - dy) + ' ' + x2 + ' ' + y2;
  }

  function bridgePath(a, b) {
    // leave from the facing sides and bow outward so a bridge never reads as a prerequisite
    var dir = b.x >= a.x ? 1 : -1;
    if (Math.abs(b.x - a.x) < W) dir = a.x <= 0 ? -1 : 1;   // stacked: both exit the same side
    var x1 = a.x + dir * W / 2, y1 = a.y, x2 = b.x + (Math.abs(b.x - a.x) < W ? dir : -dir) * W / 2, y2 = b.y;
    var bow = 60 + Math.min(140, Math.abs(y2 - y1) * 0.18);
    var c1x = x1 + dir * bow, c2x = x2 + (Math.abs(b.x - a.x) < W ? dir : -dir) * bow;
    return { d: 'M' + x1 + ' ' + y1 + ' C' + c1x + ' ' + y1 + ' ' + c2x + ' ' + y2 + ' ' + x2 + ' ' + y2,
             mx: (x1 + 3 * c1x + 3 * c2x + x2) / 8, my: (y1 + 3 * y1 + 3 * y2 + y2) / 8 };
  }

  var ICON = {
    check: 'M-6 0.5 L-1.8 4.6 L6 -4',
    lock: 'M-4.5 -1 h9 v7 h-9z M-2.8 -1 v-2.6 a2.8 2.8 0 0 1 5.6 0 V-1',
    pause: 'M-2.6 -4.5 v9 M2.6 -4.5 v9'
  };

  function drawNode(layer, n, data) {
    var g = n.g, st = stateOf(g), paused = g.priority === 'paused';
    var cls = 'atl-node st-' + st + (g.priority ? ' pr-' + g.priority : '') + (g.loose ? ' loose' : '') +
              (data.active === g.pillar ? ' here' : '');
    var root = el('g', { 'class': cls, transform: 'translate(' + (n.x - W / 2) + ' ' + (n.y - H / 2) + ')',
                         tabindex: '0', role: 'button', 'data-p': g.pillar }, layer);
    var hasLearned = typeof g.learned === 'number';
    var left = g.loose ? T.aria.looseLeft : (g.total - g.done) + ' of ' + g.total + ' ' + T.aria.conceptsLeft +
               (hasLearned ? ', ' + g.learned + ' ' + T.aria.learned : '');
    root.setAttribute('aria-label', g.pillar + ', ' + STATE_WORD[st] + ', ' + left +
                      (g.priority ? ', ' + T.aria.priority + ' ' + T.priority[g.priority] : ''));
    if (g.priority === 'now') el('ellipse', { 'class': 'atl-glow', cx: W / 2, cy: H / 2, rx: W * 0.86, ry: H * 1.25, fill: 'url(#atl-now)' }, root);
    // the grove's canopy, then the card (a page with an inner hairline rule)
    var crown = el('g', { 'class': 'atl-crown', 'aria-hidden': 'true', transform: 'translate(-4 0) scale(1.18)' }, root);
    el('path', { d: CROWN }, crown);
    if (st === 'mastered') [[27, -9], [40, -11], [52, -5]].forEach(function (b) {
      el('circle', { cx: b[0], cy: b[1], r: 1.9, 'class': 'atl-bloom' }, crown);
    });
    el('rect', { 'class': 'atl-card', x: 0, y: 0, width: W, height: H, rx: 12 }, root);
    el('rect', { 'class': 'atl-inner', x: 3.5, y: 3.5, width: W - 7, height: H - 7, rx: 9 }, root);
    // progress ring: arc = learned share of the track (mastered share when levels are unknown),
    // set in a dotted rosette
    var cx = 30, cy = H / 2, r = 15, C = 2 * Math.PI * r, pct = ringShare(g);
    el('circle', { 'class': 'atl-rosette', cx: cx, cy: cy, r: r + 4.6 }, root);
    el('circle', { 'class': 'atl-ring-track', cx: cx, cy: cy, r: r }, root);
    if (pct > 0) el('circle', { 'class': 'atl-ring', cx: cx, cy: cy, r: r, 'stroke-dasharray': (C * pct) + ' ' + C,
                                transform: 'rotate(-90 ' + cx + ' ' + cy + ')' }, root);
    var ig = el('g', { transform: 'translate(' + cx + ' ' + cy + ')', 'class': 'atl-ico' }, root);
    if (st === 'mastered') el('path', { d: ICON.check }, ig);
    else if (st === 'locked') el('path', { d: ICON.lock }, ig);
    else if (paused) el('path', { d: ICON.pause }, ig);
    else if (g.loose) el('circle', { r: 4, 'class': 'atl-dot' }, ig);
    else txt('text', { 'class': 'atl-pct' + (pct >= 0.995 ? ' full' : ''), y: '3.6' }, Math.round(pct * 100) + '%', ig);
    // text
    var nm = splitName(g.pillar), tx = 56, maxW = W - tx - 10;
    var word = g.loose ? T.practised : STATE_WORD[st];
    var tag = (word + (nm.tag ? ' · ' + nm.tag : '')).toUpperCase();
    if (nm.tag && wrap(tag, '600 12px "JetBrains Mono", monospace', maxW - 8, 1)[0] !== tag)
      tag = (word + ' · ' + nm.tag.replace(/^Foundations\b/, 'Fdn')).toUpperCase();
    txt('text', { 'class': 'atl-tag', x: tx, y: 20 }, tag, root);
    var lines = wrap(nm.title, '16px Marcellus, serif', maxW, 2);
    lines.forEach(function (ln, i) {
      txt('text', { 'class': 'atl-title', x: tx, y: (lines.length === 1 ? 45 : 38) + i * 18 }, ln, root);
    });
    var meta = g.loose ? T.meta.rating + ' ' + g.practice.rating + ' · ' + g.practice.reps + ' ' + T.meta.reps
             : hasLearned ? g.learned + '/' + g.total + ' ' + T.meta.learned + ' · ' + g.done + ' ' + T.meta.mastered
             : g.done + '/' + g.total + ' · ' + (g.total - g.done) + ' ' + T.meta.left;
    if (hasLearned && wrap(meta, '12px "JetBrains Mono", monospace', maxW, 1)[0] !== meta)
      meta = g.learned + '/' + g.total + ' ' + T.meta.learned;
    txt('text', { 'class': 'atl-meta', x: tx, y: H - 10 }, meta, root);
    if (g.priority) {
      var word = T.priority[g.priority].toUpperCase(), bw = word.length * 7.4 + 14;
      var b = el('g', { 'class': 'atl-badge', transform: 'translate(' + (W - bw - 8) + ' -9)' }, root);
      el('rect', { width: bw, height: 18, rx: 9 }, b);
      txt('text', { x: bw / 2, y: 12.6, 'text-anchor': 'middle' }, word, b);
    }
    return root;
  }

  function drawHere(layer, n) {
    var g = el('g', { 'class': 'atl-here', transform: 'translate(' + n.x + ' ' + (n.y - H / 2) + ')' }, layer);
    el('rect', { 'class': 'atl-here-ring', x: -W / 2 - 6, y: -6, width: W + 12, height: H + 12, rx: 16 }, g);
    // a diya (oil lamp) on the label: the light you carry through the forest
    var label = T.youAreHere.toUpperCase(), pw = label.length * 7.6 + 40;
    var p = el('g', { transform: 'translate(0 -22)' }, g);
    el('rect', { x: -pw / 2, y: -11, width: pw, height: 22, rx: 11 }, p);
    el('path', { d: 'M-5 11 L0 17 L5 11z' }, p);
    var lamp = el('g', { 'class': 'atl-diya', transform: 'translate(' + (-pw / 2 + 15) + ' 1)' }, p);
    el('path', { d: 'M-6.5 0.5 Q0 7 6.5 0.5 Q0 2.6 -6.5 0.5z' }, lamp);
    el('path', { d: 'M0 -8.5 C2.6 -5.6 2.4 -2.2 0 -0.8 C-2.4 -2.2 -2.6 -5.6 0 -8.5z' }, lamp);
    txt('text', { x: 9, y: 4.2, 'text-anchor': 'middle' }, label, p);
  }

  function render() {
    var svg = S.svg, data = S.data, L = S.L = layout(data);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    defs(svg);
    el('rect', { x: 0, y: 0, width: '100%', height: '100%', fill: 'url(#atl-ground)' }, svg);
    el('rect', { x: 0, y: 0, width: '100%', height: '100%', fill: 'url(#atl-stars)', 'class': 'atl-sky' }, svg);
    var root = S.root = el('g', { 'class': 'atl-root' }, svg);
    var gStage = el('g', { 'class': 'atl-stages' }, root);
    var gEdges = el('g', { 'class': 'atl-edges' }, root);
    var gBridges = el('g', { 'class': 'atl-bridges' }, root);
    var gNodes = el('g', { 'class': 'atl-nodes' }, root);
    var gTop = el('g', { 'class': 'atl-top' }, root);

    // stage labels + faint rules
    var lx = L.box.x + 8;
    // mist bands: one soft band behind each row of groves, fading at both ends
    var band = function (y) {
      el('ellipse', { 'class': 'atl-band', cx: L.box.x + L.box.w / 2, cy: y, rx: L.box.w * 0.56, ry: H * 0.95,
                      fill: 'url(#atl-mist)' }, gStage);
    };
    if (L.hasLoose) band(0);
    L.rows.forEach(function (r, i) { band(L.y0 + i * (H + GAP_Y)); });
    if (L.byP[data.active]) {
      var hn = L.byP[data.active];
      el('ellipse', { cx: hn.x, cy: hn.y, rx: W * 0.95, ry: H * 1.35, fill: 'url(#atl-here-glow)' }, gStage);
    }
    if (L.hasLoose) {
      txt('text', { 'class': 'atl-stage', x: lx, y: -H / 2 - 22 }, T.loose.toUpperCase(), gStage);
    }
    // each label sits just above the left end of its own row, so it stays near the cards
    var rowLeft = function (stage) {
      var xs = L.nodes.filter(function (n) { return n.stage === stage; }).map(function (n) { return n.x; });
      return xs.length ? Math.min.apply(null, xs) - W / 2 : lx;
    };
    if (L.hasLoose) gStage.lastChild.setAttribute('x', rowLeft(-1));
    L.rows.forEach(function (r, i) {
      var y = L.y0 + i * (H + GAP_Y);
      var ry = y - H / 2 - 46;
      el('line', { x1: L.box.x, x2: L.box.x + L.box.w, y1: ry, y2: ry, 'class': 'atl-rule' }, gStage);
      el('rect', { 'class': 'atl-rule-gem', x: -3.5, y: -3.5, width: 7, height: 7,
                   transform: 'translate(' + (L.box.x + L.box.w / 2) + ' ' + ry + ') rotate(45)' }, gStage);
      var lbl = el('text', { 'class': 'atl-stage', x: rowLeft(i), y: y - H / 2 - 22 }, gStage);
      txt('tspan', { 'class': 'atl-stage-n' }, T.stage + ' ' + (i + 1), lbl);
      if (i === 0) txt('tspan', {}, '  ·  ' + T.startAnywhere.toUpperCase(), lbl);
    });

    // prerequisites (drawn = transitive reduction; implied ones appear only when focused)
    var groveOf = function (p) { var n = L.byP[p]; return n && n.g; };
    ((data.atlas && data.atlas.links) || []).forEach(function (lk) {
      var a = L.byP[lk.from], b = L.byP[lk.to]; if (!a || !b) return;
      var met = stateOf(groveOf(lk.from)) === 'mastered';
      el('path', { 'class': 'atl-edge' + (lk.drawn ? '' : ' implied') + (met ? ' met' : ''),
                   d: edgePath(a, b), 'data-from': lk.from, 'data-to': lk.to, 'marker-end': 'url(#atl-arrow)',
                   'marker-start': 'url(#atl-arrow-f)' }, gEdges);
    });

    // bridges, one curve per pair of tracks
    var pairs = {};
    (data.bridges || []).forEach(function (b) {
      var k = [b.from_pillar, b.to_pillar].sort().join('\u0001');
      (pairs[k] = pairs[k] || { a: b.from_pillar, b: b.to_pillar, list: [] }).list.push(b);
    });
    S.bridgePairs = [];
    Object.keys(pairs).forEach(function (k) {
      var pr = pairs[k], a = L.byP[pr.a], b = L.byP[pr.b]; if (!a || !b) return;
      if (a.y > b.y || (a.y === b.y && a.x > b.x)) { var t = a; a = b; b = t; }
      var bp = bridgePath(a, b);
      var g = el('g', { 'class': 'atl-bridge', 'data-a': pr.a, 'data-b': pr.b, 'data-i': S.bridgePairs.length }, gBridges);
      el('path', { 'class': 'atl-bridge-glow', d: bp.d }, g);
      el('path', { 'class': 'atl-bridge-line', d: bp.d }, g);
      el('path', { 'class': 'atl-bridge-hit', d: bp.d }, g);
      var m = el('g', { 'class': 'atl-bridge-knot', transform: 'translate(' + bp.mx + ' ' + bp.my + ')' }, g);
      el('rect', { x: -6, y: -6, width: 12, height: 12, rx: 2, transform: 'rotate(45)' }, m);
      if (pr.list.length > 1) txt('text', { y: 3.6, 'text-anchor': 'middle' }, String(pr.list.length), m);
      S.bridgePairs.push(pr);
    });

    L.nodes.forEach(function (n) { n.elm = drawNode(gNodes, n, data); });
    var here = L.byP[data.active];
    if (here) drawHere(gTop, here);
    apply();
    if (S.sel) focus(S.sel, true);
  }

  /* ---------- focus / highlight ---------- */
  function focus(p, sticky) {
    var svg = S.svg;
    svg.querySelectorAll('.nb,.hl-in,.hl-out,.is-sel,.is-hover').forEach(function (e) {
      e.classList.remove('nb', 'hl-in', 'hl-out', 'is-sel', 'is-hover');
    });
    if (!p) { svg.classList.remove('focusing'); return; }
    svg.classList.add('focusing');
    var nb = {}; nb[p] = 1;
    svg.querySelectorAll('.atl-edge').forEach(function (e) {
      var mk = 'atl-arrow';
      if (e.getAttribute('data-to') === p) { e.classList.add('hl-in'); nb[e.getAttribute('data-from')] = 1; mk = 'atl-arrow-hi'; }
      else if (e.getAttribute('data-from') === p) { e.classList.add('hl-out'); nb[e.getAttribute('data-to')] = 1; mk = 'atl-arrow-out'; }
      e.setAttribute('marker-end', 'url(#' + mk + ')'); e.setAttribute('marker-start', 'url(#' + mk + '-f)');
    });
    svg.querySelectorAll('.atl-bridge').forEach(function (b) {
      var a = b.getAttribute('data-a'), c = b.getAttribute('data-b');
      if (a === p || c === p) { b.classList.add('nb'); nb[a] = nb[c] = 1; }
    });
    svg.querySelectorAll('.atl-node').forEach(function (n) {
      var q = n.getAttribute('data-p');
      if (nb[q]) n.classList.add('nb');
      if (q === p) n.classList.add(sticky ? 'is-sel' : 'is-hover');
    });
  }
  function clearHover() { if (S.sel) focus(S.sel, true); else focus(null); }

  /* ---------- view transform ---------- */
  function apply() {
    if (S.raf) return;
    S.raf = requestAnimationFrame(function () {
      S.raf = 0;
      if (S.root) S.root.setAttribute('transform', 'translate(' + S.tx.toFixed(1) + ' ' + S.ty.toFixed(1) + ') scale(' + S.k.toFixed(4) + ')');
    });
  }
  function viewSize() { var r = S.svg.getBoundingClientRect(); return { w: r.width, h: r.height }; }
  function panelInset() { return (S.opts.panelInset && S.opts.panelInset()) || 0; }
  function bottomInset() { return (S.opts.bottomInset && S.opts.bottomInset()) || 0; }
  function clampK(k) { return Math.max(0.18, Math.min(1.8, k)); }
  function clampPan() {
    var v = viewSize(), b = S.L.box, m = 80;
    var minX = m - (b.x + b.w) * S.k, maxX = v.w - m - b.x * S.k;
    var minY = m - (b.y + b.h) * S.k, maxY = v.h - m - b.y * S.k;
    S.tx = Math.min(maxX, Math.max(minX, S.tx));
    S.ty = Math.min(maxY, Math.max(minY, S.ty));
  }
  function flyTo(k, tx, ty) {
    cancelAnimationFrame(S.fly || 0);
    if (S.opts.reduced) { S.k = k; S.tx = tx; S.ty = ty; clampPan(); apply(); return; }
    var k0 = S.k, x0 = S.tx, y0 = S.ty, t0 = performance.now(), dur = 320;
    var step = function (now) {
      var t = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - t, 3);
      S.k = k0 + (k - k0) * e; S.tx = x0 + (tx - x0) * e; S.ty = y0 + (ty - y0) * e;
      if (t >= 1) clampPan();
      apply();
      if (t < 1) S.fly = requestAnimationFrame(step);
    };
    S.fly = requestAnimationFrame(step);
  }
  function centerOn(x, y, k, yFrac) {
    var v = viewSize(), w = v.w - panelInset(), h = Math.max(160, v.h - bottomInset());
    flyTo(k, w / 2 - x * k, h * (yFrac || 0.5) - y * k);
  }
  function fit() {
    var v = viewSize(), b = S.L.box, w = v.w - panelInset();
    var k = clampK(Math.min(w / b.w, v.h / b.h));
    flyTo(k, w / 2 - (b.x + b.w / 2) * k, v.h / 2 - (b.y + b.h / 2) * k);
  }
  function locate() {
    var n = S.L.byP[S.data.active] || S.L.nodes[0]; if (!n) return;
    var v = viewSize(), w = v.w - panelInset();
    var k = clampK(Math.max(S.k, Math.min(1, w / (W * 3.4))));
    centerOn(n.x, n.y, k, 0.42);
  }
  function initialView() {
    var v = viewSize(), b = S.L.box, w = v.w - panelInset();
    var n = S.L.byP[S.data.active] || S.L.nodes[0];
    var k = clampK(Math.min(1, Math.max(w < 600 ? 0.9 : 1, w / b.w)));
    S.k = k;
    S.tx = w / 2 - (b.x + b.w / 2) * k;
    if (w / b.w < k && n) S.tx = w / 2 - n.x * k;   // too wide to fit: centre the learner instead
    S.ty = n ? v.h * 0.36 - n.y * k : 40;
    clampPan(); apply();
  }
  function zoomBy(f, cx, cy) {
    var v = viewSize(); if (cx == null) { cx = (v.w - panelInset()) / 2; cy = v.h / 2; }
    var k = clampK(S.k * f); f = k / S.k;
    S.tx = cx - (cx - S.tx) * f; S.ty = cy - (cy - S.ty) * f; S.k = k;
    clampPan(); apply();
  }

  /* ---------- input ---------- */
  function wire() {
    var svg = S.svg, ptrs = {}, start = null, moved = false, pinch = null;
    function local(e) { var r = svg.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; }
    function onDown(e) {
      if (e.button !== undefined && e.button !== 0 && e.pointerType === 'mouse') return;
      cancelAnimationFrame(S.fly || 0);
      ptrs[e.pointerId] = local(e);
      var ids = Object.keys(ptrs);
      if (ids.length === 1) { start = { p: ptrs[e.pointerId], tx: S.tx, ty: S.ty, target: e.target }; moved = false; }
      if (ids.length === 2) {
        var a = ptrs[ids[0]], b = ptrs[ids[1]];
        pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: S.k, cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2, tx: S.tx, ty: S.ty };
        moved = true;
      }
    }
    function onMove(e) {
      if (!(e.pointerId in ptrs)) return;
      ptrs[e.pointerId] = local(e);
      var ids = Object.keys(ptrs);
      if (ids.length === 2 && pinch) {
        var a = ptrs[ids[0]], b = ptrs[ids[1]];
        var k = clampK(pinch.k * Math.hypot(a.x - b.x, a.y - b.y) / (pinch.d || 1)), f = k / pinch.k;
        var cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
        S.k = k; S.tx = cx - (pinch.cx - pinch.tx) * f; S.ty = cy - (pinch.cy - pinch.ty) * f;
        clampPan(); apply(); return;
      }
      if (!start) return;
      var p = ptrs[e.pointerId], dx = p.x - start.p.x, dy = p.y - start.p.y;
      if (!moved && Math.hypot(dx, dy) > 6) { moved = true; svg.classList.add('panning'); try { svg.setPointerCapture(e.pointerId); } catch (x) {} }
      if (moved) { S.tx = start.tx + dx; S.ty = start.ty + dy; clampPan(); apply(); }
    }
    function onUp(e) {
      var wasStart = start;
      delete ptrs[e.pointerId];
      if (Object.keys(ptrs).length < 2) pinch = null;
      if (Object.keys(ptrs).length === 0) {
        svg.classList.remove('panning');
        if (wasStart && !moved) tap(wasStart.target, e);
        start = null;
      }
    }
    function tap(target, e) {
      var node = target.closest && target.closest('.atl-node');
      if (node) { S.opts.onSelect && S.opts.onSelect(node.getAttribute('data-p')); hideTip(); return; }
      var br = target.closest && target.closest('.atl-bridge');
      if (br) { showTip(+br.getAttribute('data-i'), e, true); return; }
      hideTip();
    }
    function onWheel(e) {
      e.preventDefault();
      cancelAnimationFrame(S.fly || 0);
      var p = local(e);
      if (e.ctrlKey || e.metaKey) zoomBy(Math.exp(-e.deltaY * 0.0105), p.x, p.y);   // pinch or Ctrl+scroll
      else { var m = e.deltaMode === 1 ? 18 : 1; S.tx -= e.deltaX * m; S.ty -= e.deltaY * m; clampPan(); apply(); }
    }
    function onKey(e) {
      var node = e.target.closest && e.target.closest('.atl-node');
      if (node && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); S.opts.onSelect && S.opts.onSelect(node.getAttribute('data-p')); }
      else if (e.key === '+' || e.key === '=') zoomBy(1.2);
      else if (e.key === '-') zoomBy(1 / 1.2);
    }
    function onOver(e) {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      if (start && moved) return;
      var node = e.target.closest && e.target.closest('.atl-node');
      if (node) { if (node.getAttribute('data-p') !== S.sel) focus(node.getAttribute('data-p'), false); return; }
      var br = e.target.closest && e.target.closest('.atl-bridge');
      if (br) { showTip(+br.getAttribute('data-i'), e, false); return; }
    }
    function onOut(e) {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      var from = e.target.closest && (e.target.closest('.atl-node') || e.target.closest('.atl-bridge'));
      var to = e.relatedTarget && e.relatedTarget.closest && (e.relatedTarget.closest('.atl-node') || e.relatedTarget.closest('.atl-bridge'));
      if (from && from !== to) { clearHover(); if (!S.tipPinned) hideTip(); }
    }
    function onDbl(e) { var p = local(e); zoomBy(1.6, p.x, p.y); }
    function onResize() { clampPan(); apply(); }
    svg.addEventListener('pointerdown', onDown);
    svg.addEventListener('pointermove', onMove);
    svg.addEventListener('pointerup', onUp);
    svg.addEventListener('pointercancel', onUp);
    svg.addEventListener('wheel', onWheel, { passive: false });
    svg.addEventListener('keydown', onKey);
    svg.addEventListener('pointerover', onOver);
    svg.addEventListener('pointerout', onOut);
    svg.addEventListener('dblclick', onDbl);
    window.addEventListener('resize', onResize);
    S.unwire = function () { window.removeEventListener('resize', onResize); };
  }

  /* ---------- bridge tooltip ---------- */
  function showTip(i, e, pin) {
    var pr = S.bridgePairs[i], tip = S.tip; if (!pr || !tip) return;
    tip.innerHTML = '';
    var h = document.createElement('div'); h.className = 'atl-tip-h';
    h.textContent = T.bridge + ' · ' + pr.a + ' ↔ ' + pr.b; tip.appendChild(h);
    pr.list.forEach(function (b) {
      var row = document.createElement('div'); row.className = 'atl-tip-row';
      var k = document.createElement('div'); k.className = 'atl-tip-k';
      k.textContent = (b.kind || T.bridgeKind).replace(/_/g, ' ') + ': ' + b.from + ' → ' + b.to;
      var x = document.createElement('div'); x.className = 'atl-tip-x'; x.textContent = b.exercise;
      row.appendChild(k); row.appendChild(x); tip.appendChild(row);
    });
    var host = S.host.getBoundingClientRect();
    tip.style.display = 'block';
    var tw = tip.offsetWidth, th = tip.offsetHeight;
    var x = Math.min(host.width - tw - 8, Math.max(8, e.clientX - host.left + 14));
    var y = e.clientY - host.top + 16; if (y + th > host.height - 8) y = Math.max(8, e.clientY - host.top - th - 12);
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
    S.tipPinned = !!pin;
  }
  function hideTip() { if (S && S.tip) { S.tip.style.display = 'none'; S.tipPinned = false; } }

  /* ---------- HTML helpers for the panel and the legend ---------- */
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }

  // five arrow-feather notches along a shaft; the first `lv` are lit
  function notches(lv) {
    var h = '<svg class="lv-svg" viewBox="0 0 40 12" aria-hidden="true"><path class="lv-shaft" d="M1 6H39"/>';
    for (var i = 0; i < 5; i++) {
      var x = 4 + i * 7;
      h += '<path class="lv-n' + (i < lv ? ' on' : '') + '" d="M' + x + ' 1.5 L' + (x + 4) + ' 6 L' + x + ' 10.5"/>';
    }
    return h + '</svg>';
  }
  function levelTip(lv, en, sa) {
    return T.level.title + ' ' + lv + ' ' + T.level.of + ' 5: ' + en +
           (sa ? ' · ' + T.level.sanskrit + ': ' + sa + (T.level.meaning[lv] ? ' (' + T.level.meaning[lv] + ')' : '') : '');
  }
  // a concept's mastery badge, or '' when the server sent no level (today's behaviour)
  function levelBadge(c) {
    if (!c || typeof c.level !== 'number') return '';
    var lv = Math.max(0, Math.min(5, Math.round(c.level)));
    var en = c.level_en || T.level.en[lv], sa = c.level_sa || T.level.sa[lv];
    return '<span class="lv lv-' + lv + '" title="' + esc(levelTip(lv, en, sa)) + '">' + notches(lv) +
           '<span class="lv-en">' + esc(en) + '</span>' +
           (sa ? '<span class="lv-sa" lang="sa-Latn"> (' + esc(sa) + ')</span>' : '') + '</span>';
  }
  function legendHTML() {
    var L = T.legend, lv = '';
    for (var i = 1; i <= 5; i++) {
      lv += '<div class="lg-lv" title="' + esc(levelTip(i, T.level.en[i], T.level.sa[i])) + '">' + notches(i) +
            '<span><b>' + esc(T.level.en[i]) + '</b> <i lang="sa-Latn">' + esc(T.level.sa[i]) + '</i></span></div>';
    }
    var row = function (sw, text) { return '<div class="lg-row">' + sw + '<span>' + esc(text) + '</span></div>'; };
    return '<div class="lg-h">' + esc(L.title) + '</div>' +
      row('<span class="lg-sw st-mastered"></span>', L.mastered) +
      row('<span class="lg-sw st-progress"></span>', L.progress) +
      row('<span class="lg-sw st-open"></span>', L.open) +
      row('<span class="lg-sw st-locked"></span>', L.locked) +
      row('<span class="lg-sw now"></span>', L.now) +
      row('<svg viewBox="0 0 40 16" aria-hidden="true"><path class="lg-diya" d="M13.5 9.5 Q20 16 26.5 9.5 Q20 11.6 13.5 9.5z M20 0.5 C22.6 3.4 22.4 6.8 20 8.2 C17.6 6.8 17.4 3.4 20 0.5z"/></svg>', L.here) +
      row('<svg viewBox="0 0 40 12" aria-hidden="true"><path d="M3 6H33" class="lg-edge"/><path d="M5 6L2 2.5M5 6L2 9.5M9 6L6 2.5M9 6L6 9.5" class="lg-edge"/><path d="M31 2.4L38 6L31 9.6L33 6z" class="lg-tip"/></svg>', L.prereq) +
      row('<svg viewBox="0 0 40 12" aria-hidden="true"><path d="M2 6h36" class="lg-bridge-glow"/><path d="M2 6h36" class="lg-bridge"/></svg>', L.bridge) +
      '<div class="lg-sub">' + esc(L.levels) + '</div><div class="lg-lvs">' + lv + '</div>' +
      '<div class="lg-note">' + esc(L.levelsHint) + '</div>' +
      '<div class="lg-hint">' + esc(L.hint) + '</div>';
  }

  /* ---------- public ---------- */
  function mount(host, data, opts) {
    destroy();
    S = { host: host, data: data, opts: opts || {}, k: 1, tx: 0, ty: 0, sel: null };
    host.innerHTML = '';
    S.svg = el('svg', { 'class': 'atl-svg', role: 'group', 'aria-label': T.aria.map }, host);
    S.svg.setAttribute('tabindex', '-1');
    S.tip = document.createElement('div'); S.tip.className = 'atl-tip'; S.tip.setAttribute('role', 'tooltip'); host.appendChild(S.tip);
    render();
    initialView();
    wire();
    return S;
  }
  function update(data) { if (!S) return; S.data = data; render(); }
  function select(p, opts) {
    if (!S) return;
    S.sel = p || null;
    if (!p) { focus(null); return; }
    focus(p, true);
    var n = S.L.byP[p];
    if (n && !(opts && opts.noFly)) {
      var v = viewSize(), w = v.w - panelInset(), h = v.h - bottomInset(), sx = n.x * S.k + S.tx, sy = n.y * S.k + S.ty;
      var k = Math.max(S.k, w < 600 ? 0.62 : 0.72);
      if (k !== S.k || sx < W * k * 0.6 || sx > w - W * k * 0.6 || sy < H * k + 30 || sy > h - H * k - 30) centerOn(n.x, n.y, k, 0.45);
    }
  }
  function destroy() {
    if (!S) return;
    cancelAnimationFrame(S.fly || 0); cancelAnimationFrame(S.raf || 0);
    if (S.unwire) S.unwire();
    if (S.host) S.host.innerHTML = '';
    S = null;
  }
  window.ForestAtlas = {
    mount: mount, update: update, select: select, destroy: destroy,
    fit: function () { if (S) fit(); }, locate: function () { if (S) locate(); },
    zoomBy: function (f) { if (S) zoomBy(f); },
    state: function () { return S && { k: S.k, tx: S.tx, ty: S.ty, sel: S.sel, nodes: S.L.nodes.length }; },
    stateOf: stateOf, splitName: splitName,
    STRINGS: T, levelBadge: levelBadge, legendHTML: legendHTML
  };
})();
