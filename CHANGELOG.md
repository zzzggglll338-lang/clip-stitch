# Changelog

All notable changes to this project will be documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2027-01-01

### Added

- `clip-stitch tail-frame`: extract the tail frame (or a frame at
  `--at`) as an image, for the next segment's first-frame reference.
- `clip-stitch stitch`: dissolve-stitch clips in order with xfade
  (default 0.7s, `--transition 0` for hard cuts) and matching audio
  acrossfades; resolution/fps are unified first, silent segments get
  generated silence, and per-clip plus total durations are reported.
- `clip-stitch interp`: minterpolate to a target frame rate (default
  120fps, parameters adjustable), preserving the original audio, with
  an up-front speed warning and rough time estimate.
- `clip-stitch burn-subs`: burn ASS/SRT subtitles into the video,
  pairing with anisub-sync bilingual output.
- `clip-stitch probe`: duration, resolution, fps and audio streams
  for delivery checks, as text or JSON.
- `--dry-run` on every subcommand: print the ffmpeg command without
  executing it, no ffmpeg installation required.
- Standard-library-only core; ffmpeg/ffprobe are external tools with
  path detection and friendly errors. Pure command-building logic is
  unit-tested without ffmpeg; integration tests skip when it is absent.
