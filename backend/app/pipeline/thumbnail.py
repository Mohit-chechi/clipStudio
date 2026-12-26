from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.config import PROJECT_ROOT
from app.pipeline.crop import YUNET_MODEL_PATH, load_yunet_detector
from app.pipeline.text import has_devanagari

THUMB_W = 1080
THUMB_H = 1920
SAFE_MARGIN_X = 90
TOP_MARGIN_Y = 220
BOTTOM_MARGIN_Y = 420
DEFAULT_KEEP_FRAMES = 3
DEFAULT_SAMPLE_COUNT = 12
DEFAULT_LINE1_COLOR = "#FFFFFF"
DEFAULT_LINE2_COLOR = "#FFD60A"
HEADLINE_FONT_PATH = (
    PROJECT_ROOT / "backend" / "assets" / "fonts" / "Montserrat-ExtraBold.ttf"
)
_MAX_DETECT_WIDTH = 640
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

ThumbPosition = Literal["top", "middle", "bottom"]
_VALID_POSITIONS = ("top", "middle", "bottom")


class ThumbnailError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class FrameCandidate:
    frame_idx: int
    timestamp: float
    sharpness: float
    face_area_ratio: float
    score: float
    path: Path


def compute_sharpness(frame: np.ndarray) -> float:
    """Measure frame sharpness using Laplacian variance (higher means sharper)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def score_frame_candidate(
    sharpness: float,
    face_area_ratio: float,
    *,
    max_sharpness: float,
) -> float:
    """Rank frames by preferring sharp images with a large visible face (0.0 to 1.0)."""
    sharp_norm = (
        max(0.0, min(1.0, sharpness / max_sharpness))
        if max_sharpness > 0.0
        else 0.0
    )
    face_norm = max(0.0, min(1.0, face_area_ratio / 0.15))
    return round(0.60 * face_norm + 0.40 * sharp_norm, 4)


def _sample_frame_indices(
    start_frame: int,
    end_frame: int,
    sample_count: int,
) -> list[int]:
    span = end_frame - start_frame
    if span <= 0 or sample_count <= 0:
        return []
    if span <= sample_count:
        return list(range(start_frame, end_frame))
    # Skip the outer 5% when possible to avoid black fade-in/out frames.
    pad = span // 20 if span >= 20 else 0
    lo = start_frame + pad
    hi = end_frame - 1 - pad
    if hi <= lo:
        lo, hi = start_frame, end_frame - 1
    if sample_count == 1:
        return [(lo + hi) // 2]
    step = (hi - lo) / (sample_count - 1)
    indices = [round(lo + i * step) for i in range(sample_count)]
    return sorted(set(indices))


def _atomic_save_jpeg(path: Path, frame: np.ndarray, *, quality: int = 92) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.stem}.tmp{path.suffix}")
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ThumbnailError("frame_save_failed", "Could not save thumbnail frame.")
    try:
        tmp_path.write_bytes(buf.tobytes())
        tmp_path.replace(path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def select_best_frames(
    video_path: Path,
    output_dir: Path,
    *,
    keep: int = DEFAULT_KEEP_FRAMES,
    sample_count: int = DEFAULT_SAMPLE_COUNT,
    start: float = 0.0,
    end: float | None = None,
    score_threshold: float = 0.7,
    model_path: Path = YUNET_MODEL_PATH,
) -> list[FrameCandidate]:
    """Sample frames from `video_path`, keep the `keep` sharpest with largest faces."""
    if not video_path.exists() or not video_path.is_file():
        raise ThumbnailError("video_missing", "Video file was not found.")
    if keep < 1:
        raise ValueError("keep must be >= 1")
    sample_count = max(sample_count, keep)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ThumbnailError("video_unreadable", "Could not open video file.")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if total <= 0 or width <= 0 or height <= 0:
            raise ThumbnailError("video_unreadable", "Could not read video frames.")

        start_frame = max(0, min(total - 1, round(start * fps)))
        end_frame = total if end is None else max(start_frame + 1, min(total, round(end * fps)))
        indices = _sample_frame_indices(start_frame, end_frame, sample_count)
        if not indices:
            raise ThumbnailError("no_frames", "No frames were found in this clip.")

        if width > _MAX_DETECT_WIDTH:
            scale = _MAX_DETECT_WIDTH / width
            det_w = _MAX_DETECT_WIDTH
            det_h = max(1, round(height * scale))
        else:
            scale = 1.0
            det_w, det_h = width, height

        detector = load_yunet_detector(
            (det_w, det_h),
            score_threshold=score_threshold,
            model_path=model_path,
        )
        detector.setInputSize((det_w, det_h))

        raw_samples: list[tuple[int, float, float, float, np.ndarray]] = []
        det_area = float(det_w * det_h)
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                continue
            sharpness = compute_sharpness(frame)
            det_frame = cv2.resize(frame, (det_w, det_h)) if scale != 1.0 else frame
            _, detections = detector.detect(det_frame)
            best_face_ratio = 0.0
            if detections is not None and det_area > 0:
                for row in detections:
                    area = max(0.0, float(row[2])) * max(0.0, float(row[3]))
                    best_face_ratio = max(best_face_ratio, area / det_area)
            raw_samples.append((idx, round(idx / fps, 3), sharpness, best_face_ratio, frame))
    finally:
        cap.release()

    if not raw_samples:
        raise ThumbnailError("no_frames", "Could not read any sample frames from this clip.")

    max_sharp = max(s[2] for s in raw_samples)
    scored = [
        (
            score_frame_candidate(sharp, face_ratio, max_sharpness=max_sharp),
            idx,
            ts,
            sharp,
            face_ratio,
            frame,
        )
        for idx, ts, sharp, face_ratio, frame in raw_samples
    ]
    scored.sort(key=lambda item: item[0], reverse=True)

    # Prefer distinct moments first, then fill remaining slots by score.
    min_gap = max(1, (end_frame - start_frame) // (keep * 3))
    chosen: list[tuple[float, int, float, float, float, np.ndarray]] = []
    for item in scored:
        if all(abs(item[1] - prev[1]) >= min_gap for prev in chosen):
            chosen.append(item)
            if len(chosen) == keep:
                break
    if len(chosen) < keep:
        chosen_ids = {c[1] for c in chosen}
        for item in scored:
            if item[1] not in chosen_ids:
                chosen.append(item)
                chosen_ids.add(item[1])
                if len(chosen) == keep:
                    break

    output_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[FrameCandidate] = []
    for rank, (score, idx, ts, sharp, face_ratio, frame) in enumerate(chosen, start=1):
        out_path = output_dir / f"frame_{rank}.jpg"
        _atomic_save_jpeg(out_path, frame)
        candidates.append(
            FrameCandidate(
                frame_idx=idx,
                timestamp=ts,
                sharpness=round(sharp, 2),
                face_area_ratio=round(face_ratio, 4),
                score=score,
                path=out_path,
            )
        )
    return candidates


def _validate_hex_color(color: str) -> str:
    cleaned = color.strip()
    if not _HEX_COLOR_RE.match(cleaned):
        raise ThumbnailError(
            "invalid_color",
            "Thumbnail text colour must be a hex value like #FFD60A.",
        )
    return cleaned.upper()


def _fit_font_size(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font_path: Path,
    *,
    max_width: int,
    start_size: int = 104,
    min_size: int = 48,
) -> ImageFont.FreeTypeFont:
    for size in range(start_size, min_size - 1, -4):
        font = ImageFont.truetype(str(font_path), size=size)
        stroke = max(4, size // 12)
        widest = 0.0
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke)
            widest = max(widest, bbox[2] - bbox[0])
        if widest <= max_width:
            return font
    return ImageFont.truetype(str(font_path), size=min_size)


def _apply_readability_scrim(
    image: Image.Image,
    band_top: int,
    band_bottom: int,
    *,
    pad: int = 140,
    max_alpha: int = 155,
) -> Image.Image:
    """Blend a soft dark gradient behind the headline area for readability."""
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y0 = max(0, band_top - pad)
    y1 = min(image.height, band_bottom + pad)
    for y in range(y0, y1):
        if y < band_top:
            ratio = (y - y0) / max(1, band_top - y0)
        elif y > band_bottom:
            ratio = (y1 - y) / max(1, y1 - band_bottom)
        else:
            ratio = 1.0
        alpha = round(max_alpha * max(0.0, min(1.0, ratio)))
        draw.line([(0, y), (image.width, y)], fill=(12, 18, 36, alpha))
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


DEVANAGARI_FONT_PATH = HEADLINE_FONT_PATH.with_name("Poppins-ExtraBold.ttf")


def _ass_colour(hex_colour: str) -> str:
    """'#RRGGBB' to the ASS '&HBBGGRR&' order."""
    value = hex_colour.lstrip("#")
    return f"&H{value[4:6]}{value[2:4]}{value[0:2]}&".upper()


def _save_hindi_thumbnail(
    background: Image.Image,
    output_path: Path,
    lines: list[tuple[str, str]],
    position: ThumbPosition,
) -> None:
    """Write the headline with FFmpeg's libass, which joins Hindi letters correctly."""
    if not DEVANAGARI_FONT_PATH.is_file():
        raise ThumbnailError("font_missing", "The Hindi thumbnail font file was not found.")
    size = 112
    font = ImageFont.truetype(str(DEVANAGARI_FONT_PATH), size=size)
    widest = max(font.getlength(text) for text, _ in lines)
    max_width = THUMB_W - 2 * SAFE_MARGIN_X
    if widest > max_width:
        size = max(44, int(size * max_width / widest))

    alignment, margin_v = {
        "top": (8, TOP_MARGIN_Y),
        "middle": (5, 0),
        "bottom": (2, BOTTOM_MARGIN_Y),
    }[position]
    body = r"\N".join(
        "{\\c" + _ass_colour(colour) + "}" + text.replace("{", "(").replace("}", ")")
        for text, colour in lines
    )
    ass = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {THUMB_W}",
            f"PlayResY: {THUMB_H}",
            "WrapStyle: 0",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
                "MarginV, Encoding"
            ),
            # ASS font size covers ascent + descent, so it is larger than the Pillow size.
            (
                f"Style: T,Poppins ExtraBold,{int(size * 1.4)},&H00FFFFFF,&H00FFFFFF,"
                f"&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,2,{alignment},"
                f"{SAFE_MARGIN_X},{SAFE_MARGIN_X},{margin_v},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            f"Dialogue: 0,0:00:00.00,0:00:05.00,T,,0,0,0,,{body}",
            "",
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        background.save(work / "bg.png")
        (work / "text.ass").write_text(ass, encoding="utf-8")
        (work / "fonts").mkdir()
        shutil.copy2(DEVANAGARI_FONT_PATH, work / "fonts" / DEVANAGARI_FONT_PATH.name)
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", "bg.png",
             "-vf", "ass=text.ass:fontsdir=fonts:shaping=complex",
             "-frames:v", "1", "-q:v", "2", "out.jpg"],
            cwd=work, capture_output=True, check=False, shell=False,
        )
        if result.returncode != 0:
            raise ThumbnailError("thumbnail_failed", "Could not create the thumbnail.")
        shutil.move(str(work / "out.jpg"), str(output_path))


