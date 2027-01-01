"""Core logic for clip-stitch.

Everything here uses only the Python standard library.  ffmpeg/ffprobe are
external tools: this module builds their command lines (pure, testable
logic) and only runs them when asked.

The tool was born from a segmented video-generation workflow: generate a
clip, take its tail frame as the next segment's first-frame reference,
dissolve-stitch the segments together (about 0.7s), interpolate locally
to a high frame rate, and burn bilingual subtitles in.  ``probe`` is the
delivery check: duration, resolution, frame rate and audio streams.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

__all__ = [
    "ClipInfo",
    "ToolNotFoundError",
    "find_tool",
    "parse_ffprobe_json",
    "probe_clip",
    "format_duration",
    "stitch_offsets",
    "stitch_total_duration",
    "escape_filter_path",
    "build_tail_frame_command",
    "build_stitch_command",
    "build_interp_command",
    "build_burn_subs_command",
    "build_probe_command",
    "interp_time_hint",
    "run_command",
]

DEFAULT_TRANSITION = 0.7  # seconds of dissolve between segments


class ToolNotFoundError(RuntimeError):
    """Raised when ffmpeg/ffprobe cannot be found."""


def find_tool(name: str, explicit: str | None = None) -> str:
    """Return the path to *name* (ffmpeg/ffprobe) or raise a friendly error."""
    candidate = explicit or shutil.which(name)
    if candidate and (Path(candidate).exists() or shutil.which(candidate)):
        return candidate
    raise ToolNotFoundError(
        f"{name} not found. clip-stitch needs ffmpeg (which provides "
        f"ffmpeg and ffprobe) installed and on your PATH, or pass "
        f"--{name} /path/to/{name}. "
        f"Install: https://ffmpeg.org/download.html"
    )


@dataclass
class ClipInfo:
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str = ""
    audio_streams: int = 0
    audio_codecs: list[str] = field(default_factory=list)

    @property
    def has_audio(self) -> bool:
        return self.audio_streams > 0

    def as_dict(self) -> dict:
        return {
            "duration": round(self.duration, 3),
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 3),
            "video_codec": self.video_codec,
            "audio_streams": self.audio_streams,
            "audio_codecs": self.audio_codecs,
        }


def _parse_fps(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        return float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        try:
            return float(value)
        except ValueError:
            return 0.0


def parse_ffprobe_json(data: dict) -> ClipInfo:
    """Parse ffprobe ``-show_streams -show_format -of json`` output."""
    info = ClipInfo()
    fmt = data.get("format") or {}
    try:
        info.duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        info.duration = 0.0
    for stream in data.get("streams") or []:
        kind = stream.get("codec_type")
        if kind == "video" and not info.video_codec:
            info.video_codec = stream.get("codec_name") or ""
            info.width = int(stream.get("width") or 0)
            info.height = int(stream.get("height") or 0)
            info.fps = _parse_fps(stream.get("avg_frame_rate")) or _parse_fps(
                stream.get("r_frame_rate")
            )
            if not info.duration:
                try:
                    info.duration = float(stream.get("duration") or 0.0)
                except (TypeError, ValueError):
                    pass
        elif kind == "audio":
            info.audio_streams += 1
            if stream.get("codec_name"):
                info.audio_codecs.append(stream["codec_name"])
    return info


def build_probe_command(input_path: str, *, ffprobe: str = "ffprobe") -> list[str]:
    return [
        ffprobe, "-v", "error",
        "-show_streams", "-show_format",
        "-of", "json",
        str(input_path),
    ]


def probe_clip(input_path: str, *, ffprobe: str | None = None) -> ClipInfo:
    tool = find_tool("ffprobe", ffprobe)
    result = subprocess.run(
        build_probe_command(input_path, ffprobe=tool),
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {input_path}: {result.stderr.strip() or 'unknown error'}"
        )
    return parse_ffprobe_json(json.loads(result.stdout))


def format_duration(seconds: float) -> str:
    seconds = max(0.0, seconds)
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:05.2f}"
    return f"{int(minutes)}:{secs:05.2f}"


# ---------------------------------------------------------------------------
# Stitch timing (pure logic)
# ---------------------------------------------------------------------------


def _validate_durations(durations: list[float], transition: float) -> None:
    if len(durations) < 2:
        raise ValueError("stitch needs at least two clips")
    if any(d <= 0 for d in durations):
        raise ValueError(f"clip durations must be positive, got {durations}")
    if transition < 0:
        raise ValueError("transition must not be negative")
    if transition >= min(durations):
        raise ValueError(
            f"transition ({transition}s) must be shorter than the shortest "
            f"clip ({min(durations)}s); lower --transition or use longer clips"
        )


def stitch_offsets(durations: list[float], transition: float = DEFAULT_TRANSITION) -> list[float]:
    """xfade offsets for joining clips 1..n-1 onto the accumulated output."""
    _validate_durations(durations, transition)
    offsets: list[float] = []
    accumulated = durations[0]
    for duration in durations[1:]:
        offsets.append(accumulated - transition)
        accumulated += duration - transition
    return offsets


def stitch_total_duration(
    durations: list[float], transition: float = DEFAULT_TRANSITION
) -> float:
    _validate_durations(durations, transition)
    return sum(durations) - transition * (len(durations) - 1)


# ---------------------------------------------------------------------------
# Command builders (pure logic; nothing runs here)
# ---------------------------------------------------------------------------


def escape_filter_path(path: str) -> str:
    """Escape a path for use inside an ffmpeg filter argument."""
    return (
        str(path)
        .replace("\\", "/")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def build_tail_frame_command(
    input_path: str,
    output_path: str,
    *,
    at: float | None = None,
    duration: float | None = None,
    from_end: float = 0.1,
    quality: int = 2,
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Extract one frame: at *at* seconds, or *from_end* before the tail."""
    if at is not None:
        seek = max(0.0, at)
    elif duration is not None:
        seek = max(0.0, duration - max(0.0, from_end))
    else:
        raise ValueError(
            "tail-frame needs either --at SECONDS or a probed duration; "
            "pass --duration for a dry run without ffprobe"
        )
    return [
        ffmpeg, "-y",
        "-ss", f"{seek:.3f}",
        "-i", str(input_path),
        "-frames:v", "1",
        "-q:v", str(quality),
        str(output_path),
    ]


