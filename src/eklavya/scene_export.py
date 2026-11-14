"""Export a scene spec as a video (H.264 MP4, or WebM).

A scene frame is a pure function of (spec, params, t), so export is: open the scene in headless Chrome,
`seek(t)` for every frame at a fixed fps, screenshot, and pipe the JPEGs to ffmpeg. See docs/SCENE_EXPORT.md.

    python -m eklavya scene-export spec.json -o out.mp4

The spec is untrusted data. It always goes through `scene_spec.validate_scene` first, the page may only
talk to the local server (everything else is aborted), and duration, size, frame count, wall time and
concurrency are capped.
"""

from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import scene_spec

FPS_RANGE = (10, 60)
HEIGHTS = {720: (1280, 720), 1080: (1920, 1080)}   # layout is always 960x540 CSS px, scaled up by device_scale_factor
LAYOUT = (960, 540)
MAX_SECONDS = 120          # scene time plus the end hold
MAX_FRAMES = 3600
END_HOLD = 1.0             # seconds the last frame stays on screen
STILL_SECONDS = 3.0        # scenes with no timeline (sliders only) become a short still
WALL_SECONDS = 300         # whole-export deadline
MAX_MP4_MB = 200
CHROME_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]

# The scene card is drawn flat and edge to edge, and the controls are left out of the video.
VIDEO_CSS = """
body { background: #0a0d1c !important; margin: 0; overflow: hidden; }
#ek { max-width: none !important; width: 100vw; min-height: 100vh; margin: 0 auto !important; border: 0 !important; border-radius: 0 !important; box-shadow: none !important; }
#ek .ek-controls, #ek .ek-hint { display: none !important; }
#ek .ek-stage.ek-wide:has(.ek-codebox) { grid-template-columns: minmax(0, 1fr) minmax(340px, 46%); }
#ek .ek-stage.ek-wide:has(.ek-codebox) .ek-side { grid-column: 2; grid-row: 2; align-self: start; }
#ek .ek-stage.ek-wide:has(.ek-codebox) .ek-bottom { grid-row: 3; }
#ek .ek-codeline code { white-space: pre; }
#ek .ek-codebox { font-size: 11px; }
"""
SETTLE_JS = """async (t) => {
  await window.__player.seek(t);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
}"""

# The scene's caption sits under the figure, so the card must fit the frame height at every moment. Try the full
# width first. 3D scenes size their canvas from the width, so narrowing never helps: shrink the figure's height
# instead (the card stays full width). Other scenes narrow the card (centred, same background, so it reads as side
# margins) until their tallest moment fits.
FIT_JS = """async (duration) => {
  const card = document.getElementById('ek'), frame = window.innerHeight;
  const settle = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 60))));
  const tallestMoment = async () => {
    let tallest = 0;
    for (let i = 0; i <= 12; i++) {
      await window.__player.seek(duration * i / 12);
      await settle();
      tallest = Math.max(tallest, card.scrollHeight);
    }
    return tallest;
  };
  card.style.width = window.innerWidth + 'px';
  await settle();
  if (await tallestMoment() <= frame) return window.innerWidth;
  const host = card.querySelector('.ek-3d');
  if (host) {
    const style = document.createElement('style');
    document.head.appendChild(style);
    for (let height = host.clientHeight; height >= 240; height -= 20) {
      style.textContent = `#ek .ek-main { height: ${height}px !important; } #ek .ek-3d { height: ${height}px !important; }`;
      await settle();
      if (await tallestMoment() <= frame) return window.innerWidth;
    }
    return window.innerWidth;
  }
  for (let width = window.innerWidth - 60; width >= 480; width -= 60) {
    card.style.width = width + 'px';
    await settle();
    if (await tallestMoment() <= frame) return width;
  }
  return card.style.width;
}"""

