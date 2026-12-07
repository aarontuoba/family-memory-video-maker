#!/usr/bin/env python3
"""Read-only media inventory with conservative capture-time provenance."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except ImportError:  # pragma: no cover - exercised only when Pillow is absent
    Image = None  # type: ignore[assignment]


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".wmv", ".mts", ".m2ts"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}
MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME_DIGITIZED = 36868
EXIF_DATETIME = 306

FILENAME_PATTERNS = (
    (re.compile(r"(?<!\d)((?:19|20)\d{2})[-_\.]?(\d{2})[-_\.]?(\d{2})(?!\d)"), "filename_yyyymmdd"),
    (re.compile(r"(?<!\d)(1[0-9]{12})(?!\d)"), "filename_unix_ms"),
    (re.compile(r"(?<!\d)(1[0-9]{9})(?!\d)"), "filename_unix_seconds"),
)


def classify(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTS:
        return "image"
    if suffix in VIDEO_EXTS:
        return "video"
    if suffix in AUDIO_EXTS:
        return "audio"
    return "other"


def iso_local(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.isoformat(timespec="seconds")


def parse_exif_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            return datetime.strptime(text, fmt).astimezone()
        except ValueError:
            continue
    return None


def datetime_from_epoch(value: int) -> datetime | None:
    try:
        if value >= 10_000_000_000:
            dt = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        else:
            dt = datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if 2000 <= dt.year <= 2100:
        return dt.astimezone()
    return None


def filename_datetime(name: str) -> tuple[datetime | None, str | None]:
    for pattern, source in FILENAME_PATTERNS:
        match = pattern.search(name)
        if not match:
            continue
        if source == "filename_yyyymmdd":
            year, month, day = (int(part) for part in match.groups())
            try:
                return datetime(year, month, day).astimezone(), source
            except ValueError:
                continue
        return datetime_from_epoch(int(match.group(1))), source
    return None, None


def read_image_date(path: Path) -> tuple[datetime | None, str | None, tuple[int, int] | None, str | None]:
    if Image is None:
        return None, None, None, "Pillow is not installed"
    try:
        with Image.open(path) as image:
            size = image.size
            exif = image.getexif()
            for tag, source in (
                (EXIF_DATETIME_ORIGINAL, "exif_datetime_original"),
                (EXIF_DATETIME_DIGITIZED, "exif_datetime_digitized"),
                (EXIF_DATETIME, "exif_datetime"),
            ):
                dt = parse_exif_datetime(exif.get(tag))
                if dt is not None:
                    return dt, source, size, None
            return None, None, size, None
    except Exception as exc:  # Pillow raises different format-specific errors
        return None, None, None, f"{type(exc).__name__}: {exc}"


def find_ffprobe(explicit: str | None = None) -> str | None:
    candidate = explicit or os.environ.get("FAMILY_MEMORY_FFPROBE")
    if candidate:
        path = Path(candidate).expanduser()
        return str(path) if path.exists() else None
    return shutil.which("ffprobe")


def read_video_metadata(path: Path, ffprobe: str | None) -> tuple[datetime | None, dict[str, Any] | None, str | None]:
    if not ffprobe:
        return None, None, "ffprobe unavailable; video capture time not parsed"
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            return None, None, proc.stderr.strip() or "ffprobe failed"
        payload = json.loads(proc.stdout or "{}")
        tags = (payload.get("format") or {}).get("tags") or {}
        raw_date = tags.get("creation_time") or tags.get("date")
        dt = None
        if raw_date:
            text = str(raw_date).replace("Z", "+00:00")
            try:
                dt = datetime.fromisoformat(text).astimezone()
            except ValueError:
                dt = parse_exif_datetime(raw_date)
        streams = payload.get("streams") or []
        return dt, {"format": payload.get("format"), "streams": streams}, None
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def file_timestamp(path: Path, stat: os.stat_result) -> datetime:
    birth = getattr(stat, "st_birthtime", None)
    stamp = birth if birth is not None else stat.st_ctime
    return datetime.fromtimestamp(stamp).astimezone()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_media(root: Path, recursive: bool = True, ffprobe: str | None = None) -> dict[str, Any]:
    if not root.exists():
        raise FileNotFoundError(f"Source directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Expected a directory: {root}")

    iterator = root.rglob("*") if recursive else root.glob("*")
    files = [path for path in iterator if path.is_file()]
    files.sort(key=lambda item: str(item).casefold())

    records: list[dict[str, Any]] = []
    unreadable: list[dict[str, str]] = []
    size_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for path in files:
        try:
            stat = path.stat()
        except OSError as exc:
            unreadable.append({"path": str(path), "error": str(exc)})
            continue

        kind = classify(path)
        record: dict[str, Any] = {
            "path": str(path),
            "relative_path": str(path.relative_to(root)),
            "name": path.name,
            "extension": path.suffix.lower(),
            "kind": kind,
            "size_bytes": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
            "created_at": datetime.fromtimestamp(stat.st_ctime).astimezone().isoformat(timespec="seconds"),
        }

        readable_error: str | None = None
        if kind == "image":
            exif_dt, exif_source, size, readable_error = read_image_date(path)
            record["width"], record["height"] = size if size else (None, None)
        elif kind == "video":
            exif_dt, video_meta, readable_error = read_video_metadata(path, ffprobe)
            exif_source = "ffprobe_creation_time" if exif_dt else None
            if video_meta:
                streams = video_meta.get("streams") or []
                video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
                if video_stream:
                    record["width"] = video_stream.get("width")
                    record["height"] = video_stream.get("height")
                record["duration_seconds"] = float((video_meta.get("format") or {}).get("duration") or 0) or None
        else:
            exif_dt, exif_source = None, None

        filename_dt, filename_source = filename_datetime(path.name)
        file_dt = file_timestamp(path, stat)

        if exif_dt is not None:
            best_dt = exif_dt
            best_source = exif_source
            confidence = "high"
        elif filename_dt is not None:
            best_dt = filename_dt
            best_source = filename_source
            confidence = "medium"
        else:
            best_dt = file_dt
            best_source = "file_creation_time"
            confidence = "low_sort_only"

        record.update(
            {
                "best_time": iso_local(best_dt),
                "best_time_source": best_source,
                "time_confidence": confidence,
                "filename_time": iso_local(filename_dt) if filename_dt else None,
                "filename_time_source": filename_source,
                "file_creation_time": file_dt.isoformat(timespec="seconds"),
                "needs_confirmation": confidence == "low_sort_only",
            }
        )
        if readable_error:
            record["read_warning"] = readable_error
        records.append(record)
        size_groups[stat.st_size].append(record)

    duplicate_groups: list[dict[str, Any]] = []
    for size, candidates in size_groups.items():
        if len(candidates) < 2 or size == 0:
            continue
        by_hash: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in candidates:
            try:
                digest = sha256_file(Path(record["path"]))
            except OSError as exc:
                unreadable.append({"path": record["path"], "error": str(exc)})
                continue
            record["sha256"] = digest
            by_hash[digest].append(record)
        for digest, group in by_hash.items():
            if len(group) > 1:
                duplicate_groups.append(
                    {
                        "sha256": digest,
                        "size_bytes": size,
                        "files": [item["relative_path"] for item in group],
                    }
                )

    counts = {"total": len(records), "image": 0, "video": 0, "audio": 0, "other": 0}
    for record in records:
        counts[record["kind"]] += 1

    return {
        "schema_version": 1,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "root": str(root),
        "recursive": recursive,
        "counts": counts,
        "need_date_confirmation": sum(1 for item in records if item["needs_confirmation"]),
        "files": records,
        "exact_duplicate_groups": duplicate_groups,
        "unreadable": unreadable,
    }


def write_csv(report: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "relative_path",
        "name",
        "kind",
        "size_bytes",
        "width",
        "height",
        "best_time",
        "best_time_source",
        "time_confidence",
        "needs_confirmation",
        "sha256",
    ]
    with output.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["files"])


def human_summary(report: dict[str, Any]) -> str:
    counts = report["counts"]
    duplicates = report["exact_duplicate_groups"]
    return "\n".join(
        [
            f"扫描目录：{report['root']}",
            f"文件数量：{counts['total']}（图片 {counts['image']}，视频 {counts['video']}，音频 {counts['audio']}，其他 {counts['other']}）",
            f"日期仅能按文件时间参考：{report['need_date_confirmation']}",
            f"精确重复组：{len(duplicates)}",
            f"读取异常：{len(report['unreadable'])}",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only media inventory with date provenance and exact duplicates.")
    parser.add_argument("source", help="Source directory")
    parser.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    parser.add_argument("--json", metavar="PATH", help="Write full JSON report")
    parser.add_argument("--csv", metavar="PATH", help="Write a compact CSV report")
    parser.add_argument("--ffprobe", help="Optional ffprobe executable path")
    parser.add_argument("--no-print", action="store_true", help="Do not print the human summary")
    args = parser.parse_args()

    try:
        report = audit_media(Path(args.source), recursive=args.recursive, ffprobe=find_ffprobe(args.ffprobe))
    except (FileNotFoundError, NotADirectoryError) as exc:
        parser.error(str(exc))

    if args.json:
        output = Path(args.json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.csv:
        write_csv(report, Path(args.csv))
    if not args.no_print:
        print(human_summary(report))
        if report["files"] and not args.json:
            print("提示：需要完整结果时请加 --json 报告路径。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

