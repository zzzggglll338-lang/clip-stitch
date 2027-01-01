import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clip_stitch.core import (  # noqa: E402
    ToolNotFoundError,
    build_burn_subs_command,
    build_interp_command,
    build_probe_command,
    build_stitch_command,
    build_tail_frame_command,
    escape_filter_path,
    find_tool,
    format_duration,
    interp_time_hint,
    parse_ffprobe_json,
    probe_clip,
    stitch_offsets,
    stitch_total_duration,
)

ROOT = Path(__file__).resolve().parents[1]
HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def joined(command: list[str]) -> str:
    return " ".join(command)


class TestStitchTiming(unittest.TestCase):
    def test_offsets_and_total(self):
        durations = [5.0, 4.0, 6.0]
        offsets = stitch_offsets(durations, 0.7)
        self.assertEqual(len(offsets), 2)
        self.assertAlmostEqual(offsets[0], 4.3)
        self.assertAlmostEqual(offsets[1], 7.6)
        self.assertAlmostEqual(stitch_total_duration(durations, 0.7), 13.6)

    def test_zero_transition_is_plain_sum(self):
        self.assertAlmostEqual(stitch_total_duration([3.0, 2.0], 0.0), 5.0)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            stitch_total_duration([5.0], 0.7)
        with self.assertRaises(ValueError):
            stitch_offsets([0.5, 4.0], 0.7)
        with self.assertRaises(ValueError):
            stitch_offsets([5.0, -1.0], 0.7)