# Encoders in order of preference: libx264 (GPL build of ffmpeg), the macOS hardware encoder, Cisco's BSD openh264.
H264_ENCODERS = [
    ("libx264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]),
    ("h264_videotoolbox", ["-c:v", "h264_videotoolbox", "-b:v", "6M"]),
    ("libopenh264", ["-c:v", "libopenh264", "-b:v", "6M"]),
]
WEBM_ENCODERS = [("libvpx-vp9", ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1", "-deadline", "realtime", "-cpu-used", "5"])]


class ExportError(Exception):
    pass


def plan(duration: float, fps: int) -> tuple[int, int]:
    """(frames rendered by seeking, frames the last one is held for)."""
    if duration <= 0:
        return 1, round(STILL_SECONDS * fps) - 1
    return int(duration * fps) + 1, round(END_HOLD * fps)


def check_options(duration: float, fps: int, height: int) -> None:
    if height not in HEIGHTS:
        raise ExportError(f"height must be one of {sorted(HEIGHTS)}")
    if not FPS_RANGE[0] <= fps <= FPS_RANGE[1]:
        raise ExportError(f"fps must be between {FPS_RANGE[0]} and {FPS_RANGE[1]}")
    seeked, held = plan(duration, fps)
    if (seeked + held) / fps > MAX_SECONDS or seeked + held > MAX_FRAMES:
        raise ExportError(f"scene is too long to export (limit {MAX_SECONDS}s / {MAX_FRAMES} frames)")


def pick_encoder(fmt: str) -> tuple[str, list[str]]:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ExportError("ffmpeg and ffprobe are needed for video export (install ffmpeg)")
    listing = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
    for name, args in (H264_ENCODERS if fmt == "mp4" else WEBM_ENCODERS):
        if f" {name} " in listing:
            return name, args
    raise ExportError(f"this ffmpeg has no {'H.264' if fmt == 'mp4' else 'VP9'} encoder")


def render(spec: dict, out_path: Path, fps: int = 30, height: int = 720, fmt: str = "mp4",
           on_progress: Callable[[int, int], None] | None = None) -> dict:
    """Render a normalised spec to `out_path` and return the self-check report. Raises ExportError."""
    from playwright.sync_api import sync_playwright
    from .scene_verify import ENGINE_DIR, SceneServer

    width_px, height_px = HEIGHTS[height]
    encoder, enc_args = pick_encoder(fmt)
    deadline = time.monotonic() + WALL_SECONDS
    with SceneServer(spec, ENGINE_DIR / "engine.js") as server, sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True, args=CHROME_ARGS)
        except Exception as e:  # noqa: BLE001 - Playwright raises its own Error type
            raise ExportError(f"Chrome is needed for video export: {e}") from e
        try:
            ctx = browser.new_context(viewport={"width": LAYOUT[0], "height": LAYOUT[1]}, device_scale_factor=width_px / LAYOUT[0])
            page = ctx.new_page()
            page.set_default_timeout(20000)
            origin = f"http://127.0.0.1:{server.port}"
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith((origin, "data:", "blob:")) else r.abort())
            page.goto(server.url)
            page.wait_for_function("window.__ready === true", timeout=30000)
            mount_error = page.evaluate("window.__mountError || null")
            player_errors = page.evaluate("(window.__player && window.__player.errors || []).slice()")
            if mount_error or player_errors:
                raise ExportError(f"scene did not draw: {mount_error or player_errors[0]}")
            page.add_style_tag(content=VIDEO_CSS)
            duration = float(page.evaluate("window.__player.duration") or 0)
            check_options(duration, fps, height)
            page.evaluate(FIT_JS, duration)
            seeked, held = plan(duration, fps)
            total = seeked + held

            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
                   "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", *enc_args, "-r", str(fps)]
            cmd += ["-movflags", "+faststart"] if fmt == "mp4" else []
            with tempfile.TemporaryFile() as log:
                ff = subprocess.Popen(cmd + [str(out_path)], stdin=subprocess.PIPE, stderr=log)
                try:
                    last = b""
                    for i in range(seeked):
                        if time.monotonic() > deadline:
                            raise ExportError("export took too long and was stopped")
                        page.evaluate(SETTLE_JS, min(i / fps, duration))
                        last = page.screenshot(type="jpeg", quality=95)   # PNG encoding was ~3x slower; x264 re-compresses anyway
                        ff.stdin.write(last)
                        if on_progress:
                            on_progress(i + 1, total)
                    for i in range(held):
                        ff.stdin.write(last)
                        if on_progress and i % fps == 0:
                            on_progress(seeked + i + 1, total)
                    ff.stdin.close()
                    if ff.wait(timeout=120) != 0:
                        raise ExportError(f"ffmpeg failed: {ffmpeg_errors(log)}")
                except BrokenPipeError:
                    ff.wait(timeout=10)
                    raise ExportError(f"ffmpeg stopped early: {ffmpeg_errors(log)}") from None
                finally:
                    if ff.poll() is None:
                        ff.kill()
        finally:
            browser.close()
    if on_progress:
        on_progress(total, total)
    report = self_check(out_path, fmt, total, fps, width_px, height_px, moving=duration > 0)
    report.update(encoder=encoder, scene_seconds=duration, fps=fps)
    return report


def ffmpeg_errors(log) -> str:
    log.seek(0)
    return log.read().decode(errors="replace")[-400:]


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                          "stream=codec_name,width,height,nb_read_frames:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise ExportError(f"ffprobe could not read the output: {out.stderr[-300:]}")
    info = json.loads(out.stdout)
    stream = info["streams"][0]
    return {"codec": stream["codec_name"], "width": stream["width"], "height": stream["height"],
            "frames": int(stream["nb_read_frames"]), "seconds": float(info["format"]["duration"])}


