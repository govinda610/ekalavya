"""Semantic data-viz rules: "obvious to a human" mistakes, checked on the normalised spec (no browser, no pixels).

Each rule is a function `spec -> list[Finding]`. To add a rule, write the function and append it to RULES; the
`semantic_checks` stage in scene_verify.py runs every rule and fails closed if one crashes.
Rule ids follow docs/research/AGENT_VIZ_FAILURE_MODES.md (D1 bar-sort, D2 temporal-order, D3 baseline, D15 title-axes-units, D17 provenance, D18 claim-vs-data, D19 data-integrity, D22 dynamic-range, D5/D11/D24 banned encodings, D9 colour count, D12 colour-blind safety, D14 series labels, D20 plot domain, table integrity).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from .scene_verify_checks import Finding

LAST_BUCKET = {"other", "others", "rest", "misc", "miscellaneous", "n/a", "unknown"}
MAX_BARS = 12                      # beyond this, category labels stop fitting beside bars
AUTO_SLIDER = {"min": 0.0, "max": 3.0, "value": 1.0, "step": 0.05}   # what the normaliser gives an undeclared name
PLACEHOLDER_AXIS_LABELS = {"x", "y", "z"}
MAX_DYNAMIC_RANGE = 100            # biggest bar / smallest bar beyond this makes the small ones invisible
TOP_WORDS = ("highest", "largest", "biggest", "most", "leads", "leading", "top", "peak", "maximum", "best")
MIN_CVD_DISTANCE = 25              # Lab distance between two series colours under colour-blind simulation
MAX_COLOURS, HARD_MAX_COLOURS = 8, 10
BANNED_COLORMAPS = {"jet", "rainbow", "hsv", "gist_rainbow", "nipy_spectral"}
BANNED_KEYS = {"y2", "y2label", "yaxis2", "secondary_axis", "dual_axis"}     # two y axes in one plot
BANNED_TYPES_WORDS = ("pie3d", "3dpie", "bar3d", "3dbar", "exploded", "donut3d")
# Machado et al. 2009 simulation matrices (severity 1.0), applied to linear RGB
CVD_MATRICES = {
    "protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "tritanopia": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900)),
}
BOTTOM_WORDS = ("lowest", "smallest", "least", "fewest", "minimum", "worst", "trails")


def _fail(check: str, message: str, hint: str, **kw) -> Finding:
    return Finding("semantic", check, "fail", message, hint, **kw)


def _warn(check: str, message: str, hint: str, **kw) -> Finding:
    return Finding("semantic", check, "warn", message, hint, **kw)


def _bars(spec: dict) -> list[dict]:
    return [o for o in spec.get("objects", []) if isinstance(o, dict) and o.get("type") == "bars"]


def rule_bar_sort(spec: dict) -> list[Finding]:
    """D1: bars of unordered (nominal) categories are sorted largest first, 'Other' last.
    Time, ordered levels and positions (axis_kind != nominal) keep their order; sort:'as_given' pins the order."""
    out = []
    for o in _bars(spec):
        values, labels = o.get("values"), o.get("labels") or []
        if o.get("frames") or not isinstance(values, list) or len(values) < 2:
            continue   # animated bars (e.g. a sorting algorithm) show a sequence, not a ranking
        if o.get("axis_kind", "nominal") != "nominal":
            continue
        pairs = [(str(labels[i]).strip().lower() in LAST_BUCKET if i < len(labels) else False, values[i]) for i in range(len(values))]
        ordered = sorted(pairs, key=lambda p: (p[0], -p[1]))
        if pairs == ordered:
            continue
        if o.get("sort") == "as_given":
            out.append(_warn("bar-sort-pinned", f"bars '{o['id']}' are unsorted nominal categories pinned with sort:'as_given'",
                             "keep as_given only when the order is the lesson; otherwise remove it so bars sort largest first", ids=[o["id"]]))
        else:
            out.append(_fail("bar-sort", f"bars '{o['id']}' are nominal categories but not sorted by value",
                             "sort the bars largest first (put 'Other' last); if the categories are dates, ordered levels or steps set axis_kind to temporal, ordinal or positional",
                             ids=[o["id"]]))
    return out


def rule_bar_integrity(spec: dict) -> list[Finding]:
    """D19: one label per value, finite numbers, no duplicate categories, not too many bars to label."""
    out = []
    for o in _bars(spec):
        frames = o.get("frames")
        value_sets = frames if isinstance(frames, list) and frames else [o.get("values") or []]
        labels = [str(x) for x in (o.get("labels") or [])]
        for values in value_sets:
            if labels and len(labels) != len(values):
                out.append(_fail("bar-labels-count", f"bars '{o['id']}' have {len(values)} values but {len(labels)} labels",
                                 "give exactly one label per value", ids=[o["id"]]))
                break
            if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
                out.append(_fail("bar-bad-value", f"bars '{o['id']}' contain a missing or non-finite value",
                                 "every bar needs a real number; remove the category if there is no data", ids=[o["id"]]))
                break
        if len(set(labels)) != len(labels):
            out.append(_fail("bar-duplicate-label", f"bars '{o['id']}' repeat a category label",
                             "merge duplicate categories into one bar or make the labels distinct", ids=[o["id"]]))
        if len(labels) > MAX_BARS:
            out.append(_warn("bar-too-many", f"bars '{o['id']}' show {len(labels)} categories (over {MAX_BARS})",
                             f"keep the top {MAX_BARS - 1} categories and merge the rest into 'Other'", ids=[o["id"]]))
    return out


def rule_axis_units(spec: dict) -> list[Finding]:
    """D15: a quantitative axis has a title and a unit. The normaliser fills 'x'/'y'/'z' when the author gave none."""
    out = []
    for o in _bars(spec):
        if not o.get("ylabel"):
            out.append(_warn("bar-no-ylabel", f"bars '{o['id']}' have no ylabel", "set ylabel to what the bar length measures, e.g. 'revenue'", ids=[o["id"]]))
        if not o.get("unit"):
            out.append(_warn("bar-no-unit", f"bars '{o['id']}' have no unit", "set unit (e.g. '%', 'M', 'ms') so readers know the scale", ids=[o["id"]]))
    has_plot = any(isinstance(o, dict) and o.get("type") in ("plot", "function", "vector", "point", "surface") for o in spec.get("objects", []))
    if has_plot and spec.get("axes", True):
        for key in ("xlabel", "ylabel") + (("zlabel",) if spec.get("kind") == "3d" else ()):
            if str(spec.get(key, "")).strip().lower() in PLACEHOLDER_AXIS_LABELS | {""}:
                out.append(_warn("axis-placeholder-label", f"{key} is the default placeholder '{spec.get(key, '')}'",
                                 f"set {key} to the quantity and its unit, e.g. 'time (s)'"))
    return out


def rule_inferred_slider(spec: dict) -> list[Finding]:
    """A typo in an expression silently becomes a new 0..3 slider. The normaliser gives undeclared names the exact
    default range and label == name; a 2-letter one is likely a typo, a 1-letter one is flagged as undeclared."""
    out = []
    for name, p in (spec.get("params") or {}).items():
        if not isinstance(p, dict) or p.get("label") != name or any(p.get(k) != v for k, v in AUTO_SLIDER.items()):
            continue
        if len(name) >= 2:
            out.append(_fail("inferred-slider", f"param '{name}' was not declared; the expression name became a default 0..3 slider (likely a typo)",
                             f"fix the spelling of '{name}' in the expression, or declare it in params with a label, min, max and value", ids=[name]))
        else:
            out.append(_warn("inferred-slider-undeclared", f"param '{name}' was not declared and got a default 0..3 slider",
                             f"declare '{name}' in params with a descriptive label and a sensible range", ids=[name]))
    return out


MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def rule_temporal_order(spec: dict) -> list[Finding]:
    """D2: month or weekday labels must be in calendar order (alphabetical months are a known LLM failure)."""
    out = []
    for o in _bars(spec):
        if o.get("frames"):
            continue
        names = [str(x).strip().lower()[:3] for x in o.get("labels") or []]
        for calendar in (MONTHS, WEEKDAYS):
            if len(names) >= 3 and all(n in calendar for n in names):
                positions = [calendar.index(n) for n in names]
                if positions != sorted(positions):
                    out.append(_fail("temporal-order", f"bars '{o['id']}' list months/days out of calendar order",
                                     "order the labels Jan, Feb, Mar... (or Mon, Tue...) and set axis_kind to temporal", ids=[o["id"]]))
    return out


def _captions(spec: dict) -> list[str]:
    texts = [str(spec.get("title") or "")] + [str(st.get("caption") or "") for st in spec.get("steps", []) if isinstance(st, dict)]
    return [t for t in texts if t]


def rule_bar_claims(spec: dict) -> list[Finding]:
    """D18: a caption that names a bar and calls it highest/lowest must be true of the data."""
    out = []
    for o in _bars(spec):
        values, labels = o.get("values"), [str(x) for x in (o.get("labels") or [])]
        if o.get("frames") or not isinstance(values, list) or len(values) < 2 or len(labels) != len(values):
            continue
        hi, lo = max(values), min(values)
        for text in _captions(spec):
            sentences = re.split(r"[.;!?]", text.lower())
            for i, label in enumerate(labels):
                for sentence in (x for x in sentences if label.lower() in x):
                    words = set(re.findall(r"[a-z]+", sentence))
                    if words & set(TOP_WORDS) and values[i] != hi:
                        out.append(_fail("claim-vs-data", f"caption says '{label}' is the highest but its value {values[i]:g} is not the maximum ({hi:g})",
                                         f"rewrite the caption from the data: the largest bar is '{labels[values.index(hi)]}'", ids=[o["id"]]))
                    if words & set(BOTTOM_WORDS) and values[i] != lo:
                        out.append(_fail("claim-vs-data", f"caption says '{label}' is the lowest but its value {values[i]:g} is not the minimum ({lo:g})",
                                         f"rewrite the caption from the data: the smallest bar is '{labels[values.index(lo)]}'", ids=[o["id"]]))
    return out


def rule_caption_numbers(spec: dict) -> list[Finding]:
    """D17: a number typed into a caption should be a value of the bars (or a total/percentage computed from them)."""
    out = []
    for o in _bars(spec):
        values = o.get("values")
        if o.get("frames") or not isinstance(values, list) or not all(isinstance(v, (int, float)) for v in values):
            continue
        total = sum(values)
        known = set(values) | {total, len(values)}
        known |= {round(100 * v / total, d) for v in values for d in (0, 1)} if total else set()
        for text in _captions(spec):
            for raw in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])", text):
                n = float(raw)
                if not any(math.isclose(n, k, rel_tol=0.005, abs_tol=0.051) for k in known):
                    out.append(_warn("unsourced-number", f"caption mentions {raw}, which is not a bar value, total or share of '{o['id']}'",
                                     "use a number that comes from the data, or remove it", ids=[o["id"]]))
    return out


def rule_bar_scale(spec: dict) -> list[Finding]:
    """D3 / D22: bars need a zero baseline, so negative values need a different chart; huge ratios hide the small bars."""
    out = []
    for o in _bars(spec):
        values = o.get("values")
        if o.get("frames") or not isinstance(values, list) or not all(isinstance(v, (int, float)) for v in values):
            continue
        if any(v < 0 for v in values):
            out.append(_warn("bar-negative", f"bars '{o['id']}' include negative values", "bars hang from zero; check the axis shows the negative side clearly", ids=[o["id"]]))
        positive = [v for v in values if v > 0]
        if positive and max(positive) / min(positive) > MAX_DYNAMIC_RANGE:
            out.append(_warn("bar-dynamic-range", f"bars '{o['id']}' differ by more than {MAX_DYNAMIC_RANGE}x, so the small ones are unreadable",
                             "show the small categories on a separate panel or group them as 'Other'", ids=[o["id"]]))
    return out


def _series(spec: dict) -> list[dict]:
    return [o for o in spec.get("objects", []) if isinstance(o, dict) and o.get("type") in ("plot", "line", "vector", "point")]


def _hex(color) -> tuple[float, float, float] | None:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(color or "").strip())
    return tuple(int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4)) if m else None


def _lab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    x = (0.4124 * lin[0] + 0.3576 * lin[1] + 0.1805 * lin[2]) / 0.95047
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    z = (0.0193 * lin[0] + 0.1192 * lin[1] + 0.9505 * lin[2]) / 1.08883
    f = lambda v: v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116   # noqa: E731
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _simulate(rgb: tuple[float, float, float], matrix) -> tuple[float, float, float]:
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    out = [min(1.0, max(0.0, sum(m * c for m, c in zip(row, lin)))) for row in matrix]
    return tuple(12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in out)


def rule_series_labels(spec: dict) -> list[Finding]:
    """D14: with two or more plotted series, every one needs its own name so a reader can tell them apart."""
    plots = [o for o in _series(spec) if o.get("type") == "plot"]
    if len(plots) < 2:
        return []
    out = [_fail("series-unlabelled", f"'{o['id']}' is one of {len(plots)} series but has no label", "give every series a short label (its name)", ids=[o["id"]])
           for o in plots if not str(o.get("label") or "").strip()]
    names = [str(o["label"]).strip().lower() for o in plots if str(o.get("label") or "").strip()]
    if len(set(names)) != len(names):
        out.append(_fail("series-duplicate-label", "two series share the same label", "label each series with a different name"))
    return out


def rule_series_colours(spec: dict) -> list[Finding]:
    """D9 / D12: not too many colours, and two series must stay apart for colour-blind readers unless one is dashed."""
    out = []
    # only curves are told apart by colour; points and vectors carry their own labels
    coloured = [(o, _hex(o.get("color"))) for o in _series(spec) if o.get("type") in ("plot", "line") and _hex(o.get("color"))]
    distinct = {c for _, c in coloured}
    if len(distinct) > HARD_MAX_COLOURS:
        out.append(_fail("too-many-colours", f"{len(distinct)} distinct series colours (limit {HARD_MAX_COLOURS})", "group the minor series or label them directly and use one colour"))
    elif len(distinct) > MAX_COLOURS:
        out.append(_warn("too-many-colours", f"{len(distinct)} distinct series colours (prefer at most {MAX_COLOURS})", "group the minor series"))
    for n, (a, ca) in enumerate(coloured):
        for b, cb in coloured[n + 1:]:
            if ca == cb or bool(a.get("dashed")) != bool(b.get("dashed")):
                continue   # a shared colour is deliberate; a dash pattern tells them apart without colour
            worst = min((math.dist(_lab(_simulate(ca, m)), _lab(_simulate(cb, m))), name) for name, m in CVD_MATRICES.items())
            if worst[0] < MIN_CVD_DISTANCE:
                both_labelled = bool(str(a.get("label") or "").strip() and str(b.get("label") or "").strip())
                make = _warn if both_labelled else _fail   # direct labels already tell labelled series apart
                out.append(make("cvd-unsafe", f"'{a['id']}' and '{b['id']}' look almost the same under {worst[1]} (distance {worst[0]:.0f}, need {MIN_CVD_DISTANCE})",
                                 "pick colours from a colour-blind-safe palette (blue #0072B2 and orange #E69F00) or make one series dashed", ids=[a["id"], b["id"]]))
    return out


def rule_plot_domain(spec: dict) -> list[Finding]:
    """D20: a plot's x range must be a real interval that covers the points it draws."""
    out = []
    for o in (x for x in _series(spec) if x.get("type") == "plot"):
        lo, hi = o.get("xmin"), o.get("xmax")
        if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo >= hi:
            out.append(_fail("plot-bad-domain", f"plot '{o['id']}' has xmin {lo:g} >= xmax {hi:g}", "make xmin smaller than xmax", ids=[o["id"]]))
            continue
        xs = [p[0] for p in o.get("points") or [] if isinstance(p, (list, tuple)) and p and isinstance(p[0], (int, float))]
        if xs and isinstance(lo, (int, float)) and min(xs) < lo or xs and isinstance(hi, (int, float)) and max(xs) > hi:
            out.append(_fail("plot-domain-short", f"plot '{o['id']}' has points outside its x range [{lo}, {hi}]", "widen xmin/xmax to cover every point", ids=[o["id"]]))
    return out


