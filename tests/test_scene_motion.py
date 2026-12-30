"""Static-scene detector: every example must visibly change between seek(0), mid and end."""

import hashlib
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
PORT = 4691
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


def test_every_example_moves(server):
    names = sorted(json.load(urllib.request.urlopen(server + "/api/scenes/examples")))
    static = []
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        for name in names:
            page = browser.new_page(viewport={"width": 900, "height": 700})
            page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
            page.goto(f"{server}/static/scenes/preview.html?still#{name}")
            page.wait_for_function("window.player", timeout=15000)
            dur = page.evaluate("window.player.duration")
            hashes = set()
            for frac in (0, 0.5, 1):
                page.evaluate(f"window.player.seek({dur}*{frac})")
                page.wait_for_timeout(400)
                hashes.add(hashlib.md5(page.screenshot()).hexdigest())
            if len(hashes) < 2:
                static.append(name)
            page.close()
        browser.close()
    assert not static, f"scenes that never change: {static}"


def test_3d_labels_follow_shapes_and_pan_is_off(server):
    """Dragging a 3D scene (left, right or shift) must never leave the axis labels behind."""
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.goto(f"{server}/static/scenes/preview.html?still#11_vectors_3d")
        page.wait_for_function("window.player", timeout=15000)
        page.wait_for_timeout(2500)
        box = page.locator("canvas").first.bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        label_x = "[...document.querySelectorAll('.ek-3dlabel')].map(e => Math.round(e.getBoundingClientRect().x))"
        before = page.evaluate(label_x)
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 120, cy + 30, steps=8)
        page.mouse.up()
        page.wait_for_timeout(600)
        rotated = page.evaluate(label_x)
        assert rotated != before, "labels did not follow a rotation"
        page.mouse.move(cx, cy)
        page.mouse.down(button="right")
        page.mouse.move(cx + 200, cy + 120, steps=8)
        page.mouse.up(button="right")
        page.wait_for_timeout(600)
        after_pan = page.evaluate(label_x)
        assert max(abs(a - b) for a, b in zip(rotated, after_pan)) < 15, "right-drag panned the scene"
        browser.close()


def test_slider_box_clamps_and_slider_only_scene_hides_transport(server):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1000, "height": 760})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.goto(f"{server}/static/scenes/preview.html?still#12_surface_slider")
        page.wait_for_function("window.player", timeout=15000)
        page.wait_for_timeout(1500)
        assert page.locator(".ek-transport").first.is_hidden(), "slider-only scene should hide the transport bar"
        box = page.locator(".ek-sval").first
        box.fill("999")
        box.press("Enter")
        page.wait_for_timeout(700)
        top = float(page.locator(".ek-slider input[type=range]").first.get_attribute("max"))
        assert float(box.input_value()) == top, "typed value should clamp to the slider max"
        page = browser.new_page(viewport={"width": 1000, "height": 760})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.goto(f"{server}/static/scenes/preview.html?still#06_bfs")
        page.wait_for_function("window.player", timeout=15000)
        assert page.locator(".ek-transport").first.is_visible(), "stepped scene keeps its transport"
        page.evaluate("window.player.seek(window.player.duration)")
        page.wait_for_timeout(500)
        shown = page.evaluate("document.querySelector('.ek-body').innerText")
        for node in "ABCDE":
            assert node in shown.split("Visited:")[-1], f"visited list missing {node}: {shown!r}"
        browser.close()


def test_a_seek_made_while_the_scene_loads_is_kept(server):
    # The end of loading used to put the scene back at its start, whatever had been asked meanwhile.
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1000, "height": 760})
        page.goto(f"{server}/static/scenes/preview.html?still#06_bfs")
        page.wait_for_function("window.player", timeout=15000)
        for autoplay in ("false", "true"):
            got = page.evaluate("""async autoplay => { const el = document.createElement('div'); document.body.prepend(el);
                const p = window.EkScene.mount(el, window.player.spec, {autoplay});
                const early = !p.isReady; p.seek(p.duration); await p.ready; await new Promise(r => setTimeout(r, 600));
                return [early, p.t === p.duration, el.innerText.split('Visited:').pop()]; }""", autoplay == "true")
            assert got[:2] == [True, True] and all(n in got[2] for n in "ABCDE"), got
        browser.close()


