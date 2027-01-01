"""Command-line interface for clip-stitch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import (
    DEFAULT_TRANSITION,
    ToolNotFoundError,
    build_burn_subs_command,
    build_interp_command,
    build_probe_command,
    build_stitch_command,
    build_tail_frame_command,
    find_tool,
    format_duration,
    interp_time_hint,
    probe_clip,
    run_command,
    stitch_total_duration,
)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print the ffmpeg command without executing it",
    )
    parser.add_argument("--ffmpeg", default=None, help="path to ffmpeg")
    parser.add_argument("--ffprobe", default=None, help="path to ffprobe")


def _ffmpeg(args: argparse.Namespace) -> str:
    # Dry runs print the command as it would run; they must work even
    # on a machine without ffmpeg installed.
    if args.dry_run:
        return args.ffmpeg or "ffmpeg"
    return find_tool("ffmpeg", args.ffmpeg)


def _check_inputs(paths: list[str], dry_run: bool) -> None:
    if dry_run:
        return
    for path in paths:
        if not Path(path).exists():
            raise FileNotFoundError(f"input not found: {path}")


def cmd_tail_frame(args: argparse.Namespace) -> int:
    _check_inputs([args.input], args.dry_run)
    duration = args.duration
    if args.at is None and duration is None:
        if args.dry_run:
            raise ValueError(
                "dry run without --at needs --duration SECONDS so the "
                "tail seek can be computed without ffprobe"
            )
        duration = probe_clip(args.input, ffprobe=args.ffprobe).duration
    command = build_tail_frame_command(
        args.input, args.output,
        at=args.at, duration=duration, from_end=args.from_end,
        quality=args.quality, ffmpeg=_ffmpeg(args),
    )
    return run_command(command, dry_run=args.dry_run)


def cmd_stitch(args: argparse.Namespace) -> int:
    _check_inputs(args.inputs, args.dry_run)
    if args.durations:
        durations = [float(part) for part in args.durations.split(",") if part.strip()]
        if len(durations) != len(args.inputs):
            raise ValueError("--durations must list one duration per input clip")
        has_audio = [not args.no_audio] * len(args.inputs)
        width, height, fps = args.width or 1280, args.height or 720, args.fps or 30.0
    else:
        if args.dry_run:
            raise ValueError(
                "dry run needs --durations 5,4,6 (one per clip) so the "
                "xfade offsets can be computed without ffprobe"
            )
        infos = [probe_clip(path, ffprobe=args.ffprobe) for path in args.inputs]
        durations = [info.duration for info in infos]
        has_audio = [info.has_audio and not args.no_audio for info in infos]
        width = args.width or infos[0].width or 1280
        height = args.height or infos[0].height or 720
        fps = args.fps or infos[0].fps or 30.0
    for path, duration in zip(args.inputs, durations):
        print(f"{path}: {format_duration(duration)} ({duration:.2f}s)")
    total = stitch_total_duration(durations, args.transition)
    print(
        f"transition {args.transition:g}s x {len(durations) - 1}, "
        f"total {format_duration(total)} ({total:.2f}s), "
        f"output {width}x{height} @ {fps:g}fps"
    )
    command = build_stitch_command(
        args.inputs, args.output,
        durations=durations, transition=args.transition,
        width=width, height=height, fps=fps, has_audio=has_audio,
        crf=args.crf, preset=args.preset, ffmpeg=_ffmpeg(args),
    )
    return run_command(command, dry_run=args.dry_run)


def cmd_interp(args: argparse.Namespace) -> int:
    _check_inputs([args.input], args.dry_run)
    duration, width, height = None, 0, 0
    if not args.dry_run:
        info = probe_clip(args.input, ffprobe=args.ffprobe)
        duration, width, height = info.duration, info.width, info.height
        print(
            f"{args.input}: {format_duration(duration)}, {width}x{height}, "
            f"{info.fps:g}fps -> {args.fps:g}fps, audio streams: {info.audio_streams}"
        )
    command = build_interp_command(
        args.input, args.output,
        fps=args.fps, mi_mode=args.mi_mode, mc_mode=args.mc_mode,
        me_mode=args.me_mode, vsbmc=args.vsbmc, audio=args.audio,
        crf=args.crf, preset=args.preset, ffmpeg=_ffmpeg(args),
    )
    return run_command(
        command, dry_run=args.dry_run,
        note=interp_time_hint(duration, width, height, args.fps),
    )


def cmd_burn_subs(args: argparse.Namespace) -> int:
    _check_inputs([args.input, args.subtitles], args.dry_run)
    command = build_burn_subs_command(
        args.input, args.subtitles, args.output,
        font_name=args.font_name, font_size=args.font_size,
        crf=args.crf, preset=args.preset, ffmpeg=_ffmpeg(args),
    )
    return run_command(command, dry_run=args.dry_run)


def cmd_probe(args: argparse.Namespace) -> int:
    if args.dry_run:
        command = build_probe_command(args.input, ffprobe=args.ffprobe or "ffprobe")
        return run_command(command, dry_run=True)
    _check_inputs([args.input], False)
    info = probe_clip(args.input, ffprobe=args.ffprobe)
    if args.json:
        print(json.dumps(info.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"{args.input}")
        print(f"  duration: {format_duration(info.duration)} ({info.duration:.2f}s)")
        print(f"  video:    {info.width}x{info.height} @ {info.fps:g}fps ({info.video_codec or 'none'})")
        codecs = ", ".join(info.audio_codecs) or "none"
        print(f"  audio:    {info.audio_streams} stream(s) ({codecs})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clip-stitch",
        description="Segmented-video workflow tools: tail-frame extraction, "
        "dissolve stitching, frame interpolation, subtitle burn-in, probing. "
        "Wraps ffmpeg; every command supports --dry-run.",
    )
    parser.add_argument("--version", action="version", version=f"clip-stitch {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tail = sub.add_parser(
        "tail-frame",
        help="extract the tail frame (or a frame at --at) as an image, "
        "for the next segment's first-frame reference",
    )
    p_tail.add_argument("input", help="input video")
    p_tail.add_argument("-o", "--output", required=True, help="output image (.png/.jpg)")
    p_tail.add_argument("--at", type=float, default=None, help="extract at this second instead of the tail")
    p_tail.add_argument("--from-end", type=float, default=0.1, help="seconds before the end (default 0.1)")
    p_tail.add_argument("--duration", type=float, default=None, help="clip duration, for dry runs without ffprobe")
    p_tail.add_argument("--quality", type=int, default=2, help="JPEG quality 2-31, lower is better (default 2)")
    _add_common(p_tail)
    p_tail.set_defaults(func=cmd_tail_frame)

    p_stitch = sub.add_parser(
        "stitch",
        help="dissolve-stitch clips in order (xfade + acrossfade), "
        "unifying resolution and frame rate first",
    )
    p_stitch.add_argument("inputs", nargs="+", help="input clips, in order")
    p_stitch.add_argument("-o", "--output", required=True, help="output video (.mp4)")
    p_stitch.add_argument("--transition", type=float, default=DEFAULT_TRANSITION,
                          help="dissolve seconds between clips (default 0.7, 0 = hard cut)")
    p_stitch.add_argument("--width", type=int, default=None, help="output width (default: first clip)")
    p_stitch.add_argument("--height", type=int, default=None, help="output height (default: first clip)")
    p_stitch.add_argument("--fps", type=float, default=None, help="output fps (default: first clip)")
    p_stitch.add_argument("--durations", default=None,
                          help="comma-separated clip durations, for dry runs without ffprobe")
    p_stitch.add_argument("--no-audio", action="store_true", help="drop audio from the output")
    p_stitch.add_argument("--crf", type=int, default=18, help="x264 CRF (default 18)")
    p_stitch.add_argument("--preset", default="medium", help="x264 preset (default medium)")
    _add_common(p_stitch)
    p_stitch.set_defaults(func=cmd_stitch)

    p_interp = sub.add_parser(
        "interp",
        help="interpolate to a target frame rate with minterpolate (slow; see --dry-run)",
    )
    p_interp.add_argument("input", help="input video")
    p_interp.add_argument("-o", "--output", required=True, help="output video (.mp4)")
    p_interp.add_argument("--fps", type=float, default=120.0, help="target fps (default 120)")
    p_interp.add_argument("--mi-mode", default="mci", help="minterpolate mi_mode (default mci)")
    p_interp.add_argument("--mc-mode", default="aobmc", help="minterpolate mc_mode (default aobmc)")
    p_interp.add_argument("--me-mode", default="bidir", help="minterpolate me_mode (default bidir)")
    p_interp.add_argument("--vsbmc", type=int, default=1, help="minterpolate vsbmc (default 1)")
    p_interp.add_argument("--audio", choices=("copy", "aac", "none"), default="copy",
                          help="audio handling (default copy: keep the original sound)")
    p_interp.add_argument("--crf", type=int, default=18, help="x264 CRF (default 18)")
    p_interp.add_argument("--preset", default="medium", help="x264 preset (default medium)")
    _add_common(p_interp)
    p_interp.set_defaults(func=cmd_interp)

    p_burn = sub.add_parser(
        "burn-subs",
        help="burn ASS/SRT subtitles into the video (pairs with anisub-sync output)",
    )
    p_burn.add_argument("input", help="input video")
    p_burn.add_argument("subtitles", help="subtitle file (.ass/.srt)")
    p_burn.add_argument("-o", "--output", required=True, help="output video (.mp4)")
    p_burn.add_argument("--font-name", default=None, help="force subtitle font name")
    p_burn.add_argument("--font-size", type=int, default=None, help="force subtitle font size")
    p_burn.add_argument("--crf", type=int, default=18, help="x264 CRF (default 18)")
    p_burn.add_argument("--preset", default="medium", help="x264 preset (default medium)")
    _add_common(p_burn)
    p_burn.set_defaults(func=cmd_burn_subs)

    p_probe = sub.add_parser(
        "probe",
        help="show duration, resolution, fps and audio streams (delivery check)",
    )
    p_probe.add_argument("input", help="input video")
    p_probe.add_argument("--json", action="store_true", help="print JSON instead of text")
    _add_common(p_probe)
    p_probe.set_defaults(func=cmd_probe)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, RuntimeError, ToolNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
