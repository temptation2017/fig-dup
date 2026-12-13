# fig-dup

在本地文件夹里查找**重复或近似重复的图片**：完全相同的文件、缩放 / 重新压缩 / 轻微调色后的近似图、水平翻转的图；可选检测 90°/180°/270° 旋转和裁剪。结果按组输出到终端或 JSON，也可以生成一个单文件 HTML 报告，把疑似重复的图并排展示。

所有计算都在本机完成，不上传任何图片，也不会修改或删除文件。

![HTML 报告截图](docs/report.png)

## 功能

- 递归扫描目录（`--no-recursive` 可关闭），支持 png、jpg、webp、gif、bmp、tiff 等 Pillow 能读取的常见格式；动图只取第一帧，按 EXIF 方向摆正后再比较。
- 完全相同：比较文件内容的 SHA-256。
- 近似重复：dHash + pHash 组合判断（两者的汉明距离都不超过阈值），aHash 一并算出并显示作参考。
- 水平翻转检测默认开启，`--no-flip` 关闭。
- `--rotations`：额外检测 90°/180°/270° 旋转、垂直翻转和两种对角翻转。
- `--crops`：额外检测裁剪（含裁剪后再翻转），用缩放后的模板匹配。
- `--threshold` 调整近似判定阈值；`--min-size` 忽略过小的图标。
- 用并查集把两两匹配的图片聚成组。
- 终端表格、`--json` 输出；`--html report.html` 生成单文件报告，缩略图以 base64 内嵌，不引用任何外部资源。
- `demo` 子命令用代码生成示例图片。

## 安装

需要 Python 3.9+。

```bash
git clone https://github.com/temptation2017/fig-dup.git
cd fig-dup
pip install -r requirements.txt
```

之后可以直接运行 `python3 -m figdup ...`，或 `./fig-dup ...`。

## 用法

```text
python3 -m figdup [选项] [目录或文件 ...]

  -t, --threshold N        近似重复的汉明距离阈值，0-32，默认 8，越大越宽松
  --min-size N             忽略宽或高小于 N 的图片
  --no-flip                不检测水平翻转
  --rotations              同时检测旋转和垂直翻转
  --crops                  同时检测裁剪（较慢）
  --crop-threshold F       裁剪判定的相关度阈值，默认 0.85
  --no-recursive           不进入子目录
  --json                   以 JSON 输出
  --html FILE              生成单文件 HTML 报告
```

不给路径时扫描当前目录。

### 示例数据

`examples/` 里的图片全部由代码绘制（几何图形和合成图案），包含：原图、字节级复制、缩小并重新压缩的 jpg、调亮后的 webp、水平翻转、旋转 90°、裁剪、三张互不相同的图，以及一对重复的小图标。重新生成：

```bash
python3 -m figdup demo -o examples
```

### 默认扫描

```bash
python3 -m figdup examples
```

```text
组 1：5 张，可节省约 49.7 KB
  examples/backup/cells_a_copy.png  480x360  20.3 KB  基准
  examples/cells_a.png              480x360  20.3 KB  完全相同 ← cells_a_copy.png
  examples/cells_a_bright.webp      480x360   5.5 KB  近似重复 距离 4 ← cells_a_copy.png
  examples/cells_a_mirror.png       480x360  20.0 KB  水平翻转 距离 0 ← cells_a_copy.png
  examples/cells_a_small.jpg        240x180   3.9 KB  近似重复 距离 0 ← cells_a_copy.png

组 2：2 张，可节省约 1.0 KB
  examples/icon_small.png       24x24  1.0 KB  基准
  examples/icon_small_copy.png  24x24  1.0 KB  完全相同 ← icon_small.png

扫描 13 张，2 组疑似重复，涉及 7 张，跳过 0 个文件。
```

每行末尾是这张图与组内某张图的匹配关系，“距离”是 dHash 与 pHash 汉明距离中较大的一个。“可节省”是组内除最大文件外其余文件大小之和，仅供参考。

### 加上旋转、裁剪，并忽略小图标

```bash
python3 -m figdup examples --rotations --crops --min-size 32
```

