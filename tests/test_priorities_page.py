"""The Priorities page: one "Move to" menu per card plus up and down, by mouse, keyboard and touch, and every
move is still there after a reload. No model is called."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
PORT = 4698
SEED = """
from eklavya import priorities, tools
from eklavya.db import init_db
init_db()
for name in ("Python", "SQL", "Statistics"):
    tools.add_pillar(name)
priorities.save_priorities([{"pillar": "Python", "horizon": "now"}, {"pillar": "SQL", "horizon": "now"}])
"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    env = {**os.environ, "EKLAVYA_HOME": str(tmp_path_factory.mktemp("home"))}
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


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["desktop", "phone"])
def page(server, request):
    width, height = request.param
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=["--mute-audio"])
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        phone = width < 900
        ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=phone, is_mobile=phone)
        ctx.add_init_script("localStorage.setItem('ek_story_seen','1')")
        page = ctx.new_page()
        page.goto(server + "/priorities")
        page.wait_for_selector(".pr-to")
        yield page
        browser.close()


def column(page, n):
    return page.locator(".pr-wrap > .pr-cols > .pr-col").nth(n).locator(".pr-name").all_inner_texts()


def move_to(page, name, where):
    page.get_by_role("button", name=f"Move {name} to").click()
    page.get_by_role("menuitemradio", name=where, exact=True).click()
    page.wait_for_function("!document.querySelector('.pr-menu')")


def test_a_card_moves_between_columns_and_back_and_stays_after_a_reload(page):
    move_to(page, "Python", "Later")
    sync_api.expect(page.locator(".pr-wrap > .pr-cols > .pr-col").nth(2)).to_contain_text("Python")
    page.reload()
    page.wait_for_selector(".pr-to")
    assert column(page, 0) == ["SQL"] and column(page, 2) == ["Python"]
    move_to(page, "Python", "Not prioritised")
    sync_api.expect(page.locator(".pr-unset summary")).to_contain_text("(2)")
    page.locator(".pr-unset summary").click()
    move_to(page, "Python", "Now")
    sync_api.expect(page.locator(".pr-wrap > .pr-cols > .pr-col").first).to_contain_text("Python")
    assert page.locator(".pr-unset[open]").count() == 1, "the list you were working in stays open"
    page.get_by_role("button", name="Move Python up").click()
    sync_api.expect(page.locator(".pr-col .pr-name").first).to_have_text("Python")
    page.reload()
    page.wait_for_selector(".pr-to")
    assert column(page, 0) == ["Python", "SQL"]
    assert page.get_by_role("button", name="Move Python up").is_disabled()


def test_the_move_menu_works_by_keyboard_and_closes_on_escape_and_outside(page):
    opener = page.get_by_role("button", name="Move SQL to")
    opener.focus()
    page.keyboard.press("Enter")
    menu = page.get_by_role("menu")
    assert menu.get_by_role("menuitemradio").all_inner_texts() == ["Now", "Next", "Later", "Paused", "Not prioritised"]
    assert menu.locator("[aria-checked=true]").inner_text() == "Now"
    page.keyboard.press("Escape")
    assert menu.count() == 0 and opener.evaluate("e => e === document.activeElement")
    opener.click()
    page.locator(".lb-title", has_text="Priorities").click()
    assert menu.count() == 0
    opener.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    sync_api.expect(page.locator(".pr-wrap > .pr-cols > .pr-col").nth(1)).to_contain_text("SQL")
    assert page.evaluate("document.activeElement.dataset.name") == "SQL", "the keyboard stays with the card"
    move_to(page, "SQL", "Now")


def test_the_controls_are_big_enough_to_tap(page):
    if page.viewport_size["width"] > 900:
        pytest.skip("phones only")
    page.get_by_role("button", name="Move SQL to").click()
    for box in page.evaluate("[...document.querySelectorAll('.pr-acts button')].filter(b=>b.offsetWidth).map(b=>[b.offsetWidth,b.offsetHeight])"):
        assert min(box) >= 44
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
