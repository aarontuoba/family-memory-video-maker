from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from qc_video import run_qc  # noqa: E402


def find_ffmpeg() -> str | None:
    return os.environ.get("FAMILY_MEMORY_FFMPEG") or shutil.which("ffmpeg")


@unittest.skipUnless(find_ffmpeg(), "FFmpeg is required for integration QC test")
class QcVideoTests(unittest.TestCase):
    def test_generated_video_passes_qc(self) -> None:
        ffmpeg = find_ffmpeg()
        assert ffmpeg
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "sample.mp4"
            command = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=0x8899AA:s=320x180:d=1.5:r=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1.5",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(output),
            ]
            proc = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = run_qc(
                output,
                ffmpeg,
                None,
                expected_width=320,
                expected_height=180,
                expected_duration=1.5,
                duration_tolerance=0.5,
                expected_video_codec="h264",
                expected_audio_codec="aac",
                require_audio=True,
            )
            self.assertTrue(report["passed"], report)
            self.assertTrue(report["metadata"]["has_audio"])


if __name__ == "__main__":
    unittest.main()