def build_stitch_command(
    inputs: list[str],
    output_path: str,
    *,
    durations: list[float],
    transition: float = DEFAULT_TRANSITION,
    width: int = 1280,
    height: int = 720,
    fps: float = 30.0,
    has_audio: list[bool] | None = None,
    crf: int = 18,
    preset: str = "medium",
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Dissolve-stitch clips in order, unifying size/fps first.

    Video: scale + fps + format per clip, then an xfade chain (concat
    when *transition* is 0).  Audio: acrossfade chain; clips without
    audio get generated silence so the mix never drops a segment's
    sound.  When no clip has audio, the output is silent.
    """
    if len(inputs) != len(durations):
        raise ValueError("inputs and durations must have the same length")
    _validate_durations(durations, transition)
    if has_audio is None:
        has_audio = [True] * len(inputs)
    if len(has_audio) != len(inputs):
        raise ValueError("has_audio must match inputs in length")
    any_audio = any(has_audio)

    cmd: list[str] = [ffmpeg, "-y"]
    for path in inputs:
        cmd += ["-i", str(path)]
    silence_index: dict[int, int] = {}
    if any_audio:
        for i, present in enumerate(has_audio):
            if not present:
                silence_index[i] = len(inputs) + len(silence_index)
                cmd += [
                    "-f", "lavfi",
                    "-t", f"{durations[i]:.3f}",
                    "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                ]

    filters: list[str] = []
    for i in range(len(inputs)):
        filters.append(
            f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            f"fps={fps:g},format=yuv420p[v{i}]"
        )
        if any_audio:
            source = i if has_audio[i] else silence_index[i]
            filters.append(f"[{source}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")

    if transition == 0:
        pairs = "".join(f"[v{i}]" + (f"[a{i}]" if any_audio else "") for i in range(len(inputs)))
        filters.append(
            f"{pairs}concat=n={len(inputs)}:v=1:a={1 if any_audio else 0}"
            + ("[vout][aout]" if any_audio else "[vout]")
        )
    else:
        offsets = stitch_offsets(durations, transition)
        current_v = "[v0]"
        for i in range(1, len(inputs)):
            label = "[vout]" if i == len(inputs) - 1 else f"[vx{i}]"
            filters.append(
                f"{current_v}[v{i}]xfade=transition=fade:"
                f"duration={transition:g}:offset={offsets[i - 1]:.3f}{label}"
            )
            current_v = label
        if any_audio:
            current_a = "[a0]"
            for i in range(1, len(inputs)):
                label = "[aout]" if i == len(inputs) - 1 else f"[ax{i}]"
                filters.append(
                    f"{current_a}[a{i}]acrossfade=d={transition:g}{label}"
                )
                current_a = label

    cmd += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
    if any_audio:
        cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
    cmd += [
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
        "-r", f"{fps:g}",
    ]
    if str(output_path).lower().endswith(".mp4"):
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(output_path))
    return cmd


def interp_time_hint(
    duration: float | None = None,
    width: int = 0,
    height: int = 0,
    target_fps: float = 120.0,
) -> str:
    """A rough, honest warning about local interpolation speed."""
    base = (
        "note: local minterpolate is slow (order of 6+ minutes for "
        "10s of 720p to 120fps on a typical CPU); use --dry-run to "
        "preview the command first"
    )
    if duration:
        pixels = max(width * height, 1280 * 720)
        # ~0.65 min per second of 720p at 120fps, scaled by pixels/fps.
        minutes = duration * 0.65 * (pixels / (1280 * 720)) * (target_fps / 120.0)
        return f"{base}; rough estimate for this clip: ~{minutes:.1f} min"
    return base


def build_interp_command(
    input_path: str,
    output_path: str,
    *,
    fps: float = 120.0,
    mi_mode: str = "mci",
    mc_mode: str = "aobmc",
    me_mode: str = "bidir",
    vsbmc: int = 1,
    audio: str = "copy",
    crf: int = 18,
    preset: str = "medium",
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Interpolate to *fps* with minterpolate, preserving the audio."""
    if fps <= 0:
        raise ValueError("target fps must be positive")
    if audio not in ("copy", "aac", "none"):
        raise ValueError("audio must be one of: copy, aac, none")
    vf = (
        f"minterpolate=fps={fps:g}:mi_mode={mi_mode}:mc_mode={mc_mode}:"
        f"me_mode={me_mode}:vsbmc={vsbmc}"
    )
    cmd = [
        ffmpeg, "-y", "-i", str(input_path),
        "-filter:v", vf,
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
    ]
    if audio == "copy":
        cmd += ["-c:a", "copy"]
    elif audio == "aac":
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-an"]
    if str(output_path).lower().endswith(".mp4"):
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(output_path))
    return cmd


