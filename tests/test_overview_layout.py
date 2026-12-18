"""Overview (/progress) and Profile (/profile) layout: the page scrolls, cards don't (no nested
scroll areas), nothing overflows horizontally at desktop or phone width, and tracks that were
seeded but never practised are grouped as "Not started yet" instead of flooding the skill map
and the "invest here" lists. No model is called."""

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-ovlayout-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import overview_view, profileview  # noqa: E402
from eklavya.db import init_db  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PORT = 4697
IDLE = "Foundations Z: A track nobody has started"

SEED = f"""
from eklavya import tools
from eklavya.db import init_db
init_db()
tools.add_pillar("Python")
tools.add_pillar("SQL")
tools.record_attempt("Python", "recall", "list comprehension", 3, True, 12.0)
tools.record_attempt("Python", "debugging", "off-by-one", 2, False, 20.0)
tools.record_attempt("SQL", "recall", "group by", 1, False, 30.0)
tools.add_pillar({IDLE!r}, subject="maths")
for ax in ("recall", "application", "transfer"):
    tools.set_baseline_rating({IDLE!r}, ax, "unknown", subject="maths")
tools.add_goal("short", "Solve 3 problems unaided")
"""

# --- render-level checks (no browser) -----------------------------------------------------


@pytest.fixture
def seeded():
    from eklavya import config as _cfg
    if _cfg.DB_PATH.exists():
        _cfg.DB_PATH.unlink()
    init_db()
    exec(SEED, {})
    yield
    # leave the shared test home as we found it (other modules expect an empty learner)
    _cfg.DB_PATH.unlink(missing_ok=True)
    _cfg.PROFILE_PATH.unlink(missing_ok=True)
    init_db()


def test_untouched_tracks_are_grouped_not_weaknesses(seeded):
    html = overview_view.render()
    assert "Not started yet" in html
    # the idle track is listed once, inside the group, never as a map row or an "invest" pill
    assert f'<span class="ns-chip">{IDLE}</span>' in html
    assert f'<th class="hm-p" scope="row">{IDLE}</th>' not in html
    assert f'<span class="efpn">{IDLE}</span>' not in html
    assert f'<span class="ss-pill weak">{IDLE}' not in html
    assert "Python" in html and "hm-p" in html


def test_now_priority_keeps_an_untouched_track_on_the_map(seeded):
    from eklavya import priorities
    priorities.save_priorities([{"pillar": IDLE, "horizon": "now"}])
    html = overview_view.render()
    assert f'<th class="hm-p" scope="row">{IDLE}</th>' in html


def test_profile_reuses_the_grouped_map_and_about_card(seeded):
    profileview.write_profile("# Learner Profile: Test\n\n## Background\n- **Role:** engineer\n\n## Empty\n")
    page = profileview.render()
    assert "Mastery map" in page and "Not started yet" in page
    title, lead, n = profileview.profile_summary()
    assert (title, lead, n) == ("Learner Profile: Test", "Role: engineer", 1)
    assert "About you" in overview_view.render()


# --- browser checks ---------------------------------------------------------------------

sync_api = pytest.importorskip("playwright.sync_api")

SCROLLERS = """() => [...document.querySelectorAll('body *')].filter(e => {
  const s = getComputedStyle(e);
  return (/(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 1)
      || (/(auto|scroll)/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 1);
}).map(e => e.tagName + '.' + [...e.classList].join('.'))"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    env = {**os.environ, "EKLAVYA_HOME": str(home), "EKLAVYA_PROFILE": str(home / "profile.md"),
           "PYTHONPATH": str(ROOT / "src")}
    (home / "profile.md").write_text("# Learner Profile: Test\n\n## Background\n- engineer\n\n"
                                     "## Goals\n- ship\n", encoding="utf-8")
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
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome")
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        yield b
        b.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)], ids=["desktop", "phone"])
@pytest.mark.parametrize("route", ["progress", "profile"])
def test_no_nested_scrollers_or_overflow(browser, server, route, width, height):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=width < 900, has_touch=width < 900)
    page = ctx.new_page()
    page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
    try:
        page.goto(f"{server}/{route}")
        page.wait_for_timeout(1000)
        # open every fold so the expanded state is checked too
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        page.wait_for_timeout(200)
        assert page.evaluate(SCROLLERS) == []
        assert page.evaluate("document.scrollingElement.scrollWidth - innerWidth") <= 0
        assert page.locator("details.ov-notstarted").count() >= 1
        assert IDLE in page.locator("details.ov-notstarted").first.inner_text()
    finally:
        ctx.close()
