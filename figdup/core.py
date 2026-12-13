"""扫描、比对与分组。"""
import hashlib
import os
from dataclasses import dataclass, field

from PIL import Image, ImageOps, UnidentifiedImageError

from .hashes import Container, crop_score, fingerprint, hamming

EXTENSIONS = {".png", ".jpg", ".jpeg", ".jpe", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".ppm", ".pgm"}

KIND_LABEL = {
    "exact": "完全相同",
    "near": "近似重复",
    "flip": "水平翻转",
    "rotate": "旋转/翻转",
    "crop": "裁剪",
    "crop-flip": "裁剪+水平翻转",
}


@dataclass
class Item:
    path: str
    size: int
    sha256: str
    width: int = 0
    height: int = 0
    fmt: str = ""
    fp: list = field(default_factory=list)
    image: object = None  # 仅在需要裁剪检测或生成报告时保留缩小后的 RGB 图


@dataclass
class Options:
    threshold: int = 8
    min_size: int = 0
    flip: bool = True
    rotations: bool = False
    crops: bool = False
    crop_threshold: float = 0.85
    recursive: bool = True
    keep_images: bool = False


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_files(paths, recursive=True):
    seen = set()
    for p in paths:
        if os.path.isfile(p):
            cands = [p]
        elif os.path.isdir(p):
            cands = []
            if recursive:
                for root, dirs, files in os.walk(p):
                    dirs.sort()
                    for name in sorted(files):
                        cands.append(os.path.join(root, name))
            else:
                for name in sorted(os.listdir(p)):
                    fp = os.path.join(p, name)
                    if os.path.isfile(fp):
                        cands.append(fp)
        else:
            raise FileNotFoundError(p)
        for c in cands:
            if os.path.splitext(c)[1].lower() not in EXTENSIONS:
                continue
            real = os.path.realpath(c)
            if real in seen:
                continue
            seen.add(real)
            yield c


def load_image(path):
    with Image.open(path) as im:
        im.seek(0)  # 动图取第一帧
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P", "PA"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(bg, im)
        return im.convert("RGB")


def scan(paths, opt, keep_images=False):
    items, skipped = [], []
    for path in iter_files(paths, opt.recursive):
        try:
            img = load_image(path)
        except (UnidentifiedImageError, OSError, ValueError) as e:
            skipped.append({"path": path, "reason": "无法读取: %s" % e})
            continue
        w, h = img.size
        if opt.min_size and min(w, h) < opt.min_size:
            skipped.append({"path": path, "reason": "小于 --min-size %d" % opt.min_size})
            continue
        it = Item(path=path, size=os.path.getsize(path), sha256=sha256_file(path),
                  width=w, height=h, fmt=(os.path.splitext(path)[1].lower().lstrip(".")))
        it.fp = fingerprint(img, rotations=opt.rotations)
        if not opt.flip and not opt.rotations:
            it.fp = it.fp[:1]
        if opt.crops or keep_images:
            small = img.copy()
            small.thumbnail((512, 512), Image.Resampling.LANCZOS)
            it.image = small
        items.append(it)
    items.sort(key=lambda x: x.path)
    return items, skipped


class UnionFind:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _similar(base, other, t):
    """dHash 与 pHash 的距离都不超过阈值才算近似，aHash 只作参考。"""
    d = hamming(base[1], other[1])
    p = hamming(base[2], other[2])
    a = hamming(base[3], other[3])
    return max(d, p) <= t, d, p, a


def compare(a, b, opt, containers=None):
    """比较两张图，返回匹配信息或 None。"""
    if a.sha256 == b.sha256:
        return {"kind": "exact", "transform": "原图", "dhash": 0, "phash": 0, "ahash": 0, "distance": 0}

    base_a = a.fp[0]
    best = None
    for name, *hs in b.fp:
        other = (name, *hs)
        ok, d, p, ah = _similar(base_a, other, opt.threshold)
        if not ok:
            continue
        if name == "原图":
            kind = "near"
        elif name == "水平翻转":
            kind = "flip"
        else:
            kind = "rotate"
        dist = max(d, p)
        if best is None or dist < best["distance"]:
            best = {"kind": kind, "transform": name, "dhash": d, "phash": p, "ahash": ah, "distance": dist}
    # 反向：a 经过变换后与 b 原图比，覆盖 a 是 b 的变换版本时指纹顺序不同的情况
    base_b = b.fp[0]
    for name, *hs in a.fp[1:]:
        ok, d, p, ah = _similar(base_b, (name, *hs), opt.threshold)
        if not ok:
            continue
        kind = "flip" if name == "水平翻转" else "rotate"
        dist = max(d, p)
        if best is None or dist < best["distance"]:
            best = {"kind": kind, "transform": name, "dhash": d, "phash": p, "ahash": ah, "distance": dist}
    if best is not None:
        return best

    if opt.crops and containers is not None:
        ca, cb = containers
        gate = opt.crop_threshold - 0.1
        cands = [
            ("crop", "b在a中", crop_score(ca, b.image, gate)),
            ("crop", "a在b中", crop_score(cb, a.image, gate)),
        ]
        if opt.flip:
            cands.append(("crop-flip", "b翻转后在a中", crop_score(ca, ImageOps.mirror(b.image), gate)))
            cands.append(("crop-flip", "a翻转后在b中", crop_score(cb, ImageOps.mirror(a.image), gate)))
        kind, where, score = max(cands, key=lambda x: x[2])
        if score >= opt.crop_threshold:
            d = hamming(base_a[1], base_b[1])
            p = hamming(base_a[2], base_b[2])
            ah = hamming(base_a[3], base_b[3])
            return {"kind": kind, "transform": where, "dhash": d, "phash": p, "ahash": ah,
                    "distance": max(d, p), "crop_score": round(score, 3)}
    return None


def find_groups(items, opt):
    n = len(items)
    uf = UnionFind(n)
    containers = None
    if opt.crops:
        containers = [Container(it.image) for it in items]
    matches = []
    for i in range(n):
        for j in range(i + 1, n):
            cs = (containers[i], containers[j]) if containers else None
            m = compare(items[i], items[j], opt, cs)
            if m:
                m = dict(m, i=i, j=j)
                matches.append(m)
                uf.union(i, j)
    buckets = {}
    for i in range(n):
        buckets.setdefault(uf.find(i), []).append(i)
    groups = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        ms = set(members)
        gm = [m for m in matches if m["i"] in ms]
        groups.append({"members": sorted(members), "matches": gm})
    groups.sort(key=lambda g: (-len(g["members"]), items[g["members"][0]].path))
    return groups
