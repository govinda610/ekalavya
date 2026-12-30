"""Forest Atlas (the default Forest map): /api/forest carries the layered layout, bridges,
priorities and practice evidence; the map draws a grove for every track; clicking a grove opens
its panel; the chooser lists only Now groves; nothing overflows on a phone. No model is called
(/api/stream is aborted). Browser tests skip when Chrome is not installed."""

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-forestmap-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PORT = 4697
TRACKS = ["Python Fundamentals", "Data Structures", "Calculus", "Probability"]

# One seeding script, used in-process for the API test and in a subprocess for the browser server.
SEED = """
from eklavya import priorities, tools
from eklavya.db import connect, init_db
init_db()
tools.save_baseline(
    pillars=["Python Fundamentals", "Data Structures", {"name": "Calculus", "prereq_pillars": []},
             {"name": "Probability", "prereq_pillars": ["Calculus"]}],
    ratings=[{"pillar": "Python Fundamentals", "axis": "debugging", "level": "familiar"},
             {"pillar": "Mock interview drills", "axis": "recall", "level": "familiar"}])
tools.add_curriculum("Variables and control flow", "", "Python Fundamentals")
tools.add_curriculum("Functions and scope", "Variables and control flow", "Python Fundamentals")
tools.add_curriculum("Hash maps", "Functions and scope", "Data Structures")
tools.add_curriculum("Limits", "", "Calculus")
tools.add_curriculum("Random variables", "Limits", "Probability")
conn = connect()
conn.execute("INSERT INTO concept_bridges(concept, to_concept, kind, exercise) VALUES "
             "('Hash maps', 'Random variables', 'applies_in', 'Simulate hash collisions and compare with the birthday bound.')")
conn.commit(); conn.close()
priorities.save_priorities([{"pillar": "Calculus", "horizon": "now"}])
"""


def _seed_here():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    exec(SEED, {})


def test_api_returns_layout_bridges_priorities_and_evidence():
    _seed_here()
    from fastapi.testclient import TestClient

    from eklavya.webapp import create_app
    fm = TestClient(create_app()).get("/api/forest").json()
    # existing fields are untouched
    for key in ("groves", "edges", "order", "active", "layout"):
        assert key in fm
    groves = {g["pillar"]: g for g in fm["groves"]}
    assert set(groves) == set(TRACKS)
    # every track sits in exactly one stage, and a prerequisite sits in an earlier stage
    rows = fm["atlas"]["rows"]
    stage = {p: i for i, r in enumerate(rows) for p in r}
    assert set(stage) == set(TRACKS)
    assert stage["Calculus"] < stage["Probability"]
    assert stage["Python Fundamentals"] < stage["Data Structures"]
    assert {(l["from"], l["to"]) for l in fm["atlas"]["links"]} >= {
        ("Calculus", "Probability"), ("Python Fundamentals", "Data Structures")}
    # bridges, priorities, practice evidence, totals
    assert fm["bridges"] == [{"from": "Hash maps", "to": "Random variables", "from_pillar": "Data Structures",
                              "to_pillar": "Probability", "kind": "applies_in",
                              "exercise": "Simulate hash collisions and compare with the birthday bound.",
                              "breaks_at": "", "open": False}]
    assert groves["Calculus"]["priority"] == "now"
    assert groves["Probability"]["priority"] is None
    assert groves["Python Fundamentals"]["practice"]["rating"] > 0
    assert groves["Calculus"]["next"] == "Limits"
    assert groves["Data Structures"]["status"] == "locked"
    assert groves["Data Structures"]["unlock_by"] == [{"concept": "Functions and scope", "pillar": "Python Fundamentals"}]
    assert fm["totals"] == {"done": 0, "total": 5, "left": 5}
    # a practised pillar with no curriculum is still shown as growth
    assert [p["pillar"] for p in fm["practised_only"]] == ["Mock interview drills"]


# ---------------------------------------------------------------- browser ----------------

