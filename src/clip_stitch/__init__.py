"""clip-stitch: segmented-video workflow tools wrapping ffmpeg."""

from .core import (
    ClipInfo,
    ToolNotFoundError,
    build_burn_subs_command,
    build_interp_command,
    build_probe_command,
    build_stitch_command,
    build_tail_frame_command,
    find_tool,
    format_duration,
    parse_ffprobe_json,
    probe_clip,
    stitch_offsets,
    stitch_total_duration,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ClipInfo",
    "ToolNotFoundError",
    "build_burn_subs_command",
    "build_interp_command",
    "build_probe_command",
    "build_stitch_command",
    "build_tail_frame_command",
    "find_tool",
    "format_duration",
    "parse_ffprobe_json",
    "probe_clip",
    "stitch_offsets",
    "stitch_total_duration",
]
