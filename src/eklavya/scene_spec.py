"""Scene spec: the small JSON a (possibly weak) model writes, and the lenient normaliser.

A scene is flat JSON: a title, optional slider `params`, a list of `objects` drawn in order,
and ordered `steps` (caption + which objects to reveal). `normalise_scene` turns whatever the
model wrote into the strict form the browser engine (static/scenes/engine.js) draws, fixing
common slips (aliases, strings for numbers, a single string where a list belongs) and
raising `SceneSpecError` with short, specific messages when it can't. Everything in the spec
is DATA: text is escaped by the engine, colours are palette names or hex, expressions use a
tiny math whitelist, and there are no URLs, HTML or scripts anywhere in the vocabulary.

Eight one-line TEMPLATES (function_explorer, vector_transform, ...) expand into full specs
here, so the author fills a few fields and the engine only ever sees the full form.
"""

from __future__ import annotations

import json
import math
import re

# ---- limits (abuse / runaway-render guards) ----------------------------------------------
MAX_SPEC_BYTES = 60_000
MAX_OBJECTS = 60
MAX_STEPS = 40
MAX_PARAMS = 6
MAX_TEXT = 400
MAX_EXPR = 200
MAX_POINTS = 300
MAX_NODES = 40
MAX_EDGES = 120
MAX_BARS = 40
MAX_TABLE = 14          # rows and columns
MAX_CODE_LINES = 40
MAX_DURATION = 600.0

# ---- vocabulary ---------------------------------------------------------------------------
TYPES_2D = ("plot", "vector", "point", "shape", "line")
TYPES_PANEL = ("text", "equation", "table", "bars", "graph", "code")
TYPES_3D = ("surface3d", "arrows3d", "points3d", "descent")
ALL_TYPES = TYPES_2D + TYPES_PANEL + TYPES_3D

TYPE_ALIASES = {
    "function": "plot", "curve": "plot", "fn": "plot", "line_plot": "plot", "series": "plot",
    "arrow": "vector", "vec": "vector",
    "dot": "point", "marker": "point",
    "rect": "shape", "circle": "shape", "ellipse": "shape", "polygon": "shape", "square": "shape",
    "triangle": "shape",
    "segment": "line",
    "label": "text", "note": "text", "caption": "text", "title": "text", "paragraph": "text",
    "tex": "equation", "math": "equation", "formula": "equation", "latex": "equation",
    "grid": "table", "matrix": "table", "heatmap": "table",
    "bar": "bars", "barchart": "bars", "bar_chart": "bars", "histogram": "bars",
    "network": "graph", "tree": "graph", "nodes": "graph", "node_graph": "graph",
    "trace": "code", "pseudocode": "code", "code_trace": "code", "code-trace": "code",
    "surface": "surface3d", "surface_3d": "surface3d", "mesh": "surface3d",
    "arrow3d": "arrows3d", "vectors3d": "arrows3d", "arrows_3d": "arrows3d", "vector3d": "arrows3d",
    "scatter3d": "points3d", "point3d": "points3d", "points_3d": "points3d",
    "gradient_descent": "descent", "path3d": "descent",
}

PALETTE = {
    "gold": "#e7b64b", "amber": "#f7d98a", "teal": "#7fd7c4", "cyan": "#5fd0e8", "blue": "#6aa7ff",
    "green": "#7fcf8a", "red": "#ff6b6b", "violet": "#b79cff", "purple": "#b79cff",
    "orange": "#ff9d5c", "pink": "#ff8fc1", "white": "#f2ede0", "gray": "#8b93a7", "grey": "#8b93a7",
    "indigo": "#4a55a8", "black": "#0b0f17", "vermilion": "#f2703a", "yellow": "#f0e442",
}
# the first four stay apart under colour-blind simulation (teal, vermilion, violet, yellow)
DEFAULT_COLORS = ["teal", "vermilion", "violet", "yellow", "blue", "pink", "green", "red"]
STAGE_LUMINANCE = 0.005   # the scene background (#0a0d1c)
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

MATH_NAMES = {"sin", "cos", "tan", "exp", "log", "ln", "sqrt", "abs", "pi", "e", "min", "max",
              "tanh", "sigmoid", "relu", "floor", "ceil", "sign", "pow", "atan", "asin", "acos"}
RESERVED_PARAM_NAMES = MATH_NAMES | {"x", "y", "z"}
# names a model uses for the distribution template's sliders (mu, sigma)
SET_ALIASES = {"mean": "mu", "std": "sigma", "sd": "sigma", "stdev": "sigma"}
ID_RE = re.compile(r"[^A-Za-z0-9_]+")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,15}$")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PLACES = ("side", "top", "bottom", "stage")

# Per-type fields (the single source for unknown-key warnings and the JSON Schema).
_NUM = {"type": ["number", "string"], "description": "number or expression in params"}
_PT = {"type": "array", "items": _NUM, "minItems": 2, "maxItems": 3}
_STR = {"type": "string", "maxLength": MAX_TEXT}
_COLOR = {"type": "string", "description": "palette name (gold, teal, blue, green, red, violet, orange, pink, white, gray) or #hex"}
OBJECT_FIELDS: dict[str, dict] = {
    "plot": {"expr": {"type": "string", "description": "y = f(x), may use params"}, "points": {"type": "array", "items": _PT},
             "xmin": _NUM, "xmax": _NUM, "color": _COLOR, "label": _STR, "dashed": {"type": "boolean"}},
    "vector": {"from": _PT, "to": _PT, "color": _COLOR, "label": _STR},
    "point": {"at": _PT, "color": _COLOR, "label": _STR},
    "shape": {"shape": {"enum": ["rect", "circle", "ellipse", "polygon"]}, "at": _PT, "w": _NUM, "h": _NUM,
              "r": _NUM, "points": {"type": "array", "items": _PT}, "color": _COLOR, "label": _STR},
    "line": {"from": _PT, "to": _PT, "points": {"type": "array", "items": _PT}, "color": _COLOR,
             "dashed": {"type": "boolean"}, "label": _STR},
    "text": {"text": _STR, "place": {"enum": list(PLACES)}, "size": {"enum": ["s", "m", "l"]}, "color": _COLOR, "at": _PT},
    "equation": {"tex": _STR, "place": {"enum": list(PLACES)}},
    "table": {"rows": {"type": "array", "items": {"type": "array"}}, "header": {"type": "array"},
              "rowlabels": {"type": "array"}, "heat": {"type": "boolean"}, "place": {"enum": list(PLACES)}},
    "bars": {"values": {"type": "array", "items": {"type": "number"}}, "labels": {"type": "array"},
             "axis_kind": {"enum": ["nominal", "ordinal", "temporal", "positional"],
                           "description": "what the labels are; nominal bars are sorted largest first"},
             "sort": {"enum": ["auto", "as_given"]}, "unit": _STR, "ylabel": _STR,
             "frames": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
             "color": _COLOR, "place": {"enum": list(PLACES)}},
    "graph": {"nodes": {"type": "array"}, "edges": {"type": "array"}, "layer_labels": {"type": "array"},
              "layout": {"enum": ["circle", "layers", "line", "tree", "grid"]}, "directed": {"type": "boolean"},
              "place": {"enum": list(PLACES)}},
    "code": {"lines": {"type": "array", "items": {"type": "string"}}, "place": {"enum": list(PLACES)}},
    "surface3d": {"expr": {"type": "string", "description": "z = f(x,y)"}, "xrange": {"type": "array"},
                  "yrange": {"type": "array"}, "color": _COLOR},
    "arrows3d": {"vectors": {"type": "array", "items": _PT}, "labels": {"type": "array"}, "color": _COLOR},
    "points3d": {"points": {"type": "array", "items": _PT}, "labels": {"type": "array"}, "color": _COLOR},
    "descent": {"on": {"type": "string"}, "start": {"type": "array"}, "lr": _NUM, "n": {"type": "integer"},
                "iter": _NUM, "color": _COLOR},
}
FIELD_ALIASES: dict[str, dict] = {
    "plot": {"y": "expr", "fn": "expr", "f": "expr", "function": "expr", "formula": "expr", "equation": "expr",
             "data": "points", "xy": "points", "x_min": "xmin", "x_max": "xmax", "colour": "color", "name": "label"},
    "vector": {"start": "from", "origin": "from", "end": "to", "vec": "to", "v": "to", "vector": "to", "colour": "color",
               "name": "label"},
    "point": {"pos": "at", "position": "at", "xy": "at", "coords": "at", "pt": "at", "p": "at", "colour": "color",
              "name": "label"},
    "shape": {"kind": "shape", "pos": "at", "center": "at", "position": "at", "width": "w", "height": "h",
              "radius": "r", "vertices": "points", "fill": "color", "colour": "color", "name": "label"},
    "line": {"start": "from", "end": "to", "p1": "from", "p2": "to", "vertices": "points", "colour": "color",
             "name": "label"},
    "text": {"content": "text", "label": "text", "caption": "text", "string": "text", "body": "text",
             "position": "place", "where": "place", "pos": "at", "colour": "color"},
    "equation": {"latex": "tex", "formula": "tex", "eq": "tex", "equation": "tex", "math": "tex", "expr": "tex",
                 "text": "tex", "position": "place", "where": "place"},
    "table": {"data": "rows", "cells": "rows", "values": "rows", "matrix": "rows", "headers": "header",
              "columns": "header", "cols": "header", "col_labels": "header", "row_labels": "rowlabels",
              "position": "place", "where": "place", "heatmap": "heat"},
    "bars": {"data": "values", "y": "values", "heights": "values", "counts": "values", "categories": "labels",
             "names": "labels", "x": "labels", "colour": "color", "position": "place", "where": "place",
             "kind": "axis_kind", "scale": "axis_kind", "axis": "axis_kind", "order": "sort", "units": "unit",
             "y_label": "ylabel"},
    "graph": {"vertices": "nodes", "links": "edges", "connections": "edges", "position": "place", "where": "place"},
    "code": {"code": "lines", "trace": "lines", "source": "lines", "program": "lines", "position": "place",
             "where": "place"},
    "surface3d": {"z": "expr", "fn": "expr", "f": "expr", "function": "expr", "formula": "expr", "x_range": "xrange",
                  "y_range": "yrange", "colour": "color"},
    "arrows3d": {"to": "vectors", "vecs": "vectors", "arrows": "vectors", "points": "vectors", "colour": "color",
                 "names": "labels"},
    "points3d": {"data": "points", "pts": "points", "colour": "color", "names": "labels"},
    "descent": {"surface": "on", "start_at": "start", "x0": "start", "learning_rate": "lr", "steps": "n",
                "iterations": "n", "progress": "iter", "colour": "color"},
}
STEP_ALIASES = {"text": "caption", "title": "caption", "say": "caption", "narration": "caption",
                "reveal": "show", "add": "show", "appear": "show", "remove": "hide",
                "highlight": "focus", "emphasize": "focus", "emphasise": "focus",
                "params": "set", "param": "set", "values": "set", "duration": "dur", "seconds": "dur"}
