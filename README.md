# ClipStudio

ClipStudio turns an uploaded video or YouTube link into captioned `1080×1920` vertical clips with face tracking, **Clip potential** scoring, plain `.srt` subtitles, two-colour Pillow thumbnails, ZIP exports, private accounts (up to 4 users), and optional scheduled YouTube publishing.

> **Status:** Full backend + **Aurora Glass** frontend complete (Parts A–E plus Saved looks and OAuth cancel redirect). Live end-to-end runs verified on both English and Hindi videos. Remaining manual steps: optional licensed audio files in `backend/assets/`, optional Google Cloud YouTube OAuth keys in `M:\clipstudio\.env`, `ratings.csv` evaluation, and optional Tailscale sharing.

## Architecture

```mermaid
flowchart LR
    User["Browser / Phone (Tailscale HTTPS)"] -->|"/api/* + cookie + X-ClipStudio-Request"| API["FastAPI (127.0.0.1:8000)"]
    API -->|"WAL SQLite"| DB[("data/app.db")]
    API -->|"Byte-range 206 streaming"| Files[("data/videos/<id>/")]
    Worker["Background Worker (python -m app.worker)"] -->|"UPDATE ... RETURNING"| DB
    Worker --> Pipeline["Ingest -> Whisper -> Gemini/Ollama -> OpenCV YuNet -> libass -> Pillow"]
    Pipeline --> Files
    Worker -->|"Resumable upload (private + publishAt UTC)"| YT["YouTube Data API v3"]
```

## Requirements (Windows)

- Python 3.11 (managed by `uv`)
- `uv`, `node` + `npm`, `deno` (2.3+ for `yt-dlp`), `ffmpeg` + `ffprobe` (with `libass` / `ass` filter)
- Optional: NVIDIA GPU (`cuda` / `h264_nvenc`). Without one, ClipStudio automatically uses CPU `int8` (`small.en`) and `libx264`.

## Setup

1. Copy `.env.example` to `.env` at `M:\clipstudio\.env` and fill in only the keys you need:
   - **Clip selection:** `GEMINI_API_KEY` and `GEMINI_MODEL` (recommended free-tier Flash-Lite model), or set `LLM_PROVIDER=ollama` and `OLLAMA_MODEL`.
   - **YouTube publishing (optional):** `TOKEN_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`.
   - **Important YouTube policy note:** YouTube's API Developer Policies prohibit apps using the API from offering YouTube video downloading. Fine for personal testing in Testing mode; set `ALLOW_YOUTUBE_LINKS=false` before any public showcase.
2. Install backend dependencies (locked in `backend/uv.lock`):
   ```powershell
   cd M:\clipstudio\backend
   uv sync
   ```
3. Create your private account (there is **no** public sign-up):
   ```powershell
   uv run python -m app.cli create-user <username>
   ```

## How to Run

**Option 1 — Start API server + background worker together:**
```powershell
M:\clipstudio\start.ps1
```
Open `http://localhost:8000` (use `localhost`, not `127.0.0.1`, if connecting YouTube OAuth). Build the frontend first (`cd frontend && npm run build`) whenever frontend files change.

**Option 2 — Manual terminals (refresh `PATH` if PowerShell was opened before tool installs):**
```powershell
$env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
# Terminal 1 (API)
cd M:\clipstudio\backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# Terminal 2 (Worker)
cd M:\clipstudio\backend
uv run python -m app.worker
```

**Option 3 — Single CLI run (no web server needed):**
```powershell
cd M:\clipstudio\backend
uv run python -m app.cli run "<video-path-or-youtube-link>" --count 5 --length medium --style bold_pop
```

## Useful Maintenance Commands

```powershell
cd M:\clipstudio\backend
uv run pytest -q                                  # Run full backend test suite
uv run ruff check .                               # Lint check
uv run python -m app.cli cleanup-sources --days 7 # Delete old source.* files (keeps clips)
uv run python -m app.cli cleanup-sources --dry-run
uv run python -m app.cli backup-db                # WAL-safe online backup to data/backups/
```

