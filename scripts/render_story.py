#!/usr/bin/env python3
"""Render a stable static-page story video from project.json using Pillow + FFmpeg."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Pillow is required: pip install -r requirements.txt") from exc

from validate_project import validate


def find_ffmpeg(explicit: str | None = None) -> str | None:
    candidate = explicit or os.environ.get("FAMILY_MEMORY_FFMPEG")
    if candidate:
        path = Path(candidate).expanduser()
        return str(path) if path.exists() else None
    return shutil.which("ffmpeg")


def find_font(explicit: str | None = None) -> str | None:
    candidates = [
        explicit,
        os.environ.get("FAMILY_MEMORY_FONT"),
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None


def load_font(path: str | None, size: int) -> ImageFont.ImageFont:
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


def hex_color(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    value = value.strip()
    if value.startswith("#") and len(value) in {4, 7}:
        return value
    return fallback


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    for explicit_line in str(text).splitlines() or [""]:
        current = ""
        for char in explicit_line:
            candidate = current + char
            if current and draw.textlength(candidate, font=font) > max_width:
                lines.append(current.rstrip())
                current = char.lstrip()
            else:
                current = candidate
        if current.strip() or not explicit_line:
            lines.append(current.rstrip())
    return lines


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    xy: tuple[int, int],
    font: ImageFont.ImageFont,
    max_width: int,
    fill: str,
    line_spacing: int,
    max_lines: int | None = None,
) -> int:
    lines = wrap_text(draw, text, font, max_width)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        if lines:
            lines[-1] = lines[-1].rstrip("，。；; ") + "…"
    bbox = draw.textbbox((0, 0), "国Ag", font=font)
    line_height = bbox[3] - bbox[1] + line_spacing
    x, y = xy
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        y += line_height
    return y


def rounded_paste(canvas: Image.Image, image: Image.Image, box: tuple[int, int, int, int], radius: int) -> None:
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    mask = Image.new("L", (width, height), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((0, 0, width, height), radius=radius, fill=255)
    canvas.paste(image, (x1, y1), mask)


def photo_card(
    path: Path,
    size: tuple[int, int],
    fit: str,
    radius: int,
) -> Image.Image:
    width, height = size
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
        if fit == "contain":
            backdrop = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
            backdrop = backdrop.filter(ImageFilter.GaussianBlur(max(8, min(size) // 18)))
            backdrop = Image.blend(backdrop, Image.new("RGB", size, "#2A2522"), 0.34)
            contained = ImageOps.contain(image, size, method=Image.Resampling.LANCZOS)
            x = (width - contained.width) // 2
            y = (height - contained.height) // 2
            backdrop.paste(contained, (x, y))
            return backdrop
        return ImageOps.fit(image, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.42))


def draw_text_panel(
    draw: ImageDraw.ImageDraw,
    slide: dict[str, Any],
    box: tuple[int, int, int, int],
    colors: dict[str, str],
    font_path: str | None,
    landscape: bool,
) -> None:
    x1, y1, x2, y2 = box
    width = x2 - x1
    height = y2 - y1
    min_dim = min(width, height)
    eyebrow_font = load_font(font_path, max(14, int(min_dim * 0.042)))
    title_font = load_font(font_path, max(24, int(min_dim * 0.082)))
    body_font = load_font(font_path, max(16, int(min_dim * 0.047)))
    body_gap = max(8, int(min_dim * 0.022))

    y = y1
    eyebrow = str(slide.get("eyebrow") or "").strip()
    if eyebrow:
        draw.text((x1, y), eyebrow.upper(), fill=colors["accent"], font=eyebrow_font)
        y += max(18, int(min_dim * 0.06))

    title = str(slide.get("title") or "").strip()
    if title:
        y = draw_wrapped(
            draw,
            title,
            (x1, y),
            title_font,
            width,
            colors["text"],
            max(4, int(min_dim * 0.014)),
            max_lines=3 if landscape else 4,
        )
        draw.line((x1, y + body_gap, min(x2, x1 + max(42, width // 5)), y + body_gap), fill=colors["accent"], width=max(2, min_dim // 220))
        y += body_gap * 2

    body = slide.get("body") or []
    if isinstance(body, str):
        body = [body]
    for paragraph in body:
        if y >= y2 - body_font.size:
            break
        y = draw_wrapped(
            draw,
            str(paragraph),
            (x1, y),
            body_font,
            width,
            colors["text"],
            max(5, int(min_dim * 0.015)),
        )
        y += body_gap


def render_slide(
    slide: dict[str, Any],
    project: dict[str, Any],
    width: int,
    height: int,
    font_path: str | None,
) -> Image.Image:
    colors = {
        "background": hex_color(project.get("background"), "#F6F1E8"),
        "text": hex_color(project.get("text_color"), "#332E2A"),
        "accent": hex_color(project.get("accent_color"), "#A66B45"),
    }
    canvas = Image.new("RGB", (width, height), colors["background"])
    draw = ImageDraw.Draw(canvas)
    margin = max(18, int(min(width, height) * 0.052))
    gap = max(12, int(min(width, height) * 0.024))
    landscape = width >= height
    kind = slide.get("kind")
    images = [Path(str(item)).expanduser() for item in (slide.get("images") or [])]
    fit = str(slide.get("fit") or "contain").lower()
    if fit not in {"contain", "cover"}:
        fit = "contain"

    if kind in {"title", "closing"}:
        panel_width = int(width * (0.78 if landscape else 0.84))
        panel_height = int(height * (0.58 if landscape else 0.52))
        x1 = (width - panel_width) // 2
        y1 = (height - panel_height) // 2
        draw_text_panel(
            draw,
            slide,
            (x1, y1, x1 + panel_width, y1 + panel_height),
            colors,
            font_path,
            landscape,
        )
        draw.ellipse((x1, y1 + panel_height - 8, x1 + 42, y1 + panel_height + 34), fill=colors["accent"])
        return canvas

    if landscape and kind == "single":
        text_width = int(width * 0.32)
        panel_box = (margin, margin, margin + text_width, height - margin)
        photo_box = (
            panel_box[2] + gap,
            margin,
            width - margin,
            height - margin,
        )
        draw_text_panel(draw, slide, panel_box, colors, font_path, landscape)
    elif landscape:
        caption_height = int(height * 0.27)
        photo_box = (margin, margin, width - margin, height - margin - caption_height - gap)
        panel_box = (margin, photo_box[3] + gap, width - margin, height - margin)
        draw_text_panel(draw, slide, panel_box, colors, font_path, landscape)
    else:
        caption_height = int(height * 0.30)
        photo_box = (margin, margin, width - margin, height - margin - caption_height - gap)
        panel_box = (margin, photo_box[3] + gap, width - margin, height - margin)
        draw_text_panel(draw, slide, panel_box, colors, font_path, landscape)

    radius = max(12, min(width, height) // 35)
    photo_width = photo_box[2] - photo_box[0]
    photo_height = photo_box[3] - photo_box[1]
    count = len(images)
    if count == 1:
        card_sizes = [(photo_width, photo_height)]
    elif count == 2:
        card_width = (photo_width - gap) // 2
        card_sizes = [(card_width, photo_height), (photo_width - card_width - gap, photo_height)]
    elif count == 3:
        card_width = (photo_width - 2 * gap) // 3
        card_sizes = [
            (card_width, photo_height),
            (card_width, photo_height),
            (photo_width - card_width * 2 - gap * 2, photo_height),
        ]
    else:
        raise ValueError(f"Slide {slide.get('id')} has unsupported image count: {count}")

    x = photo_box[0]
    for index, (image_path, card_size) in enumerate(zip(images, card_sizes)):
        if not image_path.is_file():
            raise FileNotFoundError(f"Image not found: {image_path}")
        card_box = (x, photo_box[1], x + card_size[0], photo_box[1] + card_size[1])
        card = photo_card(image_path, card_size, fit, radius)
        rounded_paste(canvas, card, card_box, radius)
        x += card_size[0] + gap
        if index == 0 and slide.get("date_label"):
            badge_font = load_font(font_path, max(13, int(min(width, height) * 0.027)))
            label = str(slide["date_label"])
            bbox = draw.textbbox((0, 0), label, font=badge_font)
            badge_width = bbox[2] - bbox[0] + 24
            badge_height = bbox[3] - bbox[1] + 16
            bx = card_box[0] + 18
            by = card_box[3] - badge_height - 18
            draw.rounded_rectangle(
                (bx, by, bx + badge_width, by + badge_height),
                radius=badge_height // 2,
                fill=colors["accent"],
            )
            draw.text((bx + 12, by + 7), label, fill="#FFFFFF", font=badge_font)
    return canvas


def ffmpeg_command(
    ffmpeg: str,
    slide_pages: list[Path],
    durations: list[float],
    fps: int,
    audio: Path | None,
    output: Path,
) -> list[str]:
    command = [ffmpeg, "-hide_banner", "-loglevel", "warning"]
    for page, duration in zip(slide_pages, durations):
        command.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{duration:.3f}", "-i", str(page)])
    if audio:
        command.extend(["-i", str(audio)])

    filters = []
    concat_inputs = "".join(f"[{index}:v]" for index in range(len(slide_pages)))
    filters.append(f"{concat_inputs}concat=n={len(slide_pages)}:v=1:a=0[outv]")
    command.extend(["-filter_complex", ";".join(filters), "-map", "[outv]"])
    if audio:
        command.extend(["-map", f"{len(slide_pages)}:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    command.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            "-movflags",
            "+faststart",
            "-t",
            f"{sum(durations):.3f}",
            str(output),
        ]
    )
    return command


def render(project_path: Path, output: Path, scale: float, allow_no_audio: bool, ffmpeg_path: str, keep_slides: bool) -> Path:
    project, errors, warnings = validate(project_path)
    if errors:
        raise ValueError("项目校验失败：\n" + "\n".join(errors))
    for warning in warnings:
        print(f"警告：{warning}")
    if output.exists():
        raise FileExistsError(f"输出已存在，不覆盖旧版本：{output}")
    if not 0 < scale <= 2:
        raise ValueError("scale 必须在 (0, 2] 范围")

    width = int(project["width"] * scale)
    height = int(project["height"] * scale)
    if width % 2:
        width += 1
    if height % 2:
        height += 1
    slides = project["slides"]
    durations = [float(slide["duration"]) for slide in slides]
    audio_value = project.get("audio")
    audio = Path(str(audio_value)).expanduser() if audio_value else None
    if audio is None and not allow_no_audio:
        raise ValueError("项目尚未设置音频；如只需无音轨视觉审片，请加 --allow-no-audio")
    if audio and not audio.is_file():
        raise FileNotFoundError(f"音频不存在：{audio}")
    if not Path(ffmpeg_path).exists():
        raise FileNotFoundError(f"FFmpeg 不存在：{ffmpeg_path}")

    output.parent.mkdir(parents=True, exist_ok=True)
    slide_dir = output.parent / "work" / f"{output.stem}_slides"
    slide_dir.mkdir(parents=True, exist_ok=True)
    font_path = find_font(project.get("font_path"))
    slide_pages: list[Path] = []
    for index, slide in enumerate(slides, start=1):
        page = render_slide(slide, project, width, height, font_path)
        page_path = slide_dir / f"{index:02d}_{slide['id']}.png"
        page.save(page_path, optimize=True)
        slide_pages.append(page_path)

    command = ffmpeg_command(ffmpeg_path, slide_pages, durations, int(project["fps"]), audio, output)
    print("开始编码：")
    print(" ".join(f'"{part}"' if " " in part else part for part in command))
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").splitlines()[-20:])
        raise RuntimeError(f"FFmpeg 编码失败（exit {proc.returncode}）：\n{tail}")
    if not keep_slides:
        shutil.rmtree(slide_dir, ignore_errors=True)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Render static story pages to MP4 with FFmpeg.")
    parser.add_argument("--project", required=True, help="Path to project.json")
    parser.add_argument("--output", help="Output MP4 path; default output_dir/output_name")
    parser.add_argument("--scale", type=float, default=1.0, help="Resolution scale; 0.5 gives a 16:9 960x540 preview")
    parser.add_argument("--preview", action="store_true", help="Use scale 0.5 unless --scale is specified")
    parser.add_argument("--allow-no-audio", action="store_true", help="Allow a visual-only review file with no audio stream")
    parser.add_argument("--ffmpeg", help="FFmpeg executable path; also FAMILY_MEMORY_FFMPEG")
    parser.add_argument("--keep-slides", action="store_true", help="Keep rendered page PNGs")
    args = parser.parse_args()

    project_path = Path(args.project).expanduser().resolve()
    try:
        project = json.loads(project_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        parser.error(f"无法读取项目：{exc}")
    if args.preview and args.scale == 1.0:
        args.scale = 0.5
    output = Path(args.output).expanduser().resolve() if args.output else None
    if output is None:
        output_dir = Path(str(project.get("output_dir"))).expanduser()
        output_name = str(project.get("output_name") or "family_memory.mp4")
        if args.scale != 1.0:
            output_name = f"{Path(output_name).stem}_preview{Path(output_name).suffix or '.mp4'}"
        output = (output_dir / output_name).resolve()
    ffmpeg_path = find_ffmpeg(args.ffmpeg)
    if not ffmpeg_path:
        parser.error("找不到 FFmpeg；请安装后加入 PATH，或用 --ffmpeg / FAMILY_MEMORY_FFMPEG 指定")
    try:
        result = render(project_path, output, args.scale, args.allow_no_audio, ffmpeg_path, args.keep_slides)
    except Exception as exc:
        parser.error(str(exc))
    print(f"渲染完成：{result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

