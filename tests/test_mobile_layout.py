"""Phones and tablets: every view fits the width, the composer stays on screen, touch users can
rename and delete chats, every section is reachable from the bottom nav, and the mode chooser
shows two columns. No model is called (/api/stream is never hit; /api/chats is mocked)."""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
PORT = 4694
PHONE = {"width": 390, "height": 844}
TABLET = {"width": 820, "height": 1180}
VIEWS = ["practice", "tree", "library", "prog", "profile", "settings", "leaderboard", "priorities"]
CHATS = [{"thread_id": "t1", "title": "Merge sort practice", "mode": "practice", "updated_at": "2026-11-26T10:00:00"},
         {"thread_id": "t2", "title": "Graphs", "mode": "chat", "updated_at": "2026-11-25T10:00:00"}]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    env = {**os.environ, "EKLAVYA_HOME": str(tmp_path_factory.mktemp("home"))}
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


def open_app(browser, server, viewport):
    touch = viewport["width"] <= 1024
    ctx = browser.new_context(viewport=viewport, has_touch=touch, is_mobile=viewport["width"] < 900)
    page = ctx.new_page()
    page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
    page.route("**/api/stream", lambda r: r.abort())  # never reach a model
    page.route("**/api/chats", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(CHATS)))
    page.goto(server + "/")
    page.wait_for_selector("#chatin")
    page.wait_for_timeout(800)
    return ctx, page


def overflow(page):
    return page.evaluate("document.scrollingElement.scrollWidth - innerWidth")


def visible_in_viewport(page, selector):
    return page.evaluate("""s => { const e=document.querySelector(s); if(!e) return false; const r=e.getBoundingClientRect();
        return r.width>0 && r.height>0 && r.top>=0 && r.bottom<=innerHeight+1 && r.left>=0 && r.right<=innerWidth+1; }""", selector)


@pytest.mark.parametrize("viewport", [PHONE, TABLET], ids=["phone", "tablet"])
def test_no_view_overflows_horizontally(browser, server, viewport):
    ctx, page = open_app(browser, server, viewport)
    try:
        for view in VIEWS:
            page.evaluate(f"railGo('{view}')")
            page.wait_for_timeout(700)
            assert overflow(page) <= 0, view
        for overlay in ["openDrawer()", "openModes()", "showChooser()"]:
            page.evaluate(overlay)
            page.wait_for_timeout(500)
            assert overflow(page) <= 0, overlay
    finally:
        ctx.close()


@pytest.mark.parametrize("viewport", [PHONE, TABLET], ids=["phone", "tablet"])
def test_composer_is_on_screen(browser, server, viewport):
    ctx, page = open_app(browser, server, viewport)
    try:
        assert visible_in_viewport(page, "#chatin")
        assert visible_in_viewport(page, ".inbar .send")
        page.evaluate("railGo('library')")
        page.evaluate("railGo('practice')")  # coming back to the arena keeps the composer pinned
        page.wait_for_timeout(500)
        assert visible_in_viewport(page, "#chatin")
    finally:
        ctx.close()


@pytest.mark.parametrize("viewport", [PHONE, TABLET], ids=["phone", "tablet"])
def test_chat_rename_and_delete_are_visible_and_tappable(browser, server, viewport):
    ctx, page = open_app(browser, server, viewport)
    try:
        page.evaluate("openDrawer()")
        page.wait_for_selector("#chatlist .chatitem")
        sizes = page.evaluate("""[...document.querySelectorAll('#chatlist .chatitem .cedit')].map(b => {
            const r=b.getBoundingClientRect(); return [parseFloat(getComputedStyle(b).opacity), r.width, r.height]; })""")
        assert len(sizes) == 2 * len(CHATS)
        for opacity, w, h in sizes:
            assert opacity > 0.5 and round(w, 2) >= 44 and round(h, 2) >= 44   # the browser reports 43.99999 at times
    finally:
        ctx.close()


@pytest.mark.parametrize("viewport", [PHONE, TABLET], ids=["phone", "tablet"])
def test_mode_chooser_shows_two_columns(browser, server, viewport):
    ctx, page = open_app(browser, server, viewport)
    try:
        page.evaluate("showChooser()")
        page.wait_for_selector("#chooserModesGrid .ekch-panel")
        cols = page.evaluate("getComputedStyle(document.getElementById('chooserModesGrid')).gridTemplateColumns.split(' ').length")
        assert cols == 2
    finally:
        ctx.close()


