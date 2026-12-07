#!/usr/bin/env python3
"""Video metadata and full-decode QC using FFprobe when available, FFmpeg otherwise."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


DURATION_RE = re.compile(r"Duration:\s*(\d{2}:\d{2}:\d{2}(?:\.\d+)?)")
VIDEO_RE = re.compile(r"Stream #\d+:\d+.*?: Video: ([^,]+).*?(\d{2,5})x(\d{2,5})", re.IGNORECASE)
FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s+fps", re.IGNORECASE)


def find_tool(explicit: str | None, env_name: str, name: str) -> str | None:
    candidate = explicit or os.environ.get(env_name)
    if candidate:
        path = Path(candidate).expanduser()
        return str(path) if path.exists() else None
    return shutil.which(name)


def parse_duration(seconds_text: str) -> float:
    hours, minutes, seconds = seconds_text.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def ffprobe_metadata(ffprobe: str, video: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffprobe failed")
    return json.loads(proc.stdout or "{}")


def ffmpeg_metadata(ffmpeg: str, video: Path) -> dict[str, Any]:
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)], capture_output=True, text=True)
    stderr = proc.stderr or ""
    duration_match = DURATION_RE.search(stderr)
    duration = parse_duration(duration_match.group(1)) if duration_match else None
    video_match = VIDEO_RE.search(stderr)
    width = int(video_match.group(2)) if video_match else None
    height = int(video_match.group(3)) if video_match else None
    fps_match = FPS_RE.search(stderr) if video_match else None
    fps = float(fps_match.group(1)) if fps_match else None
    video_codec = video_match.group(1).strip().split()[0] if video_match else None
    audio_match = re.search(r"Stream #\d+:\d+.*?: Audio: ([^,]+)", stderr, re.IGNORECASE)
    audio_codec = audio_match.group(1).strip().split()[0] if audio_match else None
    return {
        "format": {"duration": str(duration) if duration is not None else None},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": video_codec,
                "width": width,
                "height": height,
                "avg_frame_rate": f"{fps}/1" if fps else None,
                "duration": str(duration) if duration is not None else None,
            },
            *(
                [{"codec_type": "audio", "codec_name": audio_codec}]
                if audio_codec
                else []
            ),
        ],
    }


def decoded_stream_end(ffmpeg: str, video: Path, stream: str) -> float | None:
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostats",
            "-i",
            str(video),
            "-map",
            stream,
            "-f",
            "null",
            "-",
            "-progress",
            "pipe:1",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    values = []
    for line in (proc.stdout or "").splitlines():
        if line.startswith("out_time_us="):
            values.append(float(line.split("=", 1)[1]) / 1_000_000)
        elif line.startswith("out_time_ms="):
            values.append(float(line.split("=", 1)[1]) / 1_000_000)
        elif line.startswith("out_time="):
            try:
                values.append(parse_duration(line.split("=", 1)[1]))
            except ValueError:
                pass
    return max(values) if values else None


def run_qc(
    video: Path,
    ffmpeg: str,
    ffprobe: str | None,
    expected_width: int | None,
    expected_height: int | None,
    expected_duration: float | None,
    duration_tolerance: float,
    expected_video_codec: str,
    expected_audio_codec: str,
    require_audio: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not video.is_file() or video.stat().st_size == 0:
        return {"passed": False, "errors": [f"视频不存在或为空：{video}"], "warnings": [], "video": str(video)}

    try:
        metadata = ffprobe_metadata(ffprobe, video) if ffprobe else ffmpeg_metadata(ffmpeg, video)
    except Exception as exc:
        return {"passed": False, "errors": [f"读取媒体信息失败：{exc}"], "warnings": [], "video": str(video)}

    streams = metadata.get("streams") or []
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video_stream:
        errors.append("没有视频流")

    duration_value = (metadata.get("format") or {}).get("duration") or (video_stream or {}).get("duration")
    duration = float(duration_value) if duration_value not in (None, "", "N/A") else None
    width = video_stream.get("width") if video_stream else None
    height = video_stream.get("height") if video_stream else None
    video_codec = video_stream.get("codec_name") if video_stream else None
    audio_codec = audio_stream.get("codec_name") if audio_stream else None

    if expected_width and width != expected_width:
        errors.append(f"宽度不符：预期 {expected_width}，实际 {width}")
    if expected_height and height != expected_height:
        errors.append(f"高度不符：预期 {expected_height}，实际 {height}")
    if expected_video_codec and video_codec and video_codec != expected_video_codec:
        warnings.append(f"视频编码为 {video_codec}，预期 {expected_video_codec}")
    if require_audio and not audio_stream:
        errors.append("缺少音频流")
    if expected_audio_codec and audio_stream and audio_codec != expected_audio_codec:
        warnings.append(f"音频编码为 {audio_codec}，预期 {expected_audio_codec}")
    if expected_duration is not None and duration is not None:
        if abs(duration - expected_duration) > duration_tolerance:
            errors.append(f"时长不符：预期 {expected_duration:.2f}s，实际 {duration:.2f}s")

    decode = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if decode.returncode != 0 or (decode.stderr or "").strip():
        errors.append("全片解码出现错误：" + "\n".join((decode.stderr or "").splitlines()[-10:]))

    audio_duration = None
    if audio_stream:
        audio_duration = decoded_stream_end(ffmpeg, video, "0:a:0")
        if audio_duration is not None and duration is not None and audio_duration + duration_tolerance < duration:
            warnings.append(f"音轨可能未覆盖全片：视频 {duration:.2f}s，音轨约 {audio_duration:.2f}s")

    black_regions = None
    try:
        black_proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "info", "-i", str(video), "-an", "-vf", "blackdetect=d=2:pix_th=0.1", "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        black_regions = re.findall(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)", black_proc.stderr or "")
        if black_regions:
            warnings.append(f"检测到长黑屏区间：{black_regions}")
    except Exception:
        pass

    return {
        "schema_version": 1,
        "passed": not errors,
        "video": str(video),
        "metadata": {
            "duration_seconds": duration,
            "width": width,
            "height": height,
            "video_codec": video_codec,
            "audio_codec": audio_codec,
            "has_audio": bool(audio_stream),
            "decoded_audio_seconds": audio_duration,
        },
        "black_regions": black_regions,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check video metadata, audio presence, and full decode.")
    parser.add_argument("video", help="Video file to inspect")
    parser.add_argument("--ffmpeg", help="FFmpeg executable path; also FAMILY_MEMORY_FFMPEG")
    parser.add_argument("--ffprobe", help="Optional FFprobe executable path; also FAMILY_MEMORY_FFPROBE")
    parser.add_argument("--expected-width", type=int)
    parser.add_argument("--expected-height", type=int)
    parser.add_argument("--expected-duration", type=float)
    parser.add_argument("--duration-tolerance", type=float, default=1.0)
    parser.add_argument("--expected-video-codec", default="h264")
    parser.add_argument("--expected-audio-codec", default="aac")
    parser.add_argument("--allow-no-audio", action="store_true", help="Do not fail when the file has no audio stream")
    parser.add_argument("--json", metavar="PATH", help="Write QC report JSON")
    args = parser.parse_args()

    ffmpeg = find_tool(args.ffmpeg, "FAMILY_MEMORY_FFMPEG", "ffmpeg")
    ffprobe = find_tool(args.ffprobe, "FAMILY_MEMORY_FFPROBE", "ffprobe")
    if not ffmpeg:
        parser.error("找不到 FFmpeg；请安装后加入 PATH，或用 --ffmpeg / FAMILY_MEMORY_FFMPEG 指定")
    if args.duration_tolerance < 0:
        parser.error("--duration-tolerance 不能为负数")

    report = run_qc(
        Path(args.video).expanduser().resolve(),
        ffmpeg,
        ffprobe,
        args.expected_width,
        args.expected_height,
        args.expected_duration,
        args.duration_tolerance,
        args.expected_video_codec,
        args.expected_audio_codec,
        not args.allow_no_audio,
    )
    if args.json:
        output = Path(args.json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    meta = report.get("metadata", {})
    print(f"视频：{report['video']}")
    print(
        "参数："
        f"{meta.get('width')}x{meta.get('height')}，"
        f"{meta.get('duration_seconds')}s，视频 {meta.get('video_codec')}，音频 {meta.get('audio_codec')}"
    )
    for warning in report.get("warnings", []):
        print(f"警告：{warning}")
    for error in report.get("errors", []):
        print(f"错误：{error}")
    print("质检通过" if report.get("passed") else "质检失败")
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

