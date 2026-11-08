"""Pure geometry / readability checks over a scene graph (no browser needed).

Input is the list returned by ``player.sceneGraph()``:
``[{id, kind, text?, box:{x,y,w,h}, z, visible, ...optional extras}]`` with boxes in CSS px relative
to the scene container. Every check returns a list of ``Finding`` that already carries a repair hint
written for a weak LLM: it names the object ids, the measured value, the limit, and one concrete edit.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass, field

# ---- thresholds (all in one place; see docs/SCENE_VERIFY.md for the reasoning) ----
BOUNDS_TOL_PX = 1.5            # boxes may stick out by sub-pixel rounding only
EDGE_MARGIN_FRAC = 0.02        # warn if non-full-bleed content is within 2% of the edge
OVERLAP_TEXT_TEXT_FAIL = 0.10  # text over text: coverage = I / min(areaA, areaB)
OVERLAP_TEXT_SHAPE_FAIL = 0.30
OVERLAP_WARN = 0.10
MIN_FONT_PX = 12.0
MIN_CONTRAST = 4.5             # WCAG 1.4.3 normal text
MIN_CONTRAST_LARGE = 3.0       # >= 24 px (or 18.66 px bold)
LARGE_TEXT_PX = 24.0
PROXIMITY_FRAC = 0.08          # label must be within 8% of the shorter scene side of its target
ROW_TOL_PX = 8.0               # items whose centres differ by less than this form a row/column
NEAR_MISS_MIN_PX = 1.0         # 1-6 px off a shared edge = unintentional misalignment
NEAR_MISS_MAX_PX = 6.0
MIN_GROUP_SIZE = 3
SPACING_CV_MAX = 0.10          # gap stdev / mean inside a declared row or column
SYMMETRY_MIN_IOU = 0.90
BALANCE_MAX_OFFSET = 0.15
MAX_VISIBLE_TEXT = 7
INK_CELL_PX = 8                # pixel-ink bbox: grid cell size
INK_CELL_MIN_SHARE = 0.06      # a cell is ink when this share of its pixels differs (a thin line counts, noise does not)
INK_MIN_CLUSTER_FRAC = 0.02    # clusters smaller than this share of the stage (titles, legends) do not count as the drawing
INK_GAP_CELLS = 3              # ink cells this close (24px) belong to the same drawing; a lone title is its own small cluster
INK_EDGE_PX = 2                # ignore the outer pixels so a stage border is not content
INK_MIN_DISTANCE = 40          # colour distance that counts as "differs" (ignores faint borders)
FILL_3D_SPAN_FRAC = 0.85       # 3D only: a figure this tall or wide is limited by the stage shape, not too small
MIN_FILL_FRAC = 0.55           # the content bbox should cover at least this share of the stage
FRUSTUM_EDGE_PX = 2.0          # a 3D surface this close to (or past) the stage edge is cut by the camera
LABEL_KINDS = ("tick", "axis")        # engine kinds that are text labels but report no 'text'
MESH_KINDS = ("surface", "surface3d", "mesh", "mesh3d")
CURVE_KINDS = {"plot"}   # a curve is clipped by the stage, so its reported box may legitimately run past the edge
BACKGROUND_KINDS = {"background", "axes", "axes3d", "grid", "group", "container"}


@dataclass
class Finding:
    stage: str
    check: str
    severity: str  # "fail" | "warn"
    message: str
    hint: str = ""
    ids: list[str] = field(default_factory=list)
    viewport: str | None = None
    t: float | None = None
    measured: dict = field(default_factory=dict)
    threshold: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# ---- helpers ----
def _box(item: dict) -> tuple[float, float, float, float]:
    b = item["box"]
    return b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]


def _area(item: dict) -> float:
    b = item["box"]
    return max(0.0, b["w"]) * max(0.0, b["h"])


def _finite(item: dict) -> bool:
    b = item.get("box") or {}
    return all(isinstance(b.get(k), (int, float)) and math.isfinite(b[k]) for k in ("x", "y", "w", "h"))


def has_text(item: dict) -> bool:
    return bool((item.get("text") or "").strip()) or item.get("kind") in LABEL_KINDS


def shown(items: list[dict]) -> list[dict]:
    return [i for i in items if i.get("visible", True) and _finite(i)]


def _intersection(a: dict, b: dict) -> tuple[float, float, float]:
    ax0, ay0, ax1, ay1 = _box(a)
    bx0, by0, bx1, by1 = _box(b)
    dx = min(ax1, bx1) - max(ax0, bx0)
    dy = min(ay1, by1) - max(ay0, by0)
    return (max(0.0, dx) * max(0.0, dy), dx, dy)


def _contains(outer: dict, inner: dict, tol: float = 1.0) -> bool:
    ox0, oy0, ox1, oy1 = _box(outer)
    ix0, iy0, ix1, iy1 = _box(inner)
    return ix0 >= ox0 - tol and iy0 >= oy0 - tol and ix1 <= ox1 + tol and iy1 <= oy1 + tol


def enrich(items: list[dict], spec: dict) -> list[dict]:
    """Fill optional per-object fields (labels, contains, ...) from the spec when the engine omits them."""
    by_id = {o.get("id"): o for o in spec.get("objects", [])}
    keys = ("labels", "annotates", "contains", "offscreenOk", "fullBleed", "opaque", "group", "decor")
    out = []
    for it in items:
        src = by_id.get(it.get("id"), {})
        merged = dict(it)
        for k in keys:
            if merged.get(k) is None and src.get(k) is not None:
                merged[k] = src[k]
        if merged.get("opaque") is None:
            merged["opaque"] = bool(src.get("bg") or src.get("fill"))
        out.append(merged)
    return out


def _related(a: dict, b: dict) -> bool:
    """True when the spec says the two objects are meant to overlap (label on target, container, ...)."""
    def lst(v):
        return v if isinstance(v, list) else ([v] if v else [])
    if a["id"].startswith(b["id"] + ".") or b["id"].startswith(a["id"] + "."):
        return True  # 'g.A' is a part of 'g': the engine reports a group and its pieces
    for x, y in ((a, b), (b, a)):
        if y["id"] in lst(x.get("contains")) or y["id"] in lst(x.get("annotates")) or y["id"] in lst(x.get("labels")):
            return True
    return False


def _msv(a: dict, b: dict, dx: float, dy: float) -> str:
    """Minimum separation vector as a sentence: the smallest axis-aligned move that clears the overlap."""
    ax0, ay0, ax1, ay1 = _box(a)
    bx0, by0, bx1, by1 = _box(b)
    if dx <= dy:
        sign = 1 if (bx0 + bx1) >= (ax0 + ax1) else -1
        return f"move '{b['id']}' {'right' if sign > 0 else 'left'} by {math.ceil(dx) + 2}px (or '{a['id']}' the other way)"
    sign = 1 if (by0 + by1) >= (ay0 + ay1) else -1
    return f"move '{b['id']}' {'down' if sign > 0 else 'up'} by {math.ceil(dy) + 2}px (or '{a['id']}' the other way)"


# ---- geometry checks ----
def check_overlaps(items: list[dict], stage: str, viewport: str | None, t: float | None, severity_override: str | None = None,
                   text_only: bool = False) -> list[Finding]:
    """text_only: in 3D the box of a surface, path or arrow is a loose bounding box, so only text against text counts."""
    vis = [i for i in shown(items) if i.get("kind") not in BACKGROUND_KINDS]
    out: list[Finding] = []
    for n, a in enumerate(vis):
        for b in vis[n + 1:]:
            if not (has_text(a) or has_text(b)) or (text_only and not (has_text(a) and has_text(b))):
                continue
            inter, dx, dy = _intersection(a, b)
            if inter <= 0:
                continue
            if has_text(a) != has_text(b):
                t_item, o_item = (a, b) if has_text(a) else (b, a)
                if _contains(o_item, t_item) and o_item.get("opaque") and o_item.get("z", 0) > t_item.get("z", 0):
                    out.append(Finding(stage, "text-hidden-behind-shape", "fail",
                                       f"text '{t_item['id']}' is inside opaque shape '{o_item['id']}' but drawn underneath it",
                                       f"raise z of '{t_item['id']}' above z={o_item.get('z', 0)} or lower '{o_item['id']}'",
                                       [t_item["id"], o_item["id"]], viewport, t))
                    continue
            if _related(a, b):
                continue
            cover = inter / max(1e-9, min(_area(a), _area(b)))
            both_text = has_text(a) and has_text(b)
            limit = OVERLAP_TEXT_TEXT_FAIL if both_text else OVERLAP_TEXT_SHAPE_FAIL
            # a big shape that fully contains the text is a container, not a collision
            text_item, other = (a, b) if has_text(a) else (b, a)
            if not both_text and _contains(other, text_item):
                continue
            if cover <= OVERLAP_WARN:
                continue
            fail = cover > limit
            sev = severity_override or ("fail" if fail else "warn")
            out.append(Finding(stage, "overlap", sev,
                               f"'{a['id']}' and '{b['id']}' overlap by {cover:.0%} of the smaller box",
                               _msv(a, b, dx, dy), [a["id"], b["id"]], viewport, t,
                               {"coverage": round(cover, 3)}, {"max": limit}))
            if (not both_text) and other.get("z", 0) > text_item.get("z", 0) and other.get("opaque"):
                out.append(Finding(stage, "text-hidden-behind-shape", sev,
                                   f"text '{text_item['id']}' is partly covered by '{other['id']}' (higher z)",
                                   f"raise z of '{text_item['id']}' or move it clear of '{other['id']}'",
                                   [text_item["id"], other["id"]], viewport, t))
    return out


def check_bounds(items: list[dict], width: float, height: float, stage: str, viewport: str | None, t: float | None,
                 severity_override: str | None = None) -> list[Finding]:
    out: list[Finding] = []
    for it in items:
        if not it.get("visible", True):
            continue
        if not _finite(it) or it.get("behindCamera"):
            out.append(Finding(stage, "behind-camera", "fail",
                               f"object '{it['id']}' is behind the camera or has a non-finite screen box",
                               f"move '{it['id']}' in front of the camera (reduce its depth coordinate) or move the camera back",
                               [it["id"]], viewport, t))
            continue
        if it.get("offscreenOk") or it.get("kind") in BACKGROUND_KINDS or it.get("kind") in CURVE_KINDS:
            continue
        x0, y0, x1, y1 = _box(it)
        over = max(-x0, -y0, x1 - width, y1 - height)
        if over > BOUNDS_TOL_PX:
            dx = 0 if x0 >= 0 and x1 <= width else (-x0 if x0 < 0 else width - x1)
            dy = 0 if y0 >= 0 and y1 <= height else (-y0 if y0 < 0 else height - y1)
            out.append(Finding(stage, "off-viewport", severity_override or "fail",
                               f"'{it['id']}' extends {over:.0f}px outside the {width:.0f}x{height:.0f} scene",
                               f"shift '{it['id']}' by dx={dx:.0f}px, dy={dy:.0f}px, or shrink it; at narrow widths keep positions relative to the scene width",
                               [it["id"]], viewport, t, {"overflow_px": round(over, 1)}, {"max": BOUNDS_TOL_PX}))
        elif not it.get("fullBleed"):
            m = EDGE_MARGIN_FRAC * min(width, height)
            if min(x0, y0, width - x1, height - y1) < m:
                out.append(Finding(stage, "edge-margin", "warn",
                                   f"'{it['id']}' is within {m:.0f}px of the scene edge",
                                   f"inset '{it['id']}' by at least {m:.0f}px from every edge", [it["id"]], viewport, t))
    return out


def check_fonts(items: list[dict], stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    out = []
    for it in shown(items):
        fs = it.get("fontSize")
        if has_text(it) and isinstance(fs, (int, float)) and fs < MIN_FONT_PX:
            out.append(Finding(stage, "min-font", "fail",
                               f"text '{it['id']}' renders at {fs:.1f}px, below {MIN_FONT_PX:.0f}px",
                               f"raise the font size of '{it['id']}' to at least {MIN_FONT_PX:.0f}px as rendered at this viewport (scale text more slowly than the layout on narrow screens)",
                               [it["id"]], viewport, t, {"font_px": round(fs, 1)}, {"min": MIN_FONT_PX}))
    return out


def check_label_proximity(items: list[dict], width: float, height: float, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    vis = {i["id"]: i for i in shown(items)}
    limit = PROXIMITY_FRAC * min(width, height)
    out = []
    for it in vis.values():
        target_id = it.get("labels")
        if not isinstance(target_id, str) or target_id not in vis:
            continue
        target = vis[target_id]
        d = _gap(it, target)
        rivals = [o for o in vis.values() if o["id"] not in (it["id"], target_id) and not has_text(o)
                  and o.get("kind") not in BACKGROUND_KINDS]
        nearer = [o["id"] for o in rivals if _gap(it, o) < d - 1.0]
        if d > limit or nearer:
            why = f"{d:.0f}px from its target (limit {limit:.0f}px)" if d > limit else f"closer to {nearer[0]!r} than to its target"
            out.append(Finding(stage, "label-proximity", "fail",
                               f"label '{it['id']}' for '{target_id}' is {why}",
                               f"move '{it['id']}' to touch or sit within {limit:.0f}px of '{target_id}' and farther from other shapes",
                               [it["id"], target_id], viewport, t, {"gap_px": round(d, 1)}, {"max": round(limit, 1)}))
    return out


def _gap(a: dict, b: dict) -> float:
    ax0, ay0, ax1, ay1 = _box(a)
    bx0, by0, bx1, by1 = _box(b)
    dx = max(0.0, max(ax0 - bx1, bx0 - ax1))
    dy = max(0.0, max(ay0 - by1, by0 - ay1))
    return math.hypot(dx, dy)


def _clusters(values: list[tuple[float, dict]], tol: float) -> list[list[tuple[float, dict]]]:
    values = sorted(values, key=lambda v: v[0])
    groups: list[list[tuple[float, dict]]] = []
    for v in values:
        if groups and v[0] - groups[-1][-1][0] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


def _near_misses(values: list[float]) -> list[int]:
    """Indices of values 1-6 px away from the cluster median (visible-but-unintentional offsets)."""
    med = statistics.median(values)
    return [i for i, v in enumerate(values) if NEAR_MISS_MIN_PX < abs(v - med) <= NEAR_MISS_MAX_PX]


def check_alignment(items: list[dict], stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    """Infer rows (similar centre y) and columns (similar centre x); flag a group only when every
    shared-edge choice (start / centre / end) still has a near miss, so mixed heights do not trip it."""
    cand = [i for i in shown(items) if has_text(i) and i.get("kind") not in BACKGROUND_KINDS | set(LABEL_KINDS)]   # projected 3D ticks sit on rotated axes, not on a layout grid
    out = []
    for axis, centre, edges in (
        ("row", lambda i: i["box"]["y"] + i["box"]["h"] / 2, (lambda i: i["box"]["y"], lambda i: i["box"]["y"] + i["box"]["h"] / 2, lambda i: i["box"]["y"] + i["box"]["h"])),
        ("column", lambda i: i["box"]["x"] + i["box"]["w"] / 2, (lambda i: i["box"]["x"], lambda i: i["box"]["x"] + i["box"]["w"] / 2, lambda i: i["box"]["x"] + i["box"]["w"])),
    ):
        for grp in _clusters([(centre(i), i) for i in cand], ROW_TOL_PX):
            if len(grp) < MIN_GROUP_SIZE:
                continue
            members = [m for _, m in grp]
            per_edge = [_near_misses([edge(m) for m in members]) for edge in edges]
            if all(per_edge):
                best = min(per_edge, key=len)
                bad = [members[i]["id"] for i in best]
                out.append(Finding(stage, "alignment", "fail",
                                   f"{axis} of {len(members)} items has {len(bad)} off by 1-{NEAR_MISS_MAX_PX:.0f}px: {bad}",
                                   f"snap {bad} to exactly the same {'y' if axis == 'row' else 'x'} edge as the others in the {axis}",
                                   bad, viewport, t, {"near_misses": len(bad), "group": len(members)}, {"tolerance_px": NEAR_MISS_MIN_PX}))
    return out


def check_spacing(items: list[dict], spec: dict, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    """Declared rows/columns (spec.groups = {name: {layout: row|column}}) must have even gaps."""
    out = []
    groups = spec.get("groups") or {}
    vis = shown(items)
    for name, g in groups.items():
        members = [i for i in vis if i.get("group") == name]
        if len(members) < 3:
            continue
        horizontal = g.get("layout", "row") == "row"
        members.sort(key=lambda i: i["box"]["x"] if horizontal else i["box"]["y"])
        gaps = []
        for p, q in zip(members, members[1:]):
            pb, qb = p["box"], q["box"]
            gaps.append((qb["x"] - (pb["x"] + pb["w"])) if horizontal else (qb["y"] - (pb["y"] + pb["h"])))
        mean = statistics.fmean(gaps)
        cv = statistics.pstdev(gaps) / abs(mean) if abs(mean) > 1e-6 else 0.0
        if cv > SPACING_CV_MAX:
            out.append(Finding(stage, "spacing", "fail",
                               f"group '{name}' has uneven gaps {[round(x) for x in gaps]} (cv {cv:.2f})",
                               f"set the gap between consecutive items of '{name}' to the same value (about {mean:.0f}px)",
                               [m["id"] for m in members], viewport, t, {"cv": round(cv, 3)}, {"max": SPACING_CV_MAX}))
    return out


def check_symmetry(items: list[dict], spec: dict, width: float, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    sym = spec.get("symmetric")
    if not sym:
        return []
    ids = sym.get("ids") if isinstance(sym, dict) else None
    vis = [i for i in shown(items) if (ids is None or i["id"] in ids)]
    if len(vis) < 2:
        return []
    mirrored = [{"x": width - (i["box"]["x"] + i["box"]["w"]), "y": i["box"]["y"], "w": i["box"]["w"], "h": i["box"]["h"]} for i in vis]

    def iou(a, b):
        ix = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
        iy = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
        inter = ix * iy
        union = a["w"] * a["h"] + b["w"] * b["h"] - inter
        return inter / union if union > 0 else 0.0

    scores = [max(iou(m, o["box"]) for o in vis) for m in mirrored]
    mean = statistics.fmean(scores)
    if mean < SYMMETRY_MIN_IOU:
        worst = vis[scores.index(min(scores))]["id"]
        return [Finding(stage, "symmetry", "fail", f"declared mirror symmetry only reaches IoU {mean:.2f}; worst item '{worst}'",
                        f"mirror '{worst}' across the vertical centre line x={width / 2:.0f}px so its counterpart lands at the same height and size",
                        [worst], viewport, t, {"mean_iou": round(mean, 3)}, {"min": SYMMETRY_MIN_IOU})]
    return []


def check_balance_density(items: list[dict], width: float, height: float, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    vis = [i for i in shown(items) if i.get("kind") not in BACKGROUND_KINDS]
    out = []
    texts = [i for i in vis if has_text(i)]
    if len(texts) > MAX_VISIBLE_TEXT:
        out.append(Finding(stage, "density", "warn", f"{len(texts)} text objects are visible at once (limit {MAX_VISIBLE_TEXT})",
                           "split the frame into steps so at most 7 text items show together", [i["id"] for i in texts], viewport, t))
    total = sum(_area(i) for i in vis)
    if total > 0:
        cx = sum(_area(i) * (i["box"]["x"] + i["box"]["w"] / 2) for i in vis) / total
        cy = sum(_area(i) * (i["box"]["y"] + i["box"]["h"] / 2) for i in vis) / total
        off = max(abs(cx - width / 2) / width, abs(cy - height / 2) / height)
        if off > BALANCE_MAX_OFFSET:
            out.append(Finding(stage, "balance", "warn", f"visual weight is {off:.0%} off-centre (limit {BALANCE_MAX_OFFSET:.0%})",
                               "spread content so the heaviest objects sit nearer the middle of the scene", [], viewport, t))
    return out


def _spans_stage(box_w: float, box_h: float, width: float, height: float) -> bool:
    """3D figures are roughly cubic, so on a wide stage the height (or on a tall stage the width) is the limit."""
    return box_w >= FILL_3D_SPAN_FRAC * width or box_h >= FILL_3D_SPAN_FRAC * height


def check_fill(items: list[dict], width: float, height: float, stage: str, viewport: str | None, t: float | None, is_3d: bool = False) -> list[Finding]:
    """The main content (union bounding box of everything shown, minus 'decor') should fill most of the stage."""
    boxes = [_box(i) for i in shown(items) if not i.get("decor") and i["box"]["w"] > 0 and i["box"]["h"] > 0]
    if not boxes or width <= 0 or height <= 0:
        return []
    x0, y0 = max(0, min(b[0] for b in boxes)), max(0, min(b[1] for b in boxes))
    x1, y1 = min(width, max(b[2] for b in boxes)), min(height, max(b[3] for b in boxes))
    frac = max(0.0, x1 - x0) * max(0.0, y1 - y0) / (width * height)
    if frac >= MIN_FILL_FRAC or (is_3d and _spans_stage(x1 - x0, y1 - y0, width, height)):
        return []
    return [Finding(stage, "empty-space", "fail", f"the content covers only {frac:.0%} of the {width:.0f}x{height:.0f} stage (needs {MIN_FILL_FRAC:.0%})",
                    "make the main drawing larger (zoom in, widen the axis range to the data, reduce margins) so it fills most of the stage",
                    [], viewport, t, {"fill": round(frac, 3)}, {"min": MIN_FILL_FRAC})]


def check_ink_fill(ink: dict, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    """Pixel version of check_fill: the union bbox of the larger clusters of drawn pixels (not of reported boxes) should fill most of the stage."""
    area = ink["w"] * ink["h"]
    if not ink["box"] or area <= 0:
        return []
    x0, y0, x1, y1 = ink["box"]
    frac = (x1 - x0) * (y1 - y0) / area
    if frac >= MIN_FILL_FRAC:
        return []
    return [Finding(stage, "empty-space", "fail", f"the drawn content covers only {frac:.0%} of the stage (needs {MIN_FILL_FRAC:.0%})",
                    "make the main drawing larger (zoom in, widen the axis range to the data, reduce margins) so it fills most of the stage",
                    [], viewport, t, {"fill": round(frac, 3)}, {"min": MIN_FILL_FRAC})]


def check_frustum_cut(items: list[dict], spec: dict, width: float, height: float, stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    """3D only: a projected surface touching or crossing the stage edge has been cut off by the camera."""
    if spec.get("kind") != "3d":
        return []
    out = []
    for it in shown(items):
        if it.get("kind") not in MESH_KINDS:
            continue
        x0, y0, x1, y1 = _box(it)
        cut = [side for side, hit in (("left", x0 <= FRUSTUM_EDGE_PX), ("top", y0 <= FRUSTUM_EDGE_PX),
                                      ("right", x1 >= width - FRUSTUM_EDGE_PX), ("bottom", y1 >= height - FRUSTUM_EDGE_PX)) if hit]
        if cut:
            out.append(Finding(stage, "frustum-cut", "fail", f"3D surface '{it['id']}' reaches the {'/'.join(cut)} edge of the stage, so the camera cuts it off",
                               "move the camera back (larger distance) or scale the surface down so it sits fully inside the view",
                               [it["id"]], viewport, t, {"edges": cut}, {"edge_px": FRUSTUM_EDGE_PX}))
    return out


def geometry_findings(items: list[dict], spec: dict, width: float, height: float, stage: str,
                      viewport: str | None, t: float | None) -> list[Finding]:
    """All resting-frame geometry checks, in one call."""
    items = enrich(items, spec)
    return (check_bounds(items, width, height, stage, viewport, t)
            + check_overlaps(items, stage, viewport, t, text_only=spec.get("kind") == "3d")
            + check_fonts(items, stage, viewport, t)
            + check_label_proximity(items, width, height, stage, viewport, t)
            + check_alignment(items, stage, viewport, t)
            + check_spacing(items, spec, stage, viewport, t)
            + check_symmetry(items, spec, width, stage, viewport, t)
            + check_balance_density(items, width, height, stage, viewport, t)
            + check_frustum_cut(items, spec, width, height, stage, viewport, t))


# ---- colour ----
def _lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb) -> float:
    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(fg, bg) -> float:
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def check_contrast(measures: list[dict], fonts: dict[str, float], stage: str, viewport: str | None, t: float | None) -> list[Finding]:
    """measures: [{id, fg:[r,g,b], bg:[r,g,b]}] sampled from rendered pixels."""
    out = []
    for m in measures:
        ratio = contrast_ratio(m["fg"], m["bg"])
        need = MIN_CONTRAST_LARGE if fonts.get(m["id"], 0) >= LARGE_TEXT_PX else MIN_CONTRAST
        if ratio < need:  # no rounding: 4.499 fails
            out.append(Finding(stage, "contrast", "fail",
                               f"text '{m['id']}' has contrast {ratio:.2f}:1 against its background (needs {need}:1)",
                               f"change the colour of '{m['id']}' (or its background) so the contrast ratio is at least {need}:1; light text on a dark fill or the reverse",
                               [m["id"]], viewport, t, {"ratio": round(ratio, 2)}, {"min": need}))
    return out


def signature(items: list[dict]) -> str:
    """Stable fingerprint of a scene graph, used to tell whether a control changed anything."""
    rows = []
    for i in items:
        b = i.get("box") or {}
        rows.append((i.get("id"), bool(i.get("visible", True)), round(b.get("x", 0), 1), round(b.get("y", 0), 1),
                     round(b.get("w", 0), 1), round(b.get("h", 0), 1), i.get("text")))
    return repr(rows)
