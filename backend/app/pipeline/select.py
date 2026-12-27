from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from app.pipeline.score import score_clip
from app.pipeline.transcribe import Sentence, Word
from app.providers.llm_base import ClipProvider

CHUNK_SECONDS = 12 * 60.0  # 12 minutes
CHUNK_OVERLAP_SECONDS = 60.0  # 1 minute
LEAD_IN_SECONDS = 0.15
TAIL_OUT_SECONDS = 0.30
MAX_OVERLAP_RATIO = 0.30


@dataclass(frozen=True)
class ClipCandidate:
    start: float
    end: float
    headline: str
    reason: str
    description: str
    hashtags: list[str]
    hook: int
    engagement: int
    start_sentence: int
    end_sentence: int
    score: float = 0.0
    pacing: float = 0.0
    wpm: float = 0.0
    wpm_score: float = 0.0
    pause_score: float = 0.0


def chunk_sentences(
    sentences: Sequence[Sentence],
    *,
    chunk_seconds: float = CHUNK_SECONDS,
    overlap_seconds: float = CHUNK_OVERLAP_SECONDS,
) -> list[list[Sentence]]:
    """Split sentences into 12-minute windows overlapping by 1 minute.

    Original sentence IDs are preserved inside every chunk.
    """
    if chunk_seconds <= 0:
        raise ValueError("chunk_seconds must be positive")
    if overlap_seconds < 0 or overlap_seconds >= chunk_seconds:
        raise ValueError("overlap_seconds must be >= 0 and < chunk_seconds")
    if not sentences:
        return []

    items = list(sentences)
    chunks: list[list[Sentence]] = []
    start_idx = 0
    total = len(items)

    while start_idx < total:
        window_start = items[start_idx].start
        window_end = window_start + chunk_seconds

        end_idx = start_idx + 1
        while end_idx < total and items[end_idx].start < window_end:
            end_idx += 1

        chunks.append(items[start_idx:end_idx])
        if end_idx >= total:
            break

        next_start_time = window_end - overlap_seconds
        next_start_idx = start_idx + 1
        while next_start_idx < end_idx and items[next_start_idx].end <= next_start_time:
            next_start_idx += 1

        start_idx = next_start_idx

    return chunks


def sentences_to_time_range(
    start_sentence: int,
    end_sentence: int,
    sentences: Sequence[Sentence],
    words: Sequence[Word],
    *,
    video_duration: float | None = None,
) -> tuple[float, float]:
    """Turn sentence IDs into `(start, end)` padded by -0.15s / +0.30s without clipping neighbours."""
    if start_sentence > end_sentence:
        raise ValueError("start_sentence must be <= end_sentence")

    sent_by_id = {s.id: s for s in sentences}
    if start_sentence not in sent_by_id or end_sentence not in sent_by_id:
        raise ValueError(
            f"Unknown sentence range: {start_sentence}..{end_sentence}"
        )

    ordered_words = list(words)
    pos_by_i = {w.i: idx for idx, w in enumerate(ordered_words)}
    first_i = sent_by_id[start_sentence].start_word_i
    last_i = sent_by_id[end_sentence].end_word_i
    if first_i not in pos_by_i or last_i not in pos_by_i:
        raise ValueError("Sentence word indexes were not found in transcript words")

    first_pos = pos_by_i[first_i]
    last_pos = pos_by_i[last_i]
    first_word = ordered_words[first_pos]
    last_word = ordered_words[last_pos]

    start = max(0.0, first_word.start - LEAD_IN_SECONDS)
    if first_pos > 0:
        prev_word = ordered_words[first_pos - 1]
        start = max(start, prev_word.end)

    end = last_word.end + TAIL_OUT_SECONDS
    if last_pos + 1 < len(ordered_words):
        next_word = ordered_words[last_pos + 1]
        end = min(end, next_word.start)
    if video_duration is not None:
        end = min(end, float(video_duration))

    end = max(start, end)
    return round(start, 3), round(end, 3)


def overlap_ratio(
    a_start: float,
    a_end: float,
    b_start: float,
    b_end: float,
) -> float:
    """Overlap duration divided by the shorter clip's duration (0.0 to 1.0)."""
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0.0:
        return 0.0
    shorter = min(a_end - a_start, b_end - b_start)
    if shorter <= 0.0:
        return 1.0
    return inter / shorter


