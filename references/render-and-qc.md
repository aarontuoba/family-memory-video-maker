# 渲染与质检

## 默认参数

| 项目 | 默认 |
| --- | --- |
| 正式画幅 | 1920×1080 横屏 |
| 低清预览 | 960×540 |
| 帧率 | 30fps |
| 视频 | H.264，`yuv420p` |
| 音频 | AAC，48kHz，双声道 |
| 容器 | MP4，fast start |

用户明确要求竖屏、4K、25fps 或平台规格时以用户要求为准，并写入项目记录。

## 渲染前

1. 校验项目 JSON；
2. 核对事实表、分镜和反馈记录；
3. 检查所有素材路径存在；
4. 检查输出不覆盖旧版本；
5. 检查音乐覆盖目标时长；
6. 先出完整低清预览，不跳过确认点。

## 渲染命令

```powershell
python scripts\validate_project.py project.json
python scripts\render_story.py --project project.json --scale 0.5 --output outputs\preview_v1.mp4
python scripts\qc_video.py outputs\preview_v1.mp4 --expected-width 960 --expected-height 540
```

确认后：

```powershell
python scripts\render_story.py --project project.json --output outputs\final_v1.mp4
python scripts\qc_video.py outputs\final_v1.mp4 --expected-width 1920 --expected-height 1080
```

## 必查项

- 文件存在且可播放；
- 分辨率、帧率、时长与预期一致；
- 视频编码为 H.264，音频为 AAC（除非用户覆盖）；
- 有音轨且不是静音；
- 全片解码 `ffmpeg -v error ... -f null -` 无错误；
- 黑屏、静帧和重复页没有出现在未预期的位置；
- 长视频抽检开头、中段、章节切换和结尾；
- 关键文字未被裁切，未遮挡人物和水印；
- 现场版本音量安全。

## 交付版本

文件名包含版本与规格，例如：

```text
family_memory_v3_1080p.mp4
```

同时交付：

- 成片；
- 低清预览（如用户需要）；
- 分镜或配文清单；
- 质检结果；
- 反馈与未解决项。

