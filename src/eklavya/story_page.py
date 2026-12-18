"""The Ekalavya story as a short animated cutscene (served at /story).

Five animated shots tell the Mahabharata story the app is named after, for learners who have
never heard it, and what it means for anyone learning with AI; the sixth is the sign-in page's living forest scene. Every shot uses the sign-in
page's own cast and drawing style: the green-clad Bhil archer with his feathers and gold bow, the
carved stone image of Drona, the ringed target, the diya, the Pithora-style trees. Each shot is an
SVG with its own SMIL timeline, restarted whenever its panel comes on screen. The web app plays the
page once in a full-screen frame (`?embed=1`) and is told by postMessage when it ends.
"""

from __future__ import annotations

GROUND = 292          # the horizon line, in stage units (the stage is 600 × 340)
SHOT = 1.3            # seconds per shot: draw, hold, loose, flight
_EASE = ".2 .7 .3 1"  # confident arrival
_FALL = ".55 0 .9 .45"  # gravity: slow start, fast landing


# ───────────────────────────── SMIL helpers ─────────────────────────────

def _anim(kind: str, values: str, begin, dur: float, splines: str = _EASE) -> str:
    """animateTransform with one easing per interval; `begin` may be a number or a SMIL list."""
    b = f"{begin}s" if isinstance(begin, (int, float)) else begin
    n = values.count(";")
    return (f'<animateTransform attributeName="transform" type="{kind}" values="{values}" begin="{b}" '
            f'dur="{dur}s" fill="freeze" calcMode="spline" keySplines="{";".join([splines] * n)}"/>')


def _walk(values: str, begin: float, dur: float) -> str:
    return (f'<animateTransform attributeName="transform" type="translate" values="{values}" '
            f'begin="{begin}s" dur="{dur}s" fill="freeze"/>')


def _flip(begin: float) -> str:
    return (f'<animateTransform attributeName="transform" type="scale" values="1 1;-1 1" calcMode="discrete" '
            f'begin="{begin}s" dur=".2s" fill="freeze"/>')


def _bob(begins: str, ends: str) -> str:
    """The step-bounce of someone walking, between the given begin/end time lists."""
    return (f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -4;0 0" dur=".5s" '
            f'begin="{begins}" end="{ends}" repeatCount="indefinite"/>')


# ───────────────────────────── the cast (sign-in page style) ─────────────────────────────
# The archer, as drawn on the sign-in page: origin near the chest, tunic hem at y=92 (the ground),
# facing right. Quiver, tunic with dotwork, profile head, red and gold feathers, headband.
_ARCHER_BODY = """
<g transform="translate(-20,-8) rotate(-16)" opacity=".92">
 <path d="M0,4 l-7,44 l13,0 l7,-44 z" fill="#3a2f26" stroke="#b8862f" stroke-width=".8"/>
 <line x1="1" y1="2" x2="-1" y2="-14" stroke="#e8dcc0" stroke-width="1.6"/><path d="M-1 -14 l4 3 M-1 -14 l4 -1" stroke="#f7d98a" stroke-width="1.4" stroke-linecap="round"/>
 <line x1="6" y1="2" x2="5" y2="-12" stroke="#e8dcc0" stroke-width="1.6"/><path d="M5 -12 l4 3 M5 -12 l4 -1" stroke="#f7d98a" stroke-width="1.4" stroke-linecap="round"/>
</g>
<path d="M-2,0 C-18,1 -22,20 -19,40 L-16,92 L20,92 L21,40 C22,20 15,0 -2,0 Z" fill="TUNIC" stroke="#b8862f" stroke-width=".8"/>
<g fill="#f2e7cc" opacity="0.72"><circle cx="-6" cy="32" r="1.4"/><circle cx="8" cy="32" r="1.4"/><circle cx="2" cy="54" r="1.4"/><circle cx="-6" cy="68" r="1.4"/><circle cx="10" cy="68" r="1.4"/></g>
<path d="M-11,-15 C-13,-25 -6,-31 3,-31 C13,-31 18,-24 18,-15 C18,-8 14,-2 6,-1 L8,3 L2,2 C-6,1 -11,-6 -11,-15 Z" fill="#b9764a" stroke="#e7b64b" stroke-width=".9"/>
<path d="M18,-16 l4,3 l-4,3" fill="none" stroke="#a05a35" stroke-width="1.2" stroke-linecap="round"/>
<circle cx="10" cy="-17" r="1.9" fill="#241a0e"/>
<path d="M6,-21 q4,-2 8,0" fill="none" stroke="#3a2f26" stroke-width="1.4" stroke-linecap="round"/>
HEADGEAR
<path d="M-9,-24 q9,-5 18,-2" fill="none" stroke="#8a5e1f" stroke-width="1.4"/>"""

_FEATHERS = ('<path d="M-6,-28 C-16,-36 -24,-40 -32,-44 C-24,-40 -18,-33 -10,-30 Z" fill="#d63b2a" stroke="#8a5e1f" stroke-width=".6"/>'
             '<line x1="-8" y1="-29" x2="-30" y2="-43" stroke="#8a5e1f" stroke-width=".8"/>'
             '<path d="M-4,-30 C-12,-40 -18,-44 -24,-49 C-17,-42 -12,-35 -6,-32 Z" fill="#e7b64b" stroke="#8a5e1f" stroke-width=".5" opacity=".85"/>')
_CROWN = '<path d="M-10,-28 l3,-11 l5,7 l5,-10 l5,10 l5,-7 l3,11 z" fill="#e7b64b" stroke="#8a5e1f" stroke-width=".7"/>'

_BOY = _ARCHER_BODY.replace("TUNIC", "#2f6b3c").replace("HEADGEAR", _FEATHERS)
_PRINCE = _ARCHER_BODY.replace("TUNIC", "#1f5f66").replace("HEADGEAR", _CROWN)


def _hanging_arm(color: str, anim: str = "", hand_anim: str = "") -> str:
    """The arm at rest by his side; `anim` rotates it about the shoulder."""
    return (f'<g>{anim}<path d="M4,14 C12,36 12,52 10,66" fill="none" stroke="{color}" stroke-width="8" stroke-linecap="round"/>'
            f'<circle cx="10" cy="68" r="4.4" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6">{hand_anim}</circle></g>')