TOP_ALIASES = {"name": "title", "heading": "title", "scene": "objects", "elements": "objects",
               "items": "objects", "shapes": "objects", "slides": "steps", "timeline": "steps",
               "sliders": "params", "parameters": "params", "variables": "params", "controls": "params",
               "dimension": "kind", "dim": "kind", "type": "kind", "xlim": "view", "bounds": "view",
               "x_label": "xlabel", "y_label": "ylabel", "z_label": "zlabel", "xaxis": "xlabel", "yaxis": "ylabel"}


class SceneSpecError(ValueError):
    """Spec problems the author can fix. `.errors` is a list of short actionable messages."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


# ---- small coercion helpers ---------------------------------------------------------------
class _Ctx:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.params: dict[str, dict] = {}
        self.ids: dict[str, str] = {}      # id -> type
        self.sorted: dict[str, dict] = {}  # bars id -> {old 1-based index: new index}

    def err(self, path: str, msg: str):
        self.errors.append(f"{path}: {msg}")

    def warn(self, path: str, msg: str):
        self.warnings.append(f"{path}: {msg}")


def _text(v, limit=MAX_TEXT) -> str:
    s = "" if v is None else str(v)
    s = "".join(ch for ch in s if ch in "\n\t" or ord(ch) >= 32)
    return s[:limit]


def _number(v, default=None):
    """Coerce numbers, numeric strings and 'pi' style strings. None if it can't be a number."""
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else default
    if isinstance(v, str):
        s = v.strip().replace(",", ".") if re.fullmatch(r"-?\d+,\d+", v.strip()) else v.strip()
        try:
            f = float(s)
            return f if math.isfinite(f) else default
        except ValueError:
            return default
    return default


def _check_expr(expr: str, allowed: set[str], ctx: _Ctx, path: str, autoparam=True) -> str | None:
    """Validate an expression against the math whitelist. Undeclared 1-2 letter names become params."""
    expr = _text(expr, MAX_EXPR + 1).strip()
    for prefix in ("y=", "y =", "z=", "z =", "f(x)=", "f(x) =", "f(x,y)=", "f(x,y) ="):
        if expr.lower().startswith(prefix):
            expr = expr[len(prefix):].strip()
    expr = expr.replace("**", "^").replace("×", "*").replace("−", "-").replace("·", "*").replace("π", "pi")
    # implicit multiplication, a common slip: 2x -> 2*x, 3(x+1) -> 3*(x+1), (a)(b) -> (a)*(b)
    expr = re.sub(r"(?<![A-Za-z_\d.])(\d+\.?\d*)\s*([A-Za-z(])", r"\1*\2", expr)
    expr = re.sub(r"\)\s*([A-Za-z\d(])", r")*\1", expr)
    if not expr:
        ctx.err(path, "expression is empty")
        return None
    if len(expr) > MAX_EXPR:
        ctx.err(path, f"expression longer than {MAX_EXPR} chars; simplify it")
        return None
    if expr.count("(") != expr.count(")"):
        ctx.err(path, "unbalanced parentheses in expression")
        return None
    bad = re.search(r"[^\w\s+\-*/^().,]", expr)
    if bad:
        ctx.err(path, f"illegal character {bad.group()!r} in expression; use only numbers, names, + - * / ^ ( ) ,")
        return None
    for name in dict.fromkeys(IDENT_RE.findall(re.sub(r"\d+\.?\d*(?:[eE][+-]?\d+)?", " ", expr))):
        if name in MATH_NAMES or name in allowed or name in ctx.params:
            continue
        is_call = re.search(rf"\b{name}\s*\(", expr) is not None
        if autoparam and not is_call and len(name) <= 2 and name not in RESERVED_PARAM_NAMES and len(ctx.params) < MAX_PARAMS:
            ctx.params[name] = {"min": 0.0, "max": 3.0, "value": 1.0, "step": 0.05, "label": name, "auto": True}
            ctx.warn(path, f"'{name}' was not declared; added a slider 0..3 for it")
            continue
        ctx.err(path, f"unknown name '{name}'. Allowed: {', '.join(sorted(allowed))}, declared params "
                      f"({', '.join(ctx.params) or 'none'}), and sin cos tan exp log sqrt abs pi")
        return None
    return expr


def _numexpr(v, ctx: _Ctx, path: str, default=0.0):
    """A number, or a short expression of params (kept as a string for the engine)."""
    n = _number(v)
    if n is not None:
        return n
    if isinstance(v, str) and v.strip():
        out = _check_expr(v, set(), ctx, path)
        return out if out is not None else default
    ctx.err(path, f"expected a number or an expression of params, got {_text(v, 40)!r}")
    return default


def _point(v, ctx: _Ctx, path: str, dims=2, default=None):
    if isinstance(v, dict):
        v = [v.get("x"), v.get("y"), v.get("z")][: max(dims, 2)]
        v = [c for c in v if c is not None]
    if isinstance(v, str):
        v = [p for p in re.split(r"[,\s;]+", v.strip("()[] ")) if p]
    if not isinstance(v, (list, tuple)) or len(v) < dims:
        ctx.err(path, f"expected [{', '.join('xyz'[:dims])}], got {_text(v, 40)!r}")
        return default if default is not None else [0.0] * dims
    return [_numexpr(c, ctx, f"{path}[{i}]") for i, c in enumerate(list(v)[:dims])]


def _points(v, ctx: _Ctx, path: str, dims=2, minimum=1):
    if not isinstance(v, list):
        ctx.err(path, f"expected a list of [{', '.join('xyz'[:dims])}] points")
        return []
    if len(v) > MAX_POINTS:
        ctx.warn(path, f"more than {MAX_POINTS} points; truncated")
        v = v[:MAX_POINTS]
    pts = [_point(p, ctx, f"{path}[{i}]", dims) for i, p in enumerate(v)]
    if len(pts) < minimum:
        ctx.err(path, f"needs at least {minimum} point(s)")
    return pts


