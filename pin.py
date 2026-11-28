#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pintool — 把多张图片沿一个方向拼接成一张

特点:
  * 单向拼接: 从左到右 / 从右到左 / 从上到下 / 从下到上
  * 只对齐接缝: 上下拼接统一宽度, 左右拼接统一高度, 另一维各按比例
  * 固定格数: 图片不够时用纯色补齐, 多了截断
  * 无损优先: 尺寸一致时逐像素原样拷贝, 不做任何重采样
  * 无配置文件: 配置走环境变量, 命令行参数可临时覆盖

环境变量:
  PIN_PATH     递归搜索图片的根目录, 多个用路径分隔符隔开
  PIN_EXCLUDE  搜索时跳过的路径片段, 多个用路径分隔符隔开
  PIN_OUT      默认输出目录
  PIN_TRASH    回收站目录
  PIN_NAME     自动命名模板 (strftime 格式)
  PIN_DIR      默认方向 right / down / left / up
  PIN_COLOR    填充色 / 留边色 / 透明底
  PIN_DELETE   是否默认把源图移入回收站 (1/0)

用法示例:
  pin -d down -n 10 shot1.png shot2.png shot3.png
  pin -d right -n 3 -c "#eeeeee" -o row1.png a.png b.png
  pin -d down -n 7 -D row1.png row2.png row3.png
"""

import argparse
import os
import re
import shutil
import sys
import time
from pathlib import Path

try:
    from PIL import Image, ImageColor, ImageOps
except ImportError:  # pragma: no cover
    sys.stderr.write(
        "错误: 缺少 Pillow。\n"
        "  PC    : pip install pillow\n"
        "  Termux: pkg install python-pillow\n"
    )
    raise SystemExit(1)

try:
    LANCZOS = Image.Resampling.LANCZOS
except AttributeError:  # Pillow < 9.1
    LANCZOS = Image.LANCZOS

# 长截图很容易超过 Pillow 默认的解压炸弹阈值, 这里关闭, 由 MAX_PIXELS 自己把关
Image.MAX_IMAGE_PIXELS = None

VERSION = "0.1.0"
DEFAULT_COLOR = "#ffffff"
DEFAULT_NAME = "pin_%Y%m%d_%H%M%S"
DEFAULT_EXCLUDE = "pintool_trash:_trash:.thumbnails:.trash"
DIRECTIONS = ("right", "left", "down", "up")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif"}
MAX_PIXELS = 300_000_000  # 输出图片总像素上限, 超过直接报错


# ---------------------------------------------------------------- 基础工具


def die(msg, code=1):
    """打印错误并退出。"""
    sys.stderr.write("错误: %s\n" % msg)
    raise SystemExit(code)


def default_out_dir():
    """按平台给默认输出目录。"""
    if os.path.isdir("/sdcard"):  # Termux
        return "/sdcard/Pictures/pintool"
    return str(Path.home() / "Pictures" / "pintool")


def env_str(name, default):
    """读字符串环境变量, 空值视为未设置。"""
    value = os.environ.get(name, "").strip()
    return value or default


def env_bool(name, default):
    """读布尔环境变量。"""
    value = os.environ.get(name, "").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    return default


def split_paths(raw):
    """把环境变量里的路径列表拆开。

    正常按 os.pathsep 拆; 但 Git Bash 里习惯用 ':' 写多路径, 而 Windows 下
    Python 的 os.pathsep 是 ';', 所以再兜一层: 只拆出一段且含 ':' 时按 ':'
    拆, 并保护盘符 (C:\\x 不能被切开)。
    """
    raw = (raw or "").strip()
    if not raw:
        return []
    parts = raw.split(os.pathsep)
    if len(parts) == 1 and ":" in raw and os.pathsep != ":":
        parts = _split_colon(raw)
    return [p.strip() for p in parts if p.strip()]


def _split_colon(raw):
    """按 ':' 拆路径, 单字母段视为盘符与后一段合并。"""
    out, buf = [], ""
    for piece in raw.split(":"):
        if buf:
            out.append(buf + ":" + piece)
            buf = ""
        elif len(piece) == 1 and piece.isalpha():
            buf = piece
        else:
            out.append(piece)
    if buf:
        out.append(buf)
    return out


def parse_color(value):
    """把 #fff / #ffffff / #ffffff80 之类的颜色转成 RGBA 元组。"""
    text = (value or "").strip()
    if not text:
        die("颜色不能为空, 例如 -c \"#ffffff\"")
    try:
        rgb = ImageColor.getrgb(text)
    except ValueError:
        die("无法识别的颜色: %s (示例: #fff / #ffffff / #ffffff80)" % text)
    if len(rgb) == 4:
        return rgb
    return (rgb[0], rgb[1], rgb[2], 255)


