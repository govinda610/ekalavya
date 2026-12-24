"""Draw the header pictures for Ekalavya's emails (src/eklavya/static/email/*.jpg).

Mail apps ignore custom fonts, so the title lettering is part of the picture. Each scene is an
SVG painted by Chrome at twice its size. Run: uv run python scripts/build_email_art.py
"""

import random
from pathlib import Path

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parent.parent / "src" / "eklavya" / "static"
W, H = 600, 300


def pine(x, base, h, fill, rnd):
    """One conifer silhouette with ragged tiers."""
    tiers, left, right = 7 + int(h / 22), [], []
    for i in range(tiers):
        t = (i + 1) / tiers
        y, half = base - h * (1 - t), h * 0.2 * t ** 0.85 * rnd.uniform(.85, 1.15)
        left += [(x - half, y), (x - half * .52, y - h * .012)]
        right += [(x + half * rnd.uniform(.88, 1.1), y + rnd.uniform(-1, 1)), (x + half * .5, y - h * .012)]
    pts = [(x, base - h)] + right + [(x + h * .012, base), (x + h * .012, base + 40), (x - h * .012, base + 40)] + left[::-1]
    return f'<polygon fill="{fill}" points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}"/>'


def ridge(base, amp, fill, rnd):
    pts, y = [], base
    for x in range(-20, W + 40, 30):
        y = base + rnd.uniform(-amp, amp)
        pts.append(f"{x},{y:.1f}")
    return f'<polygon fill="{fill}" points="-20,{H + 20} {" ".join(pts)} {W + 20},{H + 20}"/>'


def forest(rnd, gap=None):
    """Three depths of trees, pale and misty at the back; `gap` = (from, to) kept open."""
    out = [ridge(196, 16, "#1b2c4d", rnd)]
    for base, low, high, step, fill, mist in ((226, 46, 84, 15, "#18304a", .34), (256, 70, 128, 25, "#11243a", .24),
                                              (292, 96, 172, 44, "#0a1526", 0)):
        x = -10
        while x < W + 20:
            if not gap or not gap[0] < x < gap[1]:
                under_title = .62 if x < 330 else 1
                out.append(pine(x, base + rnd.uniform(-5, 7), rnd.uniform(low, high) * under_title, fill, rnd))
            x += step * rnd.uniform(.6, 1.35)
        out.append(f'<rect x="-10" y="{base - 6}" width="{W + 20}" height="{H - base + 20}" fill="{fill}"/>')
        if mist:
            out.append(f'<rect x="-40" y="{base - 40}" width="{W + 80}" height="54" fill="#5f9fb4" opacity="{mist}" filter="url(#mist)"/>')
    return "".join(out)


def stars(rnd, n=90):
    return "".join(f'<circle cx="{rnd.uniform(0, W):.1f}" cy="{rnd.uniform(0, 170):.1f}" r="{rnd.choice((.5, .6, .8, 1.2))}" '
                   f'fill="#f3e6c2" opacity="{rnd.uniform(.25, .9):.2f}"/>' for _ in range(n))


def moon(x, y, r):
    return (f'<circle cx="{x}" cy="{y}" r="{r * 3.4}" fill="url(#halo)"/><circle cx="{x}" cy="{y}" r="{r}" fill="url(#moon)"/>'
            f'<g fill="#d9b873" opacity=".28"><circle cx="{x - r * .3}" cy="{y - r * .2}" r="{r * .2}"/>'
            f'<circle cx="{x + r * .32}" cy="{y + r * .25}" r="{r * .27}"/><circle cx="{x + r * .1}" cy="{y - r * .52}" r="{r * .11}"/></g>')


