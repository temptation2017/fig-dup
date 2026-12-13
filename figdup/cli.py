import argparse
import os
import sys

from . import __version__
from .core import Options, find_groups, scan
from .report import build_result, html_report, json_report, text_report


def build_parser():
    p = argparse.ArgumentParser(
        prog="fig-dup",
        description="在本地文件夹中查找完全相同、近似重复、水平翻转（可选旋转、裁剪）的图片。",
    )
    p.add_argument("paths", nargs="*", help="要扫描的目录或文件，默认当前目录")
    p.add_argument("-t", "--threshold", type=int, default=8,
                   help="近似重复的汉明距离阈值，0-32，默认 8，越大越宽松")
    p.add_argument("--min-size", type=int, default=0, help="忽略宽或高小于该值的图片，默认 0 不忽略")
    p.add_argument("--no-flip", action="store_true", help="不检测水平翻转")
    p.add_argument("--rotations", action="store_true", help="同时检测 90°/180°/270° 旋转和垂直翻转")
    p.add_argument("--crops", action="store_true", help="同时检测裁剪（较慢，按图片数量平方增长）")
    p.add_argument("--crop-threshold", type=float, default=0.85, help="裁剪判定的相关度阈值，默认 0.85")
    p.add_argument("--no-recursive", action="store_true", help="不进入子目录")
    p.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    p.add_argument("--html", metavar="FILE", help="生成单文件 HTML 报告")
    p.add_argument("-V", "--version", action="version", version="fig-dup " + __version__)
    return p


def demo_parser():
    p = argparse.ArgumentParser(prog="fig-dup demo", description="生成一组示例图片（由代码绘制）")
    p.add_argument("-o", "--out", default="examples", help="输出目录，默认 examples")
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "demo":
        args = demo_parser().parse_args(argv[1:])
        from .demo import make_demo
        files = make_demo(args.out)
        print("已生成 %d 张示例图片到 %s" % (len(files), args.out))
        return 0

    args = build_parser().parse_args(argv)
    if not 0 <= args.threshold <= 32:
        build_parser().error("--threshold 需在 0 到 32 之间")
    paths = args.paths or ["."]
    for p in paths:
        if not os.path.exists(p):
            print("路径不存在: %s" % p, file=sys.stderr)
            return 2

    opt = Options(threshold=args.threshold, min_size=args.min_size, flip=not args.no_flip,
                  rotations=args.rotations, crops=args.crops, crop_threshold=args.crop_threshold,
                  recursive=not args.no_recursive)
    items, skipped = scan(paths, opt, keep_images=bool(args.html))
    groups = find_groups(items, opt)
    result = build_result(paths, items, groups, skipped)

    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(html_report(result, items, groups))
        if not args.json:
            print("HTML 报告已写入 %s" % args.html, file=sys.stderr)

    if args.json:
        print(json_report(result))
    else:
        print(text_report(items, groups, skipped, len(items)))
    return 0
