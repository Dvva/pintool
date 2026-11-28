#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pintool 自测：生成合成图，逐项断言输出尺寸与像素。"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

PIN = [sys.executable, str(Path(__file__).with_name("pin.py"))]
work = Path(tempfile.mkdtemp(prefix="pintest_"))
failures = []


def check(label, condition, detail=""):
    if condition:
        print("  PASS  %s" % label)
    else:
        print("  FAIL  %s  %s" % (label, detail))
        failures.append(label)


def mk(name, size, color):
    path = work / name
    Image.new("RGBA", size, color).convert("RGB").save(path)
    return path


def run(args, env=None, cwd=None):
    return subprocess.run(PIN + args, capture_output=True, text=True,
                          env=env, cwd=cwd)


# ---- 固定素材
a = mk("a.png", (100, 150), (255, 0, 0))
b = mk("b.png", (100, 150), (0, 255, 0))
c = mk("c.png", (100, 150), (0, 0, 255))

print("[1] 竖排 3 张，像素 1:1")
out = work / "t1.png"
r = run(["-d", "down", "-o", str(out), str(a), str(b), str(c)])
im = Image.open(out)
check("退出码", r.returncode == 0, r.stderr)
check("尺寸 100x450", im.size == (100, 450), im.size)
check("第1格红", im.getpixel((50, 10))[:3] == (255, 0, 0), im.getpixel((50, 10)))
check("第2格绿", im.getpixel((50, 160))[:3] == (0, 255, 0), im.getpixel((50, 160)))
check("第3格蓝", im.getpixel((50, 310))[:3] == (0, 0, 255), im.getpixel((50, 310)))

print("[2] 4 格只有 3 张，第 4 格纯色补齐")
out = work / "t2.png"
r = run(["-d", "down", "-n", "4", "-c", "#ff00ff", "-o", str(out),
         str(a), str(b), str(c)])
im = Image.open(out)
check("退出码", r.returncode == 0, r.stderr)
check("尺寸 100x600", im.size == (100, 600), im.size)
check("第4格品红", im.getpixel((50, 550))[:3] == (255, 0, 255), im.getpixel((50, 550)))
check("第1格仍是红", im.getpixel((50, 10))[:3] == (255, 0, 0))

print("[3] 横排")
out = work / "t3.png"
r = run(["-d", "right", "-o", str(out), str(a), str(b)])
im = Image.open(out)
check("尺寸 200x150", im.size == (200, 150), im.size)
check("右侧绿", im.getpixel((150, 50))[:3] == (0, 255, 0))

print("[4] 图片多于格数，截断取前 N")
out = work / "t4.png"
r = run(["-d", "right", "-n", "2", "-o", str(out), str(a), str(b), str(c)])
im = Image.open(out)
check("尺寸 200x150", im.size == (200, 150), im.size)
check("提示截断", "只取前 2 张" in r.stderr, r.stderr)

print("[5] 尺寸不同: 左右拼接对齐高度, 宽度各自按比例")
big = mk("big.png", (200, 300), (10, 20, 30))
small = mk("small.png", (50, 50), (200, 100, 50))
out = work / "t5.png"
r = run(["-d", "right", "-o", str(out), str(big), str(small)])
im = Image.open(out)
check("尺寸 500x300", im.size == (500, 300), im.size)
check("大图原样占左侧", im.getpixel((100, 150))[:3] == (10, 20, 30))
check("小图等比放大到 300x300", im.getpixel((400, 150))[:3] == (200, 100, 50))

print("[6] 固定格子模式 + 放大开关")
out = work / "t6.png"
r = run(["-d", "right", "--fit", "contain", "--size", "200x300", "--upscale",
         "-o", str(out), str(big), str(small)])
im = Image.open(out)
check("小图放大后贴左边缘", im.getpixel((205, 100))[:3] == (200, 100, 50),
      im.getpixel((205, 100)))
check("上下仍按比例留白", im.getpixel((205, 5))[:3] == (255, 255, 255),
      im.getpixel((205, 5)))

print("[7] 透明底(固定格子模式)")
out = work / "t7.png"
r = run(["-d", "right", "--fit", "contain", "--size", "200x300",
         "-c", "#ffffff00", "-o", str(out), str(a), str(small)])
im = Image.open(out)
check("模式 RGBA", im.mode == "RGBA", im.mode)
check("留白处透明", im.getpixel((150, 5))[3] == 0, im.getpixel((150, 5)))