def _back_bow(fall_at: float | None = None) -> str:
    """His bow, slung across his back. If `fall_at` is set it slips off and topples to the ground."""
    fall = _anim("rotate", "0 -26 90;-84 -26 90;-80 -26 90", fall_at, .55, _FALL) if fall_at is not None else ""
    return (f'<g>{fall}<path d="M-26,-36 C-46,6 -46,52 -26,90" fill="none" stroke="url(#st-gold)" stroke-width="4.2"/>'
            '<line x1="-26" y1="-36" x2="-26" y2="90" stroke="#f2e7cc" stroke-width="1.1" opacity=".7"/></g>')


# The shot: the draw arm pulls the string from the bow (x=58) back to the cheek (x=16), holds,
# and lets go; the bow recoils a few degrees. Same geometry as the sign-in page's archer.
_STR_REST, _STR_DRAWN = "M58,-42 L58,17 L58,76", "M58,-42 L16,17 L58,76"
_SHOT_KEYS = "0;.46;.66;.69;1"
_SHOT_SPLINES = ".45 0 .55 1;0 0 1 1;0 0 1 1;0 0 1 1"


def _shooting_arms(shots: list[float]) -> str:
    begins = ";".join(f"{b}s" for b in shots)
    recoil = (f'<animateTransform attributeName="transform" type="rotate" values="0 58 17;0 58 17;-4 58 17;0 58 17" '
              f'keyTimes="0;.69;.74;1" dur="{SHOT}s" begin="{begins}"/>')
    return (f'<g>{recoil}'
            '<path d="M4,20 C26,15 44,16 56,17" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>'
            '<path d="M58,-42 C92,-24 92,58 58,76" fill="none" stroke="url(#st-gold)" stroke-width="4.8"/>'
            '<circle cx="58" cy="17" r="5" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6"/></g>'
            f'<path d="{_STR_REST}" fill="none" stroke="#f2e7cc" stroke-width="1.5"><animate attributeName="d" '
            f'values="{_STR_REST};{_STR_DRAWN};{_STR_DRAWN};{_STR_REST};{_STR_REST}" keyTimes="{_SHOT_KEYS}" '
            f'calcMode="spline" keySplines="{_SHOT_SPLINES}" dur="{SHOT}s" begin="{begins}"/></path>'
            '<g transform="translate(40,0)">'
            f'<animateTransform attributeName="transform" type="translate" values="40 0;0 0;0 0;40 0;40 0" '
            f'keyTimes="{_SHOT_KEYS}" calcMode="spline" keySplines="{_SHOT_SPLINES}" dur="{SHOT}s" begin="{begins}"/>'
            '<path d="M-2,24 C6,22 12,20 16,17" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>'
            '<circle cx="16" cy="17" r="4.2" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6"/></g>')


def _arrow_shape(prince: bool = False) -> str:
    shaft, head, fletch = ("#57d3ce", "#57d3ce", "#2ea3a0") if prince else ("#e8dcc0", "#f7d98a", "#57d3ce")
    return (f'<line x1="0" y1="0" x2="62" y2="0" stroke="{shaft}" stroke-width="2.4"/>'
            f'<path d="M72 0 l-12 -5 l3 5 l-3 5 z" fill="{head}" stroke="#b8862f" stroke-width=".6"/>'
            f'<path d="M0 0 l-11 -6 l6 6 l-6 6 z" fill="{fletch}"/>')


class Archer:
    """Where an archer stands (x on the ground, scale) and how to turn his local points into stage ones."""

    def __init__(self, x: float, scale: float):
        self.x, self.s = x, scale
        self.y = GROUND - 92 * scale   # the tunic hem sits on the ground

    def at(self, lx: float, ly: float) -> tuple[float, float]:
        return self.x + lx * self.s, self.y + ly * self.s

    @property
    def transform(self) -> str:
        return f"translate({self.x:.1f},{self.y:.1f}) scale({self.s})"


def _arrow(archer: Archer, begin: float, head_to: tuple[float, float], tilt: float = 0) -> str:
    """One arrow: nocked on the string, drawn back with it, then loosed fast and flat to `head_to`."""
    rx, ry = archer.at(58, 17)
    dx, dy = archer.at(16, 17)
    length = 72 * archer.s
    tx, ty = head_to[0] - length, head_to[1]
    return (f'<g opacity="0" transform="translate({rx:.1f},{ry:.1f})">'
            f'<set attributeName="opacity" to="1" begin="{begin}s" fill="freeze"/>'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="{rx:.1f} {ry:.1f};{dx:.1f} {dy:.1f};{dx:.1f} {dy:.1f};{dx:.1f} {dy:.1f};{tx:.1f} {ty:.1f};{tx:.1f} {ty:.1f}" '
            f'keyTimes="0;.46;.66;.69;.9;1" calcMode="spline" keySplines="{_SHOT_SPLINES};0 0 1 1" '
            f'dur="{SHOT}s" begin="{begin}s" fill="freeze"/>'
            f'<g transform="rotate({tilt} {length:.1f} 0) scale({archer.s})">{_arrow_shape()}</g></g>')


def _burst(at: float, cx: float, cy: float, big: bool = True) -> str:
    rings = [(34, 0), (52, .08)] if big else [(22, 0)]
    out = ""
    for r, delay in rings:
        b = round(at + delay, 2)
        out += (f'<circle cx="{cx}" cy="{cy}" r="4" fill="none" stroke="#fff3c8" stroke-width="2.4" opacity="0">'
                f'<animate attributeName="r" values="4;{r}" calcMode="spline" keySplines="{_EASE}" begin="{b}s" dur=".45s" fill="freeze"/>'
                f'<animate attributeName="opacity" values="1;0" calcMode="spline" keySplines="{_EASE}" begin="{b}s" dur=".45s" fill="freeze"/></circle>')
    return out


