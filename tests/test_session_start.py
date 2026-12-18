"""The Arena never calls the model on its own, and text after a tool call starts a new paragraph."""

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
PORT = 4693


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    env = {**os.environ, "EKLAVYA_HOME": str(tmp_path_factory.mktemp("home"))}
    proc = subprocess.Popen([sys.executable, "-m", "eklavya", "serve", "--no-open", "--port", str(PORT)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{PORT}"
    for _ in range(40):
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


def ndjson(*events):
    return "\n".join(json.dumps(e) for e in events) + "\n"


@pytest.fixture()
def page(server):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        pg = browser.new_page(viewport={"width": 1100, "height": 800})
        pg.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        pg.stream_calls = []

        def fake_stream(route):
            pg.stream_calls.append(route.request.post_data)
            route.fulfill(status=200, content_type="application/x-ndjson", body=ndjson(
                {"t": "Merge sort splits the array."}, {"tool": "check_scene"},
                {"result": {"name": "check_scene"}}, {"t": "Here is the picture."}))

        pg.route("**/api/stream", fake_stream)
        yield pg
        browser.close()


def test_loading_the_arena_sends_nothing(page, server):
    page.goto(server + "/")
    page.wait_for_selector("#arenawelcome")
    page.wait_for_timeout(1500)
    assert page.stream_calls == []


def test_welcome_button_sends_the_opener_once(page, server):
    page.goto(server + "/")
    page.locator("#awbegin").click()
    page.wait_for_selector("#log .msg.ai")
    assert len(page.stream_calls) == 1
    assert json.loads(page.stream_calls[0])["text"]


def test_new_session_sends_nothing(page, server):
    page.goto(server + "/")
    page.wait_for_selector("#arenawelcome")
    page.evaluate("newSession()")
    page.wait_for_timeout(800)
    assert page.stream_calls == []


def test_text_after_a_tool_call_is_a_new_paragraph(page, server):
    page.goto(server + "/")
    page.evaluate("stream('hi')")
    page.wait_for_function("document.querySelectorAll('#log .msg.ai .reply p, #log .msg.ai .body p').length >= 2", timeout=10000)
    paras = page.locator("#log .msg.ai p").all_inner_texts()
    assert "Merge sort splits the array." in paras
    assert "Here is the picture." in paras
