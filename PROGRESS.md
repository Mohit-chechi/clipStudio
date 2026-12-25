# PROGRESS.md

## Current status

- **Current step:** Milestone 3 — Step 3.1 (Extract `audio.wav`) done
- **Next step:** Milestone 3 — Step 3.2 (`uv add faster-whisper`)

## Done

- **Milestone 0: Prepare your laptop**
  - **0.1 Read the machine:** Windows 11 Home 64-bit (`10.0.26300`), 15.7 GB RAM (0.93 GB free during check), Intel Iris Xe Graphics (no NVIDIA GPU / no `nvidia-smi`). Disk free at check time: `C:` 44.04 GB, `D:` 1.48 GB, `M:` 44.19 GB.
  - **0.2 Check tools:** Installed `uv` (`0.14.0`), `deno` (`2.9.10`), `ffmpeg`/`ffprobe` (`9.1-full_build-www.gyan.dev`), and Python `3.11.18` via `uv`. Existing `git` (`2.47.1`), `node` (`v26.15.1`), `npm` (`11.21.3`) ready. Created `M:\clipstudio` and copied `BUILD_GUIDE.md` there.
  - **0.3 Check FFmpeg features:** Confirmed `ass` filter (`libass`) and encoders `h264_nvenc`, `libx264`, `h264_qsv` are listed.
  - **0.4 Test the graphics encoder:** `h264_nvenc` failed (`Cannot load nvcuda.dll`, exit `-1`). `libx264` fallback passed (90 frames / 3s at 720p in 0.36s, `7.94x`).
  - **0.5 Choose the plan:** Checked CPU (`i5-12500H`, 12 cores / 16 threads) and confirmed `h264_qsv` also works (`2.34x`). Proposed Plan A (CPU `int8`, `small.en`, `libx264`, Gemini primary, `M:\clipstudio`) vs Plan B (`large-v3-turbo` on CPU) vs Plan C (pause). User replied `NEXT`, so Plan A is tentatively set in `.env.example` and remains easy to change before Milestone 3.
- **Milestone 1: Project skeleton and design**
  - **1.1 Folders and git:** Created folder layout (`backend/`, `frontend/`, `data/`), `.gitignore`, `.env.example`, `CLAUDE.md`, `PROGRESS.md`, and git repo (`460cd5a`).
  - **1.2 Backend:** Initialized `backend/` with `uv init --bare --no-package --vcs none --python 3.11 --name clipstudio-backend`, pinned `.python-version` to `3.11`, installed `fastapi` (`0.168.4`), `uvicorn[standard]` (`0.58.0`), `sqlmodel` (`0.0.51`), `pydantic-settings` (`2.16.4`), and dev tools `pytest` (`9.2.0`), `ruff` (`0.17.8`), `httpx` (`0.29.0`). Locked in `backend/uv.lock` (`a5ac24f`).
  - **1.3 Settings:** Added `backend/app/__init__.py`, `backend/app/config.py` (reads `M:\clipstudio\.env` with `pydantic-settings`, validates keys per milestone via `require_for()` with plain-English `SettingsError`), `[tool.pytest.ini_options]` in `backend/pyproject.toml`, and 7 tests in `backend/tests/test_config.py` (`3a4bb5f`).
  - **1.4 Health check:** Added `backend/app/main.py` with `GET /api/health` returning `{"status": "ok"}` and `backend/tests/test_health.py` (`78378fd`).
  - **1.5 Frontend:** Scaffolded `frontend/` with `npm create vite@latest frontend -- --template react-ts --no-immediate --no-interactive --overwrite`, re-created empty `src/` subfolders, ran `npm install` (locked `package-lock.json`), verified `npm run build` (`tsc -b && vite build`), and re-ran backend `pytest` (8 passed) + `ruff check` (`36d1317`).
  - **1.6 Styling:** Installed `tailwindcss` (`^4.3.5`) + `@tailwindcss/vite` (`^4.3.5`), configured Vite plugin and `@/*` alias in `vite.config.ts`, `tsconfig.json`, and `tsconfig.app.json`, and initialized `shadcn/ui` (`base-nova`, CSS variables, `pointer`). Verified `npm run build`, backend `pytest` (8 passed), and `ruff check` (`7657c80`).
  - **1.7 Libraries:** Installed `motion` (`^15.0.3`), `@tanstack/react-query` (`^5.108.9`), `zustand` (`^5.1.1`), `react-router` (`^8.5.5`), `@fontsource/space-grotesk` (`^5.3.1`), and `@fontsource/inter` (`^5.3.2`) (`lucide-react` `^1.96.0` was already added in Step 1.6). Verified `npm run build`, `pytest` (8 passed), and `ruff check` (`99ddde8`).
  - **1.8 Theme:** Created `frontend/src/styles/theme.css` with all Signal Studio tokens (colours, fonts, type scale, radii, motion, `prefers-reduced-motion`) mapped to shadcn/ui variables. Updated `src/index.css` and `src/main.tsx` (bundled Inter + Space Grotesk Latin weights offline, replaced Geist import) (`733754f`).
  - **1.9 Connect them + `/styleguide`:** Added Vite `/api` proxy to `http://127.0.0.1:8000` in `vite.config.ts`, added shadcn UI components (`card`, `input`, `label`, `dialog`, `progress`, `badge`, `skeleton`), created `ScoreRing`, `StatusChip`, and `Styleguide` page (`/styleguide`), removed unused `src/App.css`, and verified live proxy (`{"status":"ok"}` on both 8000 and 5173), `npm run build`, `npm run lint` (0 errors), `pytest` (8 passed), and `ruff check` (`0fe5053`).