@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    env = {**os.environ, "EKLAVYA_HOME": str(home), "EKLAVYA_PROFILE": str(home / "profile.md")}
    subprocess.run([sys.executable, "-c", SEED], cwd=ROOT, env=env, check=True)
    proc = subprocess.Popen([sys.executable, "-m", "eklavya", "serve", "--no-open", "--port", str(PORT)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{PORT}"
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/api/config", timeout=1)
            break
        except OSError:
            time.sleep(0.5)
    else:
        proc.terminate()
        pytest.skip("server did not start")
    yield base
    proc.terminate()


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome")
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        yield b
        b.close()


def open_map(browser, server, width, height):
    touch = width <= 1024
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=touch, is_mobile=width < 500)
    page = ctx.new_page()
    page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/api/stream", lambda r: r.abort())  # never reach a model
    page.goto(server + "/")
    page.wait_for_selector("#chatin", state="attached")
    page.wait_for_timeout(800)
    page.evaluate("closeChooser(); railGo('tree')")
    page.wait_for_selector(".atl-node")
    page.wait_for_timeout(500)
    return ctx, page, errors


def test_map_renders_a_grove_for_every_track(browser, server):
    ctx, page, errors = open_map(browser, server, 1440, 900)
    try:
        shown = set(page.eval_on_selector_all(".atl-node", "ns => ns.map(n => n.dataset.p)"))
        assert shown == set(TRACKS) | {"Mock interview drills"}
        assert page.locator(".atl-node.pr-now[data-p='Calculus'] .atl-glow").count() == 1
        assert page.locator(".atl-bridge").count() == 1
        assert page.locator(".atl-here").count() == 1
        assert not errors
    finally:
        ctx.close()


def test_clicking_a_grove_opens_its_panel(browser, server):
    ctx, page, errors = open_map(browser, server, 1280, 800)
    try:
        page.evaluate("ForestAtlas.select('Probability'); ForestAtlas.select(null)")  # bring it into view
        page.wait_for_timeout(500)
        box = page.locator(".atl-node[data-p='Probability'] .atl-card").bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(400)
        panel = page.locator("#atlasPanel")
        assert panel.is_visible()
        assert "Probability" in panel.locator(".ap-h").inner_text()
        assert panel.locator(".ap-cl li").count() == 1
        assert "Calculus" in panel.locator(".ap-chips").first.inner_text()   # builds on
        assert panel.locator(".ap-bridge").count() == 1
        panel.locator(".ap-x").click()
        panel.wait_for(state="hidden")   # it fades out first
        assert not errors
    finally:
        ctx.close()


ENGLISH = r"^[A-Za-z0-9 .,:;'()+=%\-/&·]*$"


def test_map_strings_are_english_and_levels_show_as_badges(browser, server):
    """Every label a user reads on the map is plain English (one strings object, translatable);
    Sanskrit only appears as a tooltip flourish. Concept levels, when present, show as badges."""
    ctx, page, errors = open_map(browser, server, 1280, 800)
    try:
        strings = page.evaluate("ForestAtlas.STRINGS")
        assert {"state", "priority", "youAreHere", "legend", "level"} <= set(strings)

        def english(obj, path=""):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if (path, k) != ("level", "sa"):   # the one Sanskrit list: tooltip flourish only
                        english(v, k)
            elif isinstance(obj, list):
                for v in obj:
                    english(v, path)
            else:
                assert __import__("re").match(ENGLISH, obj), obj
        english(strings)
        assert strings["level"]["en"] == ["Not started", "Student", "Practitioner", "Archer", "Marksman", "Master"]
        # every visible SVG label on the map is English
        labels = page.eval_on_selector_all(".atl-svg text", "ts => ts.map(t => t.textContent)")
        assert labels and all(__import__("re").match(ENGLISH, t) for t in labels), labels
        # legend: English first, the level names are listed
        page.click("#atlLegendBtn")
        legend = page.locator("#atlasLegend").inner_text()
        assert "Mastered" in legend and "Practitioner" in legend and "Prerequisite" in legend
        # a concept level renders as an English badge with the Sanskrit name in its tooltip
        badge = page.evaluate("ForestAtlas.levelBadge({level: 2, level_en: 'Practitioner', level_sa: 'Abhyāsī'})")
        assert ">Practitioner<" in badge and 'title="Mastery level 2 of 5: Practitioner' in badge and "Abhyāsī" in badge
        assert page.evaluate("ForestAtlas.levelBadge({name: 'x'})") == ""   # no level: today's behaviour
        assert not errors
    finally:
        ctx.close()


def test_chooser_lists_only_now_groves(browser, server):
    ctx, page, errors = open_map(browser, server, 1280, 800)
    try:
        page.evaluate("showChooser()")
        page.wait_for_selector("#chooserGroves .ekch-chip[data-pillar]")
        chips = page.eval_on_selector_all("#chooserGroves .ekch-chip[data-pillar]", "bs => bs.map(b => b.dataset.pillar)")
        assert chips == ["Calculus"]
        page.locator("#chooserGroves .ekch-all").click()
        page.wait_for_selector(".atl-node")
        assert page.evaluate("document.body.dataset.view") == "tree"
    finally:
        ctx.close()


@pytest.mark.parametrize("size", [(390, 844), (820, 1180)], ids=["phone", "tablet"])
def test_no_horizontal_overflow_on_small_screens(browser, server, size):
    ctx, page, errors = open_map(browser, server, *size)
    try:
        assert page.evaluate("document.scrollingElement.scrollWidth - innerWidth") <= 0
        page.evaluate("openAtlasGrove('Calculus')")
        page.wait_for_timeout(400)
        assert page.locator("#atlasPanel").is_visible()
        assert page.evaluate("document.scrollingElement.scrollWidth - innerWidth") <= 0
        assert not errors
    finally:
        ctx.close()


def test_a_practised_track_is_never_locked(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    from eklavya import config, report, tools
    from eklavya.db import connect, init_db
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    tools.save_baseline(pillars=["Basics", {"name": "Stats", "prereq_pillars": ["Basics"]}],
                        curriculum=[{"concept": "basics one", "pillar": "Basics"},
                                    {"concept": "stats one", "prereqs": "basics one", "pillar": "Stats"}],
                        ratings=[{"pillar": "Stats", "axis": "recall", "level": "familiar", "subject": "coding"}])
    conn = connect()
    conn.execute("UPDATE ratings SET last_practiced = datetime('now') WHERE pillar_id = "
                 "(SELECT id FROM pillars WHERE name = 'Stats')")
    conn.commit()
    conn.close()
    groves = {g["pillar"]: g["status"] for g in report.forest_map()["groves"]}
    assert groves["Stats"] != "locked"


def test_curated_dependencies_replace_loose_concept_links(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    from eklavya import config, report, tools
    from eklavya.db import connect, init_db
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    # a concept in "Basics" lists a concept in "Advanced" as a prereq: a loose, backwards link
    tools.save_baseline(pillars=["Basics", {"name": "Advanced", "prereq_pillars": ["Basics"]}],
                        curriculum=[{"concept": "adv one", "pillar": "Advanced"},
                                    {"concept": "basics one", "prereqs": "adv one|", "pillar": "Basics"}])
    def links():
        return {(l["from"], l["to"]) for l in report.forest_map()["atlas"]["links"]}
    assert ("Advanced", "Basics") in links() or ("Basics", "Advanced") in links()
    conn = connect()
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('pillar_deps_curated', '1')")
    conn.commit()
    conn.close()
    assert links() == {("Basics", "Advanced")}
