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

  // --- the feed ---
  const TABS = [['you', 'For you'], ['mine', 'My papers'], ['classics', 'Worth reading']];
  let tab = 'you', words = '', next = 0, turn = 0, cards = [], spot = null;     // `turn`: only the latest request may draw
  const when = d => /^\d{4}$/.test(d) ? d : d ? new Date(d + 'T00:00').toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}) : '';
  const cover = p => '<span class="pp-cover"><b>' + esc(p.title) + '</b><i>' + esc(p.by || p.author || '') + '</i></span>';
  const sheet = p => p.page ? '<img src="' + esc(p.page) + '" alt="" loading="lazy" referrerpolicy="no-referrer">' : cover(p);

  function lists() {
    paper = active = null; closePop();
    const at = new URLSearchParams(location.search); tab = at.get('tab') || 'you'; words = tab === 'search' ? at.get('q') || '' : '';
    root().innerHTML = '<div class="pp-scroll"><div class="pp-in pp-feed"><div class="pp-top"><h2>Papers</h2><p class="pp-lead">New research on what you are learning, and older papers still worth your time.</p>' +
      '<form class="pp-add"><input name="q" required value="' + esc(words) + '" placeholder="Search, or paste a paper’s link" aria-label="Search papers, or paste a link"><button class="pp-btn main">Find</button></form><p class="pp-err" role="alert"></p>' +
      '<nav class="pp-tabs" aria-label="Which papers"></nav></div><div id="pplists" aria-live="polite"></div><aside class="pp-now" aria-label="Reading now"></aside></div></div>';
    root().querySelector('form').onsubmit = e => { e.preventDefault(); const q = e.target.q.value.trim();
      if (/^https?:\/\//.test(q)) start({url: q}, e.target.querySelector('button')); else { words = q; go('search'); } };
    tabs([]); load();
  }
  const fail = text => { const p = root().querySelector('.pp-err'); if (p) p.textContent = text; };
  function tabs(subjects) {
    const nav = root().querySelector('.pp-tabs'), all = TABS.concat(subjects.map(s => [s.id, s.name]));
    nav.innerHTML = all.map(([id, name]) => '<button class="pp-tab" data-tab="' + id + '"' + (id === tab ? ' aria-current="true"' : '') + '>' + esc(name) + '</button>').join('');
    const on = nav.querySelector('[aria-current]'); if (on) nav.scrollLeft = on.offsetLeft - nav.offsetLeft - 60;
  }
  function go(to) {
    tab = to; if (to !== 'search') { words = ''; root().querySelector('form').q.value = ''; }
    address('/papers' + (to === 'you' ? '' : '?tab=' + to + (words ? '&q=' + encodeURIComponent(words) : ''))); load();
  }
  function load(more) {
    const box = document.getElementById('pplists'), mine = ++turn; fail('');
    if (!more) { root().querySelector('.pp-scroll').scrollTop = 0; next = 0; cards = []; box.innerHTML = '<p class="pp-lead">Finding papers…</p>'; root().querySelectorAll('.pp-tab').forEach(b => b.toggleAttribute('aria-current', b.dataset.tab === tab)); }
    const ask = tab === 'mine' ? {cards: [], more: false} : lnSend('/api/papers/feed?tab=' + encodeURIComponent(tab) + '&page=' + next + '&q=' + encodeURIComponent(words), null, 'GET');
    Promise.all([ask, more ? null : lnSend('/api/papers', null, 'GET')]).then(([d, my]) => {
      if (mine !== turn || !box.isConnected) return;
      if (my) { tabs(my.subjects); reading(my.mine); box.innerHTML = tab === 'mine' ? myPapers(my.mine) : ''; }
      if (tab === 'mine') return;
      box.querySelector('.pp-more')?.remove();
      const seen = new Set(cards.map(c => c.url)), fresh = d.cards.filter(c => !seen.has(c.url)), from = cards.length; cards = cards.concat(fresh);
      if (!more && tab === 'you' && !d.topics) box.insertAdjacentHTML('beforeend', '<p class="pp-lead">Choose what you are learning now in <a href="/priorities" data-prio>Priorities</a>, and this page fills with papers about it.</p>');
      box.insertAdjacentHTML('beforeend', fresh.map((c, i) => (c.group && c.group !== (cards[from + i - 1] || {}).group && tab === 'classics' ? '<h3>' + esc(c.group) + '</h3>' : '') + card(c, from + i)).join('') ||
        (more ? '' : '<p class="pp-lead">' + (tab === 'search' ? 'No papers matched that. Try fewer or more common words.' : 'No papers could be loaded just now. Try again in a minute.') + '</p>'));
      next++;
      if (d.more && fresh.length) box.insertAdjacentHTML('beforeend', '<button class="pp-btn pp-more">Show more papers</button>');
      typesetMath(box); trim(box);
      if (spot && spot.at === location.search) root().querySelector('.pp-scroll').scrollTop = spot.top;
      spot = null;
    }).catch(e => { if (mine !== turn) return; if (more) { const b = box.querySelector('.pp-more'); if (b) b.disabled = false; } else box.innerHTML = ''; fail(e.message); });
  }
  function card(c, i) {
    const read = 'data-card="' + i + '"';
    return '<article class="pp-card' + (c.figure ? ' wide' : '') + '"><button class="pp-pic' + (c.figure || c.page ? '' : ' drawn') + '" ' + read + ' tabindex="-1" aria-hidden="true">' +
      (c.figure ? '<img src="' + esc(c.figure) + '" alt="" loading="lazy" referrerpolicy="no-referrer">' : sheet(c)) + '</button><div class="pp-body">' +
      '<p class="pp-meta">' + [c.source, when(c.date)].filter(Boolean).map(esc).join(' · ') + (c.verdict ? '<span class="pp-v ' + c.verdict + '">' + VERDICT[c.verdict] + '</span>' : '') + '</p>' +
      '<button class="pp-t" ' + read + '>' + esc(c.title) + '</button><p class="pp-by">' + esc(c.by) + (c.ilya ? ' · from Ilya Sutskever’s list' : '') + '</p>' +
      (c.why.length ? '<p class="pp-for"><b>Why it is here</b> ' + c.why.map(esc).join(' · ') + '</p>' : '') +
      (c.line ? '<p class="pp-line">' + esc(c.line) + '</p>' : '') +
      (c.abstract ? '<p class="pp-abs">' + maths(esc(c.abstract)) + '</p><button class="pp-link pp-full" hidden aria-expanded="false">Read the whole abstract</button>' : '') +
      '<div class="pp-acts"><button class="pp-btn main" ' + read + '>Read it here</button>' +
      (c.shelf ? '<span class="pp-v">' + SHELF[c.shelf] + '</span>' : '<button class="pp-btn" data-want="' + i + '">Save for later</button>') +
      '<a class="pp-link" href="' + esc(c.url) + '" target="_blank" rel="noopener">Original</a>' +
      (tab === 'classics' || tab === 'search' ? '' : '<button class="pp-link" data-hide="' + i + '">Not for me</button>') + '</div></div></article>';
  }
  const trim = box => box.querySelectorAll('.pp-abs').forEach(p => { p.nextElementSibling.hidden = p.scrollHeight <= p.clientHeight + 2 && !p.classList.contains('all'); });
  const row = p => '<div class="pp-row"><button class="pp-thumb" data-read="' + p.id + '" tabindex="-1" aria-hidden="true">' + sheet(p) + '</button><div><button class="pp-t" data-read="' + p.id + '">' + esc(p.title) + '</button><p class="pp-by">' + esc(p.author) +
    (p.marks ? (p.author ? ' · ' : '') + p.marks + ' highlight' + (p.marks === 1 ? '' : 's') : '') + '</p></div><div class="pp-side">' + shelfSelect(p.id, p.shelf) + '</div></div>';
  const myPapers = mine => Object.keys(SHELF).filter(s => mine[s].length).map(s => '<h3>' + SHELF[s] + '</h3>' + mine[s].map(row).join('')).join('') ||
    '<p class="pp-lead">Nothing here yet. Save a paper from the feed, or paste a link above.</p>';
  function reading(mine) {
    const box = root().querySelector('.pp-now');
    box.innerHTML = tab === 'mine' || !mine.now.length ? '' : '<h3>Reading now</h3>' + mine.now.slice(0, 5).map(p =>
      '<button class="pp-mini" data-read="' + p.id + '"><span class="pp-thumb">' + sheet(p) + '</span><span>' + esc(p.title) + '</span></button>').join('') + '<button class="pp-link" data-tab="mine">All my papers</button>';
  }
  function hide(button, c) {
    const art = button.closest('.pp-card');
    lnSend('/api/papers/hide', {url: c.url}).then(() => {
      const note = document.createElement('p'); note.className = 'pp-gone'; note.innerHTML = 'You will not see this paper again. <button class="pp-link">Undo</button>';
      art.replaceWith(note);
      note.querySelector('button').onclick = e => { e.stopPropagation(); lnSend('/api/papers/hide', {url: c.url, hidden: false}).then(() => note.replaceWith(art)).catch(x => fail(x.message)); };
      note.querySelector('button').focus();
    }).catch(e => fail(e.message));
  }
  function start(c, button) {
    spot = {at: location.search, top: root().querySelector('.pp-scroll').scrollTop};      // Papers brings them back here
    if (button) button.disabled = true;
    lnSend('/api/papers', {url: c.url, title: c.title || '', by: c.by || '', shelf: 'now'}).then(p => read(p.id)).catch(e => { fail(e.message); if (button) button.disabled = false; });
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
      else if (x.want) { b.disabled = true; const c = cards[x.want]; lnSend('/api/papers', {url: c.url, title: c.title, by: c.by}).then(() => { const s = document.createElement('span'); s.className = 'pp-v'; s.textContent = SHELF.want; b.replaceWith(s); }).catch(er => fail(er.message)); }
      else if ('back' in x) { address('/papers' + (spot ? spot.at : '')); lists(); }
      else if (x.tab) { if (root().querySelector('.pp-tabs')) go(x.tab); }
      else if (x.card) start(cards[x.card], b);
      else if (x.hide) hide(b, cards[x.hide]);
      else if (b.classList.contains('pp-more')) { b.disabled = true; load(true); }
      else if (b.classList.contains('pp-full')) { const p = b.previousElementSibling, all = p.classList.toggle('all'); b.textContent = all ? 'Show less' : 'Read the whole abstract'; b.setAttribute('aria-expanded', all); }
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