- **Milestone 2: Get the video**
  - **2.1 One folder per video:** Added `backend/app/pipeline/__init__.py`, `backend/app/pipeline/ingest.py` (`generate_video_id`, `validate_video_id`, `get_video_dir`, `create_video_dir`, `IngestError`), and tests in `backend/tests/test_ingest.py` (`2022d91`).
  - **2.2 Local file:** Extended `backend/app/pipeline/ingest.py` with `MediaInfo`, `probe_media()` (`ffprobe` JSON, `shell=False`), `validate_media_info()` (4 GB & 2-hour limits, video + audio required, exact guide messages), and `ingest_local_file()` (copies to `source<safe_ext>`, cleans up folder on failure). Added real FFmpeg/ffprobe tests in `backend/tests/test_ingest.py` (`c472ffd`).
  - **2.3 Check the link:** Added `validate_youtube_url()` in `backend/app/pipeline/ingest.py` (HTTPS only, exact host allowlist `youtube.com`/`www.youtube.com`/`m.youtube.com`/`youtu.be`, blocks userinfo/ports/playlists/bad IDs, honors `ALLOW_YOUTUBE_LINKS`, normalizes to single-video URL) and 27 new test cases in `backend/tests/test_ingest.py` (`e9b48df`).
  - **2.4 Read before downloading:** Installed `yt-dlp[default]` (`2026.12.12` + `yt-dlp-ejs 0.9.0`, locked in `uv.lock`). Added `YouTubeInfo`, `_map_ytdlp_error()`, and `fetch_youtube_info()` (`--dump-single-json --no-playlist`, `shell=False`, no cookies/proxies, refuses live/upcoming/>2h) with 9 new unit tests + live metadata check (`jNQXAC9IVRw`) (`3c319a6`).
  - **2.5 Download:** Added `YOUTUBE_FORMAT` (`bv*[height<=1080]+ba/b[height<=1080]`), `_find_downloaded_source()`, and `download_youtube_video()` (`--no-playlist`, `--merge-output-format mp4`, `--max-filesize 4G`, progress callback via `--progress-template`, `shell=False`, no cookies/proxies, cleanup on failure) plus unit tests and a real live download test (`jNQXAC9IVRw`) (`1e5c5de`).
  - **2.6 Working copy:** Added `WORK_VIDEO_FILTER`, `fps` parsing in `probe_media()`, and `make_working_copy()` (H.264 `libx264` CRF 20 `fast`, AAC 192k 48 kHz stereo, CFR 30 fps via `-fps_mode cfr`, caps landscape at 1920×1080 & portrait at 1080×1920 without upscaling, even dimensions, atomic `work.tmp.mp4` -> `work.mp4`, `shell=False`) with 3 real FFmpeg tests (`3746451`).
  - **2.7 Light preview:** Extracted shared `_transcode_video()` helper and added `PREVIEW_VIDEO_FILTER` + `make_preview_copy()` (`preview.mp4`, <=720p landscape or portrait, `libx264` `veryfast` CRF 28, AAC 96k, `-movflags +faststart`). Added real FFmpeg test confirming `moov` precedes `mdat` and 720p scaling for both landscape and portrait (`ad8cde5`).
  - **2.8 Command:** Added `IngestResult`, `_looks_like_url()`, and `ingest()` in `backend/app/pipeline/ingest.py`, created `backend/app/cli.py` (`python -m app.cli ingest <file or link>`), and added 4 tests in `backend/tests/test_cli.py`. Verified live CLI runs on a short local file, upright portrait video, real YouTube video (`jNQXAC9IVRw`), and a wrong link (`ee0412a`).
- **Milestone 3: Transcript**
  - **3.1 Extract audio:** Added `backend/app/pipeline/transcribe.py` (`TranscribeError`, `extract_audio()` producing mono 16 kHz `pcm_s16le` `audio.wav` atomically with `shell=False`) and 2 real FFmpeg/ffprobe tests in `backend/tests/test_transcribe.py`. Extracted real `audio.wav` for `927546a61c48681f82bed37587fb1f62`.

## Known problems / open notes

- **No NVIDIA GPU:** Transcription will run on CPU (`int8`); `libx264` will be used for video encoding. Please confirm **Plan A** (`small.en`) vs **Plan B** (`large-v3-turbo`) before Milestone 3.
- **Disk space:** `M:` has `44.19 GB` free (just under the guide's `50 GB` target). Watch `M:\clipstudio\data\` size when processing long 1080p videos. `D:\AI-CLIPPING-PROJECT` only had `1.48 GB` free and is no longer used as the project root (original copy of `BUILD_GUIDE.MD` left untouched).
- **Low free RAM during Step 0.1:** Only `0.93 GB` of `15.7 GB` was free when checked — closing heavy apps before Milestone 3 transcription will help.
- **Guide minor typos:** `BUILD_GUIDE.md` mentions `C:\projects\clipstudio` in Milestone 0 (we use `M:\clipstudio`), and "Ideas to improve the project" says "after Step 16" instead of Milestone 14.