## Optional Audio & Brand Assets

- **Sound effects:** Drop your own licensed `.wav`, `.mp3`, or `.m4a` files into `M:\clipstudio\backend\assets\sfx\`. They appear in **Clip Editor → Details → Sound effect**.
- **Background music:** Drop your own licensed `.wav`, `.mp3`, or `.m4a` files into `M:\clipstudio\backend\assets\music\`. Music ducks automatically while someone speaks.
- **Brand kit:** Upload an optional PNG logo (≤2 MB) and caption highlight colour in **Settings → Brand kit**.
- **Saved looks:** Save and reuse caption style, position, colour look, progress bar, opening zoom, pause cut, and audio choices in one click under **Clip Editor → Details → Saved looks**.

## Sharing with 2–3 Friends (Tailscale)

Keep the server bound to `127.0.0.1:8000` (never open router ports). Install Tailscale, sign in, and run:
```powershell
tailscale serve --bg 8000
```
Invite up to 3 friends on your Tailscale network. ClipStudio detects `X-Forwarded-Proto: https` and automatically marks session cookies `Secure`.

## Limits & Security

- Max source video: **4 GB**, **2 hours**, up to **1080p** (requires both video & audio streams; minimum 50 spoken words in long mode, or 5 words and ≤90 seconds in short mode).
- Clips: **2 to 10** per video, **20 to 90 seconds** each (short mode outputs 1 clip from 0 to end, 3–90 s trim).
- Languages & editing: English, Hindi (`auto`/`en`/`hi`), Hinglish conversion, 5 caption styles (`bold_pop`, `boxed`, `clean`, `neon_lime`, `minimal`), colour looks (`none`/`bright`/`warm`/`mono`), progress bar, opening punch-in zoom, pause/filler tightening, SFX & ducked music, brand kit, and saved looks.
- Security: Argon2id password hashes (`argon2-cffi`), SHA-256-hashed session tokens in `HttpOnly`/`SameSite=Lax` cookies (`Secure` on HTTPS), mandatory `X-ClipStudio-Request` header on all mutating `/api/` calls, 5-failure / 60-second login lockout, strict cross-user ownership (`404 not_found`), Fernet-encrypted YouTube tokens, path-traversal protection (`data/` is never statically mounted), and subprocess calls strictly using argument lists (`shell=False`).

## Privacy & What Leaves the Laptop

- **Stored locally:** SQLite DB (`data/app.db`), videos/clips/transcripts/thumbnails (`data/videos/<id>/`), backups (`data/backups/`), Whisper model cache (`data/models/whisper/`).
- **Sent to Google:** Only transcript text (when `LLM_PROVIDER=gemini`) and explicitly scheduled video uploads (when you connect YouTube). Google's free Gemini tier may use prompts to improve models — do not send private videos on the free tier.

## College Evaluation Guide

1. Pick 3 non-private talking videos (5–20 min each).
2. Have friends manually pick the best 5 moments in each video.
3. Run ClipStudio (`python -m app.cli run ...`) and record ratings in `ratings.csv` (`video,clip,rating,reason` with `good`/`usable`/`bad`).
4. Report how many clips match your friends' picks and how many score `good`/`usable` (target: at least 3 of every 5).

## Library Credits

- **Backend:** FastAPI, Uvicorn, SQLModel, SQLAlchemy, pydantic-settings, `argon2-cffi`, `cryptography`, `pytest`, `ruff`, `httpx`
- **Media & AI:** FFmpeg (`libass`, `libx264`), `yt-dlp`, Deno, `faster-whisper`, `google-genai`, OpenCV + YuNet (`opencv_zoo`), PySceneDetect, Pillow
- **Fonts (OFL):** Montserrat ExtraBold, Inter (Regular / SemiBold / Bold), Poppins ExtraBold, Noto Sans Devanagari
- **Frontend (Aurora Glass):** React, TypeScript, Vite, Tailwind CSS, shadcn/ui, Lucide, Motion, TanStack Query, Zustand, React Router