def sample_frame(path: Path, at: float) -> bytes:
    """A 64x36 grey thumbnail of the frame at `at` seconds, decoded from the finished file."""
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1",
                          "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    return out.stdout


def self_check(path: Path, fmt: str, frames: int, fps: int, width: int, height: int, moving: bool) -> dict:
    """Read the finished file back: right codec, size, frame count and length, and not blank or frozen."""
    info = probe(path)
    expected = "h264" if fmt == "mp4" else "vp9"
    problems = []
    if info["codec"] != expected:
        problems.append(f"codec is {info['codec']}, expected {expected}")
    if (info["width"], info["height"]) != (width, height):
        problems.append(f"size is {info['width']}x{info['height']}, expected {width}x{height}")
    if info["frames"] != frames:
        problems.append(f"{info['frames']} frames, expected {frames}")
    if abs(info["seconds"] - frames / fps) > 0.5:
        problems.append(f"{info['seconds']:.2f}s long, expected {frames / fps:.2f}s")
    samples = [sample_frame(path, info["seconds"] * f) for f in (0.02, 0.5, 0.9)]
    if any(len(s) != 64 * 36 or max(s) - min(s) < 12 for s in samples):
        problems.append("a sampled frame is blank")
    if moving and len(set(samples)) < 2:
        problems.append("sampled frames are identical, the scene does not move")
    size_mb = path.stat().st_size / 1e6
    if size_mb > MAX_MP4_MB:
        problems.append(f"file is {size_mb:.0f} MB, over the {MAX_MP4_MB} MB cap")
    if problems:
        raise ExportError("; ".join(problems))
    return {**info, "megabytes": round(size_mb, 2)}


def export_spec(raw, out_path: Path, **options) -> dict:
    """Validate untrusted spec text/JSON, then render. Used by the CLI and the job runner."""
    spec, _warnings, errors = scene_spec.validate_scene(raw)
    if errors:
        raise ExportError("invalid scene: " + "; ".join(errors[:3]))
    return render(spec, out_path, **options)


# ---- background jobs for the web API --------------------------------------------------------------
# One export at a time per server (Chrome plus ffmpeg is heavy); a second request is refused, not queued.

JOB_TTL = 15 * 60
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _forget_old_jobs() -> None:
    for job_id, job in list(_jobs.items()):
        if job["state"] != "running" and time.monotonic() - job["finished"] > JOB_TTL:
            shutil.rmtree(job["dir"], ignore_errors=True)   # our own mkdtemp directory
            del _jobs[job_id]


def start_job(raw, fps: int = 30, height: int = 720, fmt: str = "mp4") -> str:
    """Validate, then render in a background thread. Raises ExportError (bad input or busy)."""
    if fmt not in ("mp4", "webm"):
        raise ExportError("format must be mp4 or webm")
    spec, _warnings, errors = scene_spec.validate_scene(raw)
    if errors:
        raise ExportError("invalid scene: " + "; ".join(errors[:3]))
    check_options(0, fps, height)
    with _jobs_lock:
        _forget_old_jobs()
        if any(j["state"] == "running" for j in _jobs.values()):
            raise ExportError("busy: another export is running, try again in a minute")
        job_id = secrets.token_urlsafe(12)
        folder = Path(tempfile.mkdtemp(prefix="ek_export_"))
        job = {"state": "running", "done": 0, "total": 0, "dir": folder, "path": folder / f"scene.{fmt}", "fmt": fmt,
               "title": spec.get("title") or "scene", "finished": 0.0}
        _jobs[job_id] = job

    def progress(done: int, total: int) -> None:
        job["done"], job["total"] = done, total

    def run() -> None:
        try:
            job["report"] = render(spec, job["path"], fps=fps, height=height, fmt=fmt, on_progress=progress)
            job["state"] = "done"
        except ExportError as e:
            job["state"], job["error"] = "failed", str(e)
        except Exception as e:  # noqa: BLE001 - never leave a job stuck on "running"
            job["state"], job["error"] = "failed", f"export crashed: {e}"
        job["finished"] = time.monotonic()

    threading.Thread(target=run, daemon=True).start()
    return job_id


def job_status(job_id: str) -> dict | None:
    job = _jobs.get(job_id)
    if not job:
        return None
    return {k: job[k] for k in ("state", "done", "total", "error", "report") if k in job}


def job_file(job_id: str) -> tuple[Path, str] | None:
    """(path, download name) once the job is done."""
    job = _jobs.get(job_id)
    if not job or job["state"] != "done":
        return None
    safe = "".join(c if c.isalnum() else "_" for c in job["title"])[:60].strip("_") or "scene"
    return job["path"], f"{safe}.{job['fmt']}"
