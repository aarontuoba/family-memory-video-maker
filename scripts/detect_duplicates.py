#!/usr/bin/env python3
"""Detect exact and perceptual duplicate media without deleting anything."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

from audit_media import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, classify, sha256_file

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]


def average_hash(path: Path) -> int:
    if Image is None or ImageOps is None:
        raise RuntimeError("Pillow is required for perceptual duplicate checks")
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("L")
        image = image.resize((8, 8), Image.Resampling.LANCZOS)
        pixels = list(image.getdata())
    mean = sum(pixels) / len(pixels)
    value = 0
    for pixel in pixels:
        value = (value << 1) | (1 if pixel >= mean else 0)
    return value


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, left: str, right: str) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def scan(root: Path, recursive: bool, threshold: int) -> dict[str, Any]:
    iterator = root.rglob("*") if recursive else root.glob("*")
    paths = [path for path in iterator if path.is_file() and classify(path) in {"image", "video"}]
    paths.sort(key=lambda item: str(item).casefold())

    sizes: dict[int, list[Path]] = defaultdict(list)
    exact_by_hash: dict[str, list[str]] = defaultdict(list)
    warnings: list[dict[str, str]] = []

    for path in paths:
        try:
            size = path.stat().st_size
        except OSError as exc:
            warnings.append({"path": str(path), "error": str(exc)})
            continue
        sizes[size].append(path)

    for size, candidates in sizes.items():
        if size == 0 or len(candidates) < 2:
            continue
        for path in candidates:
            try:
                digest = sha256_file(path)
            except OSError as exc:
                warnings.append({"path": str(path), "error": str(exc)})
                continue
            exact_by_hash[digest].append(str(path))

    exact_groups = [
        {"sha256": digest, "files": sorted(group, key=str.casefold)}
        for digest, group in exact_by_hash.items()
        if len(group) > 1
    ]
    exact_groups.sort(key=lambda item: item["files"][0].casefold())

    perceptual_hashes: dict[str, int] = {}
    for path in paths:
        if classify(path) != "image":
            continue
        try:
            perceptual_hashes[str(path)] = average_hash(path)
        except Exception as exc:
            warnings.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})

    uf = UnionFind()
    pairs: list[dict[str, Any]] = []
    for left, right in combinations(sorted(perceptual_hashes, key=str.casefold), 2):
        distance = hamming(perceptual_hashes[left], perceptual_hashes[right])
        if distance <= threshold:
            uf.union(left, right)
            pairs.append({"left": left, "right": right, "distance": distance})

    grouped: dict[str, list[str]] = defaultdict(list)
    for item in perceptual_hashes:
        grouped[uf.find(item)].append(item)
    perceptual_groups = [
        {"files": sorted(group, key=str.casefold), "max_distance": threshold}
        for group in grouped.values()
        if len(group) > 1
    ]
    perceptual_groups.sort(key=lambda item: item["files"][0].casefold())

    return {
        "schema_version": 1,
        "root": str(root),
        "recursive": recursive,
        "threshold": threshold,
        "files_considered": len(paths),
        "exact_groups": exact_groups,
        "perceptual_groups": perceptual_groups,
        "pairs": pairs,
        "warnings": warnings,
        "policy": "report_only_no_delete",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Report exact and perceptual duplicate media. Never deletes files.")
    parser.add_argument("source", help="Source directory")
    parser.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    parser.add_argument("--threshold", type=int, default=4, help="Average-hash Hamming threshold, default 4 (0-16)")
    parser.add_argument("--json", metavar="PATH", help="Write full JSON report")
    args = parser.parse_args()

    if not 0 <= args.threshold <= 16:
        parser.error("--threshold must be between 0 and 16")
    root = Path(args.source)
    if not root.is_dir():
        parser.error(f"Source directory does not exist: {root}")

    report = scan(root, args.recursive, args.threshold)
    if args.json:
        output = Path(args.json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"扫描媒体：{report['files_considered']}")
    print(f"精确重复组：{len(report['exact_groups'])}")
    print(f"近重复组（阈值 {args.threshold}）：{len(report['perceptual_groups'])}")
    print(f"读取异常：{len(report['warnings'])}")
    print("本工具只报告重复，不删除或覆盖任何文件。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

