# 项目启动与配置

## 第一次盘点前

建立独立工作目录，原素材目录只读。建议结构：

```text
项目名/
├── project.json
├── facts.md
├── storyboard.md
├── feedback-log.md
├── source/
├── work/
└── outputs/
```

`source/` 可以是指向用户素材的只读目录、复制出的审查副本，或直接在 `project.json` 中写绝对源目录。不要移动源素材到项目目录。

## `project.json`

最少字段：

```json
{
  "schema_version": 1,
  "project_name": "示例家庭纪念片",
  "mode": "main_film",
  "event": "成长记录",
  "source_dir": "E:/path/to/source",
  "work_dir": "E:/path/to/project/work",
  "output_dir": "E:/path/to/project/outputs",
  "facts_file": "E:/path/to/project/facts.md",
  "storyboard_file": "E:/path/to/project/storyboard.md",
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "output_name": "family_memory_v1.mp4"
}
```

## 需要固定的范围

- 包含哪些子目录，是否递归；
- 哪些照片绝不使用；
- 是否需要保留现场原声；
- 交付给谁观看，在什么设备播放；
- 是否有平台时长或文件大小限制；
- 是否有统一的姓名、称谓、日期和事件名。

## 项目记录

- `facts.md`：只记录已确认事实，带来源；待确认内容单独列出。
- `storyboard.md`：逐段列素材、配文、版式和时长。
- `feedback-log.md`：记录版本、用户原话、处理结果和未处理项。

任何会影响事实、叙事顺序或关键画面的变更，都更新这些文件后再渲染新版本。