def rule_table_integrity(spec: dict) -> list[Finding]:
    """D19 for tables: rectangular rows, header/row-label counts match, heat tables are numeric."""
    out = []
    for o in (x for x in spec.get("objects", []) if isinstance(x, dict) and x.get("type") == "table"):
        rows = o.get("rows") if isinstance(o.get("rows"), list) else []
        widths = {len(r) for r in rows if isinstance(r, list)}
        if len(widths) > 1:
            out.append(_fail("table-ragged", f"table '{o['id']}' rows have different lengths {sorted(widths)}", "give every row the same number of cells (use '' for empty)", ids=[o["id"]]))
        elif widths and o.get("header") and len(o["header"]) != widths.copy().pop():
            out.append(_fail("table-header-count", f"table '{o['id']}' has {len(o['header'])} headers for {widths.copy().pop()} columns", "one header per column", ids=[o["id"]]))
        if o.get("rowlabels") and len(o["rowlabels"]) != len(rows):
            out.append(_fail("table-rowlabel-count", f"table '{o['id']}' has {len(o['rowlabels'])} row labels for {len(rows)} rows", "one row label per row", ids=[o["id"]]))
        if o.get("heat") and any(not isinstance(c, (int, float)) or not math.isfinite(c) for r in rows if isinstance(r, list) for c in r):
            out.append(_fail("heat-non-numeric", f"heat table '{o['id']}' has a non-numeric cell", "a heat table colours numbers; make every cell a number", ids=[o["id"]]))
    return out


