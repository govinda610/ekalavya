"""'Highlight and ask': the step caption's change control appears only when the host registered a handler."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
PORT = 4692
ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    env = {**os.environ, "EKLAVYA_HOME": str(tmp_path_factory.mktemp("home"))}
    proc = subprocess.Popen([sys.executable, "-m", "eklavya", "serve", "--no-open", "--port", str(PORT)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{PORT}"
    for _ in range(40):
        try:
            urllib.request.urlopen(base + "/api/scenes/examples", timeout=1)
            break
        except OSError:
            time.sleep(0.5)
    else:
        proc.terminate()
        pytest.skip("server did not start")
    yield base
    proc.terminate()


@pytest.fixture()
def page(server):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        pg = browser.new_page(viewport={"width": 900, "height": 700})
        pg.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        pg.goto(f"{server}/static/scenes/preview.html?still#02_vector_transform")
        pg.wait_for_function("window.player", timeout=15000)
        pg.wait_for_function("window.player.isReady", timeout=15000)
        yield pg
        browser.close()


def register_handler(page):
    page.evaluate("window.calls = []; window.EkScene.onEditRequest = (r) => window.calls.push(r); window.player.render();")


def test_control_hidden_without_handler(page):
    assert page.locator(".ek-editbtn").is_hidden()


def test_send_calls_handler_with_step_and_request(page):
    register_handler(page)
    page.locator(".ek-editbtn").click()
    page.locator(".ek-editin").fill("slower here")
    page.keyboard.press("Enter")
    calls = page.evaluate("window.calls")
    assert len(calls) == 1
    assert calls[0]["request"] == "slower here"
    assert calls[0]["stepIndex"] == page.evaluate("window.player.state.stepIndex")
    assert calls[0]["stepCaption"]
    assert calls[0]["spec"]["objects"]
    assert page.locator(".ek-edit").is_hidden()


def test_escape_cancels_and_keys_do_not_reach_player(page):
    register_handler(page)
    t = page.evaluate("window.player.t")
    page.locator(".ek-editbtn").click()
    page.locator(".ek-editin").type("a b ")    # space must not toggle playback
    assert page.evaluate("window.player.playing") is False
    page.keyboard.press("Escape")
    assert page.locator(".ek-edit").is_hidden()
    assert page.evaluate("window.calls") == []
    assert page.evaluate("window.player.t") == t


def test_keyboard_reachable(page):
    register_handler(page)
    page.locator(".ek-editbtn").focus()
    page.keyboard.press("Enter")
    assert page.locator(".ek-editin").evaluate("e => e === document.activeElement")