def test_phone_mode_picker_opens_on_screen(browser, server):
    ctx, page = open_app(browser, server, PHONE)
    try:
        page.evaluate("toggleHdrMenu()")
        page.locator(".hdr-mode").click()
        page.wait_for_timeout(300)
        assert visible_in_viewport(page, "#modes .modes-card")
    finally:
        ctx.close()


def test_phone_bottom_nav_reaches_every_section(browser, server):
    ctx, page = open_app(browser, server, PHONE)
    try:
        for view in ["prog", "tree", "practice", "feed"]:
            page.locator(f"#mnav .ni[data-rail='{view}']").click()
            assert page.evaluate("document.body.dataset.view") == view
        for view in ["library", "priorities", "settings", "profile"]:
            page.locator("#mnavmore").click()
            page.locator(f"#mmore .mm-item[data-rail='{view}']").click()
            assert page.evaluate("document.body.dataset.view") == view
            assert page.evaluate("document.getElementById('mnavmore').classList.contains('on')")
        page.locator("#mnavmore").click()
        page.locator("#mmore .mm-item", has_text="Chats").click()
        assert page.evaluate("document.getElementById('drawer').classList.contains('open')")
    finally:
        ctx.close()


def test_the_online_test_is_in_the_menu_on_a_phone_and_on_a_desktop(browser, server):
    ctx, page = open_app(browser, server, PHONE)
    try:
        page.locator("#mnavmore").click()
        page.locator("#mmore .mm-item[data-rail='test']").click()
        page.wait_for_url("**/test")
        page.locator(".back", has_text="Back to Ekalavya").click()
        page.wait_for_selector("#mnav")
    finally:
        ctx.close()
    for height in (900, 768):
        ctx, page = open_app(browser, server, {"width": 1440, "height": height})
        try:
            page.evaluate("closeChooser(); document.querySelectorAll('[data-rail][hidden]').forEach(x=>x.hidden=false)")
            assert visible_in_viewport(page, "#prail .rail-item[data-rail='test']")
            assert visible_in_viewport(page, "#acctbtn")
            page.locator("#prail .rail-item[data-rail='test']").click()
            page.wait_for_url("**/test")
        finally:
            ctx.close()


def test_desktop_keeps_the_rail_and_hides_phone_chrome(browser, server):
    ctx, page = open_app(browser, server, {"width": 1280, "height": 800})
    try:
        hidden = page.evaluate("""['#mnav','#mmore','.hdr-mode'].map(s => getComputedStyle(document.querySelector(s)).display)""")
        assert hidden == ["none", "none", "none"]
        assert page.evaluate("getComputedStyle(document.getElementById('prail')).display") != "none"
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", [(1440, 789), (1366, 768), (1280, 720), (1180, 720)])
def test_a_laptop_window_shows_the_chat_box_the_whole_menu_and_submit(browser, server, width, height):
    ctx, page = open_app(browser, server, {"width": width, "height": height})
    page.evaluate("closeChooser(); document.querySelectorAll('[data-rail][hidden]').forEach(x=>x.hidden=false); showView('practice')")
    page.wait_for_function("!!editor")
    if page.evaluate("document.getElementById('practice').classList.contains('nocode')"):
        page.evaluate("toggleEditor()")
    page.wait_for_timeout(400)
    for selector in ("#chatin", "#acctbtn", ".edtoolbar .submit"):
        box = page.locator(selector).bounding_box()
        assert box["y"] + box["height"] <= height and box["x"] + box["width"] <= width, selector
    ctx.close()


def test_scratch_code_survives_a_reload_and_a_new_session(browser, server):
    ctx, page = open_app(browser, server, {"width": 1440, "height": 900})
    page.wait_for_function("!!editor && _scratchReady")
    page.evaluate("editor.setValue('x = 41 + 1')")
    page.reload()
    page.wait_for_function("!!editor && _scratchReady")
    assert page.evaluate("editor.getValue()") == "x = 41 + 1"
    page.evaluate("closeChooser(); showView('practice'); newSession(); if(document.getElementById('practice').classList.contains('nocode')) toggleEditor()")
    assert page.evaluate("isStub(editor.getValue())")
    page.click("#edaside button")
    assert page.evaluate("editor.getValue()") == "x = 41 + 1"
    ctx.close()


def test_every_page_has_an_address_that_reload_and_back_keep(browser, server):
    ctx, page = open_app(browser, server, {"width": 1440, "height": 900})
    page.evaluate("closeChooser(); railGo('feed')")
    page.evaluate("railGo('settings')")
    assert page.url.endswith("/settings")
    page.reload()
    page.wait_for_function("document.body.dataset.view === 'settings'")
    assert not page.evaluate("document.getElementById('chooser-ov').classList.contains('on')")
    page.go_back()
    page.wait_for_function("document.body.dataset.view === 'feed'")
    ctx.close()