def _luminance(rgb: tuple[int, int, int]) -> float:
    lin = [(c / 255 / 12.92) if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _lighten_for_dark_stage(hex_colour: str, ctx: _Ctx, path: str) -> str:
    """The stage is near-black, so a dark hex (black, navy) would vanish: mix it toward white until it reads at 3:1."""
    h = hex_colour[1:]
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    rgb = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    for k in range(0, 11):
        mixed = tuple(round(c + (255 - c) * k / 10) for c in rgb)
        if (_luminance(mixed) + 0.05) / (STAGE_LUMINANCE + 0.05) >= 3.0:
            break
    if k:
        ctx.warn(path, f"colour {hex_colour} is too dark for the dark stage; lightened to #{''.join(f'{c:02x}' for c in mixed)}")
    return "#" + "".join(f"{c:02x}" for c in mixed)


def _color(v, ctx: _Ctx, path: str, default: str) -> str:
    if v is None or v == "":
        return PALETTE[default] if default in PALETTE else default
    s = str(v).strip().lower()
    if s in PALETTE:
        return PALETTE[s]
    if HEX_RE.match(s):
        return _lighten_for_dark_stage(s, ctx, path)
    ctx.warn(path, f"colour {_text(v, 20)!r} not in palette; using {default}")
    return PALETTE.get(default, default)


def _list(v) -> list:
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _place(v, default: str, ctx: _Ctx, path: str) -> str:
    s = str(v or default).lower().strip()
    s = {"right": "side", "left": "side", "panel": "side", "center": "stage", "centre": "stage",
         "main": "stage", "middle": "stage", "above": "top", "below": "bottom", "header": "top",
         "footer": "bottom"}.get(s, s)
    if s not in PLACES:
        ctx.warn(path, f"place {s!r} unknown; using {default}. Use one of {', '.join(PLACES)}")
        return default
    return s


def _clean_id(v, fallback: str) -> str:
    s = ID_RE.sub("_", str(v or "")).strip("_")[:32]
    return s or fallback


# ---- per-type object builders -------------------------------------------------------------
def _alias_fields(raw: dict, otype: str) -> dict:
    aliases = FIELD_ALIASES.get(otype, {})
    out = {}
    for k, v in raw.items():
        k2 = str(k).strip().lower()
        out[aliases.get(k2, k2)] = v
    return out


def _build_plot(o, ctx, path, base):
    if o.get("expr") is not None:
        base["expr"] = _check_expr(o["expr"], {"x"}, ctx, f"{path}.expr") or "0"
    elif o.get("points") is not None:
        base["points"] = _points(o["points"], ctx, f"{path}.points", 2, 2)
    else:
        ctx.err(path, "plot needs expr (like \"sin(x)\") or points ([[0,1],[1,3]])")
    for k in ("xmin", "xmax"):
        if o.get(k) is not None:
            n = _number(o[k])
            if n is None:
                ctx.err(f"{path}.{k}", "expected a number")
            else:
                base[k] = n
    base["dashed"] = bool(o.get("dashed"))
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["label"] = _text(o.get("label"), 80)


def _build_vector(o, ctx, path, base):
    base["from"] = _point(o["from"], ctx, f"{path}.from") if o.get("from") is not None else [0.0, 0.0]
    if o.get("to") is None:
        ctx.err(path, "vector needs to: [x, y]")
        base["to"] = [1.0, 1.0]
    else:
        base["to"] = _point(o["to"], ctx, f"{path}.to")
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["label"] = _text(o.get("label"), 80)


def _build_point(o, ctx, path, base):
    if o.get("at") is None:
        ctx.err(path, "point needs at: [x, y]")
    base["at"] = _point(o["at"], ctx, f"{path}.at") if o.get("at") is not None else [0.0, 0.0]
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["label"] = _text(o.get("label"), 80)


def _build_shape(o, ctx, path, base, raw_type):
    kind = str(o.get("shape") or raw_type or "").lower()
    kind = {"square": "rect", "box": "rect", "triangle": "polygon", "oval": "ellipse"}.get(kind, kind)
    if kind not in ("rect", "circle", "ellipse", "polygon"):
        kind = "polygon" if o.get("points") else "rect"
        ctx.warn(path, f"shape kind unknown; using {kind}")
    base["shape"] = kind
    if kind == "polygon":
        base["points"] = _points(o.get("points", []), ctx, f"{path}.points", 2, 3)
    else:
        base["at"] = _point(o["at"], ctx, f"{path}.at") if o.get("at") is not None else [0.0, 0.0]
        if kind == "circle":
            base["r"] = _numexpr(o.get("r", 1), ctx, f"{path}.r", 1.0)
        else:
            base["w"] = _numexpr(o.get("w", 2), ctx, f"{path}.w", 2.0)
            base["h"] = _numexpr(o.get("h", o.get("w", 1)), ctx, f"{path}.h", 1.0)
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["label"] = _text(o.get("label"), 80)


def _build_line(o, ctx, path, base):
    if o.get("points") is not None:
        base["points"] = _points(o["points"], ctx, f"{path}.points", 2, 2)
    elif o.get("from") is not None and o.get("to") is not None:
        base["points"] = [_point(o["from"], ctx, f"{path}.from"), _point(o["to"], ctx, f"{path}.to")]
    else:
        ctx.err(path, "line needs from + to ([x,y] each) or points [[x,y],...]")
    base["dashed"] = bool(o.get("dashed"))
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["label"] = _text(o.get("label"), 80)


def _build_text(o, ctx, path, base):
    base["text"] = _text(o.get("text"))
    if not base["text"]:
        ctx.err(path, "text object needs text")
    base["size"] = o.get("size") if o.get("size") in ("s", "m", "l") else "m"
    base["place"] = _place(o.get("place"), "side", ctx, path)
    base["color"] = _color(o.get("color"), ctx, path, "white")
    if o.get("at") is not None:
        base["at"] = _point(o["at"], ctx, f"{path}.at")


def _build_equation(o, ctx, path, base):
    tex = _text(o.get("tex")).strip().strip("$")
    base["tex"] = tex
    if not tex:
        ctx.err(path, "equation needs tex, e.g. \"y = a x^2 + b\"")
    base["place"] = _place(o.get("place"), "side", ctx, path)


def _build_table(o, ctx, path, base):
    rows = o.get("rows")
    if isinstance(rows, str):
        rows = [r.split() for r in rows.strip().splitlines()]
    if not isinstance(rows, list) or not rows:
        ctx.err(path, "table needs rows: [[...],[...]]")
        rows = [[""]]
    if rows and not isinstance(rows[0], (list, tuple)):  # flat list -> one column
        rows = [[c] for c in rows]
    if len(rows) > MAX_TABLE or any(len(r) > MAX_TABLE for r in rows if isinstance(r, (list, tuple))):
        ctx.warn(path, f"table limited to {MAX_TABLE}x{MAX_TABLE}; extra rows/columns dropped")
    rows = [list(r)[:MAX_TABLE] for r in rows[:MAX_TABLE] if isinstance(r, (list, tuple))]
    width = max((len(r) for r in rows), default=1)
    base["rows"] = [[(c if isinstance(c, (int, float)) and not isinstance(c, bool) else _text(c, 40))
                     for c in r] + [""] * (width - len(r)) for r in rows]
    base["header"] = [_text(h, 40) for h in _list(o.get("header"))[:MAX_TABLE]]
    base["rowlabels"] = [_text(h, 40) for h in _list(o.get("rowlabels"))[:MAX_TABLE]]
    numeric = all(isinstance(c, (int, float)) for r in base["rows"] for c in r)
    base["heat"] = bool(o["heat"]) if "heat" in o else False
    if base["heat"] and not numeric:
        ctx.warn(path, "heat needs all-number cells; turned off")
        base["heat"] = False
    base["place"] = _place(o.get("place"), "stage" if base["heat"] else "side", ctx, path)


def _build_bars(o, ctx, path, base):
    frames = o.get("frames")
    if frames is not None:
        frames = [[_number(v, 0.0) for v in _list(f)[:MAX_BARS]] for f in _list(frames)[:MAX_STEPS + 1]]
        values = frames[0] if frames else []
    else:
        values = [_number(v, 0.0) for v in _list(o.get("values"))[:MAX_BARS]]
    if any(_number(v) is None for v in _list(o.get("values"))[:MAX_BARS]):
        ctx.err(path, "bars values must be plain numbers, not expressions or param names (they cannot move with a slider). Use frames for steps")
    if not values:
        ctx.err(path, "bars needs values: [3, 5, 2]")
    base["values"] = values
    if frames:
        base["frames"] = frames
    labels = _list(o.get("labels"))[:MAX_BARS]
    base["labels"] = [_text(label, 20) for label in labels] or [f"#{i + 1}" for i in range(len(values))]
    base["unit"] = _text(o.get("unit"), 12)
    base["ylabel"] = _text(o.get("ylabel"), 40) or "value"
    _order_bars(o, base, frames is not None, bool(labels), ctx, path)
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))
    base["place"] = _place(o.get("place"), "stage", ctx, path)


MONTHS = {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "january", "february",
          "march", "april", "june", "july", "august", "september", "october", "november", "december",
          "mon", "tue", "wed", "thu", "fri", "sat", "sun", "monday", "tuesday", "wednesday", "thursday", "friday",
          "saturday", "sunday", "q1", "q2", "q3", "q4"}
ORDINAL_WORDS = {"low", "med", "medium", "high", "small", "large", "s", "m", "l", "xl", "none", "mild", "moderate", "severe",
                 "never", "rarely", "sometimes", "often", "always", "poor", "fair", "good", "excellent",
                 "a", "b", "c", "d", "f", "first", "second", "third"}
LAST_BUCKET = {"other", "others", "rest", "misc", "else"}


def _infer_axis_kind(labels: list[str], has_labels: bool, has_frames: bool) -> str:
    low = [label.strip().lower() for label in labels]
    if has_frames or not has_labels:
        return "positional"          # algorithm steps / array positions: the order is the lesson
    if all(re.fullmatch(r"\d+", t) for t in low):
        return "temporal" if all(len(t) == 4 for t in low) else "positional"   # years, or indices
    if all(t in MONTHS or re.fullmatch(r"\d{4}([-/]\d{1,2})*|\d{1,2}[-/]\d{1,2}([-/]\d{2,4})?|v?\d+(\.\d+)+", t) for t in low):
        return "temporal"
    if all(t in ORDINAL_WORDS or re.fullmatch(r"[<>]?\s*\d+\s*[-+]?\s*\d*\s*[a-z%]*", t) for t in low):
        return "ordinal"
    return "nominal"


def _order_bars(o, base, has_frames: bool, has_labels: bool, ctx, path):
    """Plain bar charts compare magnitudes: nominal categories go largest first ("Other" last).
    Time, ordered levels and algorithm positions keep the author's order."""
    declared = str(o.get("axis_kind") or "").lower()
    if declared and declared not in ("nominal", "ordinal", "temporal", "positional"):
        ctx.warn(path, f"axis_kind {declared!r} unknown; use nominal, ordinal, temporal or positional")
        declared = ""
    kind = declared or _infer_axis_kind(base["labels"], has_labels, has_frames)
    pinned = str(o.get("sort") or "").lower() in ("as_given", "none", "given", "keep")
    base["axis_kind"] = kind
    base["sort"] = "as_given" if pinned or kind != "nominal" or has_frames else "desc"
    if base["sort"] != "desc":
        return
    values, labels = base["values"], base["labels"]
    order = sorted(range(len(values)), key=lambda i: (labels[i].strip().lower() in LAST_BUCKET, -values[i]))
    if order == list(range(len(values))):
        return
    base["values"] = [values[i] for i in order]
    base["labels"] = [labels[i] for i in order]
    ctx.sorted[base["id"]] = {old + 1: new + 1 for new, old in enumerate(order)}
    ctx.warn(path, "bars sorted largest first (nominal categories). For time, ordered levels or a sequence set "
                   "\"axis_kind\" to temporal, ordinal or positional, or \"sort\":\"as_given\"")