def filter_bad_clips(
    candidates: Sequence[ClipCandidate],
    length: tuple[int, int],
    *,
    max_overlap: float = MAX_OVERLAP_RATIO,
) -> list[ClipCandidate]:
    """Drop clips outside `length` or overlapping a higher-scored clip by more than 30%."""
    min_len, max_len = length
    in_range = [
        c
        for c in candidates
        if min_len <= round(c.end - c.start, 6) <= max_len
    ]
    ranked = sorted(
        in_range,
        key=lambda c: (-c.score, -c.hook, c.start),
    )

    kept: list[ClipCandidate] = []
    for candidate in ranked:
        overlaps = any(
            round(
                overlap_ratio(candidate.start, candidate.end, k.start, k.end),
                6,
            )
            > max_overlap
            for k in kept
        )
        if not overlaps:
            kept.append(candidate)

    return kept


def select_clips(
    words: Sequence[Word],
    sentences: Sequence[Sentence],
    provider: ClipProvider,
    *,
    count: int = 5,
    length: tuple[int, int] = (30, 60),
    video_duration: float | None = None,
    focus: str = "",
    video_type: str = "auto",
    loud_ids: set[int] | None = None,
) -> list[ClipCandidate]:
    """Chunk transcript, ask AI provider, convert times, score, filter, and rank."""
    if not sentences or not words:
        return []

    chunks = chunk_sentences(sentences)
    all_candidates: list[ClipCandidate] = []
    extra_kw: dict[str, object] = {}
    if focus.strip():
        extra_kw["focus"] = focus.strip()
    if video_type and video_type != "auto":
        extra_kw["video_type"] = video_type
    if loud_ids:
        extra_kw["loud_ids"] = loud_ids

    for chunk in chunks:
        valid_ids = {s.id for s in chunk}
        if extra_kw:
            try:
                proposals = provider.propose_clips(chunk, count=count, length=length, **extra_kw)  # type: ignore[call-arg]
            except TypeError:
                proposals = provider.propose_clips(chunk, count=count, length=length)
        else:
            proposals = provider.propose_clips(chunk, count=count, length=length)
        for prop in proposals:
            if prop.start_sentence not in valid_ids or prop.end_sentence not in valid_ids:
                continue
            if prop.start_sentence > prop.end_sentence:
                continue
            start, end = sentences_to_time_range(
                prop.start_sentence,
                prop.end_sentence,
                sentences,
                words,
                video_duration=video_duration,
            )
            scored = score_clip(
                words,
                start,
                end,
                hook=prop.hook,
                engagement=prop.engagement,
            )
            all_candidates.append(
                ClipCandidate(
                    start=start,
                    end=end,
                    headline=prop.headline.strip(),
                    reason=prop.reason.strip(),
                    description=prop.description.strip(),
                    hashtags=[h.strip() for h in prop.hashtags],
                    hook=round(scored.hook),
                    engagement=round(scored.engagement),
                    start_sentence=prop.start_sentence,
                    end_sentence=prop.end_sentence,
                    score=scored.score,
                    pacing=scored.pacing,
                    wpm=scored.wpm,
                    wpm_score=scored.wpm_score,
                    pause_score=scored.pause_score,
                )
            )

    filtered = filter_bad_clips(all_candidates, length=length)
    if not filtered:
        # Nothing matched the chosen length: allow anything the editor itself accepts.
        filtered = filter_bad_clips(all_candidates, length=(20, 90))
    return filtered[:count]


def save_clips(video_dir: Path, clips: Sequence[ClipCandidate]) -> Path:
    """Atomically write ranked clips to `video_dir/clips.json`."""
    video_dir.mkdir(parents=True, exist_ok=True)
    out_path = video_dir / "clips.json"
    tmp_path = video_dir / "clips.tmp.json"
    payload = {
        "clips": [
            {
                "rank": idx + 1,
                "duration": round(c.end - c.start, 3),
                **asdict(c),
            }
            for idx, c in enumerate(clips)
        ]
    }
    try:
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return out_path


def load_clips(clips_path: Path) -> list[ClipCandidate]:
    """Load `ClipCandidate` items back from `clips.json`."""
    data = json.loads(clips_path.read_text(encoding="utf-8"))
    results: list[ClipCandidate] = []
    for item in data.get("clips") or []:
        results.append(
            ClipCandidate(
                start=float(item["start"]),
                end=float(item["end"]),
                headline=str(item["headline"]),
                reason=str(item["reason"]),
                description=str(item["description"]),
                hashtags=[str(h) for h in item["hashtags"]],
                hook=int(item["hook"]),
                engagement=int(item["engagement"]),
                start_sentence=int(item["start_sentence"]),
                end_sentence=int(item["end_sentence"]),
                score=float(item["score"]),
                pacing=float(item.get("pacing", 0.0)),
                wpm=float(item.get("wpm", 0.0)),
                wpm_score=float(item.get("wpm_score", 0.0)),
                pause_score=float(item.get("pause_score", 0.0)),
            )
        )
    return results