def rule_banned_encodings(spec: dict) -> list[Finding]:
    """D5 / D11 / D24: two y axes, rainbow colormaps and 3D bars or pies are never acceptable."""
    out = []
    for o in (x for x in spec.get("objects", []) if isinstance(x, dict)):
        if BANNED_KEYS & set(o):
            out.append(_fail("dual-axis", f"'{o.get('id')}' uses a second y axis", "draw two small charts, or index both series to 100; never two y axes", ids=[str(o.get("id"))]))
        cmap = str(o.get("cmap") or o.get("colormap") or "").lower()
        if cmap in BANNED_COLORMAPS:
            out.append(_fail("bad-colormap", f"'{o.get('id')}' uses the '{cmap}' colormap", "use a perceptually uniform map such as 'viridis'", ids=[str(o.get("id"))]))
        if any(w in str(o.get("type", "")).lower() for w in BANNED_TYPES_WORDS):
            out.append(_fail("3d-decoration", f"'{o.get('id')}' is a 3D bar/pie chart", "draw a flat 2D chart", ids=[str(o.get("id"))]))
    return out


RULES: list[Callable[[dict], list[Finding]]] = [rule_bar_sort, rule_temporal_order, rule_bar_integrity, rule_axis_units, rule_inferred_slider,
                                          rule_bar_claims, rule_caption_numbers, rule_bar_scale,
                                          rule_series_labels, rule_series_colours, rule_plot_domain, rule_table_integrity, rule_banned_encodings]


def semantic_findings(spec: dict) -> list[Finding]:
    return [f for rule in RULES for f in rule(spec)]