def _graph_node(n, i, ctx, path):
    if isinstance(n, dict):
        nid = _clean_id(n.get("id", n.get("name", n.get("label"))), f"n{i}")
        out = {"id": nid, "label": _text(n.get("label", nid), 24)}
        layer = _number(n.get("layer"))
        if layer is not None:
            out["layer"] = int(layer)
        activation = _number(n.get("activation"))
        if activation is not None:
            out["activation"] = min(1.0, max(0.0, activation))
        return out
    nid = _clean_id(n, f"n{i}")
    return {"id": nid, "label": _text(n, 24)}


def _graph_edge(e, ctx, path):
    directed = None
    if isinstance(e, str):
        m = re.match(r"^\s*(.+?)\s*(->|-->|=>|—|--|-|<->)\s*(.+?)\s*(?::\s*(.+))?$", e)
        if not m:
            ctx.err(path, f"edge {_text(e, 30)!r} should look like \"A-B\" or \"A->B\"")
            return None
        a, arrow, b, w = m.group(1), m.group(2), m.group(3), m.group(4)
        directed = arrow in ("->", "-->", "=>")
        return {"from": _clean_id(a, "a"), "to": _clean_id(b, "b"), "label": _text(w or "", 12),
                "directed": directed}
    if isinstance(e, dict):
        a, b = e.get("from", e.get("source", e.get("a"))), e.get("to", e.get("target", e.get("b")))
        w = e.get("label", e.get("weight", ""))
    elif isinstance(e, (list, tuple)) and len(e) >= 2:
        a, b, w = e[0], e[1], (e[2] if len(e) > 2 else "")
    else:
        ctx.err(path, "edge should be \"A-B\", [\"A\",\"B\"] or {from,to}")
        return None
    edge = {"from": _clean_id(a, "a"), "to": _clean_id(b, "b"), "label": _text(w, 12), "directed": None}
    strength = _number(e.get("strength")) if isinstance(e, dict) else None
    if strength is not None:
        edge["strength"] = min(1.0, max(-1.0, strength))
        edge["label"] = ""
    return edge


def _build_graph(o, ctx, path, base):
    nodes = [_graph_node(n, i, ctx, path) for i, n in enumerate(_list(o.get("nodes"))[:MAX_NODES])]
    edges = [e for e in (_graph_edge(e, ctx, f"{path}.edges[{i}]") for i, e in
                         enumerate(_list(o.get("edges"))[:MAX_EDGES])) if e]
    # nodes mentioned only in edges are added (a very common omission)
    known = {n["id"] for n in nodes}
    for e in edges:
        for end in (e["from"], e["to"]):
            if end not in known and len(nodes) < MAX_NODES:
                nodes.append({"id": end, "label": end})
                known.add(end)
    edges = [e for e in edges if e["from"] in known and e["to"] in known]
    if not nodes:
        ctx.err(path, "graph needs nodes: [\"A\",\"B\"] and/or edges: [\"A-B\"]")
    directed = bool(o.get("directed")) or any(e["directed"] for e in edges)
    for e in edges:
        e["directed"] = directed
    layout = str(o.get("layout") or ("layers" if any("layer" in n for n in nodes) else "circle")).lower()
    layout = {"layered": "layers", "ring": "circle", "row": "line", "linear": "line", "matrix": "grid"}.get(layout, layout)
    if layout not in ("circle", "layers", "line", "tree", "grid"):
        ctx.warn(path, f"layout {layout!r} unknown; using circle")
        layout = "circle"
    base.update(nodes=nodes, edges=edges, directed=directed, layout=layout,
                layer_labels=[_text(t, 16) for t in _list(o.get("layer_labels"))[:8]])
    base["place"] = _place(o.get("place"), "stage", ctx, path)


def _build_code(o, ctx, path, base):
    lines = o.get("lines")
    if isinstance(lines, str):
        lines = lines.splitlines()
    lines = [_text(line, 120) for line in _list(lines)]
    if len(lines) > MAX_CODE_LINES:
        ctx.warn(path, f"code limited to {MAX_CODE_LINES} lines")
        lines = lines[:MAX_CODE_LINES]
    if not lines:
        ctx.err(path, "code needs lines: [\"for i in range(n):\", \"    ...\"]")
    base["lines"] = lines
    base["place"] = _place(o.get("place"), "side", ctx, path)


def _build_surface(o, ctx, path, base):
    if o.get("expr") is None:
        ctx.err(path, "surface3d needs expr: z = f(x,y), e.g. \"sin(x)*cos(y)\"")
        base["expr"] = "0"
    else:
        base["expr"] = _check_expr(o["expr"], {"x", "y"}, ctx, f"{path}.expr") or "0"
    for key, default in (("xrange", [-3.0, 3.0]), ("yrange", [-3.0, 3.0])):
        r = _list(o.get(key))
        nums = [_number(v) for v in r]
        base[key] = [float(n) for n in nums[:2]] if len(nums) >= 2 and None not in nums[:2] and nums[0] != nums[1] else default
        if base[key][0] > base[key][1]:
            base[key].reverse()
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))


def _build_arrows3d(o, ctx, path, base):
    vecs = o.get("vectors")
    if isinstance(vecs, list) and vecs and not isinstance(vecs[0], (list, tuple, dict, str)):
        vecs = [vecs]  # a single flat [x,y,z]
    base["vectors"] = _points(vecs if vecs is not None else [], ctx, f"{path}.vectors", 3, 1)
    base["labels"] = [_text(label, 40) for label in _list(o.get("labels"))[: len(base["vectors"])]]
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))


def _build_points3d(o, ctx, path, base):
    base["points"] = _points(o.get("points", []), ctx, f"{path}.points", 3, 1)
    base["labels"] = [_text(label, 40) for label in _list(o.get("labels"))[: len(base["points"])]]
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))


def _build_descent(o, ctx, path, base):
    base["on"] = _clean_id(o.get("on"), "")
    base["start"] = _point(o["start"], ctx, f"{path}.start") if o.get("start") is not None else [2.0, 1.5]
    base["lr"] = _numexpr(o.get("lr", 0.1), ctx, f"{path}.lr", 0.1)
    n = _number(o.get("n"), 30)
    base["n"] = int(min(max(n, 1), 100))
    base["iter"] = _numexpr(o.get("iter", base["n"]), ctx, f"{path}.iter", float(base["n"]))
    base["color"] = _color(o.get("color"), ctx, path, base.pop("_color"))


BUILDERS = {"plot": _build_plot, "vector": _build_vector, "point": _build_point, "line": _build_line,
            "text": _build_text, "equation": _build_equation, "table": _build_table, "bars": _build_bars,
            "graph": _build_graph, "code": _build_code, "surface3d": _build_surface,
            "arrows3d": _build_arrows3d, "points3d": _build_points3d, "descent": _build_descent}


def _build_object(raw, index: int, ctx: _Ctx, used_ids: set[str]):
    path = f"objects[{index}]"
    if isinstance(raw, str):  # a bare string is just a text note
        raw = {"type": "text", "text": raw}
    if not isinstance(raw, dict):
        ctx.err(path, "each object must be a JSON object like {\"type\":\"plot\", ...}")
        return None
    raw_type = str(raw.get("type", raw.get("kind", ""))).strip().lower().replace(" ", "_")
    otype = TYPE_ALIASES.get(raw_type, raw_type)
    if otype == "graph" and (raw.get("expr") or raw.get("fn") or raw.get("function")) and not raw.get("nodes"):
        otype = "plot"
        ctx.warn(path, "'graph' is a node-link graph; function curves are type 'plot'. Treated as plot")
    if not otype:
        # guess the type from the fields present
        if raw.get("expr") or raw.get("fn"):
            otype = "plot"
        elif raw.get("tex"):
            otype = "equation"
        elif raw.get("text"):
            otype = "text"
        elif raw.get("nodes") or raw.get("edges"):
            otype = "graph"
        else:
            ctx.err(path, f"missing type. Use one of: {', '.join(ALL_TYPES)}")
            return None
        ctx.warn(path, f"no type given; guessed '{otype}'")
    if otype not in ALL_TYPES:
        ctx.err(path, f"unknown type {_text(raw_type, 30)!r}. Use one of: {', '.join(ALL_TYPES)}")
        return None
    if otype == "text" and raw_type == "title":
        raw = {**raw, "size": "l", "place": raw.get("place", "top")}
    o = _alias_fields(raw, otype)
    o.setdefault("shape", raw_type if raw_type in ("rect", "circle", "ellipse", "polygon", "square", "triangle") else None)
    oid = _clean_id(o.get("id"), f"{otype}{index + 1}")
    if oid in used_ids:
        new = f"{oid}_{index + 1}"
        ctx.warn(path, f"duplicate id '{oid}' renamed '{new}'")
        oid = new
    used_ids.add(oid)
    ctx.ids[oid] = otype
    color_default = DEFAULT_COLORS[index % len(DEFAULT_COLORS)]
    base: dict = {"id": oid, "type": otype, "_color": color_default}
    known = set(OBJECT_FIELDS[otype]) | {"id", "type", "kind"}
    for k in o:
        if k not in known and k not in ("shape",):
            ctx.warn(path, f"ignored unknown field '{k}' for type {otype}")
    if otype == "shape":
        _build_shape(o, ctx, path, base, raw_type)
    else:
        BUILDERS[otype](o, ctx, path, base)
    base.pop("_color", None)
    return base


