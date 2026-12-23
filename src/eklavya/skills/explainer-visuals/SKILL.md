---
name: explainer-visuals
description: "Build step-by-step walkthroughs and animated explanations as HTML artifacts (how an algorithm moves, how a data structure changes, how code executes line by line). Read it before writing any HTML visual that has steps, motion or a Back/Next control. For a plain chart or a 2D/3D maths scene, a ```scene block may be simpler."
---

# Explainer visuals

Read the `visual-design` skill first: the kit, tokens and floor it describes are already loaded.
Write the file to `/workspace/artifacts/<pillar>/<clear-name>.html`; it opens in the Canvas.

## The shape that works

1. A title that names the idea, and one line that says what to watch ("Watch where `dev` ends up").
2. The stage: the thing itself, drawn big. Data as objects the eye can follow (a row per element,
   boxes for array cells, nodes and arrows for a graph, a call stack as a column).
3. The code beside or above it, with the line that is running lit up.
4. A caption under the stage: one or two sentences for THIS step only.
5. Back / Next (the kit's `EK.stepper`) with arrow keys. 3 to 8 steps.

Nothing else: no second list restating the steps, no essay after the visual. The takeaway, if any,
is one `.ek-callout--warm` line at the end.

## Motion is the explanation

Things that change must MOVE, not jump, so the eye sees cause and effect:
- Reordering (sorting, a heap, a queue): give each element `data-key` and call
  `EK.reorder(container, newKeysInOrder)`; elements glide from old to new place.
- A value changing: update the text, then pulse it once (`el.animate([{background:'rgba(247,217,138,.35)'},{background:'transparent'}],{duration:700})`).
- A pointer or index moving: one absolutely positioned marker whose `transform: translateX(...)` you
  set per step (it has `transition: transform var(--ek-d3) var(--ek-ease)`).
- Something new appearing: fade and lift in over `--ek-d2`; never everything at once.
- Highlight what matters in this step with `.ek-glow`, and dim the rest (`opacity:.45`).

## Template to start from (change anything)

```html
<!doctype html><html><head><title>rank_students: one sort, two rules</title>
<style>
  .list{display:grid;gap:8px;margin:0;padding:0;list-style:none}
  .rowi{display:grid;grid-template-columns:5.5rem 1fr 3rem minmax(0,9rem);gap:12px;align-items:center;
        padding:8px 12px;border-radius:10px;background:var(--ek-surface);border:1px solid var(--ek-line-soft)}
  .bar{height:10px;border-radius:5px;background:linear-gradient(90deg,var(--ek-teal-deep),var(--ek-teal));
       transform-origin:left;transition:transform var(--ek-d3) var(--ek-ease)}
  .key{font-family:var(--ek-f-mono);font-size:14px;color:var(--ek-gold-bright);opacity:0;
       transition:opacity var(--ek-d2) var(--ek-ease)}
  .show-keys .key{opacity:1}
  .grid2{display:grid;gap:var(--ek-s4);grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr))}
</style></head><body>
<main class="ek-page">
  <h1>One sort, two rules</h1>
  <p class="ek-lede">Highest score first, ties by name. Step through and watch where <code>dev</code> lands.</p>
  <div class="grid2">
    <pre id="code"><code class="language-python">ranked = sorted(students,
                key=lambda s: (-s[1], s[0]))</code></pre>
    <div class="ek-stage"><ol class="list" id="list"></ol></div>
  </div>
  <p class="ek-caption" id="cap" aria-live="polite"></p>
  <div id="ctl"></div>
</main>
<script>
const S = [["kabir",82],["aru",91],["dev",82],["meera",95]];
const list = document.getElementById('list');
for (const [n, sc] of S) {
  const li = document.createElement('li'); li.className = 'rowi'; li.dataset.key = n;
  li.innerHTML = `<b>${n}</b><div class="bar" style="transform:scaleX(${sc/100})"></div><span>${sc}</span><span class="key">(${-sc}, "${n}")</span>`;
  list.appendChild(li);
}
const steps = [
  {cap: "The original list. Nothing is compared yet.", order: ["kabir","aru","dev","meera"]},
  {cap: "sorted() calls the key once per student. Each gets a tuple; the students themselves are never compared.", keys: true, order: ["kabir","aru","dev","meera"], lines:[2]},
  {cap: "Tuples compare left to right. -95 < -91 < -82, so the highest score comes first.", keys: true, order: ["meera","aru","kabir","dev"], lines:[1,2]},
  {cap: "kabir and dev tie at -82, so the names decide: \"dev\" < \"kabir\".", keys: true, order: ["meera","aru","dev","kabir"], focus: ["dev","kabir"]},
];
EK.stepper({count: steps.length, root: document.getElementById('ctl'), onStep(i) {
  const st = steps[i];
  list.classList.toggle('show-keys', !!st.keys);
  EK.reorder(list, st.order);
  list.querySelectorAll('.rowi').forEach(r => r.classList.toggle('ek-glow', (st.focus||[]).includes(r.dataset.key)));
  EK.highlightLines(document.getElementById('code'), st.lines || []);
  EK.caption(document.getElementById('cap'), st.cap);
}});
</script></body></html>
```

## Check before you hand it over

- Run every piece of code you show with `run_python`; captions must match what Python really does.
- Internals Python does not expose (a dict's slot table, memory layout, the C structs): model the
  algorithm in a few lines of plain Python from the documented rule (e.g. CPython's probe
  `i = (5*i + 1 + perturb) & mask`), run the model, and label the visual "a model of CPython's
  dict". Never read process memory (ctypes, `id()` arithmetic, C headers): it crashes, depends on
  the build, and teaches nothing extra. A visual should take a couple of minutes, not ten.
- Show empty states in words ("empty"), not sentinel values like `-1`, unless the sentinel is the point.
- Step through it in your head: does each step change exactly one thing, and does it move?
- Would it still make sense with the sound off and no chat beside it? The caption carries the words.
