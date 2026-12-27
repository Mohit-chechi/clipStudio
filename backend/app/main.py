from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response

from app.api.auth import router as auth_router
from app.api.brand import router as brand_router
from app.api.clips import router as clips_router
from app.api.jobs import router as jobs_router
from app.api.looks import router as looks_router
from app.api.posts import router as posts_router
from app.api.uploads import router as uploads_router
from app.api.videos import router as videos_router
from app.api.youtube import router as youtube_router
from app.auth import CSRF_HEADER_NAME, MUTATING_METHODS
from app.config import PROJECT_ROOT
from app.db import init_db

FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="ClipStudio API", lifespan=_lifespan)
app.include_router(auth_router)
app.include_router(brand_router)
app.include_router(uploads_router)
app.include_router(videos_router)
app.include_router(clips_router)
app.include_router(posts_router)
app.include_router(jobs_router)
app.include_router(looks_router)
app.include_router(youtube_router)


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return the fixed guide error envelope: `{\"error\": {\"code\", \"message\"}}`."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
        headers=headers,
    )


@app.exception_handler(HTTPException)
async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if (
        isinstance(detail, dict)
        and isinstance(detail.get("error"), dict)
        and "code" in detail["error"]
        and "message" in detail["error"]
    ):
        return JSONResponse(
            status_code=exc.status_code,
            content=detail,
            headers=dict(exc.headers) if exc.headers else None,
        )
    message = detail if isinstance(detail, str) else "Something went wrong. Please try again."
    return error_response(
        exc.status_code,
        f"http_{exc.status_code}",
        message,
        headers=dict(exc.headers) if exc.headers else None,
    )


@app.exception_handler(RequestValidationError)
async def _validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Bad input (422) uses the same error shape as every other error."""
    first = exc.errors()[0] if exc.errors() else {}
    field = str(first.get("loc", ["value"])[-1])
    return error_response(422, "invalid_input", f"Check the value of '{field}' and try again.")


@app.middleware("http")
async def require_csrf_header(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Require a custom header on every state-changing `/api/` request."""
    if (
        request.url.path.startswith("/api/")
        and request.method in MUTATING_METHODS
        and not request.headers.get(CSRF_HEADER_NAME, "").strip()
    ):
        return error_response(
            403,
            "csrf_header_missing",
            "Request blocked for safety. Reload the page and try again.",
        )
    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_fallback(full_path: str) -> Response:
    """Serve built frontend files from `frontend/dist`, falling back to `index.html`."""
    if full_path.startswith(("api/", "data/")) or full_path in ("api", "data"):
        return error_response(404, "not_found", "Not found.")

    dist_root = FRONTEND_DIST_DIR.resolve()
    index_file = dist_root / "index.html"
    if not index_file.exists():
        return error_response(404, "frontend_not_built", "Frontend build not found.")

    if full_path:
        candidate = (dist_root / full_path).resolve()
        if candidate.is_relative_to(dist_root) and candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index_file, media_type="text/html")