print("[8] 环境变量：PIN_OUT + PIN_NAME 自动命名")
env = dict(os.environ)
env["PIN_OUT"] = str(work / "outs")
env["PIN_NAME"] = "auto_%Y"
r = run(["-d", "down", str(a), str(b)], env=env)
files = list((work / "outs").glob("auto_*.png"))
check("退出码", r.returncode == 0, r.stderr)
check("自动命名落盘", len(files) == 1, files)

print("[9] PIN_PATH 递归查找 + PIN_EXCLUDE 排除")
deep = work / "root" / "sub1" / "sub2"
deep.mkdir(parents=True)
Image.new("RGB", (30, 40), (1, 2, 3)).save(deep / "deep.png")
trashdir = work / "root" / "pintool_trash"
trashdir.mkdir()
Image.new("RGB", (30, 40), (9, 9, 9)).save(trashdir / "deep.png")
env2 = dict(os.environ)
env2["PIN_PATH"] = str(work / "root")
env2["PIN_EXCLUDE"] = "pintool_trash"
env2["PIN_OUT"] = str(work / "out2")
r = run(["-d", "down", "-o", str(work / "t9.png"), "deep.png"],
        env=env2, cwd=str(work))
im = Image.open(work / "t9.png")
check("退出码", r.returncode == 0, r.stderr)
check("尺寸 30x40", im.size == (30, 40), im.size)
check("取到非排除目录那张", im.getpixel((15, 20))[:3] == (1, 2, 3),
      im.getpixel((15, 20)))

print("[9b] 省略后缀匹配（手机重命名界面不显示后缀）")
Image.new("RGB", (20, 20), (3, 3, 3)).save(work / "root" / "sub1" / "sub2" / "nomini.png")
r = run(["-d", "down", "-o", str(work / "t9b.png"), "nomini"],
        env=env2, cwd=str(work))
check("无后缀能找到", r.returncode == 0, r.stderr)
check("尺寸 20x20", Image.open(work / "t9b.png").size == (20, 20),
      Image.open(work / "t9b.png").size)

print("[9c] 无后缀命中多个扩展名 -> 报歧义")
Image.new("RGB", (20, 20), (4, 4, 4)).save(work / "root" / "sub1" / "sub2" / "nomini.jpg")
r = run(["-d", "down", "-o", str(work / "t9c.png"), "nomini"],
        env=env2, cwd=str(work))
check("失败退出", r.returncode != 0, r.returncode)
check("提示歧义", "歧义" in r.stderr, r.stderr)

print("[10] 同名多候选 -> 报歧义，不猜")
Image.new("RGB", (30, 40), (5, 5, 5)).save(work / "root" / "sub1" / "deep.png")
r = run(["-d", "down", "-o", str(work / "t10.png"), "deep.png"],
        env=env2, cwd=str(work))
check("失败退出", r.returncode != 0, r.returncode)
check("提示歧义", "歧义" in r.stderr, r.stderr)

print("[11] --delete 移入回收站 + .nomedia")
d1 = mk("d1.png", (10, 10), (1, 1, 1))
d2 = mk("d2.png", (10, 10), (2, 2, 2))
trash = work / "trash"
r = run(["-d", "down", "-D", "--trash", str(trash),
         "-o", str(work / "t11.png"), str(d1), str(d2)])
check("退出码", r.returncode == 0, r.stderr)
check("源图已移走", not d1.exists() and not d2.exists())
check(".nomedia 存在", (trash / ".nomedia").exists())
batches = [p for p in trash.iterdir() if p.is_dir()]
check("一个时间戳批次", len(batches) == 1, batches)
check("批次内 2 张", len(list(batches[0].iterdir())) == 2 if batches else False)

print("[12] left 方向反转顺序")
out = work / "t12.png"
r = run(["-d", "left", "-o", str(out), str(a), str(b), str(c)])
im = Image.open(out)
check("尺寸 300x150", im.size == (300, 150), im.size)
check("最左边是 c(蓝)", im.getpixel((50, 50))[:3] == (0, 0, 255), im.getpixel((50, 50)))

print("[13] 非法颜色 5 位要报错")
r = run(["-c", "#fffff", "-o", str(work / "x.png"), str(a)])
check("失败退出", r.returncode != 0, r.returncode)
check("提示颜色", "颜色" in r.stderr, r.stderr)

print("[14] 两段拼出 3x2 网格")
rows = []
for i in range(2):
    row = work / ("row%d.png" % i)
    r = run(["-d", "right", "-n", "3", "-o", str(row),
             str(a), str(b), str(c)])
    rows.append(row)
