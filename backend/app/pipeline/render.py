from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from app.pipeline.crop import (
    CropMode,
    FaceSample,
    FrameCrop,
    Shot,
    choose_shot_layouts,
    detect_faces_in_video,
    detect_shots,
    plan_crop_override,
    smooth_crop_path,
)

OUT_W = 1080
OUT_H = 1920
ASSETS_FONTS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
ASSETS_SFX_DIR = Path(__file__).resolve().parents[2] / "assets" / "sfx"
ASSETS_MUSIC_DIR = Path(__file__).resolve().parents[2] / "assets" / "music"
_ALLOWED_AUDIO_EXTS = frozenset({".wav", ".mp3", ".m4a"})


def list_audio_assets(folder: Path) -> list[str]:
    """Return sorted safe audio filenames inside `folder` (`.wav`, `.mp3`, `.m4a`)."""
    if not folder.exists() or not folder.is_dir():
        return []
    return sorted(
        p.name
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in _ALLOWED_AUDIO_EXTS
    )


def resolve_audio_asset(folder: Path, filename: str | None) -> Path | None:
    """Safely resolve a filename inside `folder`; returns None for `none` or unsafe paths."""
    if not filename or filename == "none":
        return None
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    root = folder.resolve()
    candidate = (root / filename).resolve()
    if (
        not candidate.is_relative_to(root)
        or not candidate.is_file()
        or candidate.suffix.lower() not in _ALLOWED_AUDIO_EXTS
    ):
        return None
    return candidate

ColorLook = Literal["none", "bright", "warm", "mono"]

COLOR_LOOK_FILTERS: dict[ColorLook, str] = {
    "none": "",
    "bright": "eq=contrast=1.08:saturation=1.18:brightness=0.01",
    "warm": "colorbalance=rs=0.06:bs=-0.06:rm=0.04:bm=-0.04,eq=saturation=1.08",
    "mono": "hue=s=0,eq=contrast=1.1",
}
PUNCH_IN_FILTER = (
    "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
    "scale=w='trunc(1080*(1+0.08*between(t,1,2.5))/2)*2':h=-2:eval=frame,"
    "crop=1080:1920,setsar=1"
)


@dataclass(frozen=True)
class DebugStats:
    output_path: Path
    checked_frames: int
    main_face_frames: int
    inside_crop_frames: int
    containment_ratio: float

BLURRED_VERTICAL_FILTER = (
    "[0:v]split[a][b];"
    "[a]scale=1080:1920:force_original_aspect_ratio=increase,"
    "crop=1080:1920,boxblur=20:2[bg];"
    "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p"
)