```text
组 1：5 张，可节省约 49.7 KB
  examples/backup/cells_a_copy.png  480x360  20.3 KB  基准
  examples/cells_a.png              480x360  20.3 KB  完全相同 ← cells_a_copy.png
  examples/cells_a_bright.webp      480x360   5.5 KB  近似重复 距离 4 ← cells_a_copy.png
  examples/cells_a_mirror.png       480x360  20.0 KB  水平翻转 距离 0 ← cells_a_copy.png
  examples/cells_a_small.jpg        240x180   3.9 KB  近似重复 距离 0 ← cells_a_copy.png

组 2：3 张，可节省约 33.5 KB
  examples/backup/blots_b_crop.png  400x310  16.8 KB  基准
  examples/blots_b.jpg              480x360  16.7 KB  旋转/翻转(旋转270°) 距离 0 ← blots_b_rot90.png
  examples/blots_b_rot90.png        360x480  20.1 KB  旋转/翻转(旋转270°) 距离 0 ← blots_b.jpg

扫描 11 张，2 组疑似重复，涉及 8 张，跳过 2 个文件。
```

### JSON

```bash
python3 -m figdup examples --json > result.json
```

输出包含 `scanned`、`skipped`、`group_count` 和 `groups`。每个组列出 `files`（路径、尺寸、字节数、sha256）和两两之间的 `matches`：

```json
{
  "a": "examples/backup/cells_a_copy.png",
  "b": "examples/cells_a_bright.webp",
  "kind": "near",
  "label": "近似重复",
  "transform": "原图",
  "dhash": 4,
  "phash": 0,
  "ahash": 1,
  "distance": 4
}
```

`kind` 取值：`exact` 完全相同、`near` 近似重复、`flip` 水平翻转、`rotate` 旋转/翻转、`crop` 裁剪、`crop-flip` 裁剪并水平翻转。裁剪匹配会多一个 `crop_score` 字段。

### HTML 报告

```bash
python3 -m figdup examples --rotations --crops --html report.html
```

报告是单个 HTML 文件，可以直接发给别人或离线打开：

- 每组一个区块，标题写明张数、可节省空间和组内出现的判定类型。
- 组内图片以缩略图并排展示，下面标注路径、尺寸、格式和大小，方便肉眼核对。
- 下方表格列出组内每一对匹配：判定原因、dHash / pHash / aHash 汉明距离、对齐变换，以及裁剪匹配的相关度。
- 读取失败或被 `--min-size` 忽略的文件列在末尾。

截图见页首。

## 算法简述

1. **精确重复**：对文件字节计算 SHA-256，相同即为一组，不再做感知比较。
2. **感知哈希**：把图片转灰度并缩小后计算三种 64 位哈希：
   - dHash：比较相邻像素的亮度变化，对缩放和压缩比较稳。
   - pHash：对 32×32 灰度图做 DCT，取左上角 8×8 低频系数与其中位数比较，对轻微调色、模糊比较稳。
   - aHash：与平均亮度比较，只作参考显示，不参与判定。
3. **判定**：dHash 与 pHash 的汉明距离都 ≤ `--threshold`（默认 8）才算近似。两个哈希互相约束，能减少单一哈希的误报。
4. **翻转与旋转**：对第二张图做水平翻转（或 `--rotations` 下的其余二面体变换）后再算哈希，与第一张比较；同时反向比较一次。
5. **裁剪**：把一张图当作模板，在另一张缩小后的灰度图上按多个尺度滑动，用 FFT 计算归一化互相关，取最大值；相关度 ≥ `--crop-threshold` 判为裁剪。两个方向、以及翻转后的模板都会尝试。只在哈希比较没有命中时才做。
6. **分组**：所有匹配的图片对用并查集合并，连通的图片归为一组。

## 限制

- 感知哈希比较的是整体构图。同一画面被大幅裁掉、加了大面积文字或边框、或者只是局部相似（例如同一实验的不同视野）时，可能漏检或需要人工判断。
- 裁剪检测要求裁剪区域的长边不小于原图长边的约 45%，且内容有足够细节；纯色或几乎空白的区域会被跳过。裁剪同时又旋转的情况不支持。
- 旋转只支持 90° 的整数倍；任意角度的小幅旋转（如 5°）不保证识别。
- 两两比较的复杂度随图片数量平方增长。默认模式几千张图可以接受；`--crops` 每对要做多次模板匹配，图片很多时会明显变慢。
- 结果是“疑似重复”，删除前请看 HTML 报告人工确认。

## 后续可改进

- 用 BK 树或分桶减少两两比较次数，支持上万张图。
- 支持任意角度旋转和局部相似区域检测（特征点匹配）。
- 增加按组分目录、生成待删除清单等整理功能（仍需人工确认）。
- 多进程并行计算哈希。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 许可证

[MIT](LICENSE) © 2026 temptation2017
