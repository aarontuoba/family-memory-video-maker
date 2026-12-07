from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_media import audit_media, filename_datetime  # noqa: E402


def make_image(path: Path, color: str, exif_datetime: str | None = None) -> None:
    image = Image.new("RGB", (80, 60), color)
    if exif_datetime:
        exif = image.getexif()
        exif[36867] = exif_datetime
        image.save(path, exif=exif)
    else:
        image.save(path)


class AuditMediaTests(unittest.TestCase):
    def test_filename_timestamp_and_exif_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            exif_path = root / "image_1704067200000.jpg"
            filename_path = root / "20240115_notes.jpg"
            make_image(exif_path, "#C94C4C", "2024:02:03 10:11:12")
            make_image(filename_path, "#4C72C9")

            report = audit_media(root, recursive=False)
            by_name = {item["name"]: item for item in report["files"]}

            self.assertEqual(by_name[exif_path.name]["best_time_source"], "exif_datetime_original")
            self.assertEqual(by_name[exif_path.name]["best_time"][:4], "2024")
            self.assertEqual(by_name[filename_path.name]["best_time_source"], "filename_yyyymmdd")
            self.assertEqual(by_name[filename_path.name]["best_time"][:10], "2024-01-15")

    def test_exact_duplicate_group(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "a.jpg"
            second = root / "b.jpg"
            make_image(first, "#D8C3A5", "2025:05:06 07:08:09")
            second.write_bytes(first.read_bytes())
            report = audit_media(root, recursive=False)
            self.assertEqual(len(report["exact_duplicate_groups"]), 1)
            self.assertEqual(len(report["exact_duplicate_groups"][0]["files"]), 2)

    def test_filename_datetime_rejects_unreasonable_epoch(self) -> None:
        parsed, source = filename_datetime("asset_9999999999999.jpg")
        self.assertIsNone(parsed)
        self.assertIsNone(source)


if __name__ == "__main__":
    unittest.main()

