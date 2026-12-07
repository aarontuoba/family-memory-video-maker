#!/usr/bin/env python3
"""Prepare a complete, loopable audio bed with conservative loudness and fades."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path


DURATION_RE = re.compile(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)")


def find_ffmpeg(explicit: str | None = None) -> str | None:
    candidate = explicit or os.environ.get("FAMILY_MEMORY_FFMPEG")
    if candidate:
        path = Path(candidate).expanduser()
        return str(path) if path.exists() else None
    return shutil.which("ffmpeg")


def audio_duration(ffmpeg: str, path: Path) -> float:
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    match = DURATION_RE.search(proc.stderr or "")
    if not match:
        raise RuntimeError(f"无法读取音频时长：{path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def run_ffmpeg(command: list[str]) -> None:
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").splitlines()[-20:])
        raise RuntimeError(f"FFmpeg 失败（exit {proc.returncode}）：\n{tail}")


def prepare_audio(
    ffmpeg: str,
    inputs: list[Path],
    output: Path,
    duration: float | None,
    loop: bool,
    fade_in: float,
    fade_out: float,
    lufs: float,
    peak: float,
    crossfade: float,
    no_loudnorm: bool,
    dry_run: bool,
) -> Path | None:
    for item in inputs:
        if not item.is_file():
            raise FileNotFoundError(f"音频不存在：{item}")
    if output.exists():
        raise FileExistsError(f"输出已存在，不覆盖旧版本：{output}")
    if fade_in < 0 or fade_out < 0 or crossfade < 0:
        raise ValueError("淡入、淡出和交叉淡化不能为负数")

    source_durations = [audio_duration(ffmpeg, item) for item in inputs]
    base_duration = sum(source_durations) - crossfade * (len(inputs) - 1)
    if base_duration <= 0:
        raise ValueError("输入音频与交叉淡化设置不产生有效时长")
    final_duration = duration or base_duration
    if final_duration > base_duration + 0.05 and not loop:
        raise ValueError(
            f"音频总长 {base_duration:.2f}s 不足以覆盖目标 {final_duration:.2f}s；请加 --loop 或提供完整长曲"
        )
    if fade_in + fade_out > final_duration:
        raise ValueError("淡入与淡出之和超过目标时长")

    output.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:8]
    base_path = output.parent / f".family_memory_audio_base_{token}.wav"
    final_temp = output.parent / f".family_memory_audio_final_{token}{output.suffix or '.wav'}"

    base_command = [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y"]
    for item in inputs:
        base_command.extend(["-i", str(item)])
    if len(inputs) == 1:
        filters = "[0:a]aformat=channel_layouts=stereo:sample_rates=48000[outa]"
    elif crossfade > 0 and len(inputs) > 1:
        parts = []
        previous = "[0:a]"
        for index in range(1, len(inputs)):
            label = f"[x{index}]"
            parts.append(f"{previous}[{index}:a]acrossfade=d={crossfade}:c1=tri:c2=tri{label}")
            previous = label
        parts.append(f"{previous}aformat=channel_layouts=stereo:sample_rates=48000[outa]")
        filters = ";".join(parts)
    else:
        concat_inputs = "".join(f"[{index}:a]" for index in range(len(inputs)))
        filters = f"{concat_inputs}concat=n={len(inputs)}:v=0:a=1,aformat=channel_layouts=stereo:sample_rates=48000[outa]"
    base_command.extend(["-filter_complex", filters, "-map", "[outa]", "-c:a", "pcm_s16le", str(base_path)])

    final_command = [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y"]
    if loop and final_duration > base_duration + 0.05:
        final_command.extend(["-stream_loop", "-1"])
    final_command.extend(["-i", str(base_path)])
    audio_filters = []
    if not no_loudnorm:
        audio_filters.append(f"loudnorm=I={lufs}:TP={peak}:LRA=11")
    if fade_in > 0:
        audio_filters.append(f"afade=t=in:st=0:d={fade_in}")
    if fade_out > 0:
        fade_start = max(0.0, final_duration - fade_out)
        audio_filters.append(f"afade=t=out:st={fade_start}:d={fade_out}")
    final_command.extend(["-t", f"{final_duration:.3f}"])
    if audio_filters:
        final_command.extend(["-af", ",".join(audio_filters)])
    if output.suffix.lower() in {".m4a", ".aac", ".mp4"}:
        final_command.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    else:
        final_command.extend(["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"])
    final_command.append(str(final_temp))

    print(f"输入总长：{base_duration:.2f}s")
    print(f"目标时长：{final_duration:.2f}s")
    print(f"循环：{'是' if loop and final_duration > base_duration + 0.05 else '否'}")
    print(f"目标响度：{'不启用 loudnorm' if no_loudnorm else f'{lufs} LUFS / peak {peak} dBTP'}")
    if dry_run:
        print("dry-run 命令 1：")
        print(" ".join(f'"{part}"' if " " in part else part for part in base_command))
        print("dry-run 命令 2：")
        print(" ".join(f'"{part}"' if " " in part else part for part in final_command))
        return None

    try:
        run_ffmpeg(base_command)
        run_ffmpeg(final_command)
        if not final_temp.is_file() or final_temp.stat().st_size == 0:
            raise RuntimeError("FFmpeg 未生成有效输出")
        final_temp.rename(output)
        return output
    finally:
        base_path.unlink(missing_ok=True)
        final_temp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a complete audio bed for a family memory video.")
    parser.add_argument("inputs", nargs="+", help="One or more approved audio files")
    parser.add_argument("--output", required=True, help="Output WAV/M4A path")
    parser.add_argument("--duration", type=float, help="Target duration in seconds")
    parser.add_argument("--loop", action="store_true", help="Loop if the approved track is shorter than target")
    parser.add_argument("--fade-in", type=float, default=0.6, help="Fade-in seconds, default 0.6")
    parser.add_argument("--fade-out", type=float, default=1.0, help="Fade-out seconds, default 1.0")
    parser.add_argument("--crossfade", type=float, default=0.0, help="Crossfade between multiple input tracks")
    parser.add_argument("--lufs", type=float, default=-20.0, help="Target integrated loudness, default -20 LUFS")
    parser.add_argument("--peak", type=float, default=-3.0, help="Target true peak, default -3 dBTP")
    parser.add_argument("--no-loudnorm", action="store_true", help="Do not normalize an already-approved master")
    parser.add_argument("--ffmpeg", help="FFmpeg executable path; also FAMILY_MEMORY_FFMPEG")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print commands without writing audio")
    args = parser.parse_args()

    ffmpeg = find_ffmpeg(args.ffmpeg)
    if not ffmpeg:
        parser.error("找不到 FFmpeg；请安装后加入 PATH，或用 --ffmpeg / FAMILY_MEMORY_FFMPEG 指定")
    if args.duration is not None and args.duration <= 0:
        parser.error("--duration 必须大于 0")
    try:
        result = prepare_audio(
            ffmpeg,
            [Path(item).expanduser().resolve() for item in args.inputs],
            Path(args.output).expanduser().resolve(),
            args.duration,
            args.loop,
            args.fade_in,
            args.fade_out,
            args.lufs,
            args.peak,
            args.crossfade,
            args.no_loudnorm,
            args.dry_run,
        )
    except Exception as exc:
        parser.error(str(exc))
    if result:
        print(f"音频已生成：{result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