def _build_params(raw, ctx: _Ctx):
    if raw is None:
        return
    if isinstance(raw, list):
        raw = {(p.get("name") if isinstance(p, dict) else str(p)): (p if isinstance(p, dict) else {})
               for p in raw}
    if not isinstance(raw, dict):
        ctx.err("params", "expected {\"a\": {\"min\":0,\"max\":3,\"value\":1}}")
        return
    for name, p in list(raw.items())[:MAX_PARAMS]:
        path = f"params.{name}"
        name = str(name).strip()
        if not NAME_RE.match(name) or name in RESERVED_PARAM_NAMES:
            ctx.err(path, f"bad param name {name!r}; use a short name like a, b, k, freq (not x, y, z or a math function)")
            continue
        if isinstance(p, (int, float)):
            p = {"value": p}
        elif isinstance(p, (list, tuple)):
            p = dict(zip(("min", "max", "value"), p))
        elif not isinstance(p, dict):
            p = {}
        lo, hi = _number(p.get("min"), 0.0), _number(p.get("max"), None)
        value = _number(p.get("value", p.get("default", p.get("initial"))), None)
        if hi is None:
            hi = max(3.0, (value or 0) * 2) if value is None or value >= lo else lo + 3
        if lo > hi:
            lo, hi = hi, lo
        if lo == hi:
            hi = lo + 1.0
        value = min(max(value if value is not None else 1.0, lo), hi)
        step = _number(p.get("step"), None)
        if step is None or step <= 0:
            step = (hi - lo) / 100
        ctx.params[name] = {"min": lo, "max": hi, "value": value, "step": step,
                            "label": _text(p.get("label", name), 40)}
    if len(raw) > MAX_PARAMS:
        ctx.warn("params", f"only the first {MAX_PARAMS} params are used")


def _build_steps(raw, ctx: _Ctx):
    if raw is None:
        return []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    if not isinstance(raw, list):
        ctx.err("steps", "expected a list of steps like [{\"caption\":\"...\",\"show\":[\"id\"]}]")
        return []
    if len(raw) > MAX_STEPS:
        ctx.warn("steps", f"only the first {MAX_STEPS} steps are used")
    steps = []
    for i, s in enumerate(raw[:MAX_STEPS]):
        path = f"steps[{i}]"
        if isinstance(s, str):
            s = {"caption": s}
        if not isinstance(s, dict):
            ctx.err(path, "each step must be a string caption or an object")
            continue
        s = {STEP_ALIASES.get(str(k).lower(), str(k).lower()): v for k, v in s.items()}
        step = {"caption": _text(s.get("caption"), 300), "show": [], "hide": [], "focus": [], "set": {}}
        for key in ("show", "hide", "focus"):
            for ref in _list(s.get(key))[:MAX_OBJECTS]:
                ref = str(ref).strip()
                base_id = _clean_id(ref.split(".")[0], "")
                if base_id not in ctx.ids and key == "focus":
                    ctx.warn(f"{path}.focus", f"no object with id '{base_id}'; highlight dropped")   # a highlight is cosmetic
                    continue
                if base_id not in ctx.ids and key == "show":
                    # milder than rejecting the scene: the object (if any) just stays visible from the start
                    ctx.warn(f"{path}.show", f"no object with id '{base_id}'; show dropped. Object ids: "
                                             f"{', '.join(ctx.ids) or '(none)'}")
                    continue
                if base_id not in ctx.ids:
                    ctx.err(f"{path}.{key}", f"no object with id '{base_id}'. Object ids: "
                                             f"{', '.join(ctx.ids) or '(none yet)'}")
                    continue
                step[key].append(ref if key == "focus" else base_id)
        set_values = s.get("set") if isinstance(s.get("set"), dict) else {}
        for name, val in set_values.items():
            if name not in ctx.params and SET_ALIASES.get(name) in ctx.params:
                name = SET_ALIASES[name]
            if name not in ctx.params:
                ctx.err(f"{path}.set", f"'{name}' is not a declared param ({', '.join(ctx.params) or 'none'})")
                continue
            n = _number(val)
            if n is None:
                ctx.err(f"{path}.set.{name}", "expected a number")
                continue
            p = ctx.params[name]
            step["set"][name] = min(max(n, p["min"]), p["max"])
        dur = _number(s.get("dur"), 3.0)
        step["dur"] = min(max(dur, 1.0), 30.0)
        frame = _number(s.get("frame"))
        if frame is not None:
            step["frame"] = int(max(frame, 0))
        if isinstance(s.get("camera"), dict):
            step["camera"] = {k: _number(s["camera"].get(k)) for k in ("theta", "phi", "distance")
                              if _number(s["camera"].get(k)) is not None}
        steps.append(step)
    return steps


# ---- templates ----------------------------------------------------------------------------
def _fmt(n: float) -> str:
    return f"{n:g}"


def _t_function_explorer(r: dict) -> dict:
    expr = str(r.get("expr") or "a*sin(b*x)")
    return {"objects": [
        {"id": "f", "type": "plot", "expr": expr, "label": r.get("label", "")},
        {"id": "eq", "type": "equation", "tex": "y = " + expr.replace("*", " ").replace("sin", r"\sin").replace("cos", r"\cos")},
    ], "steps": [{"caption": r.get("note") or "Drag the sliders and watch the curve respond."}]
        if r.get("note") else []}


def _t_vector_transform(r: dict) -> dict:
    m = r.get("matrix") or [[2, 1], [0, 1]]
    try:
        (a, b), (c, d) = [[float(v) for v in row] for row in m]
    except (TypeError, ValueError):
        raise SceneSpecError(["matrix: expected [[a,b],[c,d]] like [[2,1],[0,1]]"])
    v = r.get("v") or r.get("vector") or [1, 1]
    return {
        "params": {"a": [-3, 3, 1], "b": [-3, 3, 0], "c": [-3, 3, 0], "d": [-3, 3, 1]},   # start as the identity
        "view": [-3, 5, -2, 4],
        "objects": [
            {"id": "sq", "type": "shape", "shape": "polygon", "points": [[0, 0], [1, 0], [1, 1], [0, 1]],
             "color": "gray"},
            {"id": "sqT", "type": "shape", "shape": "polygon",
             "points": [[0, 0], ["a", "c"], ["a+b", "c+d"], ["b", "d"]], "color": "gold"},
            {"id": "v", "type": "vector", "to": v, "color": "teal", "label": "v"},
            {"id": "Av", "type": "vector", "to": [f"a*{_fmt(float(v[0]))}+b*{_fmt(float(v[1]))}",
                                                  f"c*{_fmt(float(v[0]))}+d*{_fmt(float(v[1]))}"],
             "color": "orange", "label": "A v"},
            {"id": "eq", "type": "equation", "tex": r"A = \begin{pmatrix} {{a}} & {{b}} \\ {{c}} & {{d}} \end{pmatrix}"},
        ],
        "steps": [
            {"caption": "A vector v and the unit square.", "show": ["sq", "v"]},
            {"caption": "Matrix A moves every point. The square becomes a parallelogram.", "show": ["sqT", "eq"],
             "set": {"a": a, "b": b, "c": c, "d": d}, "dur": 4},
            {"caption": "A v lands where v is carried. Change the entries of A to explore.", "show": ["Av"]},
        ]}


def _t_distribution(r: dict) -> dict:
    kind = str(r.get("kind") or "normal").lower()
    if kind.startswith("exp"):
        lam = _number(r.get("lambda"), 1.0)
        return {"params": {"lam": [0.2, 3, 0.4]}, "view": [-0.5, 6, -0.2, 3.2],
                "objects": [{"id": "pdf", "type": "plot", "expr": "lam*exp(-lam*x)", "xmin": 0, "xmax": 6},
                            {"id": "eq", "type": "equation", "tex": r"f(x) = \lambda e^{-\lambda x},\ \lambda = {{lam}}"}],
                "steps": [{"caption": "The exponential density: highest at 0, then decaying.", "dur": 2},
                          {"caption": "Raising lambda makes it start higher and decay faster.", "set": {"lam": lam}, "dur": 3}]}
    mean, std = _number(r.get("mean"), 0.0), _number(r.get("std"), 0.7)
    start_mu = max(-3.0, mean - 2.5)
    return {"params": {"mu": [-3, 3, start_mu], "sigma": [0.4, 2.5, 0.5]}, "view": [-5, 5, -0.05, 1.05],
            "objects": [
                {"id": "pdf", "type": "plot", "expr": "exp(-(x-mu)^2/(2*sigma^2))/(sigma*sqrt(2*pi))"},
                {"id": "m", "type": "line", "points": [["mu", 0], ["mu", "1/(sigma*sqrt(2*pi))"]], "dashed": True, "color": "gold"},
                {"id": "eq", "type": "equation",
                 "tex": r"\mathcal{N}(\mu={{mu}},\ \sigma={{sigma}})"},
            ], "steps": [{"caption": "A narrow bell: small sigma means a tall, tight peak.", "dur": 2},
                         {"caption": "The mean mu slides the bell sideways.", "set": {"mu": mean}, "dur": 3},
                         {"caption": "Sigma widens it and lowers the peak (the area stays 1).", "set": {"sigma": std}, "dur": 3}]}


