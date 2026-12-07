# family-memory-video-maker

一个通用的家庭纪念视频制作 Codex Skill。它把素材盘点、日期来源、查重、命名对照、叙事与配文、低清预览、配乐、渲染和质检串成一套可复用流程。

适用于：

- 宝宝满月、百日、周岁和成长记录；
- 家庭年度回顾、纪念日回顾；
- 生日宴宾客入场暖场循环；
- 只整理照片日期、查重和命名；
- 修改已有视频版本。

它不绑定具体家庭、姓名、生日、照片目录或固定文案，也不会把个人素材打进本仓库。

## 安装

把整个目录放到 Codex 的个人 Skill 目录：

```text
C:\Users\<你的用户名>\.codex\skills\family-memory-video-maker\
```

确认目录内存在 `SKILL.md` 后，新开一个对话即可通过 `@family-memory-video-maker` 唤起。

## 第一次唤起

只输入：

```text
@family-memory-video-maker
```

Skill 会先说明四种用法，不会直接开工：

```text
家庭纪念视频制作器，可以帮你做：

1. 主纪念片：把照片和视频做成有故事、有配文、有配乐的成片。
2. 宾客入场暖场循环：用照片做全屏手账式循环。
3. 只整理素材：按时间排序、查重、改名并生成对照表。
4. 修改已有版本：换照片、改文字、调节奏，保留旧版。

把“素材目录 + 用途”发给我即可。例如：
@family-memory-video-maker 用 E:\...\01_素材
做宝宝周岁纪念片，横屏，先给我方案。
```

## 常用示例

```text
@family-memory-video-maker 用 E:\照片\成长记录 做一个宝宝的成长纪念片。
用途是家庭留存，横屏，先盘点和提案，不要直接做正式版。
```

```text
@family-memory-video-maker 用 E:\照片\成长记录 做一个宾客入场暖场循环。
全部使用图片，先给视觉和配文方案，确认后再做低清预览。
```

```text
@family-memory-video-maker 只整理 E:\照片\周岁照。
按 EXIF 拍摄时间排序并生成命名对照表，不做视频。
```

```text
@family-memory-video-maker 把上一版第 5 页的照片换成 xxx.jpg，保留旧版。
```

## 默认规格

- 正式：1920×1080、30fps、H.264 MP4、AAC。
- 16:9 低清预览：960×540。
- 竖屏素材完整显示或使用模糊背景，不拉伸。
- 静态手账页保持静止。
- 原素材只读；重命名默认 dry-run 并生成对照表。
- 日期优先 EXIF；无法确定时询问，不编造。

## 工具

脚本需要 Python 3.10+ 和 Pillow；渲染与质检还需要 FFmpeg。详细参数运行：

```powershell
python scripts\audit_media.py --help
python scripts\organize_by_time.py --help
python scripts\render_story.py --help
python scripts\qc_video.py --help
```

FFmpeg 可通过 PATH、`--ffmpeg` 或 `FAMILY_MEMORY_FFMPEG` 环境变量指定。

## 隐私

这个仓库只发布流程、模板和脱敏测试代码。不要提交真实家庭照片、视频、音频、文案、姓名、生日或密钥。`.gitignore` 已默认排除常见媒体与输出目录，但仍应在提交前人工检查。

## 许可

MIT License，见 `LICENSE`。