r = run(["-d", "down", "-n", "2", "-o", str(work / "grid.png")] + [str(x) for x in rows])
im = Image.open(work / "grid.png")
check("尺寸 300x300", im.size == (300, 300), im.size)

print("[15] 同尺寸拼接是逐像素无损，不是重采样")
out = work / "t15.png"
run(["-d", "down", "-o", str(out), str(a)])
src = Image.open(a).convert("RGB")
got = Image.open(out).crop((0, 0, 100, 150))
check("整幅像素完全一致", list(got.getdata()) == list(src.getdata()))

print("[16] 中文文件名")
zh1 = work / "截图一.png"
zh2 = work / "截图二.png"
Image.new("RGB", (40, 60), (7, 8, 9)).save(zh1)
Image.new("RGB", (40, 60), (10, 11, 12)).save(zh2)
out = work / "中文输出.png"
r = run(["-d", "down", "-o", str(out), str(zh1), str(zh2)])
check("退出码", r.returncode == 0, r.stderr)
check("尺寸 40x120", Image.open(out).size == (40, 120))

print("[17] -o 给目录(斜杠结尾)自动命名")
d = work / "auto_dir"
r = run(["-d", "down", "-o", str(d) + "/", str(zh1), str(zh2)])
check("退出码", r.returncode == 0, r.stderr)
check("目录里出现 1 个文件", len(list(d.iterdir())) == 1 if d.is_dir() else False)

print("[18] PIN_DIR 环境变量")
env3 = dict(os.environ)
env3["PIN_DIR"] = "down"
out = work / "t18.png"
r = run(["-o", str(out), str(a), str(b)], env=env3)
check("按 down 排成 100x300", Image.open(out).size == (100, 300), Image.open(out).size)

print("[19] --gap 间距")
out = work / "t19.png"
r = run(["-d", "right", "--gap", "5", "-o", str(out), str(a), str(b)])
im = Image.open(out)
check("尺寸 205x150", im.size == (205, 150), im.size)
check("间隙是底色", im.getpixel((102, 75))[:3] == (255, 255, 255), im.getpixel((102, 75)))

print("[20] --base max 取最大对齐轴")
out = work / "t20.png"
r = run(["-d", "right", "--base", "max", "-o", str(out), str(big), str(small)])
im = Image.open(out)
check("对齐高度取最大 300", im.size == (500, 300), im.size)

print("[21] --fit cover 铺满并裁剪(固定格子)")
out = work / "t21.png"
r = run(["-d", "right", "--fit", "cover", "--size", "200x300",
         "-o", str(out), str(big), str(small)])
im = Image.open(out)
check("小图被裁剪铺满", im.getpixel((205, 5))[:3] == (200, 100, 50),
      im.getpixel((205, 5)))

print("[22] JPEG 输出")
out = work / "t22.jpg"
r = run(["-d", "down", "-q", "95", "-o", str(out), str(a), str(b)])
check("退出码", r.returncode == 0, r.stderr)
check("是 JPEG 且尺寸对", Image.open(out).format == "JPEG"
      and Image.open(out).size == (100, 300))

print("[23] 条带模式: 200x4000 长图 + 400x400 二维码 上下拼接")
long_img = work / "long.png"
qr = work / "qr.png"
Image.new("RGB", (200, 4000), (30, 40, 50)).save(long_img)
Image.new("RGB", (400, 400), (250, 250, 0)).save(qr)
out = work / "t23.png"
r = run(["-d", "down", "-o", str(out), str(long_img), str(qr)])
im = Image.open(out)
check("输出 200x4200", im.size == (200, 4200), im.size)
check("长图原样", im.getpixel((100, 100))[:3] == (30, 40, 50))
check("二维码缩到 200x200", im.getpixel((100, 4100))[:3] == (250, 250, 0))

print("[24] 条带模式: 上下拼接宽度不同时统一到基准宽度")
img1 = mk("w300.png", (300, 100), (1, 1, 1))
img2 = mk("w150.png", (150, 300), (2, 2, 2))
out = work / "t24.png"
r = run(["-d", "down", "-o", str(out), str(img1), str(img2)])
im = Image.open(out)
check("输出 300x700", im.size == (300, 700), im.size)
check("第二张等比缩放后填充", im.getpixel((150, 400))[:3] == (2, 2, 2),
      im.getpixel((150, 400)))

print()
if failures:
    print("失败 %d 项: %s" % (len(failures), ", ".join(failures)))
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(1)
print("全部通过")
shutil.rmtree(work, ignore_errors=True)
