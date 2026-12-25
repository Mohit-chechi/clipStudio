# PROGRESS.md

## Current status

- **Current step:** Milestone 1 — Step 1.1 (Folders and git) done
- **Next step:** Milestone 1 — Step 1.2 (Backend: `uv init` and core dependencies in `backend/`)

## Done

- **Milestone 0: Prepare your laptop**
  - **0.1 Read the machine:** Windows 11 Home 64-bit (`10.0.26300`), 15.7 GB RAM (0.93 GB free during check), Intel Iris Xe Graphics (no NVIDIA GPU / no `nvidia-smi`). Disk free at check time: `C:` 44.04 GB, `D:` 1.48 GB, `M:` 44.19 GB.
  - **0.2 Check tools:** Installed `uv` (`0.14.0`), `deno` (`2.9.10`), `ffmpeg`/`ffprobe` (`9.1-full_build-www.gyan.dev`), and Python `3.11.18` via `uv`. Existing `git` (`2.47.1`), `node` (`v26.15.1`), `npm` (`11.21.3`) ready. Created `M:\clipstudio` and copied `BUILD_GUIDE.md` there.
  - **0.3 Check FFmpeg features:** Confirmed `ass` filter (`libass`) and encoders `h264_nvenc`, `libx264`, `h264_qsv` are listed.
  - **0.4 Test the graphics encoder:** `h264_nvenc` failed (`Cannot load nvcuda.dll`, exit `-1`). `libx264` fallback passed (90 frames / 3s at 720p in 0.36s, `7.94x`).
  - **0.5 Choose the plan:** Checked CPU (`i5-12500H`, 12 cores / 16 threads) and confirmed `h264_qsv` also works (`2.34x`). Proposed Plan A (CPU `int8`, `small.en`, `libx264`, Gemini primary, `M:\clipstudio`) vs Plan B (`large-v3-turbo` on CPU) vs Plan C (pause). User replied `NEXT`, so Plan A is tentatively set in `.env.example` and remains easy to change before Milestone 3.
- **Milestone 1: Project skeleton and design**
  - **1.1 Folders and git:** Created folder layout (`backend/`, `frontend/`, `data/`), `.gitignore`, `.env.example`, `CLAUDE.md`, `PROGRESS.md`, and git repo.

## Known problems / open notes

- **No NVIDIA GPU:** Transcription will run on CPU (`int8`); `libx264` will be used for video encoding. Please confirm **Plan A** (`small.en`) vs **Plan B** (`large-v3-turbo`) before Milestone 3.
- **Disk space:** `M:` has `44.19 GB` free (just under the guide's `50 GB` target). Watch `M:\clipstudio\data\` size when processing long 1080p videos. `D:\AI-CLIPPING-PROJECT` only had `1.48 GB` free and is no longer used as the project root (original copy of `BUILD_GUIDE.MD` left untouched).
- **Low free RAM during Step 0.1:** Only `0.93 GB` of `15.7 GB` was free when checked — closing heavy apps before Milestone 3 transcription will help.
- **Guide minor typos:** `BUILD_GUIDE.md` mentions `C:\projects\clipstudio` in Milestone 0 (we use `M:\clipstudio`), and "Ideas to improve the project" says "after Step 16" instead of Milestone 14.