def test_selfcheck_note_keeps_a_live_scene(server):
    # The out-of-band self-check note used to re-render the whole reply from markdown, which
    # wiped a scene that was already drawn (the learner saw it vanish a moment after the reply).
    spec = urllib.request.urlopen(server + "/api/scenes/examples").read()
    spec = json.dumps(json.loads(spec)["11_vectors_3d"])
    buf = "Here it is:\n\n```scene\n" + spec + "\n```\n"
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.route("**/api/selfcheck", lambda r: r.fulfill(json={"note": "\n\n> Self-check: test note."}))
        page.goto(server + "/")
        page.wait_for_function("typeof maybeSelfcheck === 'function' && typeof hydrateScenes === 'function'")
        page.evaluate("""buf => { const m = document.createElement('div'); m.className = 'msg ai';
            const r = document.createElement('div'); r.className = 'reply'; m.appendChild(r);
            document.getElementById('log').appendChild(m);
            r.innerHTML = renderMd(buf); hydrateScenes(r); window._ui = {m, reply: r, buf}; }""", buf)
        page.wait_for_selector("#log .ek-3d", timeout=20000)
        page.evaluate("maybeSelfcheck(window._ui)")
        page.wait_for_function("window._ui.reply.textContent.includes('test note')", timeout=10000)
        assert page.locator("#log .ek-3d").count() == 1
        browser.close()


def test_reopened_chat_shows_its_own_mode(server):
    # Opening a saved chat restored its mode but left the header label on "Daily practice".
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.route("**/api/chats/t-mock", lambda r: r.fulfill(json={"mode": "mock", "transcript": []}))
        page.goto(server + "/")
        page.wait_for_function("typeof openChat === 'function'")
        page.evaluate("openChat('t-mock')")
        page.wait_for_function("document.getElementById('modelabel').textContent === 'Mock interview'", timeout=10000)
        browser.close()


def test_scene_opens_in_canvas_unless_learner_is_coding(server):
    # A new scene is saved to the library at the end of its turn. With an untouched editor it opens
    # in the Canvas like a lesson; with the learner's own code there it stays in the chat. Either way
    # the chat scene gets "Saved to your library · Open in Canvas".
    spec = json.dumps(json.loads(urllib.request.urlopen(server + "/api/scenes/examples").read())["11_vectors_3d"])
    library = []
    scene = lambda i: {"id": i, "kind": "scene", "title": "Vectors", "content": spec,  # noqa: E731
                       "thread_id": None, "pinned": False, "dimension": "3D"}
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=ARGS)
        except Exception:  # noqa: BLE001 - no browser installed
            pytest.skip("chrome not available")
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
        page.route("**/api/artifacts", lambda r: r.fulfill(json=library))
        page.route("**/api/scenes/saved*", lambda r: r.fulfill(json={"id": 7}))
        page.goto(server + "/")
        page.wait_for_function("typeof pingCanvas === 'function' && typeof editor !== 'undefined' && editor")
        canvas_open = "document.querySelector('#practice .col:not(.chat)').classList.contains('canvasmode')"

        # untouched editor: the new scene opens in the Canvas
        library.append(scene(7))
        page.evaluate("pingCanvas()")
        page.wait_for_function(canvas_open, timeout=10000)

        # learner has code in the editor: the next scene stays in the chat
        page.evaluate("showPane('editor'); editor.setValue('x = 1\\n')")
        library.append(scene(8))
        page.evaluate("pingCanvas()")
        page.wait_for_timeout(1500)
        assert not page.evaluate(canvas_open)

        # the chat scene links to its saved copy, and the link opens it beside the chat
        page.evaluate("""spec => { const m = document.createElement('div'); m.className = 'msg ai';
            const r = document.createElement('div'); r.className = 'reply'; m.appendChild(r);
            document.getElementById('log').appendChild(m);
            r.innerHTML = renderMd('```scene\\n' + spec + '\\n```'); hydrateScenes(r); }""", spec)
        saved = page.locator("#log .ek-saved")
        saved.wait_for(timeout=20000)
        assert "Saved to your library" in saved.text_content()
        saved.locator("button").click()
        page.wait_for_function(canvas_open, timeout=10000)
        assert page.evaluate("_curArt") == 7
        browser.close()
