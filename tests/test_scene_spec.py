"""Scene spec normaliser: valid specs, lenient repairs, rejections, injection strings."""
import json
from pathlib import Path

import pytest

from eklavya import scene_spec
from eklavya.scene_spec import SceneSpecError, cheatsheet, json_schema, normalise_scene, validate_scene

EXAMPLES = sorted((Path(__file__).resolve().parents[1] / "data" / "scene_examples").glob("*.json"))


def test_minimal_2d_spec_gets_defaults():
    spec, warnings = normalise_scene({"objects": [{"type": "plot", "expr": "sin(x)"}]})
    assert spec["kind"] == "2d"
    assert spec["objects"][0]["type"] == "plot"
    assert spec["objects"][0]["id"]
    assert warnings == []


def test_declared_params_and_steps():
    spec, _ = normalise_scene({
        "params": {"a": [0, 4, 2]},
        "objects": [{"id": "f", "type": "plot", "expr": "a*x"}, {"id": "p", "type": "point", "at": [1, "a"]}],
        "steps": [{"caption": "hi", "show": ["p"], "set": {"a": 3}}],
    })
    assert spec["params"]["a"]["value"] == 2
    assert spec["steps"][0]["show"] == ["p"]
    assert spec["steps"][0]["set"] == {"a": 3}


def test_aliases_and_coercion():
    spec, _ = normalise_scene({"scene": [{"type": "function", "fn": "2x + 1", "colour": "Gold"}],
                               "slides": [{"say": "look", "reveal": []}]})
    obj = spec["objects"][0]
    assert obj["type"] == "plot"
    assert obj["expr"] == "2*x + 1"
    assert obj["color"].startswith("#")
    assert spec["steps"][0]["caption"] == "look"


def test_undeclared_short_name_becomes_slider_with_warning():
    spec, warnings = normalise_scene({"objects": [{"type": "plot", "expr": "a*sin(b*x)"}]})
    assert {"a", "b"} <= set(spec["params"])
    assert any("not declared" in w for w in warnings)


def test_function_call_is_not_auto_param():
    with pytest.raises(SceneSpecError) as e:
        normalise_scene({"objects": [{"type": "plot", "expr": "fn(1)"}]})
    assert "unknown name" in str(e.value)


def test_json_string_input_with_fence_is_not_required_but_dict_is():
    with pytest.raises(SceneSpecError):
        normalise_scene("not a scene")


@pytest.mark.parametrize("raw, fragment", [
    ({}, "objects"),
    ({"objects": [{"type": "hologram"}]}, "hologram"),
    ({"objects": [{"type": "plot", "expr": "sin(x"}]}, "parentheses"),
    ({"objects": [{"id": "a", "type": "text", "text": "x"}], "steps": [{"hide": ["ghost"]}]}, "ghost"),
    ({"kind": "3d", "objects": [{"type": "surface3d", "expr": "x*y"}, {"type": "plot", "expr": "x"}]}, "2D"),
])
def test_rejections_have_short_actionable_errors(raw, fragment):
    with pytest.raises(SceneSpecError) as e:
        normalise_scene(raw)
    assert any(fragment in msg for msg in e.value.errors)
    assert all(len(msg) < 400 for msg in e.value.errors)


def test_validate_scene_never_raises():
    spec, warnings, errors = validate_scene({"objects": [{"type": "hologram"}]})
    assert spec is None and errors


def test_size_limits():
    many = {"objects": [{"type": "point", "at": [i, i]} for i in range(scene_spec.MAX_OBJECTS + 5)]}
    spec, warnings = normalise_scene(many)
    assert len(spec["objects"]) <= scene_spec.MAX_OBJECTS
    with pytest.raises(SceneSpecError):
        normalise_scene({"objects": [{"type": "text", "text": "x" * 70_000}]})


@pytest.mark.parametrize("payload", [
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "javascript:alert(1)",
    "https://evil.example/x.png",
])
def test_injection_strings_in_text_stay_data(payload):
    spec, _ = normalise_scene({"title": payload, "objects": [{"type": "text", "text": payload}]})
    # kept as inert text (the engine renders via textContent); never promoted to a type, url or color
    assert spec["objects"][0]["type"] == "text"
    assert set(spec["objects"][0]) <= {"id", "type", "text", "place", "size", "color", "at"}


@pytest.mark.parametrize("expr", [
    "constructor", "fetch(1)", "alert(1)", "window.location", "x; y", "x`1`", "__proto__", "import('x')",
    "sin(x)+document",
])
def test_injection_in_expressions_is_rejected(expr):
    with pytest.raises(SceneSpecError):
        normalise_scene({"objects": [{"type": "plot", "expr": expr}]})


