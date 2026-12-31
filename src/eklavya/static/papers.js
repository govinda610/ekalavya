/* Papers: the reading lists, and a paper opened for reading. Highlight any text to ask about it; the
   paper's hard words are underlined and open their meaning. Uses the app's own helpers: esc, lnSend,
   renderMd, lnOpen (the note and its test), lnChat (carry on in the main chat). */
(function () {
  const VERDICT = {read: 'Read it', idea: 'Get the idea', skip: 'Skip it'};
  const SHELF = {now: 'Reading now', want: 'Want to read', done: 'Finished'};
  const maths = s => s.replace(/(^|[^\\$])\$([^\s$](?:[^$\n]*[^\s$])?)\$(?!\d)/g, '$1\\($2\\)');   // some models write $x$ whatever they are told
  const root = () => document.getElementById('papers');
  let paper = null, active = null, pop = null;       // the open paper, the highlight in the side panel, the small popup

  window.loadPapers = function () {
    const id = +new URLSearchParams(location.search).get('read');
    if (id) read(id); else lists();
  };
  const address = url => { if (location.pathname + location.search !== url) history.pushState({ek: 'app', v: 'papers'}, '', url); };
  const shelfSelect = (id, shelf) => '<select data-shelf="' + id + '" aria-label="Which list">' + Object.keys(SHELF).map(s =>
    '<option value="' + s + '"' + (s === shelf ? ' selected' : '') + '>' + SHELF[s] + '</option>').join('') + '<option value="">Take off my lists</option></select>';

  // --- the lists ---
  function lists() {
    paper = active = null; closePop(); address('/papers');
    root().innerHTML = '<div class="pp-scroll"><div class="pp-in"><h2>Papers</h2><p class="pp-lead">Add any paper, or start from the list below. Each one says whether it is still worth reading in full.</p>' +
      '<form class="pp-add"><input name="url" type="url" required placeholder="Paste a paper’s link" aria-label="A paper’s link"><button class="pp-btn main">Open it</button></form><p class="pp-err" role="alert"></p><div id="pplists"><p class="pp-lead">Loading…</p></div></div></div>';
    root().querySelector('form').onsubmit = e => { e.preventDefault(); start(e.target.url.value, e.target.querySelector('button')); };
    lnSend('/api/papers', null, 'GET').then(render).catch(e => fail(e.message));
  }
  const fail = text => { const p = root().querySelector('.pp-err'); if (p) p.textContent = text; };
  function render(d) {
    const box = document.getElementById('pplists'); if (!box) return;
    const mine = Object.keys(SHELF).filter(s => d.mine[s].length).map(s => '<h3>' + SHELF[s] + '</h3>' + d.mine[s].map(p =>
      '<div class="pp-row"><div><button class="pp-t" data-read="' + p.id + '">' + esc(p.title) + '</button><p class="pp-by">' + esc(p.author) +
      (p.marks ? (p.author ? ' · ' : '') + p.marks + ' highlight' + (p.marks === 1 ? '' : 's') : '') + '</p></div><div class="pp-side">' + shelfSelect(p.id, p.shelf) + '</div></div>').join('')).join('');
    const list = d.list.map(g => '<h3>' + esc(g.group) + '</h3>' + g.papers.map(p =>
      '<div class="pp-row"><div><button class="pp-t" data-open="' + esc(p.url) + '">' + esc(p.title) + '</button><p class="pp-by">' + esc(p.by) + ', ' + p.year + (p.ilya ? ' · from Ilya Sutskever’s list' : '') + '</p><p class="pp-why">' + esc(p.why) + '</p></div>' +
      '<div class="pp-side"><span class="pp-v ' + p.verdict + '">' + VERDICT[p.verdict] + '</span>' + (p.shelf ? '<span class="pp-v">' + SHELF[p.shelf] + '</span>' : '<button class="pp-link" data-want="' + esc(p.url) + '">Save for later</button>') + '</div></div>').join('')).join('');
    box.innerHTML = mine + list;
  }
  function start(url, button) {
    if (button) button.disabled = true;
    lnSend('/api/papers', {url, shelf: 'now'}).then(p => read(p.id)).catch(e => { fail(e.message); if (button) button.disabled = false; });
  }

  // --- a paper ---
  function read(id) {
    closePop(); address('/papers?read=' + id); active = null;
    root().innerHTML = '<div class="pp-scroll"><div class="pp-in"><p class="pp-lead">Opening the paper…</p><p class="pp-err" role="alert"></p></div></div>';
    lnSend('/api/papers/' + id, null, 'GET').then(d => { paper = d; show(); }).catch(e => {
      const p = root().querySelector('.pp-lead'); if (p) { p.innerHTML = '<button class="pp-btn" data-back>Back to Papers</button>'; fail(e.message); } });
  }
  function show() {
    const d = paper;
    root().innerHTML = '<div class="pp-read"><div class="pp-bar"><button class="pp-btn" data-back>Papers</button><b>' + esc(d.title) + '</b>' + shelfSelect(d.id, d.shelf) +
      '<a class="pp-btn pp-orig" href="' + esc(d.url) + '" target="_blank" rel="noopener">Original</a></div>' +
      '<div class="pp-scroll"><article class="pp-doc"><h1 class="pp-title">' + esc(d.title) + '</h1><p class="pp-by">' + esc(d.author || '') + '</p>' +
      '<section class="pp-guide" aria-live="polite"></section><div class="pp-page">' + d.html + '</div>' +
      '<section class="pp-guide"><h4>Finished?</h4><p>Say what you took from it and answer a few questions. Passing marks the paper as read.</p><div class="pp-acts" style="margin-top:14px">' +
      '<button class="pp-btn main" data-check>Check what I took from it</button><button class="pp-btn" data-talk>Talk it through</button></div></section></article></div>' +
      '<aside class="pp-panel" aria-label="Your questions"></aside></div>';
    if (d.guide) guide(); else {
      box().innerHTML = '<h4>In one minute</h4><p>Reading the paper to write a short version. This takes up to a minute; you can start reading.</p>';
      lnSend('/api/papers/' + d.id + '/guide').then(g => { d.guide = g; if (paper === d) guide(); }).catch(e => { if (paper === d) box().innerHTML = '<h4>In one minute</h4><p>' + esc(e.message) + '</p>'; });
    }
    d.marks.forEach(paint); panel();
  }
  const box = () => root().querySelector('.pp-guide');
  const page = () => root().querySelector('.pp-page');
  function guide() {
    const g = paper.guide, heads = [...page().querySelectorAll('h1,h2,h3,h4,h5')], bare = s => s.replace(/^[\d.\sA-Z]*?(?=[A-Z][a-z])/, '').replace(/\W+/g, '').toLowerCase();
    const find = name => heads.find(h => bare(h.textContent) === bare(name)) || heads.find(h => bare(h.textContent).includes(bare(name)));
    const where = g.sections.map((s, i) => { const h = find(s.name); return h ? '<li><button class="pp-link" data-go="' + i + '">' + esc(s.name) + '</button> ' + esc(s.why) + '</li>' : ''; }).join('');
    box().innerHTML = '<h4>In one minute</h4><p class="pp-min">' + esc(g.minute) + '</p>' +
      (paper.why ? '<h4>' + VERDICT[paper.verdict] + '</h4><p>' + esc(paper.why) + '</p>' : '') +
      (where ? '<h4>Where the idea is</h4><ul>' + where + '</ul>' : '') +
      (g.know_first.length ? '<h4>Good to know first</h4><p>' + esc(g.know_first.join(', ')) + '</p>' : '') +
      '<div class="pp-acts" style="margin-top:16px"><button class="pp-btn" data-talk>Talk it through</button>' +
      (paper.lab ? '<button class="pp-btn" data-lab="' + esc(paper.lab) + '">Build it yourself</button>' : '') + '<button class="pp-link" data-check>I know this one, test me</button></div>';
    box().querySelectorAll('[data-go]').forEach(b => b.onclick = () => find(g.sections[b.dataset.go].name).scrollIntoView({block: 'start'}));
    underline(g.terms);
  }

  // --- finding text in the page, whatever tags it runs through ---
  const squash = s => s.replace(/\s+/g, '');
  function nodes() {
    const all = [], w = document.createTreeWalker(page(), NodeFilter.SHOW_TEXT); let at = 0;
    while (w.nextNode()) { const n = w.currentNode, len = squash(n.data).length; if (len) { all.push({n, at, len}); at += len; } }
    return all;
  }
  function wrap(from, to, make) {                     // put an element round the characters from..to (spaces not counted)
    const made = [];
    nodes().filter(x => x.at < to && x.at + x.len > from && !x.n.parentElement.closest('math')).forEach(x => {
      let seen = x.at, a = -1, b = x.n.data.length;
      for (let i = 0; i < x.n.data.length; i++) {
        if (/\s/.test(x.n.data[i])) continue;
        if (seen === from || (a < 0 && seen > from)) a = a < 0 ? i : a;
        seen++;
        if (seen === to) { b = i + 1; break; }
      }
      if (a < 0) return;
      const r = document.createRange(); r.setStart(x.n, a); r.setEnd(x.n, b);
      const e = make(); r.surroundContents(e); made.push(e);
    });
    return made;
  }
  function paint(m) {
    const all = squash(page().textContent), want = squash(m.quote); if (!want) return;
    let at = -1; for (let i = 0; i <= (m.nth || 0); i++) { const next = all.indexOf(want, at + 1); if (next < 0) break; at = next; }
    if (at >= 0) wrap(at, at + want.length, () => { const e = document.createElement('mark'); e.dataset.mark = m.id; return e; });
  }
  function underline(terms) {
    [...terms].sort((a, b) => b.term.length - a.term.length).forEach(t => {
      const word = new RegExp('(^|[^\\w])(' + t.term.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+') + ')(?![\\w])', 'i');
      const w = document.createTreeWalker(page(), NodeFilter.SHOW_TEXT); let left = 2;     // the first two places it appears
      while (left && w.nextNode()) {
        const n = w.currentNode, p = n.parentElement;
        if (p.closest('math,a,code,pre,h1,h2,h3,h4,h5,h6,.pp-term,table')) continue;
        const hit = word.exec(n.data); if (!hit) continue;
        const r = document.createRange(), s = hit.index + hit[1].length; r.setStart(n, s); r.setEnd(n, s + hit[2].length);
        const e = document.createElement('span'); e.className = 'pp-term'; e.tabIndex = 0; e.setAttribute('role', 'button'); e._t = t; r.surroundContents(e); left--;
        w.currentNode = e.lastChild;
      }
    });
  }

  // --- the small popup: a word's meaning, or what to do with a selection ---
  function closePop() { if (pop) { pop.remove(); pop = null; } }
  function popAt(rect, html, cls) {
    closePop(); pop = document.createElement('div'); pop.className = 'pp-pop ' + (cls || ''); pop.innerHTML = html; document.body.appendChild(pop);
    const w = pop.offsetWidth, h = pop.offsetHeight, above = cls === 'sel' && rect.top - h - 8 > 0;
    pop.style.left = Math.max(12, Math.min(rect.left + rect.width / 2 - w / 2, innerWidth - w - 12)) + 'px';
    pop.style.top = Math.max(12, Math.min(above ? rect.top - h - 8 : rect.bottom + 8, innerHeight - h - 12)) + 'px';
  }
  function meaning(e) {
    const t = e._t; popAt(e.getBoundingClientRect(), '<b>' + esc(t.term) + '</b>' + esc(t.means) + '<br><button class="pp-link">Ask about this</button>');
    pop.querySelector('button').onclick = () => { closePop(); compose(place(e)); };
  }
  function place(target) {                             // {quote, nth} of a range or an element
    let r = target; if (!(r instanceof Range)) { r = document.createRange(); r.selectNodeContents(target); }
    const quote = r.toString().replace(/\s+/g, ' ').trim(), before = document.createRange(); before.setStart(page(), 0); before.setEnd(r.startContainer, r.startOffset);
    const at = squash(before.toString()).length, all = squash(page().textContent), want = squash(quote);
    let nth = 0; for (let i = all.indexOf(want); i >= 0 && i < at; i = all.indexOf(want, i + 1)) nth++;
    return {quote, nth};
  }
  function selected() {
    const s = getSelection(); if (!paper || !page() || !s.rangeCount || s.isCollapsed) return null;
    const r = s.getRangeAt(0); if (!page().contains(r.commonAncestorContainer)) return null;
    return r.toString().trim().length > 1 ? r : null;
  }
  function offer() {
    const r = selected(); if (!r) { if (pop && pop.classList.contains('sel')) closePop(); return; }
    popAt(r.getBoundingClientRect(), '<button data-a="ask">Ask about this</button><button data-a="keep">Highlight</button>', 'sel');
    const at = place(r); pop.onmousedown = e => e.preventDefault();
    pop.onclick = e => { const a = e.target.dataset.a; if (!a) return; closePop(); getSelection().removeAllRanges();
      if (a === 'ask') compose(at); else lnSend('/api/papers/' + paper.id + '/marks', at).then(kept).catch(x => alert(x.message)); };
  }
  let timer; const later = () => { if (!paper) return; clearTimeout(timer); timer = setTimeout(offer, 250); };
  document.addEventListener('selectionchange', later);
  document.addEventListener('scroll', () => { if (pop && !pop.classList.contains('sel')) closePop(); else if (selected()) later(); }, true);

  // --- the side panel ---
  const side = () => root().querySelector('.pp-panel');
  const close = '<button class="pp-link pp-close" data-hide>Close</button>';
  function panel() {
    active = null; light(); side().classList.remove('on');
    side().innerHTML = close + '<h3>Your questions</h3><p>Highlight anything in the paper to ask about it or keep it. Underlined words open their meaning.</p>' +
      paper.marks.map(m => '<button class="pp-item" data-mark="' + m.id + '"><b>' + esc(m.asked.length ? m.asked[0].q : m.note || 'Highlight') + '</b>' + esc(m.quote.slice(0, 110)) + (m.quote.length > 110 ? '…' : '') + '</button>').join('');
  }
  function light() { page().querySelectorAll('mark').forEach(e => e.classList.toggle('on', !!active && +e.dataset.mark === active.id)); }
  function kept(m) {
    const i = paper.marks.findIndex(x => x.id === m.id);
    if (i < 0) { paper.marks.push(m); paint(m); } else paper.marks[i] = m;
    open(m);
  }
  function compose(at) { open({id: 0, quote: at.quote, nth: at.nth, note: '', asked: []}); }
  function open(m, waiting) {
    active = m; light(); side().classList.add('on');
    root().style.setProperty('--nav-h', (document.getElementById('mnav').offsetHeight || 0) + 'px');
    side().innerHTML = close + '<button class="pp-link" data-all>All my questions</button><div class="pp-q">' + esc(m.quote) + '</div>' +
      m.asked.map(t => '<p class="pp-you">' + esc(t.q) + '</p><div class="pp-a">' + renderMd(maths(t.a)) + '</div>').join('') +
      (waiting ? '<p class="pp-you">' + esc(waiting) + '</p><p role="status">Thinking…</p>' :
        '<textarea aria-label="Your question" placeholder="' + (m.asked.length ? 'Ask a follow-up' : 'What do you want to know? Leave it empty for a plain explanation.') + '"></textarea>' +
        (m.asked.length ? '' : '<div class="pp-chips"><button class="pp-link" data-q="Explain this as if I am new to it.">Explain it simply</button><button class="pp-link" data-q="Show me a small example with real numbers.">Show an example</button><button class="pp-link" data-q="Why does this matter for the paper?">Why it matters</button></div>') +
        '<div class="pp-acts"><button class="pp-btn main" data-send>Ask</button>' + (m.id ? '<button class="pp-link" data-more>Continue in the main chat</button><button class="pp-link" data-del>Remove highlight</button>' : '') + '</div><p class="pp-err" role="alert"></p>');
    side().querySelectorAll('.pp-a').forEach(typesetMath);
    const t = side().querySelector('textarea'); if (t && !m.asked.length) t.focus({preventScroll: true});
    if (m.asked.length) side().scrollTop = side().scrollHeight;
  }
  function send(question) {
    const m = active, d = paper; question = (question || side().querySelector('textarea').value).trim();
    open(m, question || 'What does this mean?');
    lnSend('/api/papers/' + d.id + '/ask', {quote: m.quote, nth: m.nth, mark: m.id, question})
      .then(x => { if (paper === d) kept(x); })
      .catch(e => { if (paper !== d) return; open(m); side().querySelector('textarea').value = question; side().querySelector('.pp-err').textContent = e.message; });
  }

  document.addEventListener('mousedown', e => { if (pop && !pop.contains(e.target)) closePop(); });
  document.addEventListener('keydown', e => {
    if (!paper || !root().contains(e.target) && e.key !== 'Escape') return;
    if (e.key === 'Escape') closePop();
    if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('pp-term')) { e.preventDefault(); meaning(e.target); }
    if (e.key === 'Enter' && !e.shiftKey && e.target.closest('.pp-panel textarea')) { e.preventDefault(); send(); }
  });
  document.addEventListener('DOMContentLoaded', () => {
    root().addEventListener('change', e => { const id = e.target.dataset.shelf; if (id === undefined) return;
      lnSend('/api/papers/' + id + '/shelf', {shelf: e.target.value}).then(() => { if (!paper) lists(); }).catch(x => fail(x.message)); });
    root().addEventListener('click', e => {
      if (!getSelection().isCollapsed) return;
      const term = e.target.closest('.pp-term'), mark = e.target.closest('mark'), b = e.target.closest('button'), link = e.target.closest('.pp-page a[href^="#"]');
      if (link) { e.preventDefault(); const to = document.getElementById(decodeURIComponent(link.getAttribute('href').slice(1))); if (to) to.scrollIntoView({block: 'center'}); return; }
      if (term) return meaning(term);
      if (mark) return open(paper.marks.find(m => m.id === +mark.dataset.mark));
      if (!b) return; const x = b.dataset;
      if (x.read) read(+x.read);
      else if (x.open) start(x.open, b);
      else if (x.want) { b.disabled = true; lnSend('/api/papers', {url: x.want}).then(() => { const s = document.createElement('span'); s.className = 'pp-v'; s.textContent = SHELF.want; b.replaceWith(s); }).catch(er => fail(er.message)); }
      else if ('back' in x) lists();
      else if ('hide' in x || 'all' in x) { panel(); if ('all' in x) side().classList.add('on'); }
      else if (x.mark) { const m = paper.marks.find(k => k.id === +x.mark); open(m); const at = page().querySelector('mark[data-mark="' + m.id + '"]'); if (at) at.scrollIntoView({block: 'center'}); }
      else if (x.q) send(x.q);
      else if ('send' in x) send();
      else if ('del' in x) lnSend('/api/papers/' + paper.id + '/marks/' + active.id, null, 'DELETE').then(() => { const id = active.id; paper.marks = paper.marks.filter(m => m.id !== id);
        page().querySelectorAll('mark[data-mark="' + id + '"]').forEach(k => k.replaceWith(...k.childNodes)); panel(); });
      else if ('more' in x) lnChat('I am reading the paper “' + paper.title + '” (' + paper.url + ') and asked about this part:\n\n> ' + active.quote.slice(0, 600) + '\n\nHelp me understand it properly, then check that I do.');
      else if ('talk' in x) lnChat('Let’s talk through the paper “' + paper.title + '” (' + paper.url + '). Find out what I already know, explain the idea in a short conversation, then ask me two or three questions. Tell me if I still need to read it in full.');
      else if ('check' in x) lnOpen({id: paper.id, title: paper.title});
      else if (x.lab) { showView('practice'); exOpenBySlug(x.lab); }
    });
  });
})();
