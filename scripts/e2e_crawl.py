"""Click through the whole web app like a user and record what breaks.

Starts nothing itself: point it at a running Ekalavya (ideally on a COPY of real data) with
--base. The model is never called: /api/stream is answered with a canned reply. For every view
and size it takes a screenshot, records console errors and failed requests, checks for horizontal
overflow, then clicks every visible button/tab/link that is safe to click (skipping delete, log
out, wrap-up and anything that leaves the app) and records any click that throws or errors.
Every request that would change data (any non-GET /api/ call other than the canned stream) is
answered with an empty success and listed under "writes_blocked", so a crawl never edits the
learner's priorities, goals or settings even when run against real data. Buttons a person cannot
reach (in a pane slid off the screen) are left out rather than reported as failures.

    python scripts/e2e_crawl.py --base http://localhost:4714 --out /tmp/e2e
Writes <out>/report.json and screenshots; exits 1 if anything failed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

VIEWS = ["practice", "tree", "library", "priorities", "prog", "leaderboard", "profile", "settings"]
SIZES = {"desktop": (1440, 900), "laptop": (1280, 800), "tablet": (820, 1180), "phone": (390, 844)}
SKIP = ("delete", "remove", "log out", "logout", "sign out", "wrap up", "end session", "rewind", "×", "✕",
        "reset", "clear", "drop", "submit code", "✓ submit", "penalty")
CANNED = "\n".join(json.dumps(e) for e in (
    {"t": "Here is a test reply with a list:\n\n- one\n- two\n\n```python\nprint('hi')\n```"},
)) + "\n"


def _guard_write(route, report: dict) -> None:
    """Let reads through; answer anything that would change data with an empty success."""
    req = route.request
    if req.method == "GET" or req.url.endswith("/api/stream"):
        route.fallback()
        return
    report.setdefault("writes_blocked", []).append(f"{req.method} {req.url.split('/api/', 1)[1]}")
    route.fulfill(status=200, content_type="application/json", body="{}")


def crawl(base: str, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"views": [], "problems": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for size_name, (w, h) in SIZES.items():
            page = browser.new_page(viewport={"width": w, "height": h})
            page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("requestfailed", lambda r: errors.append(f"requestfailed: {r.url}")
                    if "ABORTED" not in (r.failure or "") else None)  # aborted = page moved on
            page.on("response", lambda r: errors.append(f"HTTP {r.status}: {r.url}")
                    if r.status >= 500 else None)
            page.route("**/api/stream", lambda route: route.fulfill(
                status=200, content_type="application/x-ndjson", body=CANNED))
            page.route("**/api/**", lambda route: _guard_write(route, report))
            page.goto(base + "/")
            page.wait_for_timeout(2500)
            # Log-in lands on the mode chooser: close it the way a person would (its × button).
            close = page.locator("#chooser-ov.on button[aria-label*='lose'], #chooser-ov.on .ekch-x")
            if close.count():
                close.first.click()
            page.evaluate("()=>{ if(typeof closeChooser==='function') closeChooser(); }")
            for view in VIEWS:
                errors.clear()
                page.evaluate(f"railGo('{view}')")
                page.wait_for_timeout(1500)
                shot = out / f"{view}_{size_name}.png"
                page.screenshot(path=str(shot))
                overflow = page.evaluate(
                    "document.scrollingElement.scrollWidth > window.innerWidth + 1")
                # Scroll like a person: wheel over the middle of the view, then check it moved
                # when there is more content than fits.
                page.mouse.move(w * 0.6, h * 0.55)
                stuck = page.evaluate(f"""() => {{
                    const root=document.getElementById('{view}');
                    const sc=[root, ...root.querySelectorAll('*')].find(e=>{{const cs=getComputedStyle(e);
                      return /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight>e.clientHeight+20;}});
                    return sc ? [sc.id||sc.className, sc.scrollTop] : null; }}""")
                for _ in range(6):
                    page.mouse.wheel(0, 900)
                    page.wait_for_timeout(120)
                page.wait_for_timeout(400)
                page.screenshot(path=str(out / f"{view}_{size_name}_scrolled.png"))
                if stuck:
                    moved = page.evaluate(f"""() => {{
                        const root=document.getElementById('{view}');
                        const sc=[root, ...root.querySelectorAll('*')].find(e=>{{const cs=getComputedStyle(e);
                          return /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight>e.clientHeight+20;}});
                        return sc ? sc.scrollTop : 0; }}""")
                    if moved <= stuck[1]:
                        errors.append(f"scroll did not move ({stuck[0]})")
                page.evaluate(f"""() => {{ const root=document.getElementById('{view}');
                    [root, ...root.querySelectorAll('*')].forEach(e=>{{ if(e.scrollTop) e.scrollTop=0; }}); }}""")
                clicked, click_errors, skipped_hidden = 0, [], 0
                # Prog and profile live in an iframe; everything else is in the page.
                frame = page.frame_locator("#progframe" if view == "prog" else "#pframe") \
                    if view in ("prog", "profile") else None
                scope = (frame.locator("body") if frame else page.locator(f"#{view}"))
                n = scope.evaluate(TAG_JS := """root => {
                    const els=[...root.querySelectorAll('button,[role=button],[role=tab],a[href^="#"],summary,.lib-pill,.artpill')]
                      .filter(e=>{const r=e.getBoundingClientRect(); const cs=getComputedStyle(e);
                        const W=e.ownerDocument.defaultView.innerWidth;
                        // a pane slid off the screen (e.g. the phone editor) is not reachable by hand
                        return r.width>0&&r.height>0&&r.right>0&&r.left<W
                          &&cs.visibility!=='hidden'&&cs.display!=='none';});
                    els.forEach((e,i)=>e.setAttribute('data-e2e',i)); return els.length; }""")
                for i in range(min(n, 40)):
                    scope.evaluate(TAG_JS)
                    b = scope.locator(f"[data-e2e='{i}']")
                    try:
                        if not b.count():
                            continue
                        label = (b.first.inner_text(timeout=500) or b.first.get_attribute("aria-label") or "").strip()
                    except Exception:  # noqa: BLE001 - element went away
                        continue
                    if any(s in label.lower() for s in SKIP):
                        continue
                    if not b.first.is_visible():  # hidden by an earlier click; a person can't click it
                        skipped_hidden += 1
                        continue
                    before = len(errors)
                    try:
                        try:
                            b.first.scroll_into_view_if_needed(timeout=800)
                        except Exception:  # noqa: BLE001 - not scrollable into view; the click says why
                            pass
                        b.first.click(timeout=1500)
                        page.wait_for_timeout(250)
                        clicked += 1
                    except Exception as e:  # noqa: BLE001
                        # A control in a pane parked off the screen (the closed phone/tablet editor)
                        # cannot be reached by a person either: skip it, don't report it.
                        if "outside of the viewport" not in str(e):
                            # Playwright's call log says why (e.g. "<div …> intercepts pointer events").
                            why = next((ln.strip() for ln in str(e).splitlines()
                                        if "intercepts" in ln or "not visible" in ln
                                        or "not stable" in ln), "")
                            click_errors.append(f"{label[:40]}: {str(e).splitlines()[0][:80]} {why[:160]}")
                    if len(errors) > before:
                        click_errors.append(f"{label[:40]}: " + "; ".join(errors[before:])[:200])
                    page.keyboard.press("Escape")
                    if page.evaluate("document.body.dataset.view") != view:
                        # The click went to another view (e.g. "Next step" opens Practice): come
                        # back and give the view the same time to redraw as on first arrival.
                        page.evaluate(f"railGo('{view}')")
                        page.wait_for_timeout(1500)
                entry = {"view": view, "size": size_name, "screenshot": str(shot),
                         "overflow": overflow, "console_errors": list(errors),
                         "clicked": clicked, "skipped_hidden": skipped_hidden,
                         "click_errors": click_errors}
                report["views"].append(entry)
                if overflow or errors or click_errors:
                    report["problems"].append(entry)
            page.close()
        browser.close()
    report["writes_blocked"] = sorted(set(report.get("writes_blocked", [])))
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:4714")
    ap.add_argument("--out", default="/tmp/e2e")
    a = ap.parse_args()
    r = crawl(a.base, Path(a.out))
    for pr in r["problems"]:
        print(f"[{pr['size']}] {pr['view']}: overflow={pr['overflow']} "
              f"console={pr['console_errors'][:3]} clicks={pr['click_errors'][:4]}")
    print(f"{len(r['views'])} view/size combinations, {len(r['problems'])} with problems, "
          f"{sum(v['clicked'] for v in r['views'])} clicks, "
          f"{sum(v['skipped_hidden'] for v in r['views'])} skipped as hidden")
    print(f"data-changing requests blocked: {', '.join(r['writes_blocked']) or 'none'}")
    return 1 if r["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