def test_css_or_url_in_color_does_not_pass_through():
    spec, _ = normalise_scene({"objects": [{"type": "plot", "expr": "x", "color": "red;background:url(http://x)"}]})
    color = spec["objects"][0]["color"]
    assert color.startswith("#") and len(color) in (4, 7) and ";" not in color


def test_ids_are_sanitised():
    spec, _ = normalise_scene({"objects": [{"id": "<b>x y</b>", "type": "point", "at": [0, 0]}]})
    assert spec["objects"][0]["id"].replace("_", "").isalnum()


@pytest.mark.parametrize("name", list(scene_spec.TEMPLATES))
def test_every_template_expands_with_defaults(name):
    spec, _ = normalise_scene({"template": name})
    assert spec["objects"]
    assert json.dumps(spec)  # serialisable


def test_own_steps_keep_the_template_animation():
    # A model wrote its own steps for loss_landscape_3d and never set "iter", so the descent
    # path (drawn up to iter) stayed empty and the lr slider changed nothing visible.
    spec, _ = normalise_scene({"template": "loss_landscape_3d", "steps": [
        {"caption": "The bowl.", "show": ["loss", "path", "eq"]},
        {"caption": "Drag lr.", "show": ["loss", "path", "eq"], "set": {"lr": 0.05}}]})
    assert spec["params"]["iter"]["value"] == 40
    # the template's own steps still rewind the path and replay it
    own, _ = normalise_scene({"template": "loss_landscape_3d"})
    assert [s["set"].get("iter") for s in own["steps"]] == [None, 0, 40]


def test_unknown_template_lists_choices():
    with pytest.raises(SceneSpecError) as e:
        normalise_scene({"template": "pizza"})
    assert "function_explorer" in str(e.value)


def test_normalise_is_idempotent():
    spec, _ = normalise_scene({"template": "array_algorithm", "array": [3, 1, 2]})
    again, _ = normalise_scene(spec)
    assert again == spec


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_normalise(path):
    spec, warnings, errors = validate_scene(json.loads(path.read_text()))
    assert errors == [] and spec


def test_enough_examples_cover_2d_and_3d():
    assert len(EXAMPLES) >= 10
    kinds = {validate_scene(json.loads(p.read_text()))[0]["kind"] for p in EXAMPLES}
    assert kinds == {"2d", "3d"}


def test_json_schema_is_serialisable_and_lists_types():
    schema = json_schema()
    text = json.dumps(schema)
    for t in ("plot", "surface3d", "graph", "code"):
        assert t in text


def test_cheatsheet_fits_budget():
    sheet = cheatsheet()
    assert len(sheet) / 4 < 1200  # rough token estimate
    for name in scene_spec.TEMPLATES:
        assert name in sheet


def _bars(labels, values, **extra):
    raw = {"objects": [{"type": "bars", "id": "b", "values": values, "labels": labels, **extra}],
           "steps": [{"caption": "x", "focus": ["b.1"]}]}
    spec, warnings = normalise_scene(raw)
    return spec, spec["objects"][0], warnings


def test_nominal_bars_sorted_desc_other_last_and_focus_follows():
    spec, bars, warnings = _bars(["a", "b", "Other", "d"], [3, 9, 5, 20])
    assert bars["labels"] == ["d", "b", "a", "Other"]
    assert bars["values"] == [20, 9, 3, 5]
    assert spec["steps"][0]["focus"] == ["b.3"]       # still the bar the author called "a"
    assert any("sorted" in w for w in warnings)


def test_ordered_bars_keep_author_order():
    for labels in (["2021", "2022", "2023"], ["Jan", "Feb", "Mar"], ["Low", "Medium", "High"]):
        _, bars, _ = _bars(labels, [3, 9, 5])
        assert bars["values"] == [3, 9, 5]
    _, bars, _ = _bars(["x", "y", "z"], [3, 9, 5], sort="as_given")
    assert bars["values"] == [3, 9, 5]
    _, bars, _ = _bars(["x", "y", "z"], [3, 9, 5], axis_kind="temporal")
    assert bars["values"] == [3, 9, 5]


def test_frame_bars_never_sorted():
    raw = {"objects": [{"type": "bars", "id": "b", "frames": [[3, 1, 2], [1, 2, 3]], "labels": ["x", "y", "z"]}]}
    _, bars = normalise_scene(raw)[0], normalise_scene(raw)[0]["objects"][0]
    assert bars["frames"][0] == [3, 1, 2]


