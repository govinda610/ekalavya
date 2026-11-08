# Scene video export

Any scene spec can be exported as an H.264 MP4 (or WebM). Because a frame is a pure function of (spec, params, t), export is: seek to `t = i / fps`, screenshot, encode.

## Use it

- **Button**: a download icon in the scene player's transport row (added by `static/scenes/export.js`). It starts a job, shows percent progress, then downloads the file.
- **API** (auth as for the rest of `/api/*`):
  - `POST /api/scenes/export?fps=30&height=720&format=mp4` with the spec as the body -> `{job}` (400 bad input, 429 another export is running)
  - `GET /api/scenes/export/{job}` -> `{state: running|done|failed, done, total, report|error}`
  - `GET /api/scenes/export/{job}/file` -> the video
- **CLI**: `python -m eklavya scene-export spec.json -o out.mp4 [--fps 30] [--height 720|1080]` (`.webm` extension gives WebM).
- Code: `src/eklavya/scene_export.py`. Tests: `tests/test_scene_export.py`.

## Design choice: server-side (A) over in-browser WebCodecs (B)

| | A. Headless Chrome + ffmpeg (chosen) | B. WebCodecs `VideoEncoder` + JS MP4 muxer |
|---|---|---|
| Fidelity | Screenshots of the real page: DOM, SVG, KaTeX, three.js canvas, captions, all exactly as drawn | Browsers cannot rasterise DOM to a bitmap. Only `<canvas>` is encodable; DOM + SVG + KaTeX need `html2canvas` or SVG `foreignObject` tricks, which mis-handle fonts, CSS and the WebGL canvas |
| Determinism | `seek(t)` then two animation frames, same engine as the verifier | Same engine, but frame capture depends on the rasteriser |
| Install burden | Chrome (already needed by `scene-verify`) + ffmpeg | None for the user; the encoder codec support varies by browser |
| Cost on a hosted server | Real CPU: about 0.1-0.3 s per frame, 1 export at a time | Offloaded to the learner's machine |
| Licences | ffmpeg is a separate process, never bundled (see below) | mp4-muxer / mediabunny are MIT-style, but I did not adopt them |

The deciding factor is fidelity: B cannot capture the DOM/KaTeX/caption layer faithfully, and that layer is most of every scene. B stays attractive for a hosted SaaS where server CPU is the cost; it would need a canvas-only rendering path in the engine, which does not exist. Not prototyped.

## How a frame is made

1. The spec goes through `scene_spec.validate_scene`, then into the same localhost page the verifier uses (`scene_verify.SceneServer`).
2. Layout is 960x540 CSS px, device scale factor 4/3 (or 2 for 1080p), giving 1280x720 (1920x1080). Controls and the hint pill are hidden; captions stay (they are DOM).
3. The card is narrowed in 60 px steps until its tallest moment (13 sampled times) fits the frame height, so captions are never cut off. It is centred, so narrow scenes get side margins.
4. For each frame: `seek(i/fps)`, two animation frames, JPEG screenshot (quality 95; PNG encoding was about 3x slower), piped to ffmpeg. The last frame is held 1 s. Scenes without a timeline become a 3 s still.

## Safety

- The spec is data only; the page routes every request outside the local server to abort.
- Caps: fps 10-60, height 720 or 1080, 120 s and 3600 frames, 300 s wall time, 200 MB file, one export at a time per server process.
- Output lives in `tempfile.mkdtemp` directories we create; finished jobs are cleaned up after 15 minutes. Nothing else is touched.

## Encoders and licences

ffmpeg is called as an external process and is not shipped, so the repo stays permissively licensed. Encoder order for MP4: `libx264` (GPL-licensed ffmpeg build; fine to run, but whoever *distributes* such a binary takes on GPL terms), `h264_videotoolbox` (macOS hardware), `libopenh264` (Cisco, BSD; works with an LGPL ffmpeg build). Self-hosters with an LGPL-only ffmpeg get MP4 via openh264 or WebM via `libvpx-vp9` (BSD). If none is present, the error says which encoder is missing.

## Self-check

After encoding, `ffprobe` reads the file back and the export fails unless: codec is h264/vp9, size matches, frame count equals the plan, duration is within 0.5 s, three sampled frames are not flat, moving scenes show at least two different sampled frames, and size is under the cap.

## Not done

- No narration audio.
- Slider parameters are exported at their spec defaults (no way to choose values in the button).
- Jobs live in server memory: a restart loses them, and with several worker processes the poll may hit a different worker than the one that started the job. Run one worker or use sticky routing.
- WebM is available through the API/CLI only; the button asks for MP4.
- Speed depends on CPU: 3D uses software WebGL (SwiftShader) unless the machine has a GPU.