def build_burn_subs_command(
    input_path: str,
    subtitle_path: str,
    output_path: str,
    *,
    font_name: str | None = None,
    font_size: int | None = None,
    crf: int = 18,
    preset: str = "medium",
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Burn ASS/SRT subtitles into the video, preserving the audio."""
    vf = f"subtitles='{escape_filter_path(subtitle_path)}'"
    style: list[str] = []
    if font_name:
        style.append(f"FontName={font_name}")
    if font_size:
        style.append(f"FontSize={font_size}")
    if style:
        vf += ":force_style='" + ",".join(style) + "'"
    cmd = [
        ffmpeg, "-y", "-i", str(input_path),
        "-filter:v", vf,
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
        "-c:a", "copy",
    ]
    if str(output_path).lower().endswith(".mp4"):
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(output_path))
    return cmd


def run_command(
    command: list[str],
    *,
    dry_run: bool = False,
    note: str | None = None,
) -> int:
    """Print the command; run it unless *dry_run*.

    ffmpeg's own progress goes to stderr, so long tasks are never
    silently stuck.  Returns the process exit code (0 for dry runs).
    """
    print("+ " + shlex.join(command))
    if note:
        print(note)
    if dry_run:
        print("(dry run: nothing executed)")
        return 0
    tool = command[0]
    find_tool(Path(tool).name, tool if "/" in tool else None)
    result = subprocess.run(command)
    return result.returncode