def _t_neural_net_flow(r: dict) -> dict:
    layers = [int(_number(n, 3)) for n in _list(r.get("layers") or [3, 4, 2])][:6]
    layers = [min(max(n, 1), 8) for n in layers] or [3, 4, 2]
    names = [str(n) for n in _list(r.get("names"))]
    last = len(layers) - 1
    labels = [names[li] if li < len(names) else "Input" if li == 0 else "Output" if li == last else f"Hidden {li}"
              for li in range(len(layers))]
    # illustrative numbers: fixed pseudo-weights, a real forward pass for the activations
    act = [0.25 + 0.7 * abs(math.sin(1.7 * i + 1)) for i in range(layers[0])]
    nodes = [{"id": f"n0_{i}", "label": "", "layer": 0, "activation": round(v, 2)} for i, v in enumerate(act)]
    edges = []
    for li in range(last):
        w = [[math.sin(2.3 * (a + 1) * (b + 2) + li * 1.1) for b in range(layers[li + 1])] for a in range(layers[li])]
        edges += [{"from": f"n{li}_{a}", "to": f"n{li + 1}_{b}", "strength": round(w[a][b], 2)}
                  for a in range(layers[li]) for b in range(layers[li + 1])]
        act = [1 / (1 + math.exp(-2.0 * sum(w[a][b] * act[a] for a in range(layers[li])) / math.sqrt(layers[li])))
               for b in range(layers[li + 1])]
        nodes += [{"id": f"n{li + 1}_{b}", "label": "", "layer": li + 1, "activation": round(v, 2)} for b, v in enumerate(act)]
    steps = []
    for li, n in enumerate(layers):   # focus accumulates, so the signal visibly flows layer by layer
        steps.append({"caption": f"{labels[li]}: {n} unit{'s' if n != 1 else ''}"
                                 + ("" if li == 0 else ", each takes a weighted sum of the previous layer then applies an activation. Brighter means more active; teal lines are positive weights, orange negative, thicker is stronger."),
                      "focus": [f"net.n{lj}_{ni}" for lj in range(li + 1) for ni in range(layers[lj])]})
    return {"objects": [{"id": "net", "type": "graph", "nodes": nodes, "edges": edges, "layout": "layers",
                         "directed": True, "layer_labels": labels}],
            "steps": steps}


def _t_attention_heatmap(r: dict) -> dict:
    tokens = [str(t) for t in _list(r.get("tokens") or ["The", "cat", "sat", "down"])][:12]
    n = len(tokens)
    weights = r.get("weights")
    if not (isinstance(weights, list) and len(weights) == n and all(isinstance(w, list) and len(w) == n for w in weights)):
        weights = []  # synthetic: causal-ish, nearer tokens get more weight
        for i in range(n):
            raw = [math.exp(-abs(i - j) * 0.8) if j <= i else 0.0 for j in range(n)]
            total = sum(raw) or 1.0
            weights.append([round(v / total, 2) for v in raw])
    steps = [{"caption": "Each row is a query token; each column is a token it can attend to. Brighter means more attention."}]
    for i, tok in enumerate(tokens):
        steps.append({"caption": f"Row '{tok}': where this token looks.", "focus": [f"attn.r{i + 1}"]})
    return {"objects": [{"id": "attn", "type": "table", "rows": weights, "header": tokens, "rowlabels": tokens, "heat": True}],
            "steps": steps}


def _t_graph_traversal(r: dict) -> dict:
    edges = _list(r.get("edges") or ["A-B", "A-C", "B-D", "C-D", "C-E"])
    algo = str(r.get("algo") or "bfs").lower()
    adj: dict[str, list[str]] = {}
    for e in filter(None, (_graph_edge(e, _Ctx(), "edges") for e in edges[:MAX_EDGES])):
        adj.setdefault(e["from"], []).append(e["to"])
        if not e["directed"]:
            adj.setdefault(e["to"], []).append(e["from"])
    start = _clean_id(r.get("start") or (next(iter(adj)) if adj else "A"), "A")
    seen, order, frontier = [], [], [start]
    while frontier:
        node = frontier.pop(0) if algo == "bfs" else frontier.pop()
        if node in seen:
            continue
        seen.append(node)
        nxt = sorted(set(adj.get(node, [])) - set(seen))
        frontier = frontier + nxt if algo == "bfs" else frontier + nxt[::-1]
        order.append((node, [n for n in dict.fromkeys(frontier) if n not in seen]))
    word = "queue" if algo == "bfs" else "stack"
    pick = "the node that has waited longest (front of the queue)" if algo == "bfs" else "the most recently added node (top of the stack)"
    # one small text object per step, each hiding the one before: the visited list shows and grows as the traversal runs
    objects = [{"id": "g", "type": "graph", "edges": edges, "layout": r.get("layout", "circle")}]
    steps = [{"caption": f"{algo.upper()} from {start}. Each step takes {pick}, marks it visited, and adds its unvisited neighbours to the {word}.",
              "focus": [f"g.{start}"], "show": ["vis0"]}]
    objects.append({"id": "vis0", "type": "text", "text": f"Visited: {start}", "size": "l", "color": "gold"})
    visited = [start]
    for k, (node, waiting) in enumerate(order[1:], start=1):
        visited.append(node)
        objects.append({"id": f"vis{k}", "type": "text", "text": f"Visited: {', '.join(visited)}   |   {word.capitalize()}: {', '.join(waiting) or 'empty'}",
                        "size": "l", "color": "gold"})
        steps.append({"caption": f"Visit {node}. Newly waiting neighbours join the {word}; nodes already visited are never added again.",
                      "focus": [f"g.{v}" for v in visited], "show": [f"vis{k}"], "hide": [f"vis{k - 1}"]})
    steps[0]["caption"] += f" {word.capitalize()} now: {', '.join(order[0][1]) or 'empty'}."
    return {"objects": objects, "steps": steps[:MAX_STEPS]}


