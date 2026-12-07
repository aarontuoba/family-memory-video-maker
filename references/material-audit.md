# 素材盘点、日期与命名

## 只读盘点

运行：

```powershell
python scripts\audit_media.py "E:\素材目录" --recursive --json audit.json
```

检查：

- 图片、视频、音频、其他文件数量；
- 每张图片的有效尺寸；
- 每项的最佳可用日期和来源；
- 文件创建/修改时间；
- 精确重复文件；
- 不支持的扩展名和读取失败项。

## 日期优先级

1. EXIF `DateTimeOriginal`；
2. EXIF `DateTimeDigitized`；
3. EXIF `DateTime`；
4. 可信文件名中的 `YYYYMMDD`、`YYYY-MM-DD`、Unix 秒/毫秒时间戳；
5. 文件创建时间或修改时间，仅作排序参考。

“可信文件名”指文件名确实包含时间信息，并且用户或既有命名规则确认该含义。普通流水号不能当日期。

没有可信时间时：

- 标记 `needs_confirmation`；
- 让用户指定日期或相对顺序；
- 不根据照片看起来像多大、季节、衣着或事件氛围猜日期。

## 联系表与查重

```powershell
python scripts\make_contact_sheet.py "E:\素材目录" --output work\contact-sheet.jpg
python scripts\detect_duplicates.py "E:\素材目录" --threshold 4 --json work\duplicates.json
```

- 精确重复通常可以只保留一张，但必须让用户确认是否需要全部保留。
- 近重复可能是连拍、轻微修图或不同版本，不要自动删除。
- 联系表用于选片和顺序确认，不替代原图。

## 重命名

默认 dry-run：

```powershell
python scripts\organize_by_time.py "E:\素材目录" --event 周岁照
```

确认预览后执行：

```powershell
python scripts\organize_by_time.py "E:\素材目录" --event 周岁照 --apply
```

规则：

- 格式 `YYYYMMDD_事件_01.ext`；
- 同一日期序号从 `01` 连续；
- 不同日期分别编号；
- 保留原扩展名和内容；
- 有重名先报告，不覆盖；
- 日期不确定项跳过或中止；
- 执行后生成或更新 `命名对照表.txt`，如果旧表存在则先备份。

对照表至少包含：新文件名、原文件名、拍摄时间、时间来源、可信度或备注。

## 执行后核对

- 原文件数量 = 新文件数量 = 对照表记录数；
- 命名格式全部合规；
- 同一天序号连续；
- 无重复目标名；
- 没有内容哈希改变（改名前后比对）；
- 旧名称与新名称一一对应。