def render_thumbnail(
    frame_path: Path,
    output_path: Path,
    *,
    line1: str,
    line2: str = "",
    line1_color: str = DEFAULT_LINE1_COLOR,
    line2_color: str = DEFAULT_LINE2_COLOR,
    position: ThumbPosition = "top",
    font_path: Path = HEADLINE_FONT_PATH,
) -> Path:
    """Render a 1080x1920 thumbnail with a two-colour headline using Pillow."""
    if not frame_path.exists() or not frame_path.is_file():
        raise ThumbnailError("frame_missing", "Thumbnail base frame was not found.")
    if not font_path.exists() or not font_path.is_file():
        raise ThumbnailError("font_missing", "Thumbnail font file was not found.")
    if position not in _VALID_POSITIONS:
        raise ThumbnailError("invalid_position", "Choose top, middle, or bottom.")

    c1 = _validate_hex_color(line1_color)
    c2 = _validate_hex_color(line2_color)

    lines_with_colors: list[tuple[str, str]] = []
    if line1.strip():
        lines_with_colors.append((line1.strip(), c1))
    if line2.strip():
        lines_with_colors.append((line2.strip(), c2))

    with Image.open(frame_path) as raw_img:
        canvas = ImageOps.fit(
            raw_img.convert("RGB"),
            (THUMB_W, THUMB_H),
            method=Image.Resampling.LANCZOS,
        )

    if any(has_devanagari(t) for t, _ in lines_with_colors):
        shaded = _apply_readability_scrim(
            canvas,
            {"top": TOP_MARGIN_Y, "middle": THUMB_H // 2 - 150, "bottom": THUMB_H - BOTTOM_MARGIN_Y - 300}[position],
            {"top": TOP_MARGIN_Y + 300, "middle": THUMB_H // 2 + 150, "bottom": THUMB_H - BOTTOM_MARGIN_Y}[position],
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        _save_hindi_thumbnail(shaded.convert("RGB"), output_path, lines_with_colors, position)
        return output_path

    if lines_with_colors:
        temp_draw = ImageDraw.Draw(canvas)
        texts = [t for t, _ in lines_with_colors]
        font = _fit_font_size(
            temp_draw,
            texts,
            font_path,
            max_width=THUMB_W - 2 * SAFE_MARGIN_X,
        )
        font_size = int(getattr(font, "size", 72))
        stroke = max(4, font_size // 12)
        line_gap = max(14, round(font_size * 0.22))

        boxes = [
            temp_draw.textbbox((0, 0), t, font=font, stroke_width=stroke)
            for t in texts
        ]
        heights = [b[3] - b[1] for b in boxes]
        total_h = sum(heights) + line_gap * (len(heights) - 1)

        if position == "top":
            start_y = TOP_MARGIN_Y
        elif position == "middle":
            start_y = (THUMB_H - total_h) // 2
        else:
            start_y = THUMB_H - BOTTOM_MARGIN_Y - total_h

        canvas = _apply_readability_scrim(canvas, start_y, start_y + total_h)
        draw = ImageDraw.Draw(canvas)

        cursor_y = start_y
        for (text, color), bbox, h in zip(lines_with_colors, boxes, heights, strict=True):
            text_w = bbox[2] - bbox[0]
            x = (THUMB_W - text_w) / 2 - bbox[0]
            y = cursor_y - bbox[1]
            draw.text(
                (x, y),
                text,
                font=font,
                fill=color,
                stroke_width=stroke,
                stroke_fill="#000000",
            )
            cursor_y += h + line_gap

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    save_format = "PNG" if output_path.suffix.lower() == ".png" else "JPEG"
    save_kwargs = {"quality": 92} if save_format == "JPEG" else {}
    try:
        canvas.save(tmp_path, format=save_format, **save_kwargs)
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path