class RenderError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def detect_video_encoder(
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str:
    """Return `h264_nvenc` if it can actually encode on this machine, else `libx264`."""
    probe_cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=black:s=256x256:d=0.1",
        "-c:v",
        "h264_nvenc",
        "-f",
        "null",
        "-",
    ]
    try:
        res = runner(
            probe_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
    except FileNotFoundError:
        return "libx264"
    return "h264_nvenc" if res.returncode == 0 else "libx264"


@lru_cache(maxsize=1)
def get_video_encoder() -> str:
    """Cached result of `detect_video_encoder()` for this process."""
    return detect_video_encoder()


def video_encode_args(encoder: str | None = None) -> list[str]:
    chosen = encoder or get_video_encoder()
    if chosen == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"]


def audio_encode_args() -> list[str]:
    return ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def cut_clip(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Cut `[start, end]` from `work.mp4` with `-ss` before `-i`, `-t`, and re-encode."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(work_path),
        "-t",
        f"{duration:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-fps_mode",
        "cfr",
        "-r",
        "30",
        *video_encode_args(encoder),
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("cut_failed", "Could not cut this clip from the video.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return output_path


def render_blurred_vertical(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Render `[start, end]` as 1080x1920 with full frame centered over a blurred copy."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(work_path),
        "-t",
        f"{duration:.3f}",
        "-filter_complex",
        f"{BLURRED_VERTICAL_FILTER}[v]",
        "-map",
        "[v]",
        "-map",
        "0:a:0",
        *video_encode_args(encoder),
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError(
                "render_failed",
                "Could not render the vertical clip.",
            )
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return output_path


def compose_blur_frame(
    frame: np.ndarray,
    out_w: int = OUT_W,
    out_h: int = OUT_H,
) -> np.ndarray:
    """Place the full frame centered over a softly blurred vertical copy."""
    src_h, src_w = frame.shape[:2]

    # Fill background (cover) and blur at small size first for fast CPU rendering.
    bg_scale = max(out_w / src_w, out_h / src_h)
    bg_w = max(out_w, round(src_w * bg_scale))
    bg_h = max(out_h, round(src_h * bg_scale))
    bg_big = cv2.resize(frame, (bg_w, bg_h), interpolation=cv2.INTER_LINEAR)
    bx = (bg_w - out_w) // 2
    by = (bg_h - out_h) // 2
    bg_crop = bg_big[by : by + out_h, bx : bx + out_w]
    bg_small = cv2.resize(bg_crop, (out_w // 6, out_h // 6), interpolation=cv2.INTER_AREA)
    bg_blur = cv2.GaussianBlur(bg_small, (0, 0), sigmaX=4.0)
    canvas = cv2.resize(bg_blur, (out_w, out_h), interpolation=cv2.INTER_LINEAR)

    # Fit foreground (contain) and center it on top.
    fg_scale = min(out_w / src_w, out_h / src_h)
    fg_w = max(1, min(out_w, round(src_w * fg_scale)))
    fg_h = max(1, min(out_h, round(src_h * fg_scale)))
    interp = cv2.INTER_AREA if fg_scale < 1.0 else cv2.INTER_CUBIC
    fg = cv2.resize(frame, (fg_w, fg_h), interpolation=interp)
    fx = (out_w - fg_w) // 2
    fy = (out_h - fg_h) // 2
    canvas[fy : fy + fg_h, fx : fx + fg_w] = fg
    return canvas


def compose_crop_frame(
    frame: np.ndarray,
    fc: FrameCrop,
    out_w: int = OUT_W,
    out_h: int = OUT_H,
) -> np.ndarray:
    """Crop the frame to `fc` and resize to `(out_w, out_h)`."""
    src_h, src_w = frame.shape[:2]
    x0 = max(0, min(src_w - 1, fc.x))
    y0 = max(0, min(src_h - 1, fc.y))
    x1 = max(x0 + 1, min(src_w, x0 + fc.w))
    y1 = max(y0 + 1, min(src_h, y0 + fc.h))
    cropped = frame[y0:y1, x0:x1]
    interp = cv2.INTER_AREA if (x1 - x0) > out_w else cv2.INTER_CUBIC
    return cv2.resize(cropped, (out_w, out_h), interpolation=interp)


def _plan_clip_crops(
    work_path: Path,
    start_frame: int,
    end_frame: int,
    fps: float,
) -> list[FrameCrop]:
    start_t = start_frame / fps
    end_t = end_frame / fps
    raw_shots = detect_shots(work_path, start_time=start_t, end_time=end_t)
    # Clamp shots cleanly to [start_frame, end_frame) and shift to 0-based clip offset.
    shots: list[Shot] = []
    for s in raw_shots:
        sf = max(start_frame, s.start_frame)
        ef = min(end_frame, s.end_frame)
        if ef > sf:
            shots.append(
                Shot(
                    start_frame=sf,
                    end_frame=ef,
                    start_time=round(sf / fps, 3),
                    end_time=round(ef / fps, 3),
                )
            )
    if not shots:
        shots = [Shot(start_frame, end_frame, start_t, end_t)]

    samples, frame_w, frame_h = detect_faces_in_video(
        work_path,
        start_frame=start_frame,
        end_frame=end_frame,
    )
    plans = choose_shot_layouts(shots, samples)
    return smooth_crop_path(plans, frame_w, frame_h, fps=fps)


def render_tracked_vertical(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    crop_mode: CropMode = "auto",
    crop_x: float = 0.5,
    crop_path: Sequence[FrameCrop] | None = None,
    frame_renderer: Callable[[np.ndarray, FrameCrop], np.ndarray] | None = None,
    encoder: str | None = None,
) -> Path:
    """Read frames with OpenCV, crop/blur to 1080x1920, pipe to FFmpeg, add `work.mp4` audio."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cap = cv2.VideoCapture(str(work_path))
    if not cap.isOpened():
        raise RenderError("video_unreadable", "Could not open working video.")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        start_frame = max(0, round(start * fps))
        end_frame = min(total_frames, start_frame + max(1, round(duration * fps)))
        if end_frame <= start_frame or frame_w <= 0 or frame_h <= 0:
            raise RenderError("invalid_range", "Clip range is outside the video.")

        if crop_path is not None:
            crops = list(crop_path)
        else:
            override = plan_crop_override(
                crop_mode,
                start_frame,
                end_frame,
                frame_w,
                frame_h,
                crop_x=crop_x,
            )
            crops = (
                override
                if override is not None
                else _plan_clip_crops(work_path, start_frame, end_frame, fps)
            )
        crop_by_frame = {c.frame_idx: c for c in crops}
        # Support 0-based crop paths passed directly in tests or callers.
        zero_based = bool(crops) and crops[0].frame_idx == 0 and start_frame > 0

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{OUT_W}x{OUT_H}",
            "-r",
            f"{fps:.6f}",
            "-i",
            "pipe:0",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(work_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-fps_mode",
            "cfr",
            "-r",
            "30",
            *video_encode_args(encoder),
            *audio_encode_args(),
            "-shortest",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]

        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        with tempfile.TemporaryFile() as stderr_file:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                shell=False,
            )
            try:
                assert proc.stdin is not None
                for offset in range(end_frame - start_frame):
                    ok, frame = cap.read()
                    if not ok:
                        break
                    key = offset if zero_based else (start_frame + offset)
                    fc = crop_by_frame.get(key)
                    if fc is None:
                        fc = FrameCrop(
                            frame_idx=key,
                            layout="blur",
                            x=0,
                            y=0,
                            w=frame.shape[1],
                            h=frame.shape[0],
                        )
                    if frame_renderer is not None:
                        out_frame = frame_renderer(frame, fc)
                    elif fc.layout == "crop":
                        out_frame = compose_crop_frame(frame, fc)
                    else:
                        out_frame = compose_blur_frame(frame)
                    proc.stdin.write(out_frame.tobytes())
                proc.stdin.close()
                returncode = proc.wait()
            except BrokenPipeError:
                returncode = proc.wait()
            except Exception:
                proc.kill()
                proc.wait()
                raise

            if returncode != 0:
                raise RenderError(
                    "render_failed",
                    "Could not render the face-tracked clip.",
                )

        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        cap.release()

    return output_path


def _face_inside_crop(sample: FaceSample, fc: FrameCrop) -> bool:
    if sample.main_face is None:
        return False
    if fc.layout == "blur":
        return True
    f = sample.main_face
    return (
        f.x >= fc.x
        and f.y >= fc.y
        and (f.x + f.w) <= (fc.x + fc.w)
        and (f.y + f.h) <= (fc.y + fc.h)
    )


def render_debug_video(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> DebugStats:
    """Render original video overlaid with face boxes and the smoothed crop box."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cap = cv2.VideoCapture(str(work_path))
    if not cap.isOpened():
        raise RenderError("video_unreadable", "Could not open working video.")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        start_frame = max(0, round(start * fps))
        end_frame = min(total_frames, start_frame + max(1, round(duration * fps)))
        if end_frame <= start_frame or frame_w <= 0 or frame_h <= 0:
            raise RenderError("invalid_range", "Clip range is outside the video.")

        start_t = start_frame / fps
        end_t = end_frame / fps
        raw_shots = detect_shots(work_path, start_time=start_t, end_time=end_t)
        shots = [
            Shot(
                start_frame=max(start_frame, s.start_frame),
                end_frame=min(end_frame, s.end_frame),
                start_time=round(max(start_frame, s.start_frame) / fps, 3),
                end_time=round(min(end_frame, s.end_frame) / fps, 3),
            )
            for s in raw_shots
            if min(end_frame, s.end_frame) > max(start_frame, s.start_frame)
        ] or [Shot(start_frame, end_frame, start_t, end_t)]

        samples, _, _ = detect_faces_in_video(
            work_path, start_frame=start_frame, end_frame=end_frame
        )
        plans = choose_shot_layouts(shots, samples)
        crops = smooth_crop_path(plans, frame_w, frame_h, fps=fps)
        crop_by_frame = {c.frame_idx: c for c in crops}
        sample_by_frame = {s.frame_idx: s for s in samples}

        main_face_frames = sum(1 for s in samples if s.main_face is not None)
        inside_crop_frames = sum(
            1
            for s in samples
            if s.main_face is not None
            and s.frame_idx in crop_by_frame
            and _face_inside_crop(s, crop_by_frame[s.frame_idx])
        )
        containment = (
            inside_crop_frames / main_face_frames if main_face_frames > 0 else 1.0
        )

        # Ensure even output dimensions for yuv420p.
        out_w = frame_w - (frame_w % 2)
        out_h = frame_h - (frame_h % 2)

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{out_w}x{out_h}",
            "-r",
            f"{fps:.6f}",
            "-i",
            "pipe:0",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(work_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-fps_mode",
            "cfr",
            "-r",
            "30",
            *video_encode_args(encoder),
            *audio_encode_args(),
            "-shortest",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]

        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        last_sample: FaceSample | None = None
        with tempfile.TemporaryFile() as stderr_file:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                shell=False,
            )
            try:
                assert proc.stdin is not None
                for frame_idx in range(start_frame, end_frame):
                    ok, frame = cap.read()
                    if not ok:
                        break
                    if frame_idx in sample_by_frame:
                        last_sample = sample_by_frame[frame_idx]
                    fc = crop_by_frame.get(frame_idx)

                    canvas = frame[:out_h, :out_w].copy()
                    thickness = max(1, out_w // 320)
                    font_scale = max(0.4, out_w / 1100.0)

                    if last_sample is not None:
                        for face in last_sample.faces:
                            is_main = face == last_sample.main_face
                            color = (106, 217, 184) if is_main else (0, 215, 255)
                            p1 = (round(face.x), round(face.y))
                            p2 = (round(face.x + face.w), round(face.y + face.h))
                            cv2.rectangle(canvas, p1, p2, color, thickness)
                            tag = f"{'main' if is_main else 'face'} {face.score:.2f}"
                            cv2.putText(
                                canvas,
                                tag,
                                (p1[0], max(14, p1[1] - 4)),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                font_scale,
                                color,
                                max(1, thickness - 1),
                                cv2.LINE_AA,
                            )

                    if fc is not None and fc.layout == "crop":
                        cv2.rectangle(
                            canvas,
                            (fc.x, fc.y),
                            (fc.x + fc.w - 1, fc.y + fc.h - 1),
                            (200, 184, 50),
                            thickness + 1,
                        )
                        label = f"f{frame_idx} CROP"
                    else:
                        label = f"f{frame_idx} BLUR"

                    cv2.putText(
                        canvas,
                        label,
                        (8, max(20, round(24 * font_scale / 0.5))),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        font_scale,
                        (255, 255, 255),
                        max(1, thickness - 1),
                        cv2.LINE_AA,
                    )
                    proc.stdin.write(canvas.tobytes())
                proc.stdin.close()
                returncode = proc.wait()
            except BrokenPipeError:
                returncode = proc.wait()
            except Exception:
                proc.kill()
                proc.wait()
                raise

            if returncode != 0:
                raise RenderError("render_failed", "Could not render the debug video.")

        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        cap.release()

    return DebugStats(
        output_path=output_path,
        checked_frames=len(samples),
        main_face_frames=main_face_frames,
        inside_crop_frames=inside_crop_frames,
        containment_ratio=round(containment, 4),
    )


def _escape_ffmpeg_filter_value(value: str) -> str:
    """Escape a path for safe use inside an FFmpeg filtergraph option."""
    return (
        value.replace("\\", "/")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace(",", r"\,")
        .replace(";", r"\;")
        .replace("[", r"\[")
        .replace("]", r"\]")
    )


def _rel_or_abs_posix(target: Path, base_dir: Path) -> str:
    try:
        return Path(os.path.relpath(target.resolve(), base_dir.resolve())).as_posix()
    except ValueError:
        return target.resolve().as_posix()


def apply_raw_effects(
    input_path: Path,
    output_path: Path,
    *,
    color_look: ColorLook = "none",
    punch_in: bool = False,
    tighten_ranges: Sequence[tuple[float, float]] | None = None,
    encoder: str | None = None,
) -> Path:
    """Apply optional pause tightening, punch-in zoom, and color look before captions."""
    if not input_path.exists() or not input_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")

    vf_parts: list[str] = []
    af_parts: list[str] = []
    if tighten_ranges:
        expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in tighten_ranges)
        vf_parts.append(f"select='{expr}',setpts=N/FRAME_RATE/TB")
        af_parts.append(f"aselect='{expr}',asetpts=N/SR/TB")
    if punch_in:
        vf_parts.append(PUNCH_IN_FILTER)
    look_filter = COLOR_LOOK_FILTERS.get(color_look, "")
    if look_filter:
        vf_parts.append(look_filter)

    if not vf_parts and not af_parts:
        if input_path.resolve() != output_path.resolve():
            shutil.copy2(input_path, output_path)
        return output_path

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(input_path)]
    if vf_parts:
        cmd.extend(["-vf", ",".join(vf_parts)])
    if af_parts:
        cmd.extend(["-af", ",".join(af_parts), *audio_encode_args()])
    else:
        cmd.extend(["-c:a", "copy"])
    cmd.extend([*video_encode_args(encoder), "-movflags", "+faststart", str(tmp_path)])

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("effects_failed", "Could not apply video effects to this clip.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def burn_in_captions(
    input_path: Path,
    ass_path: Path,
    output_path: Path,
    *,
    fonts_dir: Path = ASSETS_FONTS_DIR,
    encoder: str | None = None,
    progress_bar: bool = False,
    clip_duration: float | None = None,
) -> Path:
    """Burn ASS captions into `input_path`, running FFmpeg inside the clip folder."""
    if not input_path.exists() or not input_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")
    if not ass_path.exists() or not ass_path.is_file():
        raise RenderError("captions_missing", "Caption file was not found.")
    if not fonts_dir.exists() or not fonts_dir.is_dir():
        raise RenderError("fonts_missing", "Caption font folder was not found.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    clip_dir = output_path.parent.resolve()
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    in_arg = _rel_or_abs_posix(input_path, clip_dir)
    ass_arg = _escape_ffmpeg_filter_value(_rel_or_abs_posix(ass_path, clip_dir))
    tmp_arg = tmp_path.name

    temp_fonts_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        try:
            fonts_rel = Path(
                os.path.relpath(fonts_dir.resolve(), clip_dir)
            ).as_posix()
        except ValueError:
            # Cross-drive Windows paths contain a drive colon that breaks libass filter
            # option parsing; stage fonts in a relative temp folder inside `clip_dir`.
            temp_fonts_dir = tempfile.TemporaryDirectory(dir=clip_dir, prefix="_fonts_")
            staged = Path(temp_fonts_dir.name)
            for font_file in fonts_dir.iterdir():
                if font_file.is_file():
                    shutil.copy2(font_file, staged / font_file.name)
            fonts_rel = staged.name

        fonts_arg = _escape_ffmpeg_filter_value(fonts_rel)
        if progress_bar and clip_duration and clip_duration > 0:
            dur = f"{clip_duration:.3f}"
            fc = (
                "color=c=0x6C5CE4:s=1080x14:r=30[bar];"
                f"[0:v]ass={ass_arg}:fontsdir={fonts_arg}[sub];"
                f"[sub][bar]overlay=x='-w+w*t/{dur}':y=H-h:shortest=1[v]"
            )
            filter_args = ["-filter_complex", fc, "-map", "[v]", "-map", "0:a:0?"]
        else:
            filter_args = [
                "-vf",
                f"ass={ass_arg}:fontsdir={fonts_arg}",
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
            ]
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            in_arg,
            *filter_args,
            *video_encode_args(encoder),
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            tmp_arg,
        ]

        result = subprocess.run(
            cmd,
            cwd=str(clip_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("burn_failed", "Could not add captions to this clip.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if temp_fonts_dir is not None:
            temp_fonts_dir.cleanup()

    return output_path


def apply_brand_logo(
    video_path: Path,
    logo_path: Path,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Overlay a user's PNG brand logo in the top-right corner (`E12`)."""
    if not video_path.exists() or not video_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")
    if not logo_path.exists() or not logo_path.is_file():
        if video_path.resolve() != output_path.resolve():
            shutil.copy2(video_path, output_path)
        return output_path

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(logo_path),
        "-filter_complex",
        "[1:v]scale=160:-1[logo];[0:v][logo]overlay=W-w-40:40[v]",
        "-map",
        "[v]",
        "-map",
        "0:a:0?",
        *video_encode_args(encoder),
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("logo_failed", "Could not add the brand logo to this clip.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError("ffmpeg_missing", "Video processing tool (ffmpeg) is not installed.") from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def _run_audio_filter(
    video_path: Path,
    extra_input_args: list[str],
    filter_complex: str,
    output_path: Path,
    error_message: str,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        *extra_input_args,
        "-filter_complex",
        filter_complex,
        "-map",
        "0:v:0",
        "-map",
        "[a]",
        "-c:v",
        "copy",
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("audio_mix_failed", error_message)
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError("ffmpeg_missing", "Video processing tool (ffmpeg) is not installed.") from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def mix_audio_effects(
    video_path: Path,
    output_path: Path,
    *,
    sfx_path: Path | None = None,
    music_path: Path | None = None,
) -> Path:
    """Mix optional opening SFX (`E7`) and ducked background music (`E9`) keeping video intact."""
    if not video_path.exists() or not video_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")

    active_sfx = sfx_path if sfx_path and sfx_path.is_file() else None
    active_music = music_path if music_path and music_path.is_file() else None
    if active_sfx is None and active_music is None:
        if video_path.resolve() != output_path.resolve():
            shutil.copy2(video_path, output_path)
        return output_path

    current = video_path
    intermediate: Path | None = None
    try:
        if active_sfx is not None:
            sfx_out = output_path.with_name(f"{output_path.stem}.sfx_step.mp4") if active_music else output_path
            _run_audio_filter(
                current,
                ["-i", str(active_sfx)],
                "[1:a]adelay=1000:all=1,volume=0.4[fx];[0:a][fx]amix=inputs=2:duration=first:normalize=0[a]",
                sfx_out,
                "Could not mix the sound effect into this clip.",
            )
            current = sfx_out
            if active_music:
                intermediate = sfx_out
        if active_music is not None:
            _run_audio_filter(
                current,
                ["-stream_loop", "-1", "-i", str(active_music)],
                "[0:a]asplit=2[voice][key];[1:a]volume=0.20[bed];"
                "[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[low];"
                "[voice][low]amix=inputs=2:duration=first:normalize=0[a]",
                output_path,
                "Could not mix background music into this clip.",
            )
    finally:
        if intermediate is not None:
            intermediate.unlink(missing_ok=True)
    return output_path


def normalize_loudness(
    video_path: Path,
    output_path: Path,
    *,
    target_i: float = -14.0,
    true_peak: float = -1.5,
    lra: float = 11.0,
) -> Path:
    """Normalize audio loudness (`L1`) after any music mix, keeping the video stream untouched."""
    if not video_path.exists() or not video_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-af",
        f"loudnorm=I={target_i}:TP={true_peak}:LRA={lra}",
        "-ar",
        "48000",
        "-c:v",
        "copy",
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError(
                "loudnorm_failed",
                "Could not even out the loudness for this clip.",
            )
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def denoise_audio(video_path: Path, output_path: Path) -> Path:
    """Clean steady background noise (`L2`) before loudness normalization."""
    if not video_path.exists() or not video_path.is_file():
        raise RenderError("video_missing", "Clip video file was not found.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-af",
        "highpass=f=80,afftdn=nf=-25",
        "-c:v",
        "copy",
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("denoise_failed", "Could not clean noise from this clip.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def _find_two_speaker_boxes(
    work_path: Path,
    start: float,
    end: float,
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    """Detect two horizontally separated speakers and return `(x, y, w, h)` crop boxes."""
    cap = cv2.VideoCapture(str(work_path))
    if not cap.isOpened():
        return None
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    if frame_w < 320 or frame_h < 180:
        return None
    start_f = max(0, round(start * fps))
    end_f = min(total, max(start_f + 1, round(end * fps)))
    samples, _w, _h = detect_faces_in_video(work_path, start_frame=start_f, end_frame=end_f)
    centers_left: list[tuple[float, float]] = []
    centers_right: list[tuple[float, float]] = []
    for sample in samples:
        if len(sample.faces) < 2:
            continue
        top_two = sorted(sample.faces, key=lambda f: f.area, reverse=True)[:2]
        left_f, right_f = sorted(top_two, key=lambda f: f.center_x)
        if right_f.center_x - left_f.center_x < frame_w * 0.15:
            continue
        centers_left.append((left_f.center_x, left_f.y + left_f.h / 2.0))
        centers_right.append((right_f.center_x, right_f.y + right_f.h / 2.0))
    if not centers_left or not centers_right:
        return None

    crop_w = min(frame_w // 2, round(frame_h * (1080 / 960)))
    crop_h = min(frame_h, round(crop_w * (960 / 1080)))
    crop_w = max(2, crop_w - (crop_w % 2))
    crop_h = max(2, crop_h - (crop_h % 2))

    def _box(pts: list[tuple[float, float]]) -> tuple[int, int, int, int]:
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        x = max(0, min(frame_w - crop_w, round(cx - crop_w / 2.0)))
        y = max(0, min(frame_h - crop_h, round(cy - crop_h / 2.0)))
        return x, y, crop_w, crop_h

    return _box(centers_left), _box(centers_right)


def render_dual_speaker_vertical(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Stack two detected speakers into 1080x1920 (`L4`), falling back to `auto` if <2 faces."""
    boxes = _find_two_speaker_boxes(work_path, start, end)
    if boxes is None:
        return render_tracked_vertical(
            work_path, start, end, output_path, crop_mode="auto", encoder=encoder
        )
    (x1, y1, w1, h1), (x2, y2, w2, h2) = boxes
    duration = max(0.1, end - start)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    fc = (
        f"[0:v]split=2[a][b];"
        f"[a]crop={w1}:{h1}:{x1}:{y1},scale=1080:960,setsar=1[top];"
        f"[b]crop={w2}:{h2}:{x2}:{y2},scale=1080:960,setsar=1[bottom];"
        "[top][bottom]vstack[v]"
    )
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(work_path),
        "-filter_complex",
        fc,
        "-map",
        "[v]",
        "-map",
        "0:a:0?",
        "-fps_mode",
        "cfr",
        "-r",
        "30",
        *video_encode_args(encoder),
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("dual_render_failed", "Could not render the two-speaker layout.")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def render_aspect_export(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    aspect: Literal["1:1", "16:9"],
    *,
    encoder: str | None = None,
) -> Path:
    """Cut a square (`1080x1080`) or wide (`1920x1080`) copy directly from `work.mp4` (`L5`)."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    duration = max(0.1, end - start)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    if aspect == "1:1":
        square_filter = (
            "[0:v]split[bg][fg];"
            "[bg]scale=1080:1080:force_original_aspect_ratio=increase,"
            "crop=1080:1080,boxblur=24:2[b];"
            "[fg]scale=1080:1080:force_original_aspect_ratio=decrease[f];"
            "[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1[v]"
        )
        filter_args = [
            "-filter_complex",
            square_filter,
            "-map",
            "[v]",
            "-map",
            "0:a:0?",
        ]
    else:
        wide_filter = (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1"
        )
        filter_args = [
            "-vf",
            wide_filter,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
        ]
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(work_path),
        *filter_args,
        "-fps_mode",
        "cfr",
        "-r",
        "30",
        *video_encode_args(encoder),
        *audio_encode_args(),
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RenderError("aspect_export_failed", f"Could not export {aspect} video.")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path
