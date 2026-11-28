# pintool

把多张图片沿一个方向拼成一张。适合拼截图、聊天记录、评论区这类文字长图。

- **单向拼接**：从左到右 / 从右到左 / 从上到下 / 从下到上
- **只对齐接缝**：上下拼接统一宽度、左右拼接统一高度，另一维各按比例，不做成统一格子
- **固定格数**：图片不够用纯色补齐，多了截断
- **文字不糊**：尺寸一致时逐像素原样拷贝，不做任何重采样
- **无配置文件**：配置走环境变量，命令行参数随用随改
- **一份代码**：Windows 和 Termux 跑同一个 `pin.py`

## 安装

PC（有 Python 3.8+ 即可）：

```bash
pip install pillow
```

手机 Termux：

```bash
pkg install -y python python-pillow
```

## 配置（可选）

所有配置都有内置默认，不配也能用。想固定偏好就写进 shell 配置：

- Termux：`~/.zshrc`
- PC Git Bash：`~/.bashrc`

模板见 [`pin.zshrc.example`](pin.zshrc.example)。

| 变量 | 含义 | 内置默认 |
|---|---|---|
| `PIN_PATH` | 递归搜索图片的根目录，多个分隔 | 空 |
| `PIN_EXCLUDE` | 搜索时跳过的路径片段 | `pintool_trash:_trash:.thumbnails:.trash` |
| `PIN_OUT` | 默认输出目录 | 手机 `/sdcard/Pictures/pintool`；PC `~/Pictures/pintool` |
| `PIN_TRASH` | 回收站目录 | `PIN_OUT/pintool_trash` |
| `PIN_NAME` | 自动命名模板（strftime） | `pin_%Y%m%d_%H%M%S` |
| `PIN_DIR` | 默认方向 | `right` |
| `PIN_COLOR` | 填充色 / 留边色 / 透明底 | `#ffffff` |
| `PIN_DELETE` | 是否默认删源图 | `0` |

优先级：**命令行参数 > 环境变量 > 内置默认**。

## 用法

```bash
pin [选项] 图片...
```

### 常用示例

```bash
# 10 张截图从上到下，输出到 PIN_OUT 并自动命名
pin -d down -n 10 shot1.png shot2.png shot3.png

# 长图 + 二维码 上下拼接：宽度统一，高度各按比例
pin -d down 长截图.png 二维码.png

# 4 格只有 3 张，第 4 格补白
pin -d down -n 4 a.png b.png c.png

# 横排 3 张，补灰色，指定输出文件
pin -d right -n 3 -c "#eeeeee" -o row1.png a.png b.png c.png

# 拼完把源图移进回收站
pin -d down -n 10 -D shot*.png
```

### 拼 3×7 网格

没有二维网格参数，用两段拼接完成，格子尺寸一致时接缝天然对齐：

```bash
# ① 每行横拼 3 张
pin -d right -n 3 -o row1.png a1.png a2.png a3.png
pin -d right -n 3 -o row2.png b1.png b2.png b3.png
...

# ② 7 条竖拼成一块
pin -d down -n 7 -o final.png row1.png row2.png ... row7.png
```

### 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `-d, --direction` | `right` 从左到右 / `left` 从右到左 / `down` 从上到下 / `up` 从下到上 | `PIN_DIR` 或 `right` |
| `-n, --count` | 总格数；不够补纯色，多了截断取前 N 张 | 图片数量 |
| `-c, --color` | 填充 / 留边 / 透明底颜色，支持 `#fff`、`#ffffff`、`#ffffff80` | `#ffffff` |
| `--base` | 以第几张图为格子基准（从 1 起），或 `max` | `1` |
| `--size` | 指定尺寸，如 `1080x2400`（条带模式只取对齐轴那个值） | 跟随 `--base` |
| `--fit` | `strip` 条带（默认，只对齐接缝）/ `contain` 等比放下 / `cover` 裁剪铺满 / `stretch` 拉伸 | `strip` |
| `--upscale` | 固定格子模式下允许放大小图（默认禁止，保文字） | 关 |
| `--gap` | 格子间距像素 | `0` |
| `-q, --quality` | JPEG 质量 | `95` |
| `-o, --output` | 输出文件或目录；不写则落 `PIN_OUT` 并自动命名 | — |
| `-D, --delete` | 拼完把参与拼接的源图移入回收站 | 关 |
| `--trash` | 回收站目录 | `PIN_TRASH` |
| `--force` | 忽略输出像素上限 | 关 |
| `--version` | 版本号 | — |

## 行为说明

**尺寸相同**：逐像素原样拷贝，输出与源图完全一致，文字绝不糊。

**尺寸不同**（默认条带模式）：只对齐接缝那一维 —— 上下拼接统一宽度、左右拼接统一高度，另一维按比例保留，首尾相接，**不留白也不裁切**。基准取第一张（`--base` 可改），比基准宽度大的缩、小的放。

**固定格子**（`--fit contain/cover/stretch` + `--size`）：每张塞进同一个 W×H 格子，可留白、裁切或拉伸。

**图片不够**：补纯色格，颜色 `-c`。

**图片过多**：只取前 N 张，其余忽略并提示。

**输入查找**：先看当前目录 / 绝对路径；找不到再按 `PIN_PATH` 顺序递归搜索，跳过 `PIN_EXCLUDE`；同名多候选时报错并列出所有路径，不猜。

**可以省略后缀**：写 `截图` 会匹配 `截图.png`、`截图.jpg`（手机重命名界面不显示后缀）。同名存在多个扩展名时同样报歧义。

**非交互调用**：`ssh android 'pin ...'`、Termux:Widget、定时任务不会读 `.zshrc`，所以配置同时写进了 `~/bin/pin` 包装（见 [`pin.wrapper.example`](pin.wrapper.example)），两处兜底。

**输出格式**：`.png` 永远无损；`.jpg` 编码时关闭色度抽样（4:4:4），避免文字边缘发毛。不给后缀按 PNG 处理。

**自动命名**：`PIN_NAME` 是 strftime 模板，重名自动加 `_1`、`_2`。

**回收站**：`-D` 把源图 `mv` 到 `<PIN_TRASH>/<时间戳>/`，原名保留，可整目录搬回；回收站根目录自动放 `.nomedia`，相册不会收录。

## 常见问题

**为什么手机拼图 App 拼长图会糊？**

常见 App 用 GPU 纹理（上限 4096）或 Canvas 渲染，超高的图会被降采样；解码时 `inSampleSize` 又只能按 2 的幂降；导出还常常重编码成 JPEG。本工具是纯 CPU 像素操作，PNG 无损输出，`1080×24000` 也 1:1 拼出来。

**长图发微信变糊？**

那是微信发送时二次压缩，与本工具无关。要保真就发文件/原图。

**手机内存扛得住吗？**

实测 10 张 1080×2400 竖拼约 223MB；21 张拼成 3240×16800 约 435MB。后者建议在 PC 上跑。

**`PIN_PATH` 分隔符**

Windows 下 Python 用 `;`，Linux/Git Bash 用 `:`。脚本会自动兼容这两种写法，并保护盘符不被切坏。

## 自测

```bash
python3 selftest.py
```

会生成合成图并断言尺寸、像素、补齐、截断、搜索、回收站等 22 组行为。部署到手机后可以先跑一次确认环境正常。

## 许可证

[MIT](LICENSE)
