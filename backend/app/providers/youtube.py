from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

YOUTUBE_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
)
DEFAULT_REDIRECT_URI = "http://localhost:8000/api/youtube/callback"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_CHANNELS_URL = (
    "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true"
)
YOUTUBE_UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
UPLOAD_CHUNK_BYTES = 8 * 1024 * 1024
OAUTH_STATE_TTL_SECONDS = 600.0


class YouTubeError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _fernet_from_key(token_key: str) -> Fernet:
    raw = token_key.strip()
    if not raw:
        raise YouTubeError(
            "token_key_missing",
            "Missing TOKEN_KEY in .env for encrypting YouTube tokens.",
        )
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_token(plaintext: str, token_key: str) -> str:
    if not plaintext:
        return ""
    return _fernet_from_key(token_key).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str, token_key: str) -> str:
    if not ciphertext:
        return ""
    try:
        return (
            _fernet_from_key(token_key)
            .decrypt(ciphertext.encode("ascii"))
            .decode("utf-8")
        )
    except (InvalidToken, ValueError) as exc:
        raise YouTubeError(
            "reconnect_required",
            "Reconnect YouTube to continue publishing.",
        ) from exc


def build_auth_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(YOUTUBE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


class OAuthStateStore:
    """Single-use, expiring OAuth CSRF state tokens bound to a user ID."""

    def __init__(self, *, ttl_seconds: float = OAUTH_STATE_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._states: dict[str, tuple[str, float]] = {}

    def issue(self, user_id: str) -> str:
        state = secrets.token_urlsafe(32)
        expires = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._prune(time.monotonic())
            self._states[state] = (user_id, expires)
        return state

    def consume(self, state: str, user_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            entry = self._states.pop(state, None)
        if entry is None:
            return False
        owner_id, expires = entry
        return owner_id == user_id and expires > now

    def _prune(self, now: float) -> None:
        expired = [k for k, (_, exp) in self._states.items() if exp <= now]
        for k in expired:
            self._states.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._states.clear()


oauth_state_store = OAuthStateStore()


@dataclass(frozen=True)
class TokenBundle:
    access_token: str
    refresh_token: str
    expires_at: str | None


def _http_form_post(url: str, data: dict[str, str], timeout: float = 20.0) -> dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        if "invalid_grant" in raw:
            raise YouTubeError("invalid_grant", "Reconnect YouTube") from exc
        raise YouTubeError(
            "oauth_failed",
            "Could not complete YouTube sign-in. Please try again.",
        ) from exc
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise YouTubeError(
            "oauth_unreachable",
            "Could not reach Google right now. Check your internet and try again.",
        ) from exc


def _http_json_get(url: str, access_token: str, timeout: float = 20.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        if exc.code == 401 or "invalid_grant" in raw:
            raise YouTubeError("invalid_grant", "Reconnect YouTube") from exc
        raise YouTubeError(
            "youtube_api_error",
            "YouTube did not return channel details. Please try again.",
        ) from exc
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise YouTubeError(
            "youtube_unreachable",
            "Could not reach YouTube right now. Please try again.",
        ) from exc


class YouTubeOAuthClient:
    """Real Google OAuth + YouTube channel lookup client."""

    def exchange_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> TokenBundle:
        data = _http_form_post(
            GOOGLE_TOKEN_URL,
            {
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        access_token = str(data.get("access_token") or "")
        refresh_token = str(data.get("refresh_token") or "")
        if not access_token:
            raise YouTubeError("oauth_failed", "Google did not return an access token.")
        expires_in = int(data.get("expires_in") or 0)
        expires_at = (
            (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
            if expires_in > 0
            else None
        )
        return TokenBundle(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
        )

    def fetch_channel_name(self, access_token: str) -> str:
        data = _http_json_get(YOUTUBE_CHANNELS_URL, access_token)
        items = data.get("items") or []
        if items and isinstance(items[0], dict):
            title = str((items[0].get("snippet") or {}).get("title") or "").strip()
            if title:
                return title[:200]
        return "YouTube Channel"

    def refresh_access_token(
        self,
        *,
        refresh_token: str,
        client_id: str,
        client_secret: str,
    ) -> TokenBundle:
        data = _http_form_post(
            GOOGLE_TOKEN_URL,
            {
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
            },
        )
        access_token = str(data.get("access_token") or "")
        if not access_token:
            raise YouTubeError("invalid_grant", "Reconnect YouTube")
        expires_in = int(data.get("expires_in") or 0)
        expires_at = (
            (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
            if expires_in > 0
            else None
        )
        return TokenBundle(
            access_token=access_token,
            refresh_token=str(data.get("refresh_token") or refresh_token),
            expires_at=expires_at,
        )

    def start_resumable_upload(
        self,
        *,
        access_token: str,
        file_size: int,
        title: str,
        description: str,
        made_for_kids: bool,
        publish_at_utc: str | None,
        timeout: float = 30.0,
    ) -> str:
        """Initiate a YouTube resumable upload session with privacyStatus=private."""
        status_payload: dict[str, Any] = {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": bool(made_for_kids),
        }
        if publish_at_utc:
            dt = datetime.fromisoformat(publish_at_utc).astimezone(UTC)
            status_payload["publishAt"] = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        metadata = {
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "categoryId": "22",
            },
            "status": status_payload,
        }
        body = json.dumps(metadata).encode("utf-8")
        req = urllib.request.Request(
            YOUTUBE_UPLOAD_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(file_size),
                "X-Upload-Content-Type": "video/mp4",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                location = resp.headers.get("Location") or resp.headers.get("location")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            if exc.code == 401 or "invalid_grant" in raw:
                raise YouTubeError("invalid_grant", "Reconnect YouTube") from exc
            raise YouTubeError(
                "upload_init_failed",
                "Could not start YouTube upload. Please try again.",
            ) from exc
        except urllib.error.URLError as exc:
            raise YouTubeError(
                "youtube_unreachable",
                "Could not reach YouTube right now. Please try again.",
            ) from exc

        if not location:
            raise YouTubeError(
                "upload_init_failed",
                "YouTube did not return an upload address.",
            )
        return location

    def upload_file_resumable(
        self,
        *,
        upload_url: str,
        file_path: Any,
        chunk_bytes: int = UPLOAD_CHUNK_BYTES,
        timeout: float = 120.0,
    ) -> str:
        """Stream an MP4 file to a YouTube resumable upload URL and return `youtube_id`."""
        total = file_path.stat().st_size
        offset = 0
        with file_path.open("rb") as fh:
            while offset < total:
                fh.seek(offset)
                chunk = fh.read(chunk_bytes)
                if not chunk:
                    break
                end = offset + len(chunk) - 1
                req = urllib.request.Request(
                    upload_url,
                    data=chunk,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {offset}-{end}/{total}",
                    },
                    method="PUT",
                )
                try:
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        if resp.status in (200, 201):
                            data = json.loads(resp.read().decode("utf-8"))
                            yt_id = str(data.get("id") or "")
                            if not yt_id:
                                raise YouTubeError(
                                    "upload_failed",
                                    "YouTube finished uploading but did not return a video ID.",
                                )
                            return yt_id
                        offset = end + 1
                except urllib.error.HTTPError as exc:
                    if exc.code == 308:
                        range_hdr = exc.headers.get("Range") or exc.headers.get("range") or ""
                        if range_hdr.startswith("bytes=0-"):
                            offset = int(range_hdr.split("-", 1)[1]) + 1
                        else:
                            offset = end + 1
                        continue
                    raw = exc.read().decode("utf-8", errors="replace")
                    if exc.code == 401 or "invalid_grant" in raw:
                        raise YouTubeError("invalid_grant", "Reconnect YouTube") from exc
                    raise YouTubeError(
                        "upload_failed",
                        "Could not upload the video to YouTube. Please retry.",
                    ) from exc
                except (urllib.error.URLError, json.JSONDecodeError) as exc:
                    raise YouTubeError(
                        "upload_interrupted",
                        "Upload to YouTube was interrupted. Retry to resume.",
                    ) from exc

        raise YouTubeError(
            "upload_incomplete",
            "YouTube upload stopped before finishing. Retry to resume.",
        )

    def update_scheduled_video(
        self,
        *,
        access_token: str,
        youtube_id: str,
        title: str,
        description: str,
        made_for_kids: bool,
        publish_at_utc: str | None,
        timeout: float = 20.0,
    ) -> None:
        """Update metadata/schedule via `videos.update`; omitting publishAt leaves it private."""
        status_payload: dict[str, Any] = {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": bool(made_for_kids),
        }
        if publish_at_utc:
            dt = datetime.fromisoformat(publish_at_utc).astimezone(UTC)
            status_payload["publishAt"] = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        payload = {
            "id": youtube_id,
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "categoryId": "22",
            },
            "status": status_payload,
        }
        req = urllib.request.Request(
            f"{YOUTUBE_VIDEOS_URL}?part=snippet,status",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout):
                return
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            if exc.code == 401 or "invalid_grant" in raw:
                raise YouTubeError("invalid_grant", "Reconnect YouTube") from exc
            raise YouTubeError(
                "youtube_update_failed",
                "Could not update the scheduled YouTube post.",
            ) from exc
        except urllib.error.URLError as exc:
            raise YouTubeError(
                "youtube_unreachable",
                "Could not reach YouTube right now. Please try again.",
            ) from exc

    def get_video_status(
        self,
        *,
        access_token: str,
        youtube_id: str,
        timeout: float = 20.0,
    ) -> dict[str, Any]:
        """Fetch YouTube `status` object for a previously uploaded video."""
        query = urllib.parse.urlencode({"part": "status", "id": youtube_id})
        data = _http_json_get(f"{YOUTUBE_VIDEOS_URL}?{query}", access_token, timeout=timeout)
        items = data.get("items") or []
        if not items or not isinstance(items[0], dict):
            return {"uploadStatus": "deleted"}
        return dict(items[0].get("status") or {})