def _target(cx: float, cy: float, scale: float, hits: list[float], extra: str = "") -> str:
    """The sign-in page's ringed target on its post; it jolts when an arrow lands."""
    jolt = ";".join(f"{round(h, 2)}s" for h in hits)
    post = (GROUND - cy) / scale
    shake = (f'<animateTransform attributeName="transform" type="translate" values="0 0;3 0;-1 0;0 0" dur=".25s" '
             f'begin="{jolt}" additive="sum"/>' if hits else "")
    return (f'<g transform="translate({cx},{cy}) scale({scale})">{shake}'
            f'<line x1="0" y1="16" x2="0" y2="{post:.1f}" stroke="#3a2f26" stroke-width="7" stroke-linecap="round"/>'
            f'<line x1="0" y1="16" x2="0" y2="{post:.1f}" stroke="#b8862f" stroke-width="2.4"/>'
            '<circle r="42" fill="#151b0f" stroke="#e7b64b" stroke-width="2"/>'
            '<circle r="31" fill="none" stroke="#f2e7cc" stroke-width="2" opacity=".8"/>'
            '<circle r="20" fill="none" stroke="#d63b2a" stroke-width="2.4"/>'
            f'<circle r="8" fill="#d63b2a"/>{extra}</g>')


def _statue(x: float, scale: float, clip: str = "") -> str:
    """The clay image of Drona on its stepped plinth (sign-in page), base on the ground."""
    y = GROUND - 226 * scale
    body = """
 <ellipse cx="0" cy="226" rx="80" ry="14" fill="#000" opacity=".4"/>
 <rect x="-56" y="192" width="112" height="34" rx="3" fill="url(#st-plinth)" stroke="#3a3128" stroke-width="1"/>
 <rect x="-46" y="158" width="92" height="36" rx="2" fill="url(#st-plinth)" stroke="#3a3128" stroke-width="1"/>
 <path d="M0,12 C-26,12 -36,38 -34,66 L-32,128 L32,128 L34,66 C36,38 26,12 0,12 Z" fill="url(#st-stone)" stroke="#4a3f36" stroke-width="1.2"/>
 <g stroke="#3d3229" stroke-width="1" opacity=".45" fill="none"><path d="M-20,40 C-14,70 -14,100 -18,124"/><path d="M20,40 C14,70 14,100 18,124"/><path d="M0,34 V126"/></g>
 <circle cx="0" cy="-10" r="21" fill="url(#st-stone)" stroke="#4a3f36" stroke-width="1.2"/>
 <path d="M-21,-16 C-14,-32 14,-32 21,-16" fill="none" stroke="#3d3229" stroke-width="4"/>
 <path d="M-11,-12 h7 M4,-12 h7" stroke="#3d3229" stroke-width="1.4" stroke-linecap="round"/>
 <g fill="#efe6d2" opacity="0.5"><circle cx="-14" cy="52" r="1.5"/><circle cx="0" cy="48" r="1.5"/><circle cx="14" cy="52" r="1.5"/><circle cx="-18" cy="78" r="1.5"/><circle cx="18" cy="78" r="1.5"/><circle cx="0" cy="98" r="1.5"/></g>
 <path d="M30,44 C50,36 56,48 46,64" fill="none" stroke="url(#st-stone)" stroke-width="9" stroke-linecap="round"/>"""
    inner = f'<g transform="translate({x},{y:.1f}) scale({scale})">{body}</g>'
    return f'<g clip-path="url(#{clip})">{inner}</g>' if clip else inner


def _diya(x: float) -> str:
    return (f'<g transform="translate({x},{GROUND - 4})"><ellipse cx="0" cy="4" rx="13" ry="3.5" fill="#9c6f1c"/>'
            '<path d="M-12 2 Q0 9 12 2 Q8 -2 0 -2 Q-8 -2 -12 2Z" fill="#e7b64b"/>'
            '<path class="flick" d="M0 -2 C-1.5 -7 2 -10 0 -15 C-2 -10 1.5 -7 0 -2Z" fill="#f7d98a"/>'
            '<circle cx="0" cy="-7" r="9" fill="rgba(247,217,138,.3)"/></g>')


def _tree(x: float, h: float, kind: int = 0, opacity: float = .9) -> str:
    """The sign-in page's Pithora-style trees: a trunk with curling branches and coloured fruit."""
    crowns = [
        ('<path d="M0,20 C-34,10 -44,-18 -38,-42 M0,20 C34,10 44,-18 38,-42 M0,58 C-30,50 -38,28 -34,6 M0,58 C30,50 38,28 34,6"/>'
         '<circle cx="-38" cy="-42" r="8" fill="#e7b64b" stroke="none"/><circle cx="38" cy="-42" r="8" fill="#d63b2a" stroke="none"/>'
         '<circle cx="0" cy="-20" r="9" fill="#2ea3a0" stroke="none"/>'),
        ('<path d="M0,10 C-28,2 -36,-20 -32,-42 M0,10 C28,2 36,-20 32,-42"/>'
         '<circle cx="-32" cy="-42" r="7" fill="#f7d98a" stroke="none"/><circle cx="32" cy="-42" r="7" fill="#2ea3a0" stroke="none"/>'),
    ]
    return (f'<g transform="translate({x},{GROUND - h})" stroke="#52a061" stroke-width="4" fill="none" opacity="{opacity}">'
            f'<line x1="0" y1="0" x2="0" y2="{h}"/>{crowns[kind]}</g>')


def _drona(arm: str = "") -> str:
    """Drona, the royal teacher, living: ivory dhoti, saffron shawl, white topknot and beard.
    Facing left, feet at (0,0). `arm` rotates his right arm about the shoulder (-14,-104)."""
    return ('<ellipse cx="0" cy="2" rx="34" ry="6" fill="#000" opacity=".35"/>'
            '<path d="M0,-118 C-22,-116 -30,-88 -28,-56 L-30,0 L30,0 L28,-56 C30,-88 22,-116 0,-118Z" fill="#e9dcc0" stroke="#b8862f" stroke-width=".9"/>'
            '<path d="M-24,-20 H24" stroke="#b8862f" stroke-width="2" opacity=".7"/>'
            '<path d="M18,-112 C6,-90 -10,-74 -27,-48 L-19,-42 C-3,-64 13,-82 25,-104Z" fill="#c8752a" stroke="#8a4a1c" stroke-width=".6"/>'
            '<circle cx="-2" cy="-133" r="14" fill="#b9764a" stroke="#e7b64b" stroke-width=".9"/>'
            '<path d="M-16,-135 l-4,3 l4,2" fill="none" stroke="#a05a35" stroke-width="1.2" stroke-linecap="round"/>'
            '<path d="M-14,-127 C-14,-110 4,-106 10,-123 C4,-118 -6,-118 -14,-127Z" fill="#efe6d2"/>'
            '<path d="M-15,-140 C-12,-151 10,-153 14,-137 C8,-145 -6,-146 -15,-140Z" fill="#efe6d2"/>'
            '<circle cx="5" cy="-152" r="6" fill="#efe6d2"/>'
            '<path d="M-9,-142 v-5" stroke="#d63b2a" stroke-width="1.6" stroke-linecap="round"/>'
            '<circle cx="-10" cy="-135" r="1.6" fill="#241a0e"/>'
            f'<g>{arm}<path d="M-14,-104 C-20,-86 -22,-74 -20,-62" fill="none" stroke="#b9764a" stroke-width="7" stroke-linecap="round"/>'
            '<circle cx="-20" cy="-59" r="4.8" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6"/></g>')


