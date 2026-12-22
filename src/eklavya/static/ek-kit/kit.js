/* Ekalavya artifact kit: behaviour for tutor-made pages. Everything is opt-in through classes
   and data attributes, so an artifact can use one piece or none:

   data-ek-flip                    on a .ek-card: click / Enter / Space turns it over
   data-ek-rate="got|missed"       a button inside anything carrying data-concept: reports the
                                   self-rating ("Missed it" schedules a review of that concept)
   .ek-choices + .ek-choice        multiple choice; mark the right one(s) with data-correct
   [data-ek-predict]               an .ek-input plus a check button; data-expected="..." (one or
                                   more answers separated by "||"); whitespace and quotes forgiven
   .ek-reveal                      opened by the kit after an answer (or by EK.reveal(el))
   .ek-deck > .ek-deck__item       one item at a time, progress pips, arrow keys, an end summary

   JS helpers: EK.result(concept, correct, prompt), EK.reorder(container, keys),
   EK.stepper({count, onStep, root}), EK.highlightLines(pre, [lines]), EK.toast(text).
   Results leave the sandboxed frame only as a postMessage to the Ekalavya page around it. */
(function(){
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var EK = window.EK = window.EK || {};

  function post(msg){ try{ msg.source = 'ek-kit'; parent.postMessage(msg, '*'); }catch(e){} }

  // ---------- results ----------
  var sent = {};
  EK.result = function(concept, correct, prompt){
    concept = (concept || '').trim(); if(!concept) return;
    var key = concept + '|' + (prompt || '');
    if(sent[key]) return; sent[key] = true;   // one result per question per page load
    post({type: 'result', concept: concept, correct: !!correct, prompt: (prompt || '').slice(0, 300)});
  };
  window.addEventListener('message', function(e){
    var d = e.data || {};
    if(e.source === parent && d.source === 'ekalavya' && d.type === 'result-ack' && d.note) EK.toast(d.note);
  });

  EK.toast = function(text){
    var t = document.querySelector('.ek-toast');
    if(!t){ t = document.createElement('div'); t.className = 'ek-toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = text; t.classList.add('is-on');
    clearTimeout(t._h); t._h = setTimeout(function(){ t.classList.remove('is-on'); }, 2600);
  };

  function conceptOf(el){ var h = el.closest('[data-concept]'); return h ? h.getAttribute('data-concept') : ''; }
  function promptOf(el){
    var h = el.closest('.ek-deck__item, .ek-card, [data-concept]'); if(!h) return '';
    var q = h.querySelector('.ek-card__q, h2, h3, .ek-q'); return (q ? q.textContent : '').trim();
  }
  EK.reveal = function(el){ if(el) el.classList.add('is-open'); };
  function revealNear(el){
    var scope = el.closest('.ek-deck__item, [data-concept], .ek-panel') || document.body;
    scope.querySelectorAll('.ek-reveal').forEach(EK.reveal);
  }

  // ---------- flashcards ----------
  function flip(card){
    card.classList.toggle('is-flipped');
    var item = card.closest('.ek-deck__item, [data-concept]');
    if(item && card.classList.contains('is-flipped')){
      var rate = item.querySelector('.ek-rate'); if(rate) rate.hidden = false;
    }
  }

  // ---------- decks ----------
  var decks = [];
  function Deck(root){
    this.root = root; this.items = [].slice.call(root.querySelectorAll(':scope > .ek-deck__item'));
    this.i = 0; this.results = [];
    if(!this.items.length) return;
    var top = document.createElement('div'); top.className = 'ek-deck__top';
    this.pips = document.createElement('div'); this.pips.className = 'ek-deck__pips'; this.pips.setAttribute('aria-hidden', 'true');
    this.count = document.createElement('div'); this.count.className = 'ek-deck__count';
    var self = this;
    this.items.forEach(function(){ var p = document.createElement('span'); p.className = 'ek-deck__pip'; self.pips.appendChild(p); });
    top.appendChild(this.pips); top.appendChild(this.count); root.insertBefore(top, root.firstChild);
    var nav = document.createElement('div'); nav.className = 'ek-deck__nav';
    this.back = btn('Back', 'ek-btn ek-btn--quiet'); this.next = btn('Next', 'ek-btn');
    this.back.onclick = function(){ self.go(self.i - 1); }; this.next.onclick = function(){ self.go(self.i + 1); };
    nav.appendChild(this.back); nav.appendChild(this.next); root.appendChild(nav); this.nav = nav;
    this.items.forEach(function(it){ var r = it.querySelector('.ek-rate'); if(r && it.querySelector('.ek-card')) r.hidden = true; });
    this.show(0);
  }
  function btn(label, cls){ var b = document.createElement('button'); b.type = 'button'; b.className = cls; b.textContent = label; return b; }
  Deck.prototype.show = function(i){
    var self = this;
    this.items.forEach(function(it, k){ it.classList.toggle('is-now', k === i); });
    [].forEach.call(this.pips.children, function(p, k){ p.classList.toggle('is-now', k === i); });
    this.count.textContent = (i + 1) + ' of ' + this.items.length;
    this.back.disabled = i === 0;
    this.next.textContent = i === this.items.length - 1 ? 'Finish' : 'Next';
    this.i = i;
    var f = this.items[i].querySelector('.ek-card, .ek-choice, .ek-input'); if(f && document.activeElement && document.activeElement !== document.body) f.focus({preventScroll: true});
  };
  Deck.prototype.go = function(i){
    if(i < 0) return;
    if(i >= this.items.length){ this.finish(); return; }
    var cur = this.items[this.i], self = this;
    if(reduce){ this.show(i); return; }
    cur.classList.add('is-leaving');
    setTimeout(function(){ cur.classList.remove('is-leaving'); self.show(i); }, 200);
  };
  Deck.prototype.mark = function(item, correct, concept){
    var k = this.items.indexOf(item); if(k < 0) return;
    this.results[k] = {correct: correct, concept: concept};
    var p = this.pips.children[k]; if(p){ p.classList.toggle('is-right', correct); p.classList.toggle('is-wrong', !correct); }
  };
  Deck.prototype.finish = function(){
    var done = this.results.filter(Boolean), right = done.filter(function(r){ return r.correct; }).length;
    var missed = []; done.forEach(function(r){ if(!r.correct && r.concept && missed.indexOf(r.concept) < 0) missed.push(r.concept); });
    this.items.forEach(function(it){ it.classList.remove('is-now'); });
    this.nav.hidden = true;
    var s = document.createElement('div'); s.className = 'ek-summary';
    s.innerHTML = "<div class='ek-summary__score'></div><p class='ek-lede' style='margin:12px auto 0'></p>";
    s.querySelector('.ek-summary__score').textContent = right + ' / ' + this.items.length;
    s.querySelector('p').textContent = missed.length
      ? 'The ones you missed are now in your reviews, so they come back when you are about to forget them.'
      : (done.length ? 'Clean. Nothing new added to your reviews.' : 'Done.');
    if(missed.length){
      var ul = document.createElement('ul'); ul.className = 'ek-summary__list';
      missed.forEach(function(m){ var li = document.createElement('li'); li.textContent = m; ul.appendChild(li); });
      s.appendChild(ul);
    }
    var again = btn('Go through it again', 'ek-btn'); again.style.marginTop = '22px';
    var self = this; again.onclick = function(){ s.remove(); self.nav.hidden = false; self.show(0); };
    s.appendChild(again);
    this.root.appendChild(s);
  };
  function deckOf(el){ for(var k = 0; k < decks.length; k++){ if(decks[k].root.contains(el)) return decks[k]; } return null; }
  function record(el, correct){
    var concept = conceptOf(el), item = el.closest('.ek-deck__item');
    EK.result(concept, correct, promptOf(el));
    var d = deckOf(el); if(d && item) d.mark(item, correct, concept);
  }

  // ---------- multiple choice ----------
  function choose(choice){
    var list = choice.closest('.ek-choices'); if(!list || list.classList.contains('is-done')) return;
    list.classList.add('is-done');
    var right = choice.hasAttribute('data-correct');
    list.querySelectorAll('.ek-choice').forEach(function(c){
      if(c.hasAttribute('data-correct')) c.classList.add('is-right');
      else if(c === choice) c.classList.add('is-wrong');
      else c.classList.add('is-dim');
      c.setAttribute('aria-disabled', 'true');
    });
    record(choice, right); revealNear(choice);
  }

  // ---------- predict the output / fill in ----------
  function norm(s){ return String(s || '').trim().replace(/\s+/g, ' ').replace(/["']/g, "'").toLowerCase(); }
  function check(box){
    var inp = box.querySelector('.ek-input'); if(!inp || box.dataset.done) return;
    var want = (box.getAttribute('data-expected') || '').split('||').map(norm);
    var ok = want.indexOf(norm(inp.value)) >= 0;
    box.dataset.done = '1'; inp.readOnly = true;
    box.querySelectorAll('[data-ek-check]').forEach(function(b){ b.disabled = true; });
    inp.classList.add(ok ? 'is-right' : 'is-wrong');
    var v = box.querySelector('.ek-verdict');
    if(v){
      v.classList.add(ok ? 'is-right' : 'is-wrong');
      var first = (box.getAttribute('data-expected') || '').split('||')[0].trim();
      v.textContent = ok ? 'Right.' : 'Not quite.';
      if(!ok && first){ var c = document.createElement('code'); c.textContent = first; v.appendChild(document.createTextNode(' It prints ')); v.appendChild(c); }
    }
    record(box, ok); revealNear(box);
  }

  // ---------- motion helpers ----------
  // FLIP: reorder children (each with data-key) to `keys`, animating them from where they were.
  EK.reorder = function(container, keys){
    var kids = [].slice.call(container.children), first = new Map();
    kids.forEach(function(k){ first.set(k, k.getBoundingClientRect()); });
    keys.forEach(function(key){ var n = container.querySelector(':scope > [data-key="' + key + '"]'); if(n) container.appendChild(n); });
    if(reduce) return;
    kids.forEach(function(k){
      var a = first.get(k), b = k.getBoundingClientRect(), dx = a.left - b.left, dy = a.top - b.top;
      if(dx || dy) k.animate([{transform: 'translate(' + dx + 'px,' + dy + 'px)'}, {transform: 'none'}],
                             {duration: 520, easing: 'cubic-bezier(.22,1,.36,1)'});
    });
  };
  // A Back / Next walkthrough: onStep(i) draws step i. Arrow keys work too.
  EK.stepper = function(opts){
    var root = opts.root || document.body, n = opts.count, i = 0;
    var bar = document.createElement('div'); bar.className = 'ek-stepper';
    var back = btn('Back', 'ek-btn ek-btn--quiet'), next = btn('Next step', 'ek-btn ek-btn--primary');
    var cnt = document.createElement('span'); cnt.className = 'ek-stepper__count';
    bar.appendChild(back); bar.appendChild(next); bar.appendChild(cnt); root.appendChild(bar);
    function draw(){ back.disabled = i === 0; next.disabled = i === n - 1; cnt.textContent = 'Step ' + (i + 1) + ' of ' + n; opts.onStep(i); }
    back.onclick = function(){ if(i > 0){ i--; draw(); } };
    next.onclick = function(){ if(i < n - 1){ i++; draw(); } };
    document.addEventListener('keydown', function(e){
      if(e.target.closest && e.target.closest('input,textarea')) return;
      if(e.key === 'ArrowRight') next.onclick(); else if(e.key === 'ArrowLeft') back.onclick();
    });
    draw();
    return {go: function(k){ i = Math.max(0, Math.min(n - 1, k)); draw(); }};
  };
  // Wrap each line of a highlighted <pre><code> so steps can light up lines: EK.highlightLines(pre, [2,3]).
  EK.highlightLines = function(pre, lines){
    var code = pre.querySelector('code') || pre;
    if(window.hljs && !code.dataset.highlighted && !code.classList.contains('nohighlight')){ try{ window.hljs.highlightElement(code); }catch(e){} }
    if(!code.dataset.lined){
      code.innerHTML = code.innerHTML.split('\n').map(function(l){ return "<span class='ek-code-line'>" + (l || ' ') + '</span>'; }).join('');
      code.dataset.lined = '1';
    }
    [].forEach.call(code.children, function(s, k){ s.classList.toggle('is-on', lines.indexOf(k + 1) >= 0); });
  };
  EK.caption = function(el, text){ el.textContent = text; el.classList.remove('is-new'); void el.offsetWidth; el.classList.add('is-new'); };

  // ---------- wiring ----------
  document.addEventListener('click', function(e){
    var t = e.target;
    var rate = t.closest('[data-ek-rate]');
    if(rate){
      var correct = rate.getAttribute('data-ek-rate') === 'got';
      var wrap = rate.closest('.ek-rate') || rate.parentNode;
      wrap.querySelectorAll('[data-ek-rate]').forEach(function(b){ b.disabled = true; });
      rate.classList.add(correct ? 'ek-btn--right' : 'ek-btn--wrong');
      record(rate, correct);
      var d = deckOf(rate); if(d) setTimeout(function(){ d.go(d.i + 1); }, 420);
      return;
    }
    var card = t.closest('[data-ek-flip]'); if(card){ flip(card); return; }
    var choice = t.closest('.ek-choice'); if(choice){ choose(choice); return; }
    var go = t.closest('[data-ek-check]'); if(go){ check(go.closest('[data-ek-predict]')); return; }
  });
  document.addEventListener('keydown', function(e){
    var t = e.target;
    if((e.key === 'Enter' || e.key === ' ') && t.matches && t.matches('[data-ek-flip]')){ e.preventDefault(); flip(t); return; }
    if((e.key === 'Enter' || e.key === ' ') && t.matches && t.matches('.ek-choice') && t.tagName !== 'BUTTON'){ e.preventDefault(); choose(t); return; }
    if(e.key === 'Enter' && t.matches && t.matches('[data-ek-predict] .ek-input')){ e.preventDefault(); check(t.closest('[data-ek-predict]')); return; }
    if(t.closest && t.closest('input,textarea')) return;
    var d = decks[0]; if(!d) return;
    if(e.key === 'ArrowRight') d.go(d.i + 1); else if(e.key === 'ArrowLeft') d.go(d.i - 1);
  });

  // Highlight-to-ask: a selection inside the artifact is offered to the page around it.
  var selTimer;
  document.addEventListener('selectionchange', function(){
    clearTimeout(selTimer);
    selTimer = setTimeout(function(){
      var s = window.getSelection(), txt = (s && s.toString() || '').trim();
      if(!txt || txt.length < 2){ post({type: 'select', text: ''}); return; }
      var r = s.getRangeAt(0).getBoundingClientRect();
      post({type: 'select', text: txt.slice(0, 1200), rect: {left: r.left, top: r.top, width: r.width, height: r.height}});
    }, 180);
  });

  function mount(){
    document.querySelectorAll('.ek-card[data-ek-flip]').forEach(function(c){
      if(!c.hasAttribute('tabindex')) c.setAttribute('tabindex', '0');
      c.setAttribute('role', 'button');
      if(!c.querySelector('.ek-card__inner')){   // allow the short form: two faces directly inside
        var inner = document.createElement('div'); inner.className = 'ek-card__inner';
        while(c.firstChild) inner.appendChild(c.firstChild); c.appendChild(inner);
      }
    });
    document.querySelectorAll('.ek-choice').forEach(function(c, k){
      if(c.tagName !== 'BUTTON' && !c.hasAttribute('tabindex')){ c.setAttribute('tabindex', '0'); c.setAttribute('role', 'button'); }
    });
    document.querySelectorAll('.ek-deck').forEach(function(r){ if(!r.dataset.mounted){ r.dataset.mounted = '1'; decks.push(new Deck(r)); } });
    if(window.hljs){
      document.querySelectorAll('pre code').forEach(function(c){ if(!c.dataset.highlighted && !c.classList.contains('nohighlight')){ try{ window.hljs.highlightElement(c); }catch(e){} } });
    }
  }
  EK.mount = mount;
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
})();
