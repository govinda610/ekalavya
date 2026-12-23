---
name: practice-decks
description: "Make flashcard and quiz decks (flip cards, multiple choice, predict-the-output, fill-in) that look beautiful in the Canvas and feed the learner's spaced-repetition reviews (\"Missed it\" schedules a review). Read it whenever the learner wants cards, a quiz, a self-test, revision or a check of what they just learned."
---

# Practice decks

A deck is an HTML artifact (write it to `/workspace/artifacts/<pillar>/<topic>-deck.html`). Read the
`visual-design` skill first: the kit, tokens and floor it describes are all loaded for you.

## What makes a good deck

- 5 to 10 items. One idea per item, tested from a different angle each time (recall, apply, spot the
  bug, predict, compare). Never the same question reworded.
- Questions come from THIS learner: their code, their mistakes from this chat, the concepts they are
  learning now, their résumé when it is relevant.
- Mix formats: a deck of only flip cards gets passive. Predict-the-output is the strongest for code.
- Every answer side teaches in one or two sentences: the why, not just the what.
- Verify every code answer with `run_python` before you write it into the deck. A wrong answer key
  destroys trust.
- Free-form is fine: these are building blocks. Add a small inline SVG, a diagram, a code panel, a
  title that sets the scene. Keep the floor from `visual-design`.

## Linking items to reviews (important)

Put `data-concept="<exact curriculum concept>"` on every item: the concept's exact name from the
learner's curriculum (the same names `grade(curriculum_concept=...)` takes). Look them up first with a
read-only query, which runs without asking the learner:
run_bash with the command `sqlite3 -readonly eklavya.db "SELECT concept FROM curriculum WHERE pillar LIKE '%Python%'"`
(`suggest_focus` also lists the concepts that already have review cards). When the learner answers:
- "Missed it", a wrong choice, or a wrong prediction schedules a review of that concept;
- "Got it" or a right answer counts only on a review that is already due.
An item without `data-concept`, or with a name not in the curriculum, schedules nothing. Several items
may share one concept; that is still one review card. Tell the learner that misses go to their reviews.

## The pieces

Wrap items in `.ek-deck`; each item is a `.ek-deck__item`. The kit shows one item at a time with
progress, Back/Next, arrow keys and an end summary listing the concepts that went to reviews.

### Flip card (self-rated)

```html
<div class="ek-deck__item" data-concept="Dictionaries and hashing">
  <div class="ek-card" data-ek-flip>
    <div class="ek-card__face ek-card__face--front">
      <div class="ek-card__q">Why can a list not be a dictionary key?</div>
      <div class="ek-card__hint">Tap or press Space to turn over</div>
    </div>
    <div class="ek-card__face ek-card__face--back">
      <div class="ek-card__a">Keys must be hashable, and a list is mutable: its hash could change after
        it is stored, so the dict could never find it again. Use a tuple.</div>
    </div>
  </div>
  <div class="ek-rate">
    <button class="ek-btn" data-ek-rate="missed">Missed it</button>
    <button class="ek-btn ek-btn--primary" data-ek-rate="got">Got it</button>
  </div>
</div>
```
The rating buttons stay hidden until the card is turned. Code can sit on either face in
`<pre><code class="language-python">`.

### Multiple choice

```html
<div class="ek-deck__item" data-concept="Sorting with key functions">
  <h3 class="ek-q">Which call ranks by score, highest first, ties by name?</h3>
  <div class="ek-choices">
    <button class="ek-choice"><span class="ek-choice__key">A</span><span><code>sorted(s, key=lambda x: (x[1], x[0]), reverse=True)</code></span></button>
    <button class="ek-choice" data-correct><span class="ek-choice__key">B</span><span><code>sorted(s, key=lambda x: (-x[1], x[0]))</code></span></button>
    <button class="ek-choice"><span class="ek-choice__key">C</span><span><code>sorted(s, key=lambda x: x[1])</code></span></button>
  </div>
  <div class="ek-reveal"><div><p class="ek-callout">A reverses the names too, so ties come out Z→A. Negating only
    the score flips one direction and keeps names A→Z.</p></div></div>
</div>
```
Make the wrong options plausible: each one a real misconception, explained in the reveal.

### Predict the output / fill in

```html
<div class="ek-deck__item" data-concept="Lists: mutability and copying">
  <h3 class="ek-q">What does this print?</h3>
  <pre><code class="language-python">a = [[1], [2]]
c = a[:]
a[0].append(9)
print(c[0])</code></pre>
  <div class="ek-predict" data-ek-predict data-expected="[1, 9]||[1,9]">
    <input class="ek-input" placeholder="Type the output" aria-label="Your prediction">
    <div class="ek-row"><button class="ek-btn ek-btn--primary" data-ek-check>Check</button><span class="ek-verdict" aria-live="polite"></span></div>
  </div>
  <div class="ek-reveal"><div><p>A slice copies the outer list only; both lists hold the same inner lists.</p></div></div>
</div>
```
`data-expected` takes alternatives separated by `||`; spacing, case and quote style are forgiven.

## A deck page, whole

```html
<!doctype html><html><head><title>Hashing and dictionaries: 8 cards</title></head><body>
<main class="ek-page">
  <h1>Hashing and dictionaries</h1>
  <p class="ek-lede">Eight questions from today's session. Misses go to your reviews.</p>
  <section class="ek-deck"> …items… </section>
</main></body></html>
```

Then, in chat, one sentence: what the deck covers and that misses come back in their reviews. Do not
also ask the same questions in chat.