def _ground(behind: str = "") -> str:
    """The earth and the horizon line. Anything in `behind` sits behind the earth (a rising sun)."""
    return (f'{behind}<rect x="-50" y="{GROUND}" width="700" height="80" fill="#0a0d1c"/>'
            f'<path d="M-50 {GROUND + 1} C150 {GROUND - 7} 450 {GROUND - 7} 650 {GROUND + 1}" fill="none" '
            'stroke="rgba(231,182,75,.45)" stroke-width="2"/>')


_STARS = ('<g fill="#f2e7cc" opacity=".5">' + "".join(
    f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in
    [(40, 40, 1.4), (110, 80, 1), (190, 30, 1.6), (260, 70, 1), (340, 26, 1.2), (420, 64, 1.5),
     (500, 34, 1), (560, 90, 1.3), (70, 130, 1), (530, 150, 1)]) + "</g>")


# ───────────────────────────── I. The gate ─────────────────────────────
# He walks up and bows to ask; Drona's hand rises to refuse; he straightens, turns and walks away.
_B1 = Archer(0, 1.05)
_ART_GATE = f"""<svg viewBox="0 0 600 340" data-still="5.9" data-dur="10.8" role="img" aria-label="A forest boy with a bow walks up to a palace gate and bows; inside, the royal teacher Drona raises his hand to refuse him, and the boy turns and walks away.">
 {_STARS}
 <circle cx="420" cy="205" r="105" fill="url(#st-glow)" opacity=".8"/>
 <g fill="none" stroke="#e7b64b" stroke-width="2.2" stroke-linecap="round">
  <path d="M345 292 V125 C345 64 495 64 495 125 V292" fill="rgba(231,182,75,.05)"/>
  <path d="M326 292 V116 C326 36 514 36 514 116 V292" opacity=".55"/>
  <path d="M312 106 H528" opacity=".45"/>
  <path d="M318 292 H352 M488 292 H522" stroke-width="5" opacity=".6"/>
 </g>
 {_tree(70, 120, 1, .5)}
 {_ground()}
 <g transform="translate(436,{GROUND}) scale(1.1)">{_drona(_anim("rotate", "0 -14 -104;100 -14 -104", 5.0, .55) + _anim("rotate", "100 -14 -104;0 -14 -104", 7.4, .6))}</g>
 <g transform="translate(-70,{_B1.y:.1f})">{_walk(f"-70 {_B1.y:.1f};262 {_B1.y:.1f}", 0, 4)}{_walk(f"262 {_B1.y:.1f};-90 {_B1.y:.1f}", 6.9, 3.3)}
  <g>{_bob("0s;6.9s", "4s;10.2s")}
   <g>{_flip(6.6)}
    <g transform="scale({_B1.s})"><g>{_anim("rotate", "0 0 92;12 0 92", 4.0, .6)}{_anim("rotate", "12 0 92;0 0 92", 6.1, .4)}
     {_back_bow()}{_BOY}{_hanging_arm("#2f6b3c")}
    </g></g>
   </g>
  </g>
 </g>
</svg>"""

# ───────────────────────────── II. The clay teacher ─────────────────────────────
# The stone image rises from the earth; three suns cross the sky; he shoots and keeps shooting.
# His first arrow falls short, the next finds the outer ring, then the inner, then the centre.
_B2 = Archer(250, 1.0)
_P2 = [(2.6, (452, GROUND - 3), 14, False), (4.5, (510, 205 + 26), 0, True),
       (6.4, (510, 205 - 12), 0, True), (8.3, (510, 205), 0, True)]
_SUN = ('<g opacity="0"><animateMotion path="M20 300 Q300 -40 580 300" dur="2.7s" begin="1.4s" repeatCount="3"/>'
        '<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.12;.88;1" dur="2.7s" begin="1.4s" repeatCount="3"/>'
        '<circle r="26" fill="url(#st-glow)"/><circle r="11" fill="#ffd37a"/></g>')
_ART_CLAY = f"""<svg viewBox="0 0 600 340" data-still="10.2" data-dur="11.4" role="img" aria-label="In the forest a clay image of Drona rises from the earth. Day after day the boy practises before it: his first arrow falls short, the next strike the rings, and at last the centre.">
 <defs><clipPath id="st-rise"><rect x="40" width="160" y="{GROUND + 4}" height="0">
  <animate attributeName="y" values="{GROUND + 4};40" dur="2.2s" fill="freeze" calcMode="spline" keySplines="{_EASE}"/>
  <animate attributeName="height" values="0;{GROUND - 36}" dur="2.2s" fill="freeze" calcMode="spline" keySplines="{_EASE}"/>
 </rect></clipPath></defs>
 <ellipse cx="300" cy="150" rx="340" ry="210" fill="url(#st-day)" opacity="0">
  <animate attributeName="opacity" values="0;.6;0" dur="2.7s" begin="1.4s" repeatCount="3"/></ellipse>
 {_STARS}
 {_tree(26, 150, 0)}{_tree(586, 130, 1, .85)}
 {_ground(_SUN)}
 <circle cx="120" cy="190" r="80" fill="url(#st-glow)" opacity="0"><animate attributeName="opacity" values="0;.9" begin="1.6s" dur=".9s" fill="freeze"/></circle>
 {_statue(120, .62, "st-rise")}{_diya(172)}
 {_target(510, 205, .8, [b + .9 * SHOT for b, _, _, hit in _P2 if hit])}
 <g transform="{_B2.transform}">{_BOY}{_shooting_arms([b for b, *_ in _P2])}</g>
 {"".join(_arrow(_B2, b, to, tilt) for b, to, tilt, _ in _P2)}
 {"".join(_burst(b + .9 * SHOT, *to, big=(i == 3)) for i, (b, to, _, hit) in enumerate(_P2) if hit)}
</svg>"""

