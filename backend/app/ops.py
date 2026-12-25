from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from app.config import DATA_DIR
from app.pipeline.ingest import IngestError, validate_video_id

BACKUPS_DIR = DATA_DIR / "backups"


def cleanup_old_sources(
    videos_dir: Path,
    *,
    max_age_days: int = 7,
    dry_run: bool = False,
    now_ts: float | None = None,
) -> list[Path]:
    """Delete `source.*` files older than `max_age_days` while keeping clips & working copies."""
    if max_age_days < 0:
        raise ValueError("max_age_days must be >= 0")
    if not videos_dir.exists():
        return []

    root = videos_dir.resolve()
    cutoff = (time.time() if now_ts is None else now_ts) - (max_age_days * 86400)
    matched: list[Path] = []

    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        try:
            validate_video_id(child.name)
        except IngestError:
            continue
        for item in sorted(child.iterdir()):
            if not item.is_file() or item.stem != "source":
                continue
            resolved = item.resolve()
            if not resolved.is_relative_to(root):
                continue
            if resolved.stat().st_mtime <= cutoff:
                matched.append(resolved)
                if not dry_run:
                    resolved.unlink(missing_ok=True)
    return matched


def default_backup_path(backups_dir: Path = BACKUPS_DIR) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return backups_dir / f"app-{stamp}.db"


def backup_database(db_path: Path, backup_path: Path) -> Path:
    """Create a consistent WAL-safe online backup of the SQLite database."""
    if not db_path.exists() or not db_path.is_file():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = backup_path.with_name(f"{backup_path.stem}.tmp{backup_path.suffix}")
    src_conn = sqlite3.connect(str(db_path), timeout=5.0)
    dst_conn = sqlite3.connect(str(tmp_path))
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    except Exception:
        dst_conn.close()
        src_conn.close()
        tmp_path.unlink(missing_ok=True)
        raise
    else:
        dst_conn.close()
        src_conn.close()
        tmp_path.replace(backup_path)
    return backup_path