def test_a_lab_shows_its_brief_formatted_and_only_once(browser, server):
    ctx, page = open_app(browser, server, {"width": 1440, "height": 900})
    page.wait_for_function("!!editor")
    page.evaluate("closeChooser(); openLabsFromChooser()")
    page.click(".exl-card [data-act=open]")
    page.wait_for_selector("#exbrief h1")
    assert not page.locator("#editor").is_visible()
    page.evaluate("exOpenFile(ex.files.find(f=>f.path.endsWith('.py')).path)")
    page.wait_for_function("document.getElementById('exbrief').hidden")
    assert page.locator("#editor").is_visible()
    ctx.close()


def test_a_search_in_your_path_survives_the_refresh_after_following(browser, server):
    ctx, page = open_app(browser, server, {"width": 1440, "height": 900})
    page.route("**/api/path/sources", lambda r: r.fulfill(json={"id": 1, "kind": "rss", "ref": "https://a.example", "label": "A"}))
    page.evaluate("closeChooser(); railGo('path')")
    page.wait_for_selector("#pvadd")
    page.evaluate("window._late=[]; window._st=setTimeout; setTimeout=(f,t,...a)=>t>=20000 ? _late.push(f) : _st(f,t,...a)")
    page.select_option("#pvadd select", "rss")
    page.fill("#pvadd [name=ref]", "https://a.example")
    page.click("#pvadd [type=submit]")
    page.wait_for_function("_late.length===3 && document.querySelector('.pv-said').textContent")
    page.fill("#pvfind", "attention")
    page.evaluate("document.activeElement.blur(); _late.forEach(f=>f())")
    page.wait_for_timeout(800)
    assert page.input_value("#pvfind") == "attention"
    ctx.close()


@pytest.mark.parametrize("viewport", [{"width": 390, "height": 844}, {"width": 1440, "height": 900}])
def test_a_note_on_something_watched_fits_the_screen_and_is_not_lost_by_accident(browser, server, viewport):
    ctx, page = open_app(browser, server, viewport)
    page.evaluate("closeChooser(); railGo('learned')")
    page.fill("#lnadd [name=what]", "Designing Data-Intensive Applications")
    page.click("#lnadd [type=submit]")
    page.wait_for_selector("#lndlg[open] #lntake")
    box = page.evaluate("(()=>{const r=document.getElementById('lndlg').getBoundingClientRect(); return [r.left,r.top,innerWidth-r.right,innerHeight-r.bottom]})()")
    assert min(box) >= 0
    assert page.evaluate("[...document.querySelectorAll('#lndlg button')].every(b=>b.getBoundingClientRect().height>43.4)")
    page.click("[data-lv=got]")
    page.fill("#lntake", "logs")
    asked = []
    page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert asked and page.input_value("#lntake") == "logs"
    page.fill("#lntake", "")                                          # nothing written: saved at once, no model call
    page.click("#lndlg [data-do=save]")
    page.wait_for_selector("#lndlg [data-do=delete]")
    page.click("#lndlg [data-do=close]")
    page.wait_for_selector(".ln-row:has-text('Designing Data-Intensive')")
    page.once("dialog", lambda d: d.accept())
    page.click(".ln-row")
    page.click("#lndlg [data-do=delete]")
    page.wait_for_selector("#lnlist:has-text('Nothing here yet')")
    ctx.close()


def test_papers_opened_from_its_own_address_is_never_blank(browser, server):
    """The page opened before its script had arrived, and stayed empty."""
    import time
    ctx, page = open_app(browser, server, {"width": 1440, "height": 900})
    try:
        page.route("**/static/papers.js", lambda r: (time.sleep(1), r.continue_()))
        page.goto(server + "/papers")
        page.wait_for_selector("#papers .pp-tab", timeout=10000)
    finally:
        ctx.close()


def test_back_returns_to_the_papers_seen_before(browser, server):
    ctx, page = open_app(browser, server, {"width": 390, "height": 844})
    try:
        page.goto(server + "/papers?tab=classics")
        page.wait_for_selector("#papers .pp-card", timeout=10000)
        assert page.evaluate("(b => b.scrollWidth - b.clientWidth)(document.querySelector('#papers .pp-scroll'))") <= 0
        page.click("#papers .pp-tab[data-tab=mine]")
        page.wait_for_selector("#pplists:has-text('Nothing here yet')")
        page.go_back()
        page.wait_for_selector("#papers .pp-card", timeout=10000)
    finally:
        ctx.close()