def bow(x, y, s):
    """The app's bow, drawn back with an arrow on the string, in front of the moon."""
    return (f'<g transform="translate({x} {y}) scale({s})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M-6 -64 C-2 -58 2 -56 8 -50 C34 -26 34 26 8 50 C2 56 -2 58 -6 64" stroke="#0a1526" stroke-width="9"/>'
            '<path d="M-6 -64 C-2 -58 2 -56 8 -50 C34 -26 34 26 8 50 C2 56 -2 58 -6 64" stroke="url(#gold)" stroke-width="5.4"/>'
            '<path d="M27 -10 L27 10" stroke="#8f2318" stroke-width="8"/>'
            '<path d="M-6 -64 L-44 0 L-6 64" stroke="#8fe3df" stroke-width="1.3"/>'
            '<path d="M-44 0 L62 0" stroke="#f7d98a" stroke-width="2.6"/>'
            '<path d="M76 0 L58 -7 L62 0 L58 7 Z" fill="#fff1c4" stroke="none"/>'
            '<path d="M-44 0 l-9 -7 h15 l9 7 l-9 7 h-15 Z" fill="#d63b2a" stroke="none"/></g>')


def fire(x, y):
    return (f'<ellipse cx="{x}" cy="{y - 8}" rx="190" ry="120" fill="url(#ember)"/>'
            f'<g transform="translate({x} {y})"><path d="M-30 6 L26 -6 M-26 -6 L30 6" stroke="#3a2417" stroke-width="8" stroke-linecap="round"/>'
            '<path d="M0 -72 C10 -50 26 -40 22 -16 C19 2 -19 2 -22 -16 C-24 -32 -10 -36 -9 -50 C-4 -46 -2 -42 -2 -38 C4 -48 2 -62 0 -72Z" fill="#e2672a"/>'
            '<path d="M1 -48 C7 -34 15 -28 13 -13 C11 0 -12 0 -13 -13 C-14 -23 -5 -26 -4 -34 C0 -31 2 -40 1 -48Z" fill="#f7b84b"/>'
            '<path d="M0 -26 C4 -19 7 -15 6 -8 C5 -1 -6 -1 -6 -8 C-6 -14 -1 -18 0 -26Z" fill="#fff3c9"/></g>'
            + "".join(f'<circle cx="{x + a}" cy="{y - b}" r="{r}" fill="#f7b84b" opacity=".85"/>'
                      for a, b, r in ((-16, 92, 1.4), (12, 108, 1.1), (26, 84, 1.6), (-30, 120, .9), (4, 134, 1), (34, 132, .8))))


def trail():
    """A lit path winding from the foreground to the moon, with lanterns beside it."""
    body = "M330 312 C384 286 512 276 486 254 C466 238 410 236 424 222 C434 212 462 212 458 200"
    lamps = "".join(f'<circle cx="{x}" cy="{y}" r="{r * 6}" fill="url(#ember)"/><circle cx="{x}" cy="{y}" r="{r}" fill="#ffe9ad"/>'
                    for x, y, r in ((366, 268, 3.4), (520, 256, 2.8), (404, 232, 2.1), (474, 212, 1.6)))
    return (f'<path d="{body}" stroke="#f7d98a" opacity=".22" stroke-width="30" fill="none" filter="url(#soft)"/>'
            '<path d="M300 312 C372 284 494 274 474 256 C452 240 402 238 418 221 C430 210 456 211 455 200 L461 200 C464 212 440 214 432 224 '
            'C424 236 486 238 502 254 C524 280 412 288 372 312Z" fill="#e7c987"/>' + lamps)


def constellation():
    """The week as seven stars: a bow drawn in the sky."""
    p = [(372, 34), (432, 44), (476, 74), (488, 112), (460, 146), (420, 90), (552, 60)]
    lines = "".join(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="#8fe3df" stroke-width="1.1" opacity=".75"/>'
                    for a, b in ((p[0], p[1]), (p[1], p[2]), (p[2], p[3]), (p[3], p[4]), (p[4], p[5]), (p[5], p[0]), (p[5], p[2]), (p[2], p[6])))
    return lines + "".join(
        f'<circle cx="{x}" cy="{y}" r="17" fill="url(#ember)"/><path transform="translate({x} {y}) scale({s})" fill="#fff3c9" '
        'd="M0 -9 L1.8 -1.8 L9 0 L1.8 1.8 L0 9 L-1.8 1.8 L-9 0 L-1.8 -1.8Z"/>' for (x, y), s in zip(p, (1, .8, 1.25, .8, 1, .9, 1.35)))


