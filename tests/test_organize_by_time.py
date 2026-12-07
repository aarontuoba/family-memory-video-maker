from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_media import sha256_file  # noqa: E402
from organize_by_time import apply_renames, plan_renames  # noqa: E402


def make_image(path: Path, color: str, exif_datetime: str) -> None:
    image = Image.new("RGB", (96, 72), color)
    exif = image.getexif()
    exif[36867] = exif_datetime
    image.save(path, exif=exif)


class OrganizeByTimeTests(unittest.TestCase):
    def test_dry_run_plan_then_apply_and_map(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_image(root / "image_100.jpg", "#E7B4A0", "2024:05:20 09:12:00")
            make_image(root / "image_300.jpg", "#A0C4E7", "2024:05:20 10:12:00")
            make_image(root / "image_200.jpg", "#C7E7A0", "2024:03:08 08:30:00")
            before = {path.name: sha256_file(path) for path in root.glob("*.jpg")}

            planned, unknown, collisions = plan_renames(root, "成长照")
            self.assertFalse(unknown)
            self.assertFalse(collisions)
            self.assertEqual([item.target.name for item in planned], [
                "20240308_成长照_01.jpg",
                "20240520_成长照_01.jpg",
                "20240520_成长照_02.jpg",
            ])

            mapping = root / "命名对照表.txt"
            apply_renames(planned, root, mapping)
            self.assertTrue(mapping.is_file())
            text = mapping.read_text(encoding="utf-8-sig")
            self.assertIn("新文件名\t原文件名\t拍摄时间\t时间来源", text)
            self.assertEqual(text.count("20240308_成长照_01.jpg"), 1)
            self.assertEqual(text.count("20240520_成长照_02.jpg"), 1)
            self.assertEqual(len(list(root.glob("*.jpg"))), 3)
            self.assertEqual({sha256_file(path) for path in root.glob("*.jpg")}, set(before.values()))

    def test_existing_unrelated_target_is_collision(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_image(root / "source.jpg", "#B4A0E7", "2024:03:08 08:30:00")
            (root / "20240308_成长照_01.jpg").write_bytes(b"unrelated-existing-file")
            _, _, collisions = plan_renames(root, "成长照")
            self.assertTrue(any("目标已存在" in item for item in collisions))


if __name__ == "__main__":
    unittest.main()