def test_axis_label_defaults():
    spec, _, _ = _bars(["a", "b"], [1, 2], unit="%", ylabel="share")
    assert (spec["xlabel"], spec["ylabel"]) == ("x", "y")
    assert spec["objects"][0]["unit"] == "%"
    spec3 = normalise_scene({"kind": "3d", "objects": [{"type": "surface3d", "expr": "x*y"}], "zlabel": "height"})[0]
    assert (spec3["xlabel"], spec3["zlabel"]) == ("x", "height")


def test_param_named_t_is_allowed_and_step_set_aliases_and_stray_focus_are_forgiven():
    spec, warnings, errors = validate_scene({"template": "distribution", "steps": [
        {"caption": "a", "set": {"mean": 1}, "focus": ["nope"]}]})
    assert errors == [] and spec["steps"][0]["set"] == {"mu": 1.0}
    assert any("highlight dropped" in w for w in warnings)
    spec, _, errors = validate_scene({"params": {"t": [0, 1, 0.5]}, "objects": [{"type": "vector", "to": ["t", 1]}]})
    assert errors == [] and "t" in spec["params"]


def test_bar_values_must_be_numbers_not_expressions():
    _, _, errors = validate_scene({"objects": [{"type": "bars", "values": ["p", "1-p"], "labels": ["a", "b"]}]})
    assert any("plain numbers" in e for e in errors)


def test_dark_hex_colours_are_lightened_for_the_dark_stage():
    spec, warnings, errors = validate_scene({"objects": [
        {"type": "point", "at": [0, 0], "color": "#000000", "id": "a"}, {"type": "point", "at": [1, 1], "color": "#0072B2", "id": "b"}]})
    assert errors == [] and spec["objects"][0]["color"] == "#666666" and spec["objects"][1]["color"] == "#0072b2"
    assert any("too dark" in w for w in warnings)


# --- tolerant parsing of model replies ---------------------------------------------------------

from eklavya.scene_spec import TEMPLATE_IDS, parse_scene_text  # noqa: E402


def test_parse_scene_text_tolerates_fence_prose_comments_and_trailing_commas():
    reply = 'Here you go:\n```json\n{"a": [1, 2,], // note\n "b": "x//y", /* c */ }\n```\nHope it helps.'
    assert parse_scene_text(reply) == {"a": [1, 2], "b": "x//y"}


def test_parse_scene_text_keeps_commas_and_comment_markers_inside_strings():
    assert parse_scene_text('{"t": "a, ]", "u": "http://x"}') == {"t": "a, ]", "u": "http://x"}


@pytest.mark.parametrize("reply,fragment", [
    ("", "empty"),
    ("I think a line plot would be nice.", "no JSON object"),
    ('{"title": "x", "objects": [{"type": "plot", "expr": "sin(x)"},', "cut off"),
    ('{"title": }', "not valid JSON"),
])
def test_parse_scene_text_errors_say_the_cause(reply, fragment):
    with pytest.raises(SceneSpecError) as e:
        parse_scene_text(reply)
    assert fragment in e.value.errors[0]


def test_normalise_scene_accepts_a_prose_wrapped_string_spec():
    spec, _ = normalise_scene('Sure!\n```scene\n{"objects": [{"type": "plot", "expr": "sin(x)"},],}\n```')
    assert spec["objects"][0]["type"] == "plot"


# --- template object ids -----------------------------------------------------------------------

@pytest.mark.parametrize("name", list(scene_spec.TEMPLATES))
def test_template_ids_listed_for_the_model_are_the_real_ones(name):
    spec, _ = normalise_scene({"template": name})
    listed = TEMPLATE_IDS[name]
    for obj in spec["objects"]:
        if obj["id"].startswith("vis"):
            assert "vis0" in listed
        else:
            assert obj["id"] in listed, (name, obj["id"])


def test_cheatsheet_lists_template_object_ids():
    sheet = cheatsheet()
    assert "object ids: f, eq" in sheet and "object ids: arr" in sheet


def test_step_show_of_unknown_id_is_dropped_with_a_warning_like_focus():
    spec, warnings = normalise_scene({"template": "function_explorer",
                                      "steps": [{"caption": "c", "show": ["curve", "eq"], "focus": ["line"]}]})
    assert spec["steps"][0]["show"] == ["eq"] and spec["steps"][0]["focus"] == []
    assert any("'curve'" in w and "show dropped" in w and "f, eq" in w for w in warnings)


def test_step_hide_of_unknown_id_is_still_an_error():
    with pytest.raises(SceneSpecError):
        normalise_scene({"template": "function_explorer", "steps": [{"caption": "c", "hide": ["curve"]}]})
