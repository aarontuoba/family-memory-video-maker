#!/usr/bin/env python3
"""Rename media by trusted capture date with dry-run and collision protection."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

from audit_media import audit_media, sha256_file


INVALID_EVENT_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class RenameItem:
    source: Path
    target: Path
    capture_time: str
    time_source: str
    confidence: str
    note: str = ""


def validate_event_name(event: str) -> str:
    cleaned = event.strip()
    if not cleaned:
        raise ValueError("事件名不能为空")
    if cleaned in {".", ".."} or cleaned.endswith((".", " ")):
        raise ValueError(f"事件名不能以点或空格结尾：{event!r}")
    if INVALID_EVENT_CHARS.search(cleaned):
        raise ValueError(f"事件名包含 Windows 文件名非法字符：{event!r}")
    return cleaned


def plan_renames(source_dir: Path, event: str, include_video: bool = False) -> tuple[list[RenameItem], list[dict], list[str]]:
    report = audit_media(source_dir, recursive=False)
    included_kinds = {"image", "video"} if include_video else {"image"}
    medias = [item for item in report["files"] if item["kind"] in included_kinds]
    normalized_pattern = re.compile(rf"^\d{{8}}_{re.escape(event)}_\d{{2,}}\.", re.IGNORECASE)
    # Do not pull existing normalized files into a new rename batch. If one blocks
    # a planned target, report it as a collision instead of silently rewriting it.
    medias = [item for item in medias if not normalized_pattern.match(item["name"])]
    unknown = [item for item in medias if item.get("needs_confirmation")]
    usable = [item for item in medias if not item.get("needs_confirmation")]
    usable.sort(key=lambda item: (item.get("best_time") or "", item["relative_path"].casefold()))

    by_date: dict[str, list[dict]] = defaultdict(list)
    for item in usable:
        try:
            date_key = datetime.fromisoformat(item["best_time"]).strftime("%Y%m%d")
        except (KeyError, TypeError, ValueError):
            unknown.append(item)
            continue
        by_date[date_key].append(item)

    planned: list[RenameItem] = []
    for date_key in sorted(by_date):
        day_items = sorted(by_date[date_key], key=lambda item: (item["best_time"], item["relative_path"].casefold()))
        for index, item in enumerate(day_items, start=1):
            original = Path(item["path"])
            target = source_dir / f"{date_key}_{event}_{index:02d}{original.suffix.lower()}"
            note = ""
            if item["time_confidence"] == "medium":
                note = "日期来自可信文件名，请在执行前确认"
            planned.append(
                RenameItem(
                    source=original,
                    target=target,
                    capture_time=item["best_time"],
                    time_source=item["best_time_source"],
                    confidence=item["time_confidence"],
                    note=note,
                )
            )

    target_keys: dict[str, RenameItem] = {}
    collisions: list[str] = []
    for item in planned:
        key = item.target.name.casefold()
        if key in target_keys:
            collisions.append(f"计划目标重名：{item.target.name}")
        target_keys[key] = item

    source_paths = {item.source.resolve() for item in planned}
    for item in planned:
        if item.target.exists() and item.target.resolve() not in source_paths:
            collisions.append(f"目标已存在且不属于本次改名集合：{item.target.name}")

    return planned, unknown, collisions


def mapping_text(items: Iterable[RenameItem], source_dir: Path, header: str | None = None) -> str:
    lines = []
    if header:
        lines.extend([header, ""])
    lines.append("新文件名\t原文件名\t拍摄时间\t时间来源\t可信度\t备注")
    for item in items:
        lines.append(
            "\t".join(
                [
                    item.target.name,
                    item.source.name,
                    item.capture_time,
                    item.time_source,
                    item.confidence,
                    item.note,
                ]
            )
        )
    lines.append("")
    lines.append(f"记录数：{len(list(items)) if not isinstance(items, list) else len(items)}")
    lines.append(f"目录：{source_dir}")
    return "\n".join(lines) + "\n"


def print_plan(items: list[RenameItem], unknown: list[dict], source_dir: Path) -> None:
    print("新文件名\t原文件名\t拍摄时间\t时间来源")
    for item in items:
        print(f"{item.target.name}\t{item.source.name}\t{item.capture_time}\t{item.time_source}")
    print("")
    print(f"计划改名：{len(items)}")
    print(f"日期待确认：{len(unknown)}")
    for item in unknown:
        print(f"  - {item['relative_path']}（{item.get('best_time_source') or '无可靠日期'}）")
    if not items:
        print(f"目录：{source_dir}")


def backup_existing_mapping(mapping_path: Path) -> Path | None:
    if not mapping_path.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = mapping_path.with_name(f"{mapping_path.stem}_备份_{stamp}{mapping_path.suffix}")
    counter = 1
    while backup.exists():
        backup = mapping_path.with_name(f"{mapping_path.stem}_备份_{stamp}_{counter}{mapping_path.suffix}")
        counter += 1
    mapping_path.rename(backup)
    return backup


def apply_renames(items: list[RenameItem], source_dir: Path, mapping_path: Path) -> Path | None:
    if not items:
        raise ValueError("没有可执行的改名项")
    before_hashes = {item.source: sha256_file(item.source) for item in items}
    token = uuid.uuid4().hex[:10]
    temp_items: list[tuple[RenameItem, Path]] = []

    for index, item in enumerate(items):
        temp = source_dir / f".family_memory_tmp_{token}_{index}{item.source.suffix.lower()}"
        if temp.exists():
            raise FileExistsError(f"临时文件已存在：{temp}")
        temp_items.append((item, temp))

    backup = backup_existing_mapping(mapping_path)
    staged: list[tuple[RenameItem, Path]] = []
    completed: list[RenameItem] = []
    try:
        for item, temp in temp_items:
            os.rename(item.source, temp)
            staged.append((item, temp))

        for item, temp in staged:
            if item.target.exists():
                raise FileExistsError(f"执行阶段发现目标重名：{item.target}")
            os.rename(temp, item.target)
            completed.append(item)
            after_hash = sha256_file(item.target)
            if after_hash != before_hashes[item.source]:
                raise RuntimeError(f"内容哈希变化：{item.source.name} -> {item.target.name}")

        mapping_path.parent.mkdir(parents=True, exist_ok=True)
        mapping = mapping_text(items, source_dir)
        mapping_path.write_text(mapping, encoding="utf-8-sig")
        return backup
    except Exception:
        # Roll back completed targets, then staged temporary files.
        for item in reversed(completed):
            if item.target.exists() and not item.source.exists():
                os.rename(item.target, item.source)
        for item, temp in reversed(staged):
            if temp.exists() and not item.source.exists():
                os.rename(temp, item.source)
        if backup and backup.exists() and not mapping_path.exists():
            backup.rename(mapping_path)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rename images by trusted capture date. Dry-run is the default; nothing changes without --apply."
    )
    parser.add_argument("source", help="Directory containing files to rename")
    parser.add_argument("--event", required=True, help="Event name, e.g. 周岁照")
    parser.add_argument("--apply", action="store_true", help="Actually rename files and write 命名对照表.txt")
    parser.add_argument("--include-video", action="store_true", help="Also rename videos with trusted dates")
    parser.add_argument(
        "--unknown-policy",
        choices=("fail", "skip"),
        default="fail",
        help="When dates cannot be trusted: fail before applying (default), or skip those files",
    )
    parser.add_argument("--mapping", help="Mapping path; defaults to 命名对照表.txt in source directory")
    args = parser.parse_args()

    source_dir = Path(args.source).expanduser().resolve()
    if not source_dir.is_dir():
        parser.error(f"Source directory does not exist: {source_dir}")
    try:
        event = validate_event_name(args.event)
        planned, unknown, collisions = plan_renames(source_dir, event, include_video=args.include_video)
    except Exception as exc:
        parser.error(str(exc))

    print_plan(planned, unknown, source_dir)
    if collisions:
        print("\n发现冲突，未执行：", file=sys.stderr)
        for collision in collisions:
            print(f"  - {collision}", file=sys.stderr)
        return 2
    if unknown and args.unknown_policy == "fail":
        print("\n存在无法确认日期的文件。请先确认日期，或使用 --unknown-policy skip 跳过。", file=sys.stderr)
        if args.apply:
            return 3
    if not args.apply:
        print("\n当前为 dry-run，未修改任何文件。确认后加 --apply。")
        return 0

    mapping_path = Path(args.mapping).expanduser().resolve() if args.mapping else source_dir / "命名对照表.txt"
    try:
        backup = apply_renames(planned, source_dir, mapping_path)
    except Exception as exc:
        parser.error(f"改名失败，已尝试回滚：{exc}")

    print(f"\n改名完成：{len(planned)} 个文件")
    print(f"对照表：{mapping_path}")
    if backup:
        print(f"旧对照表已备份：{backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

