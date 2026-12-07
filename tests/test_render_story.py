from __future__ import annotations

import json
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render_story import render  # noqa: E402


def find_ffmpeg() -> str | None:
    return os.environ.get("FAMILY_MEMORY_FFMPEG") or shutil.which("ffmpeg")


def make_wav(path: Path, duration: float = 1.8) -> None:
    sample_rate = 48000
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        frames = []
        for index in range(int(sample_rate * duration)):
            value = int(12000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            frames.append(struct.pack("<h", value))
        handle.writeframes(b"".join(frames))


@unittest.skipUnless(find_ffmpeg(), "FFmpeg is required for render smoke test")
class RenderStoryTests(unittest.TestCase):
    def test_small_preview_renders(self) -> None:
        ffmpeg = find_ffmpeg()
        assert ffmpeg
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            work = root / "work"
            outputs = root / "outputs"
            source.mkdir()
            work.mkdir()
            outputs.mkdir()
            Image.new("RGB", (120, 90), "#C97B63").save(source / "a.jpg")
            Image.new("RGB", (90, 120), "#6F91BE").save(source / "b.jpg")
            make_wav(root / "music.wav")
            project = {
                "schema_version": 1,
                "project_name": "测试项目",
                "mode": "main_film",
                "event": "测试",
                "source_dir": str(source),
                "work_dir": str(work),
                "output_dir": str(outputs),
                "width": 640,
                "height": 360,
                "fps": 30,
                "background": "#F6F1E8",
                "text_color": "#332E2A",
                "accent_color": "#A66B45",
                "audio": str(root / "music.wav"),
                "output_name": "test.mp4",
                "slides": [
                    {"id": "s01", "kind": "title", "duration": 0.8, "title": "测试标题", "body": ["合成测试素材"]},
                    {"id": "s02", "kind": "single", "duration": 1.0, "title": "单张照片", "body": ["静态页面"], "images": [str(source / "a.jpg")]},
                ],
            }
            project_path = root / "project.json"
            project_path.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
            output = outputs / "preview.mp4"
            result = render(project_path, output, scale=1.0, allow_no_audio=False, ffmpeg_path=ffmpeg, keep_slides=False)
            self.assertTrue(result.is_file())
            self.assertGreater(result.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()