def probe_size(path):
    """只读文件头拿尺寸, 同时按 EXIF 方向校正宽高。"""
    with Image.open(path) as im:
        width, height = im.size
        try:
            orientation = im.getexif().get(274, 1)
        except Exception:
            orientation = 1
    if orientation in (5, 6, 7, 8):  # 旋转 90/270 度, 宽高互换
        width, height = height, width
    return width, height


def load_image(path):
    """解码图片, 校正 EXIF 方向, 统一成 RGBA。

    用 with 及时关掉文件句柄: Windows 下句柄没释放会让后面的 --delete 移动失败。
    """
    try:
        with Image.open(path) as source:
            im = ImageOps.exif_transpose(source).convert("RGBA")
            im.load()
    except Exception as exc:
        die("无法读取图片 %s: %s" % (path, exc))
    return im


# ---------------------------------------------------------------- 输入路径解析


def _is_excluded(path, excludes):
    """路径里只要出现任一排除片段就跳过。"""
    normalized = str(path).replace("\\", "/")
    return any(ex and ex in normalized for ex in excludes)


def find_images(names, roots, excludes):
    """把命令行给的图片名解析成真实路径。

    规则:
      1. 当前目录 / 绝对路径 / ~ 展开后存在, 直接用;
      2. 否则在 PIN_PATH 各根目录下递归查找, 跳过 PIN_EXCLUDE;
         带后缀按完整文件名匹配, 不带后缀按主干名匹配 (手机重命名界面不显示后缀);
      3. 找不到或多个同名候选时报错, 不猜。
    """
    resolved = {}
    pending = []
    for name in names:
        candidate = Path(name).expanduser()
        if candidate.exists():
            resolved[name] = candidate
        else:
            pending.append(name)

    if not pending:
        return [resolved[n] for n in names]

    if not roots:
        missing = ", ".join(pending)
        die("找不到图片: %s\n(没有设置 PIN_PATH, 只能识别当前目录或带路径的文件)" % missing)

    # 带后缀的输入按完整文件名精确匹配; 不带后缀的按主干名匹配所有图片
    exact_names = set()
    stems = set()
    for name in pending:
        path = Path(name)
        if path.suffix:
            exact_names.add(path.name)
        else:
            stems.add(path.name)

    found = {}
    scanned_roots = [r for r in roots if Path(r).is_dir()]

    for root in scanned_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            if _is_excluded(dirpath, excludes):
                dirnames[:] = []  # 命中排除项就不再往下走
                continue
            for filename in filenames:
                if filename in exact_names:
                    found.setdefault(("name", filename), []).append(Path(dirpath) / filename)
                if Path(filename).suffix.lower() in IMAGE_EXTS:
                    stem = Path(filename).stem
                    if stem in stems:
                        found.setdefault(("stem", stem), []).append(Path(dirpath) / filename)

    for name in pending:
        path = Path(name)
        key = ("name", path.name) if path.suffix else ("stem", path.name)
        hits = found.get(key, [])
        if not hits:
            tip = "\n搜索过: %s" % " , ".join(scanned_roots) if scanned_roots else ""
            if excludes:
                tip += "\n已排除: %s" % " , ".join(excludes)
            die("找不到图片: %s%s" % (name, tip))
        if len(hits) > 1:
            listing = "\n  ".join(str(h) for h in hits[:8])
            die(
                "图片名有歧义: %s (找到 %d 个)\n  %s\n请改用完整路径, 或把该目录加进 PIN_EXCLUDE"
                % (name, len(hits), listing)
            )
        resolved[name] = hits[0]

    return [resolved[n] for n in names]