DEFS = """<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1026"/><stop offset=".5" stop-color="#172650"/><stop offset=".85" stop-color="#2b5470"/></linearGradient>
<linearGradient id="dawn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#151b45"/><stop offset=".42" stop-color="#51427a"/><stop offset=".62" stop-color="#c06a5b"/><stop offset=".76" stop-color="#f3b765"/></linearGradient>
<linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fbe3a0"/><stop offset=".5" stop-color="#e7b64b"/><stop offset="1" stop-color="#a8741f"/></linearGradient>
<radialGradient id="moon" cx=".4" cy=".35"><stop offset="0" stop-color="#fffaf0"/><stop offset="1" stop-color="#f0d493"/></radialGradient>
<radialGradient id="halo"><stop offset=".2" stop-color="#f7d98a" stop-opacity=".5"/><stop offset=".5" stop-color="#7fb5c4" stop-opacity=".2"/><stop offset="1" stop-color="#7fb5c4" stop-opacity="0"/></radialGradient>
<radialGradient id="ember"><stop offset="0" stop-color="#f7a63c" stop-opacity=".62"/><stop offset=".5" stop-color="#d8662a" stop-opacity=".2"/><stop offset="1" stop-color="#d8662a" stop-opacity="0"/></radialGradient>
<filter id="mist" x="-10%" y="-80%" width="120%" height="260%"><feGaussianBlur stdDeviation="16"/></filter>
<filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter></defs>"""

SCENES = {  # name: (title lines, sky, seed, gap in the trees, behind the trees, in front of them)
    "reviews": (("Keep what", "you learned"), "sky", 7, (330, 600), moon(446, 118, 64), bow(440, 122, 1.18)),
    "quiet": (("Your place", "is kept"), "sky", 21, (380, 540), moon(548, 48, 17), fire(462, 262)),
    "path": (("Next on", "your Path"), "sky", 5, (290, 540), moon(458, 116, 46), trail()),
    "digest": (("Your week", "in the field"), "sky", 12, None, constellation(), ""),
    "welcome": (("The forest", "is open"), "dawn", 3, (350, 570), moon(460, 196, 50), bow(456, 150, .95)),
}


def page(title, sky, seed, gap, behind, front):
    rnd = random.Random(seed)
    lettering = "".join(f'<text x="34" y="{112 + 45 * i}" class="t">{line}</text>' for i, line in enumerate(title))
    fonts = "".join(f"@font-face{{font-family:{n};src:url('fonts/{f}.woff2')}}" for n, f in (
        ("Cinzel", "cinzel-400-normal-latin"), ("Tiro", "tiro-devanagari-hindi-400-normal-devanagari")))
    return f"""<style>{fonts}body{{margin:0;background:#0b1026}}svg{{display:block}}
.t{{font:400 39px Cinzel;fill:#fff3d2;stroke:#fff3d2;stroke-width:.5}}.b{{font:400 15px Cinzel;fill:#f7d98a;letter-spacing:3px;stroke:#f7d98a;stroke-width:.3}}.d{{font:400 17px Tiro;fill:#9be0dc}}</style>
<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}">{DEFS}<rect width="{W}" height="{H}" fill="url(#{sky})"/>{stars(rnd, 90 if sky == "sky" else 30)}
{behind}{forest(rnd, gap)}{front}<g><g transform="translate(35 27) scale(.36)" fill="none" stroke-linecap="round"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="5"/><path d="M14 6V70" stroke="#57d3ce" stroke-width="2"/><path d="M14 38H50M50 38l-7-5M50 38l-7 5" stroke="#f7d98a" stroke-width="3"/></g>
<text x="62" y="46" class="b">EKALAVYA</text><text x="177" y="46" class="d">एकलव्य</text>{lettering}</g></svg>"""


if __name__ == "__main__":
    with sync_playwright() as p:
        tab = p.chromium.launch(channel="chrome").new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
        for name, scene in SCENES.items():
            draft = STATIC / "email-art.html"      # beside fonts/, so the relative font URLs work
            try:
                draft.write_text(page(*scene))
                tab.goto(draft.as_uri())
                tab.evaluate("document.fonts.ready")
                tab.screenshot(path=STATIC / "email" / f"{name}.jpg", type="jpeg", quality=86)
            finally:
                draft.unlink()
