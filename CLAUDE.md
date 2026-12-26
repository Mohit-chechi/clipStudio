# CLAUDE.md — ClipStudio Working Rules & Commands

Read `BUILD_GUIDE.md`, `CLAUDE.md`, and `PROGRESS.md` before doing any work.
Read DESIGN.md before any screen work. BUILD_PLAN.md wins over BUILD_GUIDE.md.

## Project location & hardware notes

- Project root: `M:\clipstudio` (moved from `D:\AI-CLIPPING-PROJECT` because `D:` only had 1.48 GB free; `M:` has ~44.19 GB free).
- Machine: Windows 11 Home 64-bit, Intel Core i5-12500H (12 cores / 16 threads), 15.7 GB RAM, Intel Iris Xe Graphics (no NVIDIA GPU / no CUDA).
- Hardware adaptations (Plan A, reversible via `.env`):
  - FFmpeg encoder: `libx264` (`h264_nvenc` fails with `Cannot load nvcuda.dll`; `h264_qsv` also works if benchmarked later).
  - Transcription (Milestone 3): `faster-whisper` on `cpu` with `int8`, defaulting to `small.en` (switchable to `large-v3-turbo` in `.env`). Skip Windows CUDA/cuDNN libs.
  - Clip selection (Milestone 4): Gemini primary (`LLM_PROVIDER=gemini`); if using Ollama backup, choose a small CPU-friendly model.

## Rules the AI must follow

1. Do one step at a time, in order. Stop after each and wait for the human.
2. A step is done only when every check passes. Show the real command output.
3. Never fake success. Do not use placeholder results, delete or skip failing tests, or hide errors. If something cannot be done, say so.
4. Do not guess library functions or options. Check the installed version's documentation, help text or source first.
5. Install the newest compatible versions once, then lock them (`uv.lock`, `package-lock.json`). Upgrade only to fix a named problem.
6. Commit to git after each passing step. Never commit `.env`, tokens, videos or model files.
7. If the same error returns twice, reproduce it in the smallest possible script and find the cause. After 3 failed fixes, ask the human.
8. Ask before installing system software, deleting anything outside the project, spending money or changing this specification.
9. Keep `PROGRESS.md` (done, current step, known problems) so a new session can resume. Put these rules and the run commands in `CLAUDE.md`.
10. At the end of each step, run all earlier tests too.
11. Run external programs with argument lists, never `shell=True`.
12. Unit tests may use a fake AI provider. Each step's final check must also use the real one.

## Report format after every step

```text
Step: <number and name>
Built: <files and what they do>
Checks: <command, real result>
You try: <exact actions and what you should see>
Problems or choices for you: <or "none">
```

## Run & check commands

> Note: Backend and frontend apps are created in Steps 1.2–1.9. Commands below will be updated as each step lands.

- Tool check (Windows PowerShell):
  - `git --version`, `uv --version`, `uv python list --only-installed`, `node --version`, `npm --version`, `deno --version`, `ffmpeg -version`, `ffprobe -version`
- Backend (starting in Steps 1.2–1.4, run inside `M:\clipstudio\backend`):
  - Tests: `uv run pytest`
  - Lint: `uv run ruff check`
  - Dev server: `uv run uvicorn app.main:app --reload --port 8000`
- Frontend (starting in Steps 1.5–1.9, run inside `M:\clipstudio\frontend`):
  - Dev server: `npm run dev`
  - Build: `npm run build`