def _t_array_algorithm(r: dict) -> dict:
    arr = [_number(v, 0.0) for v in _list(r.get("array") or [5, 2, 8, 1, 9, 3])][:12]
    algo = str(r.get("algo") or "bubble_sort").lower()
    frames, steps = [list(arr)], []
    if algo.startswith("binary"):
        arr = sorted(arr)
        frames = [list(arr)]
        target = _number(r.get("target"), arr[len(arr) // 2])
        lo, hi = 0, len(arr) - 1
        code = ["lo, hi = 0, len(a) - 1", "while lo <= hi:", "    mid = (lo + hi) // 2",
                "    if a[mid] == target: return mid", "    elif a[mid] < target: lo = mid + 1", "    else: hi = mid - 1"]
        steps.append({"caption": f"Binary search for {_fmt(target)} in a sorted array.", "focus": ["code.1", "code.2"]})
        while lo <= hi:
            mid = (lo + hi) // 2
            found = arr[mid] == target
            steps.append({"caption": f"mid = {mid + 1}: value {_fmt(arr[mid])}"
                                     + (" matches the target." if found else " is too small, go right." if arr[mid] < target else " is too big, go left."),
                          "focus": [f"arr.{mid + 1}", "code.3", "code.4" if found else "code.5" if arr[mid] < target else "code.6"]})
            if found:
                break
            lo, hi = (mid + 1, hi) if arr[mid] < target else (lo, mid - 1)
    elif algo.startswith("insert"):
        code = ["for i in range(1, len(a)):", "    key = a[i]          # next card to place",
                "    j = i - 1", "    while j >= 0 and a[j] > key:", "        a[j + 1] = a[j]   # shift the bigger one right",
                "        j -= 1", "    a[j + 1] = key      # drop the card into the gap"]
        a = list(arr)
        steps.append({"caption": "Insertion sort: the left part is always sorted. Take the next value (the key) and slide it left into place, like sorting playing cards in your hand.", "focus": ["code.1"]})
        for i in range(1, len(a)):
            key, j = a[i], i - 1
            steps.append({"caption": f"Key = {_fmt(key)} (position {i + 1}). Everything left of it is already sorted.",
                          "focus": [f"arr.{i + 1}", "code.2"], "frame": len(frames) - 1})
            while j >= 0 and a[j] > key:
                a[j + 1] = a[j]
                a[j] = key
                frames.append(list(a))
                steps.append({"caption": f"{_fmt(a[j + 1])} is bigger than the key {_fmt(key)}, so it shifts one place right.",
                              "focus": [f"arr.{j + 1}", f"arr.{j + 2}", "code.5"], "frame": len(frames) - 1})
                j -= 1
            steps.append({"caption": f"{_fmt(key)} settles at position {j + 2}: the sorted part now has {i + 1} values.",
                          "focus": [f"arr.{j + 2}", "code.7"], "frame": len(frames) - 1})
    elif algo.startswith("merge"):
        code = ["def merge_sort(a):", "    if len(a) <= 1: return a  # base case",
                "    mid = len(a) // 2", "    left = merge_sort(a[:mid])  # halves",
                "    right = merge_sort(a[mid:])", "    return merge(left, right)  # merge"]
        steps.append({"caption": "Merge sort: split in half, sort each half, then merge the two sorted halves. Bars below show the array as the merges finish.", "focus": ["code.1"]})
        a = list(arr)

        def msort(lo, hi):
            if hi - lo <= 1:
                return
            mid = (lo + hi) // 2
            msort(lo, mid)
            msort(mid, hi)
            merged = sorted(a[lo:hi])   # the merge step's result; each halves are already sorted
            a[lo:hi] = merged
            frames.append(list(a))
            if len(steps) < MAX_STEPS - 1:
                steps.append({"caption": f"Merge positions {lo + 1} to {hi}: two sorted halves zip into one sorted run of {hi - lo}.",
                              "focus": [f"arr.{k + 1}" for k in range(lo, hi)] + ["code.6"], "frame": len(frames) - 1})
        msort(0, len(a))
        steps.append({"caption": "Sorted. Halving gives about log n levels and each level does n work, so O(n log n).", "frame": len(frames) - 1})
    else:
        code = ["for i in range(n):                # each pass floats the largest value to the end",
                "    for j in range(n - 1 - i):   # the last i values are already in place",
                "        if a[j] > a[j + 1]:      # neighbours out of order?",
                "            a[j], a[j + 1] = a[j + 1], a[j]   # swap them"]
        a = list(arr)
        steps.append({"caption": "Bubble sort: repeatedly compare neighbours and swap if out of order. After each pass the biggest unsorted value has bubbled to the end.", "focus": ["code.1"]})
        for i in range(len(a)):
            for j in range(len(a) - 1 - i):
                swap = a[j] > a[j + 1]
                left, right = a[j], a[j + 1]
                if swap:
                    a[j], a[j + 1] = a[j + 1], a[j]
                    frames.append(list(a))
                if len(steps) < MAX_STEPS - 1:
                    steps.append({"caption": f"Compare {_fmt(left)} and {_fmt(right)}"
                                             + (f": {_fmt(left)} is bigger, so swap them." if swap else ": already in order, leave them."),
                                  "focus": [f"arr.{j + 1}", f"arr.{j + 2}", "code.4" if swap else "code.3"],
                                  "frame": len(frames) - 1})
        steps.append({"caption": "Sorted. Two nested loops give O(n squared) comparisons.", "frame": len(frames) - 1})
    return {"objects": [{"id": "arr", "type": "bars", "frames": frames, "labels": [f"a[{i}]" for i in range(len(arr))]},
                        {"id": "code", "type": "code", "lines": code}],
            "steps": steps[:MAX_STEPS]}


def _t_loss_landscape_3d(r: dict) -> dict:
    expr = str(r.get("expr") or "0.15*x^2 + 0.25*y^2 + 0.08*sin(1.5*x)*sin(1.5*y)")
    lr = _number(r.get("lr"), 0.15)
    # iter starts at 40 so the descent path is drawn even when an author writes their own
    # steps (which replace these); the steps below rewind it to 0 and replay it.
    return {"kind": "3d", "params": {"lr": [0.02, 0.5, lr], "iter": [0, 40, 40]},
            "camera": {"theta": 0.8, "phi": 1.0, "distance": 12},
            "objects": [
                {"id": "loss", "type": "surface3d", "expr": expr, "color": "violet"},
                {"id": "path", "type": "descent", "on": "loss", "start": r.get("start") or [-2.4, -1.8], "lr": "lr", "n": 40, "iter": "iter", "color": "gold"},
                {"id": "eq", "type": "equation", "tex": r"\theta \leftarrow \theta - \eta \nabla L(\theta),\ \eta = {{lr}}"},
            ],
            "steps": [
                {"caption": "Height is the loss for each pair of weights. Training means finding the lowest point (the valley). Drag to orbit and look at the shape.", "show": ["loss"]},
                {"caption": "Gradient descent starts at a random point and repeatedly steps in the steepest downhill direction. The update rule is shown: new weights = old weights minus the learning rate times the gradient.", "show": ["path", "eq"], "set": {"iter": 0}},
                {"caption": "Watch the path. A large learning rate overshoots and zig-zags; a small one crawls and may stall in a shallow dip (a local minimum). Move the lr slider and replay.", "set": {"iter": 40}, "dur": 6},
            ]}


TEMPLATES = {
    "function_explorer": (_t_function_explorer, "expr (y=f(x) with params a,b..)"),
    "vector_transform": (_t_vector_transform, "matrix [[a,b],[c,d]], v [x,y]"),
    "distribution": (_t_distribution, "kind normal|exponential, mean, std"),
    "neural_net_flow": (_t_neural_net_flow, "layers [3,4,2], names (optional)"),
    "attention_heatmap": (_t_attention_heatmap, "tokens [..], weights (optional NxN)"),
    "graph_traversal": (_t_graph_traversal, "edges [\"A-B\",..], start, algo bfs|dfs"),
    "array_algorithm": (_t_array_algorithm, "array [..], algo bubble_sort|binary_search, target"),
    "loss_landscape_3d": (_t_loss_landscape_3d, "expr z=f(x,y) (optional), lr, start [x,y]"),
}
# Object ids each template creates: the ids a step's show/hide/focus may name (a test keeps this in step with the code).
TEMPLATE_IDS = {
    "function_explorer": "f, eq",
    "vector_transform": "sq, sqT, v, Av, eq",
    "distribution": "pdf, m, eq (exponential: pdf, eq)",
    "neural_net_flow": "net (focus nodes as net.n0_0)",
    "attention_heatmap": "attn (focus rows as attn.r1)",
    "graph_traversal": "g (focus nodes as g.A), vis0, vis1, ...",
    "array_algorithm": "arr (focus bars as arr.1), code (code.1)",
    "loss_landscape_3d": "loss, path, eq",
}
TEMPLATE_ALIASES = {"function": "function_explorer", "explorer": "function_explorer", "matrix": "vector_transform",
                    "linear_transform": "vector_transform", "pdf": "distribution", "normal": "distribution",
                    "neural_net": "neural_net_flow", "mlp": "neural_net_flow", "attention": "attention_heatmap",
                    "heatmap": "attention_heatmap", "bfs": "graph_traversal", "dfs": "graph_traversal",
                    "traversal": "graph_traversal", "sorting": "array_algorithm", "sort": "array_algorithm",
                    "array": "array_algorithm", "binary_search": "array_algorithm", "loss_landscape": "loss_landscape_3d",
                    "gradient_descent": "loss_landscape_3d", "landscape": "loss_landscape_3d"}


def _expand_template(raw: dict, ctx: _Ctx) -> dict:
    name = str(raw.get("template", "")).strip().lower().replace("-", "_").replace(" ", "_")
    name = TEMPLATE_ALIASES.get(name, name)
    if name not in TEMPLATES:
        ctx.err("template", f"unknown template {_text(name, 30)!r}. Use one of: {', '.join(TEMPLATES)} "
                            f"(or omit template and list objects)")
        return raw
    expanded = TEMPLATES[name][0](raw)
    merged = {k: v for k, v in raw.items() if k not in ("template", "objects", "steps")}
    for key, val in expanded.items():  # template output fills only what the author left unset
        if merged.get(key) is None:
            merged[key] = val
    if raw.get("objects"):
        ctx.warn("template", "both template and objects given; objects ignored")
    if raw.get("steps"):
        merged["steps"] = raw["steps"]
    if isinstance(raw.get("params"), dict) and isinstance(expanded.get("params"), dict):
        merged["params"] = {**expanded["params"], **raw["params"]}
    return merged


# ---- entry points -------------------------------------------------------------------------
def _scan_json(text: str) -> tuple[str, int]:
    """Drop // and /* */ comments (outside strings); return (text, brace depth left open at the end)."""
    out, depth, i, in_str = [], 0, 0, False
    while i < len(text):
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                break
            i = j + 2
            continue
        else:
            depth += (c in "{[") - (c in "}]")
            out.append(c)
        i += 1
    return "".join(out), depth


def parse_scene_text(text: str):
    """Parse a model's scene reply into a Python object, tolerating the usual slips: a ```scene/```json fence,
    prose before or after the object, // and /* */ comments, and trailing commas. Raises SceneSpecError with
    an actionable message (no object / cut off / syntax error with position) when it cannot."""
    text = text.strip()
    start = text.find("{")
    if not text:
        raise SceneSpecError(["the reply was empty (the output budget was used up before any answer). Skip long reasoning "
                              "and reply with ONLY a SHORT JSON scene spec."])
    if start < 0:
        raise SceneSpecError(["the reply contains no JSON object (no '{'). Reply with ONLY one JSON scene spec, no prose or thinking text."])
    body, depth = _scan_json(text[start:])
    if depth > 0:
        raise SceneSpecError(["the JSON was cut off before it closed (the reply ran out of space). Reply again with a SHORTER spec: "
                              "fewer objects and steps, one-sentence captions, no explanation."])
    body = body[: body.rfind("}") + 1]
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        pass
    # trailing commas: remove a comma that is followed (after whitespace) by a closing bracket, outside strings
    fixed = _drop_trailing_commas(body)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError as e:
        raise SceneSpecError([f"not valid JSON: {e.msg} at line {e.lineno} col {e.colno}"]) from None


def _drop_trailing_commas(text: str) -> str:
    out, in_str, i = [], False, 0
    while i < len(text):
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif c == "," and re.match(r"\s*[}\]]", text[i + 1:]):
            pass
        else:
            out.append(c)
        i += 1
    return "".join(out)


def normalise_scene(raw) -> tuple[dict, list[str]]:
    """Return (strict spec, warnings). Raises SceneSpecError(errors) when it can't be repaired."""
    if isinstance(raw, (str, bytes)):
        if len(raw) > MAX_SPEC_BYTES:
            raise SceneSpecError([f"spec is larger than {MAX_SPEC_BYTES} bytes; simplify it"])
        text = raw.decode() if isinstance(raw, bytes) else raw
        raw = parse_scene_text(text)
    if not isinstance(raw, dict):
        raise SceneSpecError(["spec must be a JSON object like {\"title\":..., \"objects\":[...]}"])
    if len(json.dumps(raw, default=str)) > MAX_SPEC_BYTES:
        raise SceneSpecError([f"spec is larger than {MAX_SPEC_BYTES} bytes; simplify it"])
    ctx = _Ctx()
    raw = {TOP_ALIASES.get(str(k).lower(), str(k).lower()): v for k, v in raw.items()}
    if isinstance(raw.get("kind"), str) and raw["kind"].lower() in TEMPLATES | TEMPLATE_ALIASES and not raw.get("template"):
        raw["template"], raw["kind"] = raw["kind"], None
    if raw.get("template"):
        raw = _expand_template(raw, ctx)
    if ctx.errors:
        raise SceneSpecError(ctx.errors)

    _build_params(raw.get("params"), ctx)
    objects_raw = raw.get("objects")
    if isinstance(objects_raw, dict):
        objects_raw = [objects_raw]
    if not isinstance(objects_raw, list) or not objects_raw:
        raise SceneSpecError(["objects: give a non-empty list, e.g. [{\"type\":\"plot\",\"expr\":\"sin(x)\"}], "
                              "or set template to one of: " + ", ".join(TEMPLATES)])
    if len(objects_raw) > MAX_OBJECTS:
        ctx.warn("objects", f"only the first {MAX_OBJECTS} objects are used")
    used: set[str] = set()
    objects = [b for i, o in enumerate(objects_raw[:MAX_OBJECTS]) if (b := _build_object(o, i, ctx, used))]

    kinds_3d = [o for o in objects if o["type"] in TYPES_3D]
    kind = str(raw.get("kind") or "").lower()
    kind = "3d" if kinds_3d or kind in ("3d", "three", "3") else "2d"
    if kind == "3d":
        for i, o in enumerate(objects):
            if o["type"] in TYPES_2D:
                ctx.err(f"objects[{i}]", f"type '{o['type']}' is 2D; in a 3D scene use surface3d, arrows3d, "
                                         f"points3d, descent (text/equation/table/code panels are fine)")
    else:
        for i, o in enumerate(objects):
            if o["type"] in TYPES_3D:
                ctx.err(f"objects[{i}]", f"type '{o['type']}' needs a 3D scene (set \"kind\":\"3d\")")
    for o in objects:
        if o["type"] == "descent" and ctx.ids.get(o["on"]) != "surface3d":
            ctx.err(f"objects[{objects.index(o)}].on", f"descent.on must be the id of a surface3d ({[k for k, v in ctx.ids.items() if v == 'surface3d'] or 'none defined'})")
    steps = _build_steps(raw.get("steps"), ctx)

    if ctx.errors:
        raise SceneSpecError(ctx.errors)
    for step in steps:   # "bars.3" meant the author's third bar; follow it to its sorted position
        step["focus"] = [_moved_ref(ref, ctx.sorted) for ref in step["focus"]]

    spec: dict = {"title": _text(raw.get("title"), 120), "kind": kind, "params": ctx.params,
                  "objects": objects, "steps": steps}
    if kind == "2d":
        view = raw.get("view")
        nums = [_number(v) for v in _list(view)]
        if len(nums) == 4 and None not in nums and nums[0] < nums[1] and nums[2] < nums[3]:
            spec["view"] = nums
        elif view is not None:
            ctx.warn("view", "expected [xmin, xmax, ymin, ymax]; fitting to the objects instead")
        spec["xlabel"] = _text(raw.get("xlabel"), 40) or "x"
        spec["ylabel"] = _text(raw.get("ylabel"), 40) or "y"
        axes = raw.get("axes")
        spec["axes"] = bool(axes) if axes is not None else any(o["type"] in TYPES_2D for o in objects)
    else:
        spec["xlabel"], spec["ylabel"] = _text(raw.get("xlabel"), 40) or "x", _text(raw.get("ylabel"), 40) or "y"
        spec["zlabel"] = _text(raw.get("zlabel"), 40) or "z"
        cam = raw.get("camera") if isinstance(raw.get("camera"), dict) else {}
        spec["camera"] = {"theta": _number(cam.get("theta"), 0.8), "phi": _number(cam.get("phi"), 1.0),
                          "distance": _number(cam.get("distance"), 12.0)}
    # Timeline: each step lasts `dur`; the engine derives times, but the total is part of the contract.
    spec["duration"] = min(sum(s["dur"] for s in steps), MAX_DURATION)
    for p in ctx.params.values():
        p.pop("auto", None)
    return spec, ctx.warnings


def _moved_ref(ref: str, moved: dict) -> str:
    head, dot, tail = ref.partition(".")
    if dot and head in moved and tail.isdigit():
        return f"{head}.{moved[head].get(int(tail), int(tail))}"
    return ref


def validate_scene(raw) -> tuple[dict | None, list[str], list[str]]:
    """Non-raising wrapper: (spec_or_None, warnings, errors)."""
    try:
        spec, warnings = normalise_scene(raw)
        return spec, warnings, []
    except SceneSpecError as e:
        return None, [], e.errors


def json_schema() -> dict:
    """JSON Schema (draft 2020-12) of the AUTHORING form; the normaliser accepts looser input."""
    obj_variants = [{"type": "object", "required": ["type"],
                     "properties": {"id": {"type": "string"}, "type": {"const": t}, **fields}}
                    for t, fields in OBJECT_FIELDS.items()]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Ekalavya scene",
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 120},
            "template": {"enum": list(TEMPLATES)},
            "kind": {"enum": ["2d", "3d"]},
            "view": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
            "params": {"type": "object", "maxProperties": MAX_PARAMS, "additionalProperties": {
                "type": "object", "properties": {"min": {"type": "number"}, "max": {"type": "number"},
                                                 "value": {"type": "number"}, "label": {"type": "string"}}}},
            "objects": {"type": "array", "maxItems": MAX_OBJECTS, "items": {"oneOf": obj_variants}},
            "steps": {"type": "array", "maxItems": MAX_STEPS, "items": {
                "type": "object", "properties": {
                    "caption": {"type": "string"}, "show": {"type": "array", "items": {"type": "string"}},
                    "hide": {"type": "array", "items": {"type": "string"}},
                    "focus": {"type": "array", "items": {"type": "string"}},
                    "set": {"type": "object", "additionalProperties": {"type": "number"}},
                    "frame": {"type": "integer"}, "dur": {"type": "number", "minimum": 1, "maximum": 30}}}},
        },
        "anyOf": [{"required": ["template"]}, {"required": ["objects"]}],
    }


