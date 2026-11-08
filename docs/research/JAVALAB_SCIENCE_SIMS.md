# Javalab (javalab.org) and open science-sim alternatives

Researched 2026-11-07. "V" = verified by fetching the page; "S" = search snippet only; "U" = not found / unknown.
Open assumption: "the club" is not identified in evidence, so nothing below depends on it.

## 1. What javalab.org is

- V: A personal, blog-style site of free interactive science simulations, run by Dong-Joon Lee, a Korean middle-school science teacher. Work started in 1996 as Java applets (service from 1998). Rewriting to JavaScript/HTML5 began in 2015. English version since 2018, Japanese since 2017. https://javalab.org/en/about_en/ , https://javalab.org/ko/about/
- V: About 400 sims (Korean about page, 2026; 511 claimed in 2014) across physics, chemistry, earth, astronomy, biology, math, IT. No plugin, no membership, no fee, mobile and fullscreen supported. Roughly 2.9M active users and 15M page views in 2025 (self-reported GA4).
- V: Recent additions include teacher-run classroom games with QR join and scoreboards (reaction time, satellite orbit), a video-to-multi-flash tool, and "Javalab MBL" probeware (micro:bit). https://javalab.org/en/
- V (Korean about page): "Most of the copyright for use of the material is open." No exact terms stated there.
- S: ChemEd X describes embedding a link to a Javalab sim in an LMS (e.g. alpha-particle scattering). https://www.chemedx.org/blog/keeping-simulations-simple-javalab

## 2. Licence and reuse

- U: The footer links a "Copyright policy" page (Korean/Japanese/English labels), but I could not retrieve its text. Two URL guesses 404'd. No source repository or open licence (MIT/CC) was found.
- Practical reading: linking is clearly fine. Iframe embedding and copying or porting code are NOT established. Treat as link-only plus inspiration (concepts, parameter choices), and email the operator (address in the site footer, jorland@hanmail.net per snippets) before any embedding or redistribution. Reimplementing the underlying physics ourselves is fine, since laws are not copyrightable; do not copy their code or art.
- Tech: V "written by JavaScript" (HTML5), originally Java applets. Source is served client-side as minified JS; no public repo found.

## 3. Openly licensed alternatives

| Source | Tech | Licence | Reuse verdict | Status |
|---|---|---|---|---|
| PhET (CU Boulder) | HTML5 (also legacy Java/Flash) | Sims published before 2026-03-29: CC BY 4.0 (commercial OK with attribution). Sims after that date: moving to CC BY-NC (per PhET's own post, 2026-03-30). Code on github.com/phetsims. | Iframe/link OK for non-commercial. Commercial Ekalavya use needs a check against the new terms or a PhET agreement. Pin to pre-2026-03-29 versions only if the old CC BY terms are provable. | V (old terms page https://phet.colorado.edu/en/licensing/html); new-licence details S (https://www.instagram.com/phetsims/p/DWgtxe4jU3y/); current licensing page was JS-rendered and unreadable |
| myPhysicsLab (Erik Neumann) | JS/TypeScript, canvas | Apache 2.0, source on GitHub | Best for porting or forking: free to reuse code with notice. ~50 mechanics sims (springs, pendulums, collisions, rigid-body engine). Dimensionless units. | V https://www.myphysicslab.com/ |
| Falstad | Java applets, plus JS ports (circuit sim, ripple tank etc.) | Classroom use and unmodified screenshots OK. Modification or redistribution for non-commercial use OK with credit and link. Anything else: contact author. Some third-party code restricted. | Link or non-commercial embed with credit; commercial needs permission. | V https://falstad.com/licensing.html |
| Open Source Physics / EJS(S) | Java, now JS (Web EJS) | Open source project; per-item licences vary (many CC) | Authoring tool plus a large library; check each item. | Project V (https://www.compadre.org/osp/); per-item licence S |
| oPhysics (Tom Walsh) | GeoGebra | "Non-profit educational purposes" permitted | Non-commercial only; GeoGebra itself has its own non-commercial terms. | V https://ophysics.com/ |
| Physlets (Christian) | Java applets | not checked | Legacy; skip. | U |
| CK-12 sims | largely PhET-based | not checked | Follow PhET terms. | U |

## 4. How this fits the Ekalavya scene engine

Recommendation: JSON scene templates as the primary path; iframe only as a bonus.

- Iframe embed (PhET, Falstad, Javalab): cheap and rich, but (a) licence limits above, (b) the tutor cannot read or set slider state, so no "predict, then reveal" loop or grading, (c) third-party uptime and layout. Use for "explore further" links, not core lessons.
- JSON scene templates (our own renderer): the tutor emits `{template, params, ranges, prediction_prompt}` and the engine renders the sliders, so state is observable and testable (fits the existing teach+test+anti-atrophy design). Cost: we write each template. Reduce cost by porting equations/structure from myPhysicsLab (Apache 2.0) and by using the other sims as pedagogical reference only.
- Hybrid: template registry entry may carry an optional `external_ref` URL (PhET/Javalab link) shown as "see also".

## 5. Template types to mimic (slider-driven)

Physics: projectile motion (angle, speed, gravity); pendulum and spring-mass (length/k/mass/damping, with energy bars); free fall with drag; collisions 1D/2D (masses, elasticity); incline with friction; circular orbit and Kepler (Javalab's drag-a-satellite idea); wave superposition and interference (freq, phase, slit spacing); Snell refraction and lens ray diagrams; Ohm/series-parallel circuit (V, R); simple RC; electric field of point charges; magnetic field of a current wire.
Chemistry: gas laws (P, V, T, n); titration/pH curve; reaction rate vs temperature and concentration; atomic model/Rutherford scattering; equilibrium shift (Le Chatelier).
Biology: Punnett/genetics with allele frequencies; population growth (logistic, predator-prey sliders); Hardy-Weinberg; enzyme kinetics (Michaelis-Menten).
Math/stats: Galton board and binomial/normal; geometric sequence ratio slider; function graphing with parameters; Conway's Life (Javalab has it); Fourier series partial sums.
Game/club mechanics (Javalab 2025-26): teacher-created session with QR join and scoreboard, which may be relevant to a club setting. Concept only, not code.

## 6. Open items

- Obtain Javalab's copyright policy text or ask the operator; confirm iframe permission.
- Read PhET's post-2026-03-29 licence text and decide whether Ekalavya counts as commercial.
- Confirm what "the club" is before designing multi-user/scoreboard features.
