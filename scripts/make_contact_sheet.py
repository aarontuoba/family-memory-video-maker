#!/usr/bin/env python3
"""Create a labeled contact sheet for selection and ordering review."""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Pillow is required: pip install -r requirements.txt") from exc

from audit_media import audit_media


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


def fit_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    ellipsis = "…"
    shortened = text
    while shortened and draw.textlength(shortened + ellipsis, font=font) > max_width:
        shortened = shortened[:-1]
    return shortened + ellipsis if shortened else ellipsis


def make_sheet(
    source: Path,
    output: Path,
    recursive: bool,
    columns: int,
    cell_width: int,
    max_images: int,
    font_path: str | None,
) -> int:
    report = audit_media(source, recursive=recursive)
    images = [item for item in report["files"] if item["kind"] == "image"]
    images.sort(key=lambda item: (item.get("best_time") or "", item["relative_path"].casefold()))
    if max_images > 0:
        images = images[:max_images]
    if not images:
        raise RuntimeError("No readable image files found")

    margin = 28
    gap = 18
    caption_height = 76
    cell_height = int(cell_width * 0.72) + caption_height
    rows = math.ceil(len(images) / columns)
    sheet_width = margin * 2 + columns * cell_width + (columns - 1) * gap
    header_height = 94
    sheet_height = header_height + margin + rows * cell_height + (rows - 1) * gap + margin
    sheet = Image.new("RGB", (sheet_width, sheet_height), "#F4F0E8")
    draw = ImageDraw.Draw(sheet)
    title_font = load_font(font_path, 32)
    meta_font = load_font(font_path, 16)
    name_font = load_font(font_path, 15)
    small_font = load_font(font_path, 13)

    draw.text((margin, 22), "素材联系表", fill="#2F2A26", font=title_font)
    draw.text(
        (margin, 62),
        f"{len(images)} 张照片 · 按可用时间排序 · 日期来源请以盘点报告为准",
        fill="#7A6F67",
        font=meta_font,
    )

    for index, item in enumerate(images, start=1):
        column = (index - 1) % columns
        row = (index - 1) // columns
        x = margin + column * (cell_width + gap)
        y = header_height + row * (cell_height + gap)
        photo_height = cell_height - caption_height

        draw.rounded_rectangle(
            (x - 1, y - 1, x + cell_width + 1, y + cell_height + 1),
            radius=18,
            fill="#FFFDF9",
            outline="#DED5C9",
            width=1,
        )
        try:
            with Image.open(item["path"]) as opened:
                image = ImageOps.exif_transpose(opened).convert("RGB")
                image = ImageOps.fit(
                    image,
                    (cell_width - 16, photo_height - 16),
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.45),
                )
                sheet.paste(image, (x + 8, y + 8))
        except Exception:
            draw.rectangle((x + 8, y + 8, x + cell_width - 8, y + photo_height - 8), fill="#E5DED4")
            draw.text((x + 24, y + photo_height // 2), "无法读取", fill="#766A61", font=meta_font)

        badge = f"{index:02d}"
        draw.rounded_rectangle((x + 16, y + 16, x + 62, y + 48), radius=16, fill="#A66B45")
        draw.text((x + 27, y + 21), badge, fill="#FFFFFF", font=small_font)

        caption_y = y + photo_height + 6
        name = fit_text(draw, item["name"], name_font, cell_width - 24)
        date_text = item.get("best_time", "")[:10] if item.get("best_time") else "日期待确认"
        source = item.get("best_time_source") or ""
        draw.text((x + 12, caption_y), name, fill="#2F2A26", font=name_font)
        draw.text((x + 12, caption_y + 24), date_text, fill="#6A5E56", font=small_font)
        draw.text((x + 12, caption_y + 46), source, fill="#9A8E85", font=small_font)

    output.parent.mkdir(parents=True, exist_ok=True)
    save_options = {"quality": 90, "optimize": True}
    if output.suffix.lower() in {".jpg", ".jpeg"}:
        sheet.save(output, **save_options)
    else:
        sheet.save(output)
    return len(images)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a labeled contact sheet for image review.")
    parser.add_argument("source", help="Source directory")
    parser.add_argument("--output", required=True, help="Output image path (.jpg or .png)")
    parser.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    parser.add_argument("--columns", type=int, default=5, help="Grid columns, default 5")
    parser.add_argument("--cell-width", type=int, default=340, help="Cell width in pixels, default 340")
    parser.add_argument("--max-images", type=int, default=0, help="Limit number of images; 0 means all")
    parser.add_argument("--font", help="Optional Unicode font path")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing output image")
    args = parser.parse_args()

    if args.columns < 1 or args.cell_width < 160:
        parser.error("--columns must be >= 1 and --cell-width must be >= 160")
    output = Path(args.output)
    if output.exists() and not args.overwrite:
        parser.error(f"Output already exists; use --overwrite or choose a new version: {output}")
    try:
        count = make_sheet(
            Path(args.source),
            output,
            args.recursive,
            args.columns,
            args.cell_width,
            args.max_images,
            find_font(args.font),
        )
    except Exception as exc:
        parser.error(str(exc))
    print(f"联系表已生成：{output}")
    print(f"包含图片：{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