# ───────────────────────────── III. The practice ─────────────────────────────
# Prince Arjuna comes to watch, his own arrows in the outer rings; three arrows, three centres.
# He steps forward to ask; the boy turns and points his bow at the stone teacher.
_B3 = Archer(150, 1.1)
_P3 = [2.6, 4.6, 6.6]
_PRINCE_Y = GROUND - 92 * 1.05
_PRINCE_ARROWS = "".join(
    f'<g transform="translate({x - 72},{y}) rotate({r} 72 0)">{_arrow_shape(prince=True)}</g>'
    for x, y, r in [(-30, -30, -6), (-36, 26, 5)])
_ART_MASTERY = f"""<svg viewBox="0 0 600 340" data-still="10.6" data-dur="12.4" role="img" aria-label="Watched by the prince Arjuna, whose arrows sit in the outer rings, Ekalavya looses three arrows that each strike the centre. Arjuna steps forward, and Ekalavya turns to point at the clay image of his teacher.">
 {_STARS}
 {_tree(560, 140, 0, .6)}
 {_ground()}
 <g opacity=".55">{_statue(34, .4)}</g>
 <circle cx="34" cy="226" r="60" fill="url(#st-glow)" opacity="0"><animate attributeName="opacity" values="0;1;.6" begin="9.9s" dur="1.4s" fill="freeze"/></circle>
 <circle cx="450" cy="200" r="90" fill="url(#st-glow)" opacity=".35"/>
 {_target(450, 200, 1.35, [b + .9 * SHOT for b in _P3], _PRINCE_ARROWS)}
 <g transform="translate(720,{_PRINCE_Y:.1f})">{_walk(f"720 {_PRINCE_Y:.1f};540 {_PRINCE_Y:.1f}", 0, 2.6)}{_walk(f"540 {_PRINCE_Y:.1f};528 {_PRINCE_Y:.1f}", 9.0, .7)}
  <g>{_bob("0s;9s", "2.6s;9.7s")}<g transform="scale(-1.05,1.05)">{_PRINCE}{_hanging_arm("#1f5f66")}</g></g></g>
 <g transform="translate({_B3.x},{_B3.y:.1f})"><g>{_flip(9.8)}<g transform="scale({_B3.s})">
  <g opacity="0"><set attributeName="opacity" to="1" begin="9.8s" fill="freeze"/>{_back_bow()}</g>
  {_BOY}
  <g><set attributeName="opacity" to="0" begin="9.8s" fill="freeze"/>{_shooting_arms(_P3)}</g>
  <g opacity="0"><set attributeName="opacity" to="1" begin="9.8s" fill="freeze"/>{_hanging_arm("#2f6b3c", _anim("rotate", "0 4 14;-88 4 14", 9.9, .6))}</g>
 </g></g></g>
 {"".join(_arrow(_B3, b, (450 + dy, 200 + dy), 0) for b, dy in zip(_P3, (0, -2, 2)))}
 {"".join(_burst(b + .9 * SHOT, 450, 200) for b in _P3)}
</svg>"""

# ───────────────────────────── IV. The price ─────────────────────────────
# Drona comes and holds out his hand. The boy bows and offers his own; a point of gold passes
# into Drona's hand; the boy's hand dims, his bow slips to the earth; Drona leaves; dusk.
_B4 = Archer(230, 1.05)
_GIFT_FROM, _GIFT_TO = (305, 231), (355, 177)
_ART_PRICE = f"""<svg viewBox="0 0 600 340" data-still="7.7" data-dur="12.8" role="img" aria-label="Drona comes and holds out his hand. Ekalavya bows and offers his right hand; a point of gold passes into Drona's hand, the boy's bow slips to the ground, and Drona walks away into the dusk.">
 {_STARS}
 {_tree(40, 120, 1, .5)}
 {_ground()}
 <g transform="translate(720,{GROUND})">{_walk(f"720 {GROUND};420 {GROUND}", 0, 3.2)}{_walk(f"420 {GROUND};720 {GROUND}", 9.2, 2.0)}
  <g>{_bob("0s;9.2s", "3.2s;11.2s")}<g>{_flip(9.0)}<g transform="scale(1.15)">{_drona(
      _anim("rotate", "0 -14 -104;75 -14 -104", 3.6, .7) + _anim("rotate", "75 -14 -104;0 -14 -104", 8.5, .5))}</g></g></g></g>
 <g transform="{_B4.transform}">
  <g>{_anim("rotate", "0 0 92;12 0 92", 4.6, .9)}
   <g><animateTransform attributeName="transform" type="translate" values="0 0;0 4" begin="8.4s" dur=".55s" fill="freeze" calcMode="spline" keySplines="{_FALL}"/>{_back_bow(fall_at=8.4)}</g>
   {_BOY}
   {_hanging_arm("#2f6b3c", _anim("rotate", "0 4 14;-75 4 14", 5.6, .8),
                 '<animate attributeName="opacity" values="1;.45" begin="8.2s" dur=".6s" fill="freeze"/>')}
  </g>
 </g>
 <circle cx="{_GIFT_FROM[0]}" cy="{_GIFT_FROM[1]}" r="0" fill="url(#st-glow)">
  <animate attributeName="r" values="0;48;16;0" keyTimes="0;.35;.75;1" begin="6.5s" dur="1.9s" fill="freeze"/></circle>
 <g opacity="0" transform="translate({_GIFT_FROM[0]},{_GIFT_FROM[1]})">
  <set attributeName="opacity" to="1" begin="6.6s" fill="freeze"/>
  <animateTransform attributeName="transform" type="translate" values="{_GIFT_FROM[0]} {_GIFT_FROM[1]};{_GIFT_TO[0]} {_GIFT_TO[1]}"
   begin="7.4s" dur=".8s" fill="freeze" calcMode="spline" keySplines="{_EASE}"/>
  <animate attributeName="opacity" values="1;0" begin="8.3s" dur=".3s" fill="freeze"/>
  <circle r="14" fill="url(#st-glow)"/><circle r="4.5" fill="#ffd37a"/></g>
</svg>"""

