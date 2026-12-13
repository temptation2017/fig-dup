"""生成示例图片，全部由代码绘制。"""
import os
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def scene(seed, w=480, h=360):
    r = random.Random(seed)
    img = Image.new("RGB", (w, h), tuple(r.randint(0, 255) for _ in range(3)))
    d = ImageDraw.Draw(img)
    for _ in range(14):
        x, y = r.randint(-20, w), r.randint(-20, h)
        s = r.randint(30, 150)
        c = tuple(r.randint(0, 255) for _ in range(3))
        if r.random() < 0.5:
            d.ellipse([x, y, x + s, y + s], fill=c)
        else:
            d.rectangle([x, y, x + s, y + int(s * (0.3 + r.random()))], fill=c)
    for _ in range(6):
        d.line([r.randint(0, w), r.randint(0, h), r.randint(0, w), r.randint(0, h)],
               fill=tuple(r.randint(0, 255) for _ in range(3)), width=r.randint(3, 10))
    # 加一个不对称的标记，便于看出翻转
    d.polygon([(20, h - 20), (110, h - 20), (20, h - 90)], fill=(255, 255, 255))
    d.text((26, h - 40), "S%d" % seed, fill=(0, 0, 0))
    return img.filter(ImageFilter.GaussianBlur(0.8))


def make_demo(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    sub = os.path.join(out_dir, "backup")
    os.makedirs(sub, exist_ok=True)
    files = []

    def save(img, rel, **kw):
        p = os.path.join(out_dir, rel)
        img.save(p, **kw)
        files.append(p)

    a = scene(11)
    save(a, "cells_a.png")
    save(a, "backup/cells_a_copy.png")                       # 字节级复制
    save(a.resize((240, 180), Image.Resampling.LANCZOS), "cells_a_small.jpg", quality=35)  # 缩小+重压缩
    save(ImageEnhance.Brightness(a).enhance(1.15), "cells_a_bright.webp", quality=60)      # 调亮+webp
    save(ImageOps.mirror(a), "cells_a_mirror.png")            # 水平翻转

    b = scene(23)
    save(b, "blots_b.jpg", quality=90)
    save(b.rotate(90, expand=True), "blots_b_rot90.png")      # 旋转 90°，需 --rotations
    save(b.crop((40, 30, 440, 340)), "backup/blots_b_crop.png")  # 裁剪，需 --crops

    for seed, name in [(37, "chart_c.png"), (41, "gel_d.jpg"), (53, "map_e.webp")]:
        save(scene(seed), name, quality=85)

    icon = scene(67, 24, 24)
    save(icon, "icon_small.png")
    save(icon, "icon_small_copy.png")                        # 小图标重复，可用 --min-size 忽略
    return files
