# Vendored libraries (pinned, no CDN, no build step)

| Library | Version | Licence | Files |
|---|---|---|---|
| manim-web | 0.41.0 | MIT | `manim-web.browser.js`, `rolldown-runtime-*.js`, `LICENSE-manim-web` |
| three.js (bundled core) | 0.186.1 | MIT | `three.core-*.js`, `LICENSE-three` |
| KaTeX | 0.16.11 | MIT | served from `/static/katex/` (shared with the app); `LICENSE-katex` |

Only the files the browser bundle imports eagerly are kept. The package's lazy chunks
(MathJax 12 MB, jspdf, lottie, html2canvas, loaders, post-processing, muxers) are not shipped; the
engine never triggers them (maths is rendered by KaTeX in the DOM, not MathTex).
manim-web is used only for 3D scenes and is loaded on demand.