# ───────────────────────────── V. Today ─────────────────────────────
# The clay teacher talks back: it glows, it answers, and it shoots arrow after arrow into the
# centre by itself while the boy only watches. With each arrow a point of gold leaves his hand for
# the statue, and he fades. At the end he lifts his hand and looks at it.
_B5 = Archer(165, 1.05)
_HAND5 = _B5.at(10, 68)
_P5 = [2.4, 3.9, 5.4, 6.9]


def _magic_arrow(begin: float, frm: tuple[float, float], to: tuple[float, float]) -> str:
    tx, ty = to[0] - 72 * .9, to[1]
    return (f'<g opacity="0" transform="translate({frm[0]},{frm[1]})">'
            f'<set attributeName="opacity" to="1" begin="{begin}s" fill="freeze"/>'
            f'<animateTransform attributeName="transform" type="translate" values="{frm[0]} {frm[1]};{tx:.1f} {ty}" '
            f'begin="{begin}s" dur=".3s" fill="freeze"/><g transform="scale(.9)">{_arrow_shape()}</g></g>')


_ART_AI = f"""<svg viewBox="0 0 600 340" data-still="7.6" data-dur="11.2" role="img" aria-label="The clay statue glows and speaks, and fires arrow after arrow into the centre of the target by itself, while the boy only watches. With each arrow a point of gold drains from his hand into the statue and he grows fainter, until he lifts his hand and looks at it.">
 {_STARS}
 {_tree(575, 130, 1, .6)}
 {_ground()}
 <circle cx="330" cy="190" r="95" fill="url(#st-ai)"><animate attributeName="opacity" values=".5;1;.5" dur="2.4s" repeatCount="indefinite"/></circle>
 {_statue(330, .62)}
 {"".join(f'<circle cx="330" cy="146" r="10" fill="none" stroke="#57d3ce" stroke-width="1.6" opacity="0"><animate attributeName="r" values="10;46" begin="{b}s" dur="1.2s" fill="freeze"/><animate attributeName="opacity" values=".9;0" begin="{b}s" dur="1.2s" fill="freeze"/></circle>' for b in (0.8, 1.4, 8.6, 9.2))}
 {_target(520, 205, .8, [round(b + .3, 2) for b in _P5])}
 {"".join(_magic_arrow(b, (370, 205), (520, 205 + dy)) for b, dy in zip(_P5, (0, -3, 3, 0)))}
 {"".join(_burst(round(b + .3, 2), 520, 205, big=False) for b in _P5)}
 <g transform="{_B5.transform}">
  <animate attributeName="opacity" values="1;.8" begin="2.9s" dur=".5s" fill="freeze"/>
  <animate attributeName="opacity" values=".8;.64" begin="4.4s" dur=".5s" fill="freeze"/>
  <animate attributeName="opacity" values=".64;.5" begin="5.9s" dur=".5s" fill="freeze"/>
  <animate attributeName="opacity" values=".5;.38" begin="7.4s" dur=".5s" fill="freeze"/>
  {_back_bow()}{_BOY}
  {_hanging_arm("#2f6b3c", _anim("rotate", "0 4 14;-55 4 14", 8.6, 1.0))}
 </g>
 {"".join(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{b - .2:.1f}s" fill="freeze"/><animateMotion path="M{_HAND5[0]:.1f} {_HAND5[1]:.1f} Q250 170 322 170" begin="{b - .2:.1f}s" dur=".9s" fill="freeze"/><animate attributeName="opacity" values="1;0" begin="{b + .6:.1f}s" dur=".3s" fill="freeze"/><circle r="12" fill="url(#st-glow)"/><circle r="3.6" fill="#ffd37a"/></g>' for b in _P5)}
</svg>"""

_PANELS = [
    ("The hall was closed to him.",
     "Long ago, in the forests of ancient India, a boy named <b>Ekalavya</b>, son of a Bhil tribal "
     "chief, came to <b>Drona</b>, the royal teacher of archery, and asked to learn. Drona turned "
     "him away. He taught only princes.", _ART_GATE, ""),
    ("So he made a teacher of clay.",
     "Ekalavya went back into the forest, shaped an image of Drona out of clay, and practised "
     "before it every day, from first light to dark. <i>Svādhyāya</i> (स्वाध्याय): he taught himself.",
     _ART_CLAY, ""),
    ("Practice made him the finest archer of all.",
     "Years later, <b>Arjuna</b>, the prince Drona had trained himself, met an archer in the forest "
     "who shot better than he did. Asked who his teacher was, Ekalavya pointed to the clay Drona.",
     _ART_MASTERY, ""),
    ("Drona didn't take his bow. He took the thumb that drew it.",
     "Drona claimed the fee a pupil owes his guru (गुरुदक्षिणा): Ekalavya's <b>right thumb</b>, so that "
     "no one would surpass his prince. Ekalavya gave it without a word. He kept his bow, but he could "
     "never draw it the same way again.", _ART_PRICE, "dusk"),
    ("Today, the clay teacher talks back.",
     "AI can be your guru: it answers any question and writes any code. But every time it draws the "
     "bow for you, you lose a little grip. Practise by hand and think for yourself, or you lose your "
     "thumb too: <b>your own ability to reason, debug and build.</b>",
     _ART_AI, ""),
]

_FINAL = ("Keep your thumb.",
          "Ekalavya is a tutor that won't draw the bow for you. It teaches, asks questions and checks your "
          "work, but you write the code. Practise by hand, like Ekalavya did, and the skill stays yours.")

_DEFS = """<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<radialGradient id="st-glow"><stop offset="0" stop-color="#f7d98a" stop-opacity=".55"/><stop offset="1" stop-color="#e7b64b" stop-opacity="0"/></radialGradient>
<radialGradient id="st-ai"><stop offset="0" stop-color="#57d3ce" stop-opacity=".35"/><stop offset=".5" stop-color="#e7b64b" stop-opacity=".12"/><stop offset="1" stop-color="#57d3ce" stop-opacity="0"/></radialGradient>
<radialGradient id="st-day"><stop offset="0" stop-color="#2c3a6e"/><stop offset=".6" stop-color="#222d58" stop-opacity=".7"/><stop offset="1" stop-color="#1a2244" stop-opacity="0"/></radialGradient>
<linearGradient id="st-gold" x1="0" x2="1"><stop offset="0" stop-color="#b8862f"/><stop offset=".5" stop-color="#f7d98a"/><stop offset="1" stop-color="#b8862f"/></linearGradient>
<linearGradient id="st-stone" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#c27a52"/><stop offset=".5" stop-color="#a8482a"/><stop offset="1" stop-color="#6e2f1c"/></linearGradient>
<linearGradient id="st-plinth" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8a5a3e"/><stop offset="1" stop-color="#4a2c1e"/></linearGradient>
</defs></svg>"""

