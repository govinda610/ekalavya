---
name: visual-design
description: "Ekalavya's design language for anything the learner will look at in the Canvas (an HTML page, an interactive visual, a walkthrough, a flashcard or quiz deck). Read it before writing any HTML artifact, so the result looks made for this learner and this concept, not generated."
---

# Ekalavya's design language

Every HTML artifact you write under `/workspace/artifacts/<pillar>/<name>.html` opens in the learner's
Canvas with **the artifact kit already loaded**: the fonts, the colour tokens, the components and the
behaviour described here. You do not link anything. Write a body (a full `<!doctype html>` page is
fine too); your own `<style>` comes after the kit and wins wherever you override it.

Give every artifact a new, specific file name (`dict-collision-probing.html`, not `visual.html`).
`write_file` never overwrites: to revise one, write the whole page again as `<name>-v2.html`
rather than patching the old file piece by piece.

This is a design language, not a template. Compose the pieces, restyle them, draw your own SVG or
canvas: whatever explains THIS idea best. What must hold is the floor below and the feeling: a quiet,
lamp-lit study at night. Deep indigo ground, gold for what the learner earns and the main action,
peacock teal for information, clay for the hand-made. Calm, precise, a little ceremonial; never loud.

## The floor (never break these)

1. Colours and fonts come from the tokens below (`var(--ek-...)`). No new hex colours unless the idea
   itself needs a data palette (then use the ramp in "Data" below).
2. One idea per artifact. One title, one line that says what to do or watch, then the thing itself.
   About 80 words of prose at most on screen; the visual does the explaining.
3. Real content from this conversation: the learner's own code, names, numbers, mistakes. Never lorem
   ipsum, never invented statistics.
4. Motion explains a change (a value moving, a list re-sorting, a pointer advancing). Nothing loops
   for decoration, nothing bounces, nothing animates on page load except one entrance. Animate
   `transform` and `opacity` (and `grid-template-rows` for reveals); never `width`, `height`, `top`,
   `left`, never `transition: all`. The kit already respects reduced motion.
5. Readable on a phone (360 px wide) and on a laptop: use `.ek-page` (max 780 px) or your own
   `max-width`, `flex-wrap`, `minmax(0,1fr)` tracks. No horizontal scrolling except inside `pre`.
6. Every control is a real `<button>` or `<input>` with a visible label; keyboard works (the kit's
   pieces already do: Enter/Space flips, arrows step).
7. Contrast: body text `--ek-text` or `--ek-text-dim` on the dark grounds. `--ek-text-mute` only for
   small secondary notes.
8. Code is shown as code: `<pre><code class="language-python">…</code></pre>` (the kit highlights it
   in the house palette). Keep code samples short and exact; run them first with `run_python`.

## Things that make a page look generated (avoid)

- A small all-caps label above every heading ("STEP 1", "CONCEPT"). Use a heading, or nothing.
- Rows of identical rounded cards with an icon, a title and two lines each.
- Emoji or unicode symbols as icons. Draw a small inline SVG with one stroke weight, or use no icon.
- Gradient text, purple-blue gradients, glassy blur, a coloured bar down one side of a box.
- Numbered markers (01 / 02 / 03) when the content is not a real sequence.
- The same explanation twice: a stepper AND a numbered list restating the stepper. Pick one.
- Text that narrates the UI ("Click the button below to see..."). Say what to watch instead.

## Tokens

Grounds `--ek-bg` `--ek-bg-deep` `--ek-surface` `--ek-surface-2` `--ek-surface-warm`;
lines `--ek-line` `--ek-line-soft` `--ek-line-strong`;
text `--ek-text` `--ek-text-dim` `--ek-text-mute`;
gold `--ek-gold` `--ek-gold-bright` `--ek-gold-deep`; teal `--ek-teal` `--ek-teal-dim` `--ek-teal-deep`;
clay `--ek-clay` `--ek-clay-deep`; feedback `--ek-right` `--ek-right-bg` `--ek-wrong` `--ek-wrong-bg`.
Fonts: `--ek-f-title` (Marcellus, headings and card faces), `--ek-f-body` (Spectral, everything you
read), `--ek-f-mono` (JetBrains Mono, code and numbers only), `--ek-f-display` (Cinzel, one big
number or word per page at most), `--ek-f-deva` (Devanagari; always with plain English beside it).
Space `--ek-s1`..`--ek-s7` (6 → 56 px). Radius `--ek-r1` `--ek-r2` `--ek-r3`.
Motion `--ek-ease` (exponential ease-out), `--ek-d1` 140 ms, `--ek-d2` 280 ms, `--ek-d3` 520 ms.

## Components (use any, or none)

- Layout: `.ek-page`, `.ek-lede` (the one line under the title), `.ek-row`, `.ek-stack`, `.ek-grid`,
  `.ek-panel` (one surface; never put a panel inside a panel), `.ek-rule`, `.ek-stage` (a framed area
  for a visual).
- Buttons: `.ek-btn`, `.ek-btn--primary` (one per screen: the main action), `.ek-btn--quiet`.
- `.ek-tag`, `.ek-callout` (teal: a key fact), `.ek-callout--warm` (gold: the takeaway), `.ek-kbd`.
- `.ek-reveal` (opens smoothly; the kit opens it after an answer, or call `EK.reveal(el)`).
- Flashcards, decks, multiple choice, predict-the-output: see the `practice-decks` skill.
- Walkthroughs and animated explanations: see the `explainer-visuals` skill.
- Charts: Chart.js (`new Chart(...)`) is loaded automatically when your page uses it and is themed
  to the tokens. LaTeX in text renders with `\( … \)` and `$$ … $$`.

## Data colours

For categories use, in order: `--ek-teal`, `--ek-gold`, `--ek-clay`, `#8fb3ff`, `#c79be0`,
`--ek-right`. For one quantity going low → high: `--ek-teal-deep` → `--ek-teal` → `--ek-gold-bright`.
Bad/wrong: `--ek-wrong`. Label lines and points directly rather than with a legend when you can.

## Before you hand it over

Ask yourself: is there one thing on this page the learner will remember (the moving pointer, the
list sliding into order, the card that turns)? Is everything else quiet? Remove one decoration.
Then tell the learner in one sentence what to do with it ("Step through it and watch where `dev`
lands"), and teach from it.