class TestCommandBuilders(unittest.TestCase):
    def test_tail_frame_from_tail_and_at(self):
        cmd = build_tail_frame_command("in.mp4", "tail.png", duration=10.0, from_end=0.1)
        self.assertIn("-ss", cmd)
        self.assertIn("9.900", cmd)
        self.assertIn("tail.png", cmd)
        cmd = build_tail_frame_command("in.mp4", "f.jpg", at=2.5)
        self.assertIn("2.500", cmd)
        with self.assertRaises(ValueError):
            build_tail_frame_command("in.mp4", "f.jpg")

    def test_stitch_xfade_acrossfade_and_unify(self):
        cmd = build_stitch_command(
            ["a.mp4", "b.mp4", "c.mp4"], "out.mp4",
            durations=[5.0, 4.0, 6.0], transition=0.7,
            width=1280, height=720, fps=30,
            has_audio=[True, True, True],
        )
        text = joined(cmd)
        self.assertIn("scale=1280:720", text)
        self.assertIn("fps=30", text)
        self.assertIn("xfade=transition=fade:duration=0.7:offset=4.300", text)
        self.assertIn("offset=7.600", text)
        self.assertEqual(text.count("acrossfade"), 2)
        self.assertIn("[vout]", cmd)
        self.assertIn("[aout]", cmd)
        self.assertIn("+faststart", cmd)

    def test_stitch_missing_audio_gets_silence(self):
        cmd = build_stitch_command(
            ["a.mp4", "b.mp4"], "out.mp4",
            durations=[5.0, 4.0], has_audio=[True, False],
        )
        text = joined(cmd)
        self.assertIn("anullsrc", text)
        self.assertIn("acrossfade", text)

    def test_stitch_no_audio_anywhere_is_silent(self):
        cmd = build_stitch_command(
            ["a.mp4", "b.mp4"], "out.mp4",
            durations=[5.0, 4.0], has_audio=[False, False],
        )
        text = joined(cmd)
        self.assertNotIn("acrossfade", text)
        self.assertNotIn("[aout]", cmd)

    def test_stitch_zero_transition_uses_concat(self):
        cmd = build_stitch_command(
            ["a.mp4", "b.mp4"], "out.mp4",
            durations=[5.0, 4.0], transition=0.0,
        )
        text = joined(cmd)
        self.assertIn("concat=n=2:v=1:a=1", text)
        self.assertNotIn("xfade", text)

    def test_interp_preserves_audio_by_default(self):
        cmd = build_interp_command("in.mp4", "out.mp4", fps=120)
        text = joined(cmd)
        self.assertIn("minterpolate=fps=120:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1", text)
        self.assertIn("-c:a copy", text)
        self.assertNotIn("-an", cmd)
        with self.assertRaises(ValueError):
            build_interp_command("in.mp4", "out.mp4", fps=0)

    def test_burn_subs_escapes_path(self):
        cmd = build_burn_subs_command("in.mp4", r"C:\subs\my file.ass", "out.mp4")
        text = joined(cmd)
        self.assertIn(r"subtitles='C\:/subs/my file.ass'", text)
        self.assertIn("-c:a copy", text)
        self.assertEqual(escape_filter_path("a:b'c"), r"a\:b\'c")

    def test_probe_command_and_parse(self):
        cmd = build_probe_command("in.mp4")
        self.assertEqual(cmd[0], "ffprobe")
        self.assertIn("json", cmd)
        info = parse_ffprobe_json({
            "format": {"duration": "12.5"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1280,
                 "height": 720, "avg_frame_rate": "30000/1001"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        })
        self.assertAlmostEqual(info.duration, 12.5)
        self.assertEqual((info.width, info.height), (1280, 720))
        self.assertAlmostEqual(info.fps, 29.97, places=2)
        self.assertTrue(info.has_audio)
        self.assertEqual(info.audio_codecs, ["aac"])

    def test_format_duration_and_hint(self):
        self.assertEqual(format_duration(65.5), "1:05.50")
        self.assertEqual(format_duration(3661.0), "1:01:01.00")
        self.assertIn("slow", interp_time_hint())
        self.assertIn("rough estimate", interp_time_hint(10.0, 1280, 720, 120))

    def test_missing_tool_message_is_friendly(self):
        with self.assertRaises(ToolNotFoundError) as ctx:
            find_tool("ffmpeg", "/nonexistent/ffmpeg")
        self.assertIn("not found", str(ctx.exception))


class TestCliDryRun(unittest.TestCase):
    def run_cli(self, *argv: str) -> subprocess.CompletedProcess:
        env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin:/usr/local/bin"}
        return subprocess.run(
            [sys.executable, "-m", "clip_stitch", *argv],
            capture_output=True, text=True, env=env, cwd=ROOT,
        )

    def test_stitch_dry_run_needs_no_ffmpeg_or_files(self):
        result = self.run_cli(
            "stitch", "a.mp4", "b.mp4", "-o", "out.mp4",
            "--durations", "5,4", "--dry-run",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("xfade", result.stdout)
        self.assertIn("dry run", result.stdout)
        self.assertIn("total 0:08.30", result.stdout)

    def test_interp_and_tail_and_probe_dry_run(self):
        result = self.run_cli("interp", "in.mp4", "-o", "out.mp4", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("minterpolate=fps=120", result.stdout)
        self.assertIn("slow", result.stdout)

        result = self.run_cli(
            "tail-frame", "in.mp4", "-o", "tail.png",
            "--duration", "10", "--dry-run",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("9.900", result.stdout)

        result = self.run_cli("probe", "in.mp4", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ffprobe", result.stdout)

        result = self.run_cli(
            "burn-subs", "in.mp4", "subs.ass", "-o", "out.mp4", "--dry-run",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("subtitles=", result.stdout)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe not installed")
class TestFfmpegIntegration(unittest.TestCase):
    def make_clip(self, path: Path, seconds: float, freq: int, size: str = "160x90") -> None:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:duration={seconds}",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", str(path),
            ],
            check=True, capture_output=True, text=True,
        )

    def test_probe_tail_stitch_burn_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
            self.make_clip(a, 2.0, 440)
            self.make_clip(b, 2.0, 660, size="128x72")

            info = probe_clip(str(a))
            self.assertEqual((info.width, info.height), (160, 90))
            self.assertTrue(info.has_audio)
            self.assertAlmostEqual(info.duration, 2.0, delta=0.2)

            tail = tmp_path / "tail.png"
            result = subprocess.run(
                [sys.executable, "-m", "clip_stitch", "tail-frame", str(a),
                 "-o", str(tail)],
                capture_output=True, text=True,
                env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(tail.exists() and tail.stat().st_size > 0)

            out = tmp_path / "out.mp4"
            result = subprocess.run(
                [sys.executable, "-m", "clip_stitch", "stitch", str(a), str(b),
                 "-o", str(out), "--transition", "0.5"],
                capture_output=True, text=True,
                env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            stitched = probe_clip(str(out))
            self.assertEqual((stitched.width, stitched.height), (160, 90))
            self.assertTrue(stitched.has_audio)
            self.assertAlmostEqual(stitched.duration, 3.5, delta=0.3)

            subs = tmp_path / "subs.srt"
            subs.write_text(
                "1\n00:00:00,000 --> 00:00:01,500\ninvented line\n",
                encoding="utf-8",
            )
            burned = tmp_path / "burned.mp4"
            result = subprocess.run(
                [sys.executable, "-m", "clip_stitch", "burn-subs", str(out),
                 str(subs), "-o", str(burned)],
                capture_output=True, text=True,
                env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(probe_clip(str(burned)).has_audio)


if __name__ == "__main__":
    unittest.main()