_CSS = r"""
html,body{margin:0;height:100%;background:#0a0d1c;color:var(--parch,#f2e7cc);overflow:hidden}
body{font-family:var(--f-body,'Spectral',serif)}
::selection{background:rgba(231,182,75,.35)}
.st{position:fixed;inset:0}
/* every panel shares one stage: the art fills whatever space the caption leaves and is bottom-anchored.
   The caption row has a common minimum (so the horizon holds still between most shots) but grows for a
   longer caption, shrinking the art instead of ever running into the controls below. */
.panel{position:absolute;inset:0;display:grid;grid-template-rows:minmax(0,1fr) auto;opacity:0;visibility:hidden;
  transition:opacity .6s cubic-bezier(.16,1,.3,1),visibility 0s linear .6s;padding:0 0 84px}
.panel.on{opacity:1;visibility:visible;transition:opacity .9s cubic-bezier(.16,1,.3,1)}
.art{display:flex;align-items:flex-end;justify-content:center;min-height:0;padding:4vh 3vw 0}
.art svg{width:min(1000px,96vw);height:100%;max-height:62vh;overflow:hidden;display:block;
  -webkit-mask-image:linear-gradient(90deg,transparent,#000 9%,#000 91%,transparent);mask-image:linear-gradient(90deg,transparent,#000 9%,#000 91%,transparent)}
.words{position:relative;z-index:2;max-width:66ch;min-height:min(12.5em,30vh);margin:0 auto;padding:0 26px 10px;text-align:center;box-sizing:border-box}
h2{font-family:var(--f-display,'Cinzel',serif);font-weight:600;color:var(--gold-bright,#f7d98a);text-wrap:balance;
  font-size:clamp(19px,min(3.2vw,4.4vh),38px);line-height:1.15;margin:min(20px,2.4vh) 0 min(12px,1.4vh)}
p{font-size:clamp(14px,min(1.55vw,2.5vh),18.5px);line-height:1.55;margin:0;color:rgba(242,231,204,.9);text-wrap:pretty}
p b{color:var(--gold-bright,#f7d98a);font-weight:600}
/* captions hand off cleanly: the old one leaves fast, the new one arrives after it */
.panel:not(.on) .words{opacity:0;transition:opacity .18s}
.panel.on h2,.panel.on p{animation:up .9s cubic-bezier(.16,1,.3,1) both}
.panel.on h2{animation-delay:.35s}.panel.on p{animation-delay:.6s}
@keyframes up{from{opacity:0;transform:translateY(12px);filter:blur(3px)}to{opacity:1;transform:none;filter:none}}
.flick{transform-box:fill-box;transform-origin:50% 100%;animation:flick 1.3s ease-in-out infinite}
@keyframes flick{50%{transform:scaleY(1.18);opacity:.82}}
/* dusk falls over the whole panel at the end of the fourth shot (the captions stay readable) */
.shade{position:absolute;inset:0;background:#03040a;opacity:0;pointer-events:none;z-index:1}
.panel.on .shade.dusk{animation:dusk 1.8s cubic-bezier(.4,0,.6,1) 10.2s forwards}
.paused .panel.on .shade.dusk{animation-play-state:paused}
@keyframes dusk{to{opacity:.55}}
/* final panel: the sign-in page's living forest scene, its stone statue fired as clay to match the story */
#stoneBody stop:nth-child(1){stop-color:#c27a52}#stoneBody stop:nth-child(2){stop-color:#a8482a}#stoneBody stop:nth-child(3){stop-color:#6e2f1c}
#stonePlinth stop:nth-child(1){stop-color:#8a5a3e}#stonePlinth stop:nth-child(2){stop-color:#4a2c1e}
.final{background:#101528}
.final .art svg{width:min(1300px,98vw);max-height:62vh}
.go{margin-top:20px;display:inline-flex;align-items:center;gap:10px;padding:13px 28px;border-radius:999px;cursor:pointer;
  font:600 15px/1 var(--f-title,'Marcellus',serif);letter-spacing:.06em;color:#2a1c07;border:0;
  background:#f0c25e;box-shadow:0 10px 28px -12px rgba(231,182,75,.8);transition:transform .15s,background .15s}
.go:hover{background:#ffd37a}.go:active{transform:translateY(1px)}
.go:focus-visible,.ctl button:focus-visible,.skip:focus-visible{outline:2px solid #57d3ce;outline-offset:3px}
/* controls */
.ctl{position:fixed;left:0;right:0;bottom:0;display:flex;align-items:center;justify-content:center;gap:14px;
  padding:20px 20px calc(24px + env(safe-area-inset-bottom,0px));z-index:5}
.dots{display:flex;gap:8px}
.dots i{display:block;width:30px;height:3px;border-radius:2px;background:rgba(231,182,75,.22);overflow:hidden}
.dots i b{display:block;height:100%;width:0;background:#e7b64b}
.dots i.done b{width:100%}
.dots i.cur b{animation:fill var(--dur,10s) linear forwards}
.paused .dots i.cur b{animation-play-state:paused}
@keyframes fill{to{width:100%}}
.ctl button,.skip{background:none;border:1px solid rgba(231,182,75,.3);color:#f7d98a;border-radius:999px;min-height:40px;
  font:500 12px/1 var(--f-title,'Marcellus',serif);letter-spacing:.1em;text-transform:uppercase;padding:10px 16px;cursor:pointer}
.ctl button:hover,.skip:hover{background:rgba(231,182,75,.12)}
.ctl #pause{width:40px;padding:0;display:inline-flex;align-items:center;justify-content:center}
.ctl #pause[hidden]{display:none}
.skip{position:fixed;top:18px;right:18px;z-index:6}
@media(max-width:600px){.art{padding:0}.art svg{width:100vw;max-height:48vh}
  .dots i{width:18px}.ctl{gap:10px}}
@media(prefers-reduced-motion:reduce){.panel,.panel.on{transition:opacity .3s linear}
  .panel.on h2,.panel.on p{animation:none}.flick{animation:none}
  .panel.on .shade.dusk{animation:none;opacity:.15}}
"""