# ---------------------------------------------------------------- 尺寸与拼接


def fit_into(img, size, mode, allow_upscale, background):
    """把一张图放进指定尺寸的格子。

    contain: 等比缩放到放得下, 居中, 余下留底色 (默认; 不放大以保文字清晰)
    cover  : 等比缩放到铺满, 居中裁剪
    stretch: 直接拉伸到格子尺寸 (会变形)
    """
    cell_w, cell_h = size
    width, height = img.size

    if (width, height) == (cell_w, cell_h):
        return img  # 尺寸一致, 原样返回, 像素级无损

    if mode == "stretch":
        return img.resize((cell_w, cell_h), LANCZOS)

    if mode == "cover":
        scale = max(cell_w / width, cell_h / height)
        new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
        resized = img.resize((new_w, new_h), LANCZOS)
        left = max(0, (new_w - cell_w) // 2)
        top = max(0, (new_h - cell_h) // 2)
        return resized.crop((left, top, left + cell_w, top + cell_h))

    # contain
    scale = min(cell_w / width, cell_h / height)
    if scale >= 1.0 and not allow_upscale:
        scale = 1.0  # 只缩不放
    new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
    resized = img if (new_w, new_h) == (width, height) else img.resize((new_w, new_h), LANCZOS)

    cell = Image.new("RGBA", (cell_w, cell_h), background)
    cell.alpha_composite(resized, ((cell_w - new_w) // 2, (cell_h - new_h) // 2))
    return cell


def compose(paths, cell_w, cell_h, direction, count, gap, background, fit, allow_upscale,
            max_pixels=MAX_PIXELS):
    """生成最终画布。

    paths 是已经排好序的输入路径; 逐张加载、粘贴、随即释放, 内存峰值只多一张图。
    images 之外的空格直接由画布底色填充。
    """
    horizontal = direction in ("right", "left")

    if horizontal:
        total_w = cell_w * count + gap * (count - 1)
        total_h = cell_h
    else:
        total_w = cell_w
        total_h = cell_h * count + gap * (count - 1)

    if total_w * total_h > max_pixels:
        die(
            "输出过大: %d x %d = %.1f 万像素, 超过上限 %.0f 万。\n"
            "请用 --size 缩小格子, 或加 --force 强制继续"
            % (total_w, total_h, total_w * total_h / 10000, max_pixels / 10000)
        )

    canvas = Image.new("RGBA", (total_w, total_h), background)

    for index, path in enumerate(paths):
        image = load_image(path)
        cell = fit_into(image, (cell_w, cell_h), fit, allow_upscale, background)
        if horizontal:
            x = index * (cell_w + gap)
            y = 0
        else:
            x = 0
            y = index * (cell_h + gap)
        canvas.alpha_composite(cell, (x, y))
        del image, cell  # 及时释放, 别让 N 张图同时占内存

    return canvas


def compose_strip(paths, direction, count, gap, background, base_size, target,
                  max_pixels=MAX_PIXELS):
    """条带模式: 只对齐接缝那一维, 另一维各自保留比例。

    上下拼接(down/up): 统一宽度 = target, 每张等比缩放到该宽度, 高度按比例, 首尾相接
    左右拼接(right/left): 统一高度 = target, 每张等比缩放到该高度, 宽度按比例
    缺位补的纯色块尺寸 = 基准图缩放后的尺寸
    """
    horizontal = direction in ("right", "left")
    base_w, base_h = base_size

    if horizontal:
        base_cell = (max(1, round(base_w * target / base_h)), target)
    else:
        base_cell = (target, max(1, round(base_h * target / base_w)))

    sizes = []
    for path in paths:
        width, height = probe_size(path)
        if horizontal:
            sizes.append((max(1, round(width * target / height)), target))
        else:
            sizes.append((target, max(1, round(height * target / width))))
    sizes += [base_cell] * (count - len(sizes))  # 补空格子

    if horizontal:
        total_w = sum(s[0] for s in sizes) + gap * (len(sizes) - 1)
        total_h = target
    else:
        total_w = target
        total_h = sum(s[1] for s in sizes) + gap * (len(sizes) - 1)

    if total_w * total_h > max_pixels:
        die(
            "输出过大: %d x %d = %.1f 万像素, 超过上限 %.0f 万。\n"
            "请用 --size 缩小对齐轴, 或加 --force 强制继续"
            % (total_w, total_h, total_w * total_h / 10000, max_pixels / 10000)
        )

    canvas = Image.new("RGBA", (total_w, total_h), background)
    cursor = 0
    for index, path in enumerate(paths):
        size = sizes[index]
        image = load_image(path)
        if image.size != size:
            image = image.resize(size, LANCZOS)
        if horizontal:
            canvas.alpha_composite(image, (cursor, 0))
            cursor += size[0] + gap
        else:
            canvas.alpha_composite(image, (0, cursor))
            cursor += size[1] + gap
        del image  # 及时释放

    return canvas


# ---------------------------------------------------------------- 输出


def auto_name(directory, template, suffix):
    """按模板生成不重名的输出路径。"""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime(template)
    target = directory / (stamp + suffix)
    index = 1
    while target.exists():
        target = directory / ("%s_%d%s" % (stamp, index, suffix))
        index += 1
    return target


def resolve_output(output_arg, out_dir, template, suffix):
    """决定最终写到哪个文件。

    -o 是已存在的目录 / 以斜杠结尾 -> 当目录, 自动命名;
    -o 是文件路径 -> 原样使用, 自动补 .png;
    没给 -o -> PIN_OUT 目录 + 自动命名。
    """
    if not output_arg:
        return auto_name(out_dir, template, suffix)

    text = str(output_arg)
    candidate = Path(text).expanduser()

    if candidate.is_dir() or text.endswith(("/", "\\")):
        return auto_name(candidate, template, suffix)

    if not candidate.suffix:
        candidate = candidate.with_suffix(suffix)
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return candidate


def save_image(image, path, quality):
    """按后缀保存: .png 无损, .jpg 编码时关掉色度抽样以免糊文字。"""
    suffix = path.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        if image.mode == "RGBA" and image.getchannel("A").getextrema() != (255, 255):
            sys.stderr.write("警告: JPEG 不支持透明, 透明部分会变黑\n")
        image.convert("RGB").save(path, "JPEG", quality=quality, subsampling=0)
    elif suffix in (".png", ""):
        if image.mode == "RGBA" and image.getchannel("A").getextrema() == (255, 255):
            image = image.convert("RGB")  # 全不透明, 去掉 alpha 通道省体积
        image.save(path, "PNG")
    else:
        image.save(path)  # 交给 Pillow 按后缀推断格式


def move_to_trash(paths, trash_dir):
    """把源图移进回收站的时间戳子目录, 返回 (目标目录, 数量)。"""
    trash_root = Path(trash_dir)
    batch = trash_root / time.strftime("%Y%m%d_%H%M%S")
    batch.mkdir(parents=True, exist_ok=True)
    # .nomedia 让相册和媒体库不索引这个目录
    nomedia = trash_root / ".nomedia"
    if not nomedia.exists():
        nomedia.touch()

    moved = 0
    for source in paths:
        target = batch / source.name
        index = 1
        while target.exists():
            target = batch / ("%s_%d%s" % (source.stem, index, source.suffix))
            index += 1
        shutil.move(str(source), str(target))
        moved += 1
    return batch, moved


# ---------------------------------------------------------------- 命令行


def build_parser():
    parser = argparse.ArgumentParser(
        prog="pin",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="把多张图片沿一个方向拼接成一张(固定格数, 不足用纯色补齐)",
        epilog=(
            "方向:\n"
            "  right  从左到右(默认)   left   从右到左\n"
            "  down   从上到下         up     从下到上\n"
            "\n"
            "示例:\n"
            "  pin -d down -n 10 shot*.png          # 10 格竖排\n"
            "  pin -d down 长图.png 二维码.png      # 上下拼: 宽度对齐, 高度各按比例\n"
            "  pin -d right -n 3 a.png b.png        # 3 格横排, 缺 1 格补白\n"
            "  pin -d down -n 7 -D row1.png row2.png  # 拼完把 row* 移入回收站\n"
            "  pin -d right -n 3 row1.png ...       # 两段拼出网格\n"
            "\n"
            "环境变量: PIN_PATH PIN_EXCLUDE PIN_OUT PIN_TRASH PIN_NAME PIN_DIR PIN_COLOR PIN_DELETE\n"
        ),
    )
    parser.add_argument("images", nargs="+", help="输入图片; 可写文件名, 由 PIN_PATH 递归查找")
    parser.add_argument(
        "-d", "--direction", choices=DIRECTIONS,
        help="拼接方向, 默认取 PIN_DIR, 再退回 right",
    )
    parser.add_argument(
        "-n", "--count", type=int,
        help="总格数; 图片不够则补纯色, 多余则截断取前 N 张",
    )
    parser.add_argument("-c", "--color", help="填充/留边/透明底颜色, 默认取 PIN_COLOR")
    parser.add_argument("--base", help="以第几张图为格子基准(从 1 开始), 或 max")
    parser.add_argument("--size", help="指定尺寸, 如 1080x2400; 条带模式只取对齐轴那个值")
    parser.add_argument(
        "--fit", choices=("strip", "contain", "cover", "stretch"),
        help="strip=条带模式(默认, 上下拼对齐宽度/左右拼对齐高度); contain/cover/stretch=固定格子",
    )
    parser.add_argument("--upscale", action="store_true", help="固定格子模式下允许放大小图(默认禁止)")
    parser.add_argument("--gap", type=int, help="格子间距像素, 默认 0")
    parser.add_argument("-q", "--quality", type=int, help="JPEG 质量 1-100, 默认 95")
    parser.add_argument("-o", "--output", help="输出文件或目录; 不写则落 PIN_OUT 并自动命名")
    parser.add_argument("-D", "--delete", action="store_true", help="拼完把参与拼接的源图移入回收站")
    parser.add_argument("--trash", help="回收站目录, 默认取 PIN_TRASH")
    parser.add_argument("--force", action="store_true", help="忽略输出像素上限")
    parser.add_argument("--version", action="version", version="pintool " + VERSION)
    return parser


def main(argv=None):
    # 终端一律按 UTF-8 输出, 避免 Windows 控制台按 GBK 解码中文出错
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    direction = args.direction or env_str("PIN_DIR", "right")
    if direction not in DIRECTIONS:
        die("PIN_DIR 取值不对: %s (只能 right/left/down/up)" % direction)

    color_value = args.color or env_str("PIN_COLOR", DEFAULT_COLOR)
    background = parse_color(color_value)

    fit = args.fit or "strip"
    gap = 0 if args.gap is None else args.gap
    if gap < 0:
        die("--gap 不能是负数")
    quality = 95 if args.quality is None else args.quality
    if not 1 <= quality <= 100:
        die("--quality 必须在 1-100 之间")

    out_dir = env_str("PIN_OUT", default_out_dir())
    name_template = env_str("PIN_NAME", DEFAULT_NAME)
    trash_dir = args.trash or env_str("PIN_TRASH", str(Path(out_dir) / "pintool_trash"))

    roots = split_paths(env_str("PIN_PATH", ""))
    excludes = split_paths(env_str("PIN_EXCLUDE", DEFAULT_EXCLUDE))

    # 1. 解析输入
    paths = find_images(args.images, roots, excludes)

    # 2. 解析基准图序号
    if args.base and args.base.strip().lower() == "max":
        base_index = None
    elif args.base:
        try:
            base_index = int(args.base) - 1
        except ValueError:
            die("--base 只能是数字或 max: %s" % args.base)
        if base_index < 0 or base_index >= len(paths):
            die("--base 超出范围: %d (共 %d 张图)" % (base_index + 1, len(paths)))
    else:
        base_index = 0

    # 3. 截断到需要的格数
    count = len(paths) if args.count is None else args.count
    if count < 1:
        die("--count 至少为 1")
    used = paths[:count]
    if len(paths) > count:
        sys.stderr.write("提示: 图片 %d 张, 只取前 %d 张, 其余忽略\n" % (len(paths), count))

    # 4. 按方向决定粘贴顺序 (left/up 相当于反序)
    ordered = list(reversed(used)) if direction in ("left", "up") else used

    # 5. 拼接
    max_pixels = 10 ** 12 if args.force else MAX_PIXELS
    horizontal = direction in ("right", "left")
    target = None

    if fit == "strip":
        # 条带模式: 上下拼接对齐宽度, 左右拼接对齐高度
        if base_index is None:
            probe_all = [probe_size(p) for p in paths]
            if horizontal:
                target = max(s[1] for s in probe_all)
                base_size = max(probe_all, key=lambda s: s[1])
            else:
                target = max(s[0] for s in probe_all)
                base_size = max(probe_all, key=lambda s: s[0])
        else:
            base_size = probe_size(paths[base_index])
            target = base_size[1] if horizontal else base_size[0]

        if args.size:
            match = re.fullmatch(r"(\d+)\s*[xX*]\s*(\d+)", args.size.strip())
            if not match:
                die("--size 格式不对: %s (示例: 1080x2400)" % args.size)
            size_w, size_h = int(match.group(1)), int(match.group(2))
            if size_w <= 0 or size_h <= 0:
                die("--size 必须是正整数")
            target = size_h if horizontal else size_w
        if target <= 0:
            die("对齐轴尺寸无效")

        canvas = compose_strip(
            ordered, direction, count, gap, background, base_size, target, max_pixels,
        )
        cell_w, cell_h = base_size
    else:
        # 固定格子模式
        cell = None
        if args.size:
            match = re.fullmatch(r"(\d+)\s*[xX*]\s*(\d+)", args.size.strip())
            if not match:
                die("--size 格式不对: %s (示例: 1080x2400)" % args.size)
            cell = (int(match.group(1)), int(match.group(2)))
            if cell[0] <= 0 or cell[1] <= 0:
                die("--size 必须是正整数")
        if cell is None:
            if base_index is None:
                probe_all = [probe_size(p) for p in paths]
                cell = (max(s[0] for s in probe_all), max(s[1] for s in probe_all))
            else:
                cell = probe_size(paths[base_index])
        cell_w, cell_h = cell
        canvas = compose(
            ordered, cell_w, cell_h, direction, count,
            gap, background, fit, args.upscale, max_pixels,
        )

    # 6. 保存
    suffix = ".png"
    output_path = resolve_output(args.output, out_dir, name_template, suffix)
    if output_path.suffix.lower() in (".jpg", ".jpeg"):
        suffix = output_path.suffix.lower()
    save_image(canvas, output_path, quality)

    # 7. 可选: 移入回收站
    trash_note = ""
    if args.delete or env_bool("PIN_DELETE", False):
        batch, moved = move_to_trash(used, trash_dir)
        trash_note = "\n回收  %d 张 -> %s" % (moved, batch)

    width, height = canvas.size
    layout = "%d x %d" % (count, 1) if horizontal else "1 x %d" % count
    if fit == "strip":
        axis = "高度" if horizontal else "宽度"
        detail = "%s对齐 %d, 条带拼接, 布局 %s, 方向 %s" % (axis, target, layout, direction)
    else:
        detail = "格子 %d x %d, 布局 %s, 方向 %s" % (cell_w, cell_h, layout, direction)
    print("输出  %s" % output_path)
    print("尺寸  %d x %d  (%s)" % (width, height, detail))
    print("填充  %d 格" % (count - len(used)) if len(used) < count else "填充  0 格")
    if trash_note:
        print(trash_note.strip())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        sys.stderr.write("\n已中断\n")
        raise SystemExit(130)