def cheatsheet() -> str:
    """Compact authoring guide for prompts (kept under ~1200 tokens)."""
    templates = "\n".join(f"  {{\"template\":\"{n}\", ...}}  fields: {f}; object ids: {TEMPLATE_IDS[n]}" for n, (_, f) in TEMPLATES.items())
    return f"""SCENE = one JSON object in a ```scene fence. Flat, no HTML/URLs/scripts. Start with a TEMPLATE if one fits:
{templates}
Add "title" and optional "steps" to any template; a step's show/hide/focus may name ONLY the object ids listed for that template.

CUSTOM: {{"title":"..","params":{{"a":[min,max,start]}},"objects":[..],"steps":[..]}}
params -> sliders. Use a param name anywhere a number or expression is allowed ("a*sin(x)"). Math: + - * / ^ sin cos tan exp log sqrt abs pi.
OBJECTS (drawn in order; every object may have "id"). Colors: gold teal blue green red violet orange pink white gray vermilion yellow or #hex. Leave color off when unsure: the defaults stay distinguishable for colour-blind readers (teal, vermilion, violet, yellow); series beyond four need different dashes.
 2D data coords (axes auto-drawn):
  plot    {{"type":"plot","expr":"a*sin(x)"}} or "points":[[0,1],[2,3]]  [xmin,xmax,color,label,dashed]
  vector  {{"type":"vector","to":[2,1],"from":[0,0],"label":"v"}}
  point   {{"type":"point","at":[1,2],"label":"P"}}   (at may use params: ["a","a^2"])
  shape   {{"type":"shape","shape":"rect|circle|polygon","at":[0,0],"w":2,"h":1,"r":1,"points":[[0,0],[1,0],[0,1]]}}
  line    {{"type":"line","from":[0,0],"to":[1,1],"dashed":true}}
 Panels (auto-laid-out, never give pixel positions; place: side|top|bottom|stage):
  text      {{"type":"text","text":"Use $x^2$ for inline math","place":"top"}}
  equation  {{"type":"equation","tex":"y = {{{{a}}}}x^2"}}   ({{{{a}}}} shows the live slider value)
  table     {{"type":"table","rows":[[1,2],[3,4]],"header":["x","y"],"heat":true}}   heat colours numeric cells
  bars      {{"type":"bars","values":[3,5,2],"labels":["a","b","c"]}}  or "frames":[[..],[..]] (step "frame":k picks one)
  graph     {{"type":"graph","edges":["A-B","B->C"],"layout":"circle|layers|line|tree|grid"}}  nodes optional
  code      {{"type":"code","lines":["for i in range(n):","    s += i"]}}
 3D (set "kind":"3d"; drag to orbit): surface3d {{"expr":"sin(x)*cos(y)"}}, arrows3d {{"vectors":[[1,2,3]],"labels":["v"]}},
  points3d {{"points":[[0,0,1]]}}, descent {{"on":"<surface id>","start":[2,1],"lr":0.1,"iter":"k"}} (gradient-descent path)
STEPS (ordered; the learner steps through them): {{"caption":"one sentence","show":["id",..],"hide":[..],"focus":[..],"set":{{"a":2}},"frame":1,"dur":3}}
 Objects named in any step's show stay hidden until then; others are always visible.
 Point/vector coordinates (at, from, to) may use only numbers and param names, never x or y. "set" and "focus" must use declared param names and object ids. In a 3D scene use only 3D objects.
 focus highlights: "id" (whole object), graph node "g.A", table row "t.r2" / column "t.c1" / cell "t.2,3", bar "b.3", code line "code.2" i.e. id.N (1-based).
RULES: <=60 objects, <=40 steps, <=6 params. One idea per scene. Captions are short sentences. Unknown fields are ignored; errors tell you the fix.
GOOD CHARTS (the engine enforces some; do the rest):
 1. Never type a number the data or a formula can compute; values and labels are drawn from your data, so captions should not repeat them.
 2. Bars of unordered categories are sorted largest first ("Other" last). Time, ordered levels (low/med/high) and sequences keep your order: set "axis_kind":"temporal|ordinal|positional" or "sort":"as_given". Sorted bars: refer to them after sorting.
 3. Bars always start at zero. Give "unit" and "ylabel" on bars ("unit":"%").
 4. Label every axis: top-level "xlabel","ylabel" (and "zlabel" in 3D), with units.
 5. Define a symbol before using it; introduce one new idea per step.
 6. Highlight with focus, not with extra text; at most 8 colours."""