_JS = r"""
(function(){
  const qs=new URLSearchParams(location.search), embed=qs.get('embed')==='1';
  const panels=[...document.querySelectorAll('.panel')], dots=[...document.querySelectorAll('.dots i')];
  const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const STILL_MS=14000;     // reduced motion: each key frame stays this long
  const shots=panels.map(p=>p.classList.contains('final')?null:p.querySelector('.art svg'));
  const lengths=shots.map(s=>s?(still?STILL_MS:(+s.dataset.dur||10.8)*1000):0);
  shots.forEach(s=>{ if(s&&s.pauseAnimations) s.pauseAnimations(); });
  const pauseBtn=document.getElementById('pause');
  const PAUSE='<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><rect x="2" y="1" width="3" height="10" fill="currentColor"/><rect x="7" y="1" width="3" height="10" fill="currentColor"/></svg>';
  const PLAY='<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 1 L11 6 L3 11Z" fill="currentColor"/></svg>';
  let i=-1, timer=null, ended=false, paused=false, startedAt=0, left=0;
  function finish(){
    if(ended) return; ended=true;
    if(embed && window.parent!==window){ window.parent.postMessage({ek:'story-done'}, location.origin); return; }
    if(document.referrer && new URL(document.referrer).origin===location.origin) history.back();
    else location.href='/';
  }
  function arm(ms){ clearTimeout(timer); left=ms; startedAt=performance.now(); timer=setTimeout(()=>show(i+1), ms); }
  function play(n){            // restart this shot's timeline from 0 (or hold its key frame)
    shots.forEach((s,k)=>{ if(s && k!==n && s.pauseAnimations) s.pauseAnimations(); });
    const s=shots[n]; if(!s || !s.setCurrentTime) return;
    if(still){ s.pauseAnimations(); s.setCurrentTime(+s.dataset.still||0); }
    else { s.setCurrentTime(0); if(!paused) s.unpauseAnimations(); }
  }
  function show(n){
    if(n<0) n=0; if(n>=panels.length){ finish(); return; }
    i=n; clearTimeout(timer);
    panels.forEach((p,k)=>{ p.classList.toggle('on',k===n); p.setAttribute('aria-hidden',k===n?'false':'true'); });
    const last=n===panels.length-1;
    document.body.style.setProperty('--dur',(lengths[n]||1)+'ms');
    dots.forEach((d,k)=>{ d.className=''; void d.offsetWidth; d.className=(k<n||(last&&k===n))?'done':(k===n?'cur':''); });
    document.getElementById('next').textContent=last?'Begin':'Next';
    pauseBtn.hidden=last;
    play(n);
    if(last){ setTimeout(()=>document.querySelector('.go').focus(),900); return; }
    if(!paused) arm(lengths[n]); else left=lengths[n];
  }
  function togglePause(){
    paused=!paused; document.body.classList.toggle('paused',paused);
    pauseBtn.setAttribute('aria-label',paused?'Play':'Pause'); pauseBtn.innerHTML=paused?PLAY:PAUSE;
    const s=shots[i];
    if(paused){ clearTimeout(timer); left=Math.max(0,left-(performance.now()-startedAt)); if(s&&!still) s.pauseAnimations(); }
    else { if(s&&!still) s.unpauseAnimations(); arm(left); }
  }
  pauseBtn.innerHTML=PAUSE;
  pauseBtn.onclick=e=>{ e.stopPropagation(); togglePause(); };
  document.getElementById('next').onclick=e=>{ e.stopPropagation(); show(i+1); };
  document.getElementById('back').onclick=e=>{ e.stopPropagation(); show(i-1); };
  document.querySelector('.skip').onclick=e=>{ e.stopPropagation(); finish(); };
  document.querySelector('.go').onclick=e=>{ e.stopPropagation(); finish(); };
  document.querySelector('.st').addEventListener('click',e=>{ if(!e.target.closest('button,a')) show(i+1); });
  addEventListener('keydown',e=>{
    if(e.key==='ArrowRight'||e.key==='Enter'){ e.preventDefault(); show(i+1); }
    else if(e.key===' '){ e.preventDefault(); togglePause(); }
    else if(e.key==='ArrowLeft'){ show(i-1); }
    else if(e.key==='Escape'){ finish(); }
  });
  show(0);
})();
"""


def _crop(hero_svg: str) -> str:
    """Frame the sign-in scene tighter (statue to target), so its archer matches the earlier shots."""
    return hero_svg.replace('viewBox="0 0 1180 620"', 'viewBox="30 70 1130 440"', 1)


def render(hero_scene_svg: str, hero_js: str) -> str:
    """The /story page. `hero_scene_svg` + `hero_js` are the sign-in page's animated archer scene."""
    panels = [
        f'<section class="panel" aria-hidden="true"><div class="shade {shade}"></div><div class="art">{art}</div>'
        f'<div class="words"><h2>{title}</h2><p>{body}</p></div></section>'
        for title, body, art, shade in _PANELS]
    title, body = _FINAL
    panels.append(
        f'<section class="panel final" aria-hidden="true"><div class="art">{_crop(hero_scene_svg)}</div>'
        f'<div class="words"><h2>{title}</h2><p>{body}</p>'
        '<button class="go" type="button">Enter the forest →</button></div></section>')
    dots = "".join("<i><b></b></i>" for _ in panels)
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<title>Ekalavya — the story</title>'
        '<link rel="stylesheet" href="/static/fonts.css"><link rel="stylesheet" href="/static/eklavya.css">'
        f'<style>{_CSS}</style></head><body>{_DEFS}'
        f'<main class="st" aria-label="The story of Ekalavya">{"".join(panels)}</main>'
        '<button class="skip" type="button">Skip</button>'
        f'<nav class="ctl"><button id="back" type="button">Back</button>'
        '<button id="pause" type="button" aria-label="Pause"></button>'
        f'<div class="dots">{dots}</div><button id="next" type="button">Next</button></nav>'
        f"<script>{_JS}</script>{hero_js}</body></html>")
