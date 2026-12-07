#!/usr/bin/env python3
"""Validate a family-memory-video-maker project.json before rendering."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


REQUIRED_FIELDS = (
    "schema_version",
    "project_name",
    "mode",
    "event",
    "source_dir",
    "work_dir",
    "output_dir",
    "width",
    "height",
    "fps",
    "output_name",
)
VALID_MODES = {"main_film", "warmup_loop", "organize_only", "revise_existing"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm"}


def validate(project_path: Path, check_media_paths: bool = True) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        project = json.loads(project_path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}, [f"项目文件不存在：{project_path}"], warnings
    except json.JSONDecodeError as exc:
        return {}, [f"JSON 解析失败：{exc}"], warnings
    if not isinstance(project, dict):
        return {}, ["项目根节点必须是 JSON 对象"], warnings

    for field in REQUIRED_FIELDS:
        if field not in project or project[field] in (None, "", []):
            errors.append(f"缺少字段：{field}")

    if project.get("schema_version") != 1:
        errors.append("schema_version 必须为 1")
    if project.get("mode") not in VALID_MODES:
        errors.append(f"mode 必须是：{', '.join(sorted(VALID_MODES))}")

    for field in ("width", "height", "fps"):
        value = project.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            errors.append(f"{field} 必须是正整数")
    if project.get("width", 0) and project.get("height", 0):
        if project["width"] % 2 or project["height"] % 2:
            errors.append("H.264 输出宽高应为偶数")
    if project.get("fps", 0) and project.get("fps") not in {24, 25, 30, 50, 60}:
        warnings.append(f"非常用帧率：{project.get('fps')}；请确认播放设备要求")

    output_name = str(project.get("output_name", ""))
    if output_name and Path(output_name).suffix.lower() not in VIDEO_SUFFIXES:
        errors.append(f"output_name 扩展名应为 {', '.join(sorted(VIDEO_SUFFIXES))}")
    if Path(output_name).name != output_name:
        errors.append("output_name 只能是文件名，不要包含目录")

    source_dir = Path(str(project.get("source_dir", ""))).expanduser()
    work_dir = Path(str(project.get("work_dir", ""))).expanduser()
    output_dir = Path(str(project.get("output_dir", ""))).expanduser()
    if not source_dir.is_absolute() or not work_dir.is_absolute() or not output_dir.is_absolute():
        errors.append("source_dir、work_dir、output_dir 必须使用绝对路径")

    if check_media_paths:
        if not source_dir.is_dir():
            errors.append(f"素材目录不存在：{source_dir}")
        try:
            source_resolved = source_dir.resolve()
            for label, path in (("work_dir", work_dir), ("output_dir", output_dir)):
                resolved = path.resolve()
                if resolved == source_resolved or source_resolved in resolved.parents:
                    errors.append(f"{label} 不能在原素材目录内，避免写入源素材：{path}")
        except OSError:
            pass

    for field in ("facts_file", "storyboard_file"):
        value = project.get(field)
        if value and not Path(str(value)).expanduser().is_file():
            errors.append(f"{field} 指向的文件不存在：{value}")

    font_path = project.get("font_path")
    if font_path and not Path(str(font_path)).expanduser().is_file():
        warnings.append(f"font_path 不存在，会尝试系统字体：{font_path}")

    audio = project.get("audio")
    if audio and not Path(str(audio)).expanduser().is_file():
        errors.append(f"音频文件不存在：{audio}")

    slides = project.get("slides")
    if not isinstance(slides, list) or not slides:
        errors.append("slides 必须是非空数组")
        slides = []
    seen_ids: set[str] = set()
    for index, slide in enumerate(slides, start=1):
        prefix = f"slides[{index}]"
        if not isinstance(slide, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        slide_id = str(slide.get("id") or "").strip()
        if not slide_id:
            errors.append(f"{prefix} 缺少 id")
        elif slide_id in seen_ids:
            errors.append(f"slide id 重复：{slide_id}")
        else:
            seen_ids.add(slide_id)
        duration = slide.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            errors.append(f"{prefix} duration 必须是正数")
        kind = slide.get("kind")
        if kind not in {"title", "single", "duo", "trio", "closing"}:
            errors.append(f"{prefix} kind 不受支持：{kind!r}")
        images = slide.get("images") or []
        if not isinstance(images, list):
            errors.append(f"{prefix} images 必须是数组")
            continue
        expected = {"title": 0, "single": 1, "duo": 2, "trio": 3, "closing": 0}.get(str(kind))
        if expected is not None and len(images) != expected:
            errors.append(f"{prefix} kind={kind} 需要 {expected} 张图片，实际 {len(images)}")
        for image_index, image_path in enumerate(images, start=1):
            path = Path(str(image_path)).expanduser()
            if check_media_paths and not path.is_file():
                errors.append(f"{prefix} 图片不存在：{path}")

    if not project.get("slides") and project.get("mode") != "organize_only":
        errors.append("非 organize_only 模式必须包含分镜")
    return project, errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate project.json for rendering.")
    parser.add_argument("project", help="Path to project.json")
    parser.add_argument("--skip-media-checks", action="store_true", help="Only validate structure, not referenced files")
    args = parser.parse_args()

    project, errors, warnings = validate(Path(args.project).expanduser().resolve(), not args.skip_media_checks)
    print(f"项目：{project.get('project_name', '(无法读取')}")
    for warning in warnings:
        print(f"警告：{warning}")
    for error in errors:
        print(f"错误：{error}")
    if errors:
        print(f"校验失败：{len(errors)} 个错误")
        return 1
    print("校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

