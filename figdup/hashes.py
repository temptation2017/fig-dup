"""感知哈希与裁剪匹配。"""
import numpy as np
from PIL import Image, ImageOps

HASH_BITS = 64

# 二面体群的 8 种变换，第一项为原图
TRANSFORMS = [
    ("原图", None),
    ("旋转90°", Image.Transpose.ROTATE_90),
    ("旋转180°", Image.Transpose.ROTATE_180),
    ("旋转270°", Image.Transpose.ROTATE_270),
    ("水平翻转", Image.Transpose.FLIP_LEFT_RIGHT),
    ("垂直翻转", Image.Transpose.FLIP_TOP_BOTTOM),
    ("转置", Image.Transpose.TRANSPOSE),
    ("反对角翻转", Image.Transpose.TRANSVERSE),
]


def _gray(img, size):
    g = img.convert("L").resize(size, Image.Resampling.LANCZOS)
    return np.asarray(g, dtype=np.float64)


def _pack(bits):
    v = 0
    for b in bits:
        v = (v << 1) | int(bool(b))
    return v


def dhash(img):
    a = _gray(img, (9, 8))
    return _pack((a[:, 1:] > a[:, :-1]).flatten())


def ahash(img):
    a = _gray(img, (8, 8))
    return _pack((a > a.mean()).flatten())


_K = np.arange(32)
_DCT = np.cos(np.pi * (2 * _K[None, :] + 1) * _K[:, None] / 64.0)


def phash(img):
    a = _gray(img, (32, 32))
    c = _DCT @ a @ _DCT.T
    low = c[:8, :8].flatten()
    med = np.median(low[1:])
    bits = low > med
    bits[0] = False  # 去掉直流分量
    return _pack(bits)


def hamming(x, y):
    return int(x ^ y).bit_count()


def fingerprint(img, rotations=False):
    """返回 [(变换名, dhash, phash, ahash), ...]。"""
    names = TRANSFORMS if rotations else [TRANSFORMS[0], TRANSFORMS[4]]
    out = []
    for name, t in names:
        im = img if t is None else img.transpose(t)
        out.append((name, dhash(im), phash(im), ahash(im)))
    return out


def fit_gray(img, n=64):
    w, h = img.size
    s = n / max(w, h)
    g = img.convert("L").resize((max(1, round(w * s)), max(1, round(h * s))), Image.Resampling.LANCZOS)
    return np.asarray(g, dtype=np.float64)


class Container:
    """作为“容器”的图：预先算好 FFT 和积分图。"""

    def __init__(self, img):
        c = fit_gray(img)
        self.c = c
        self.fft = np.fft.rfft2(c, (128, 128))
        self.ii = np.pad(c.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        self.ii2 = np.pad((c * c).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def ncc(self, tpl):
        c = self.c
        H, W = c.shape
        h, w = tpl.shape
        if h > H or w > W:
            return None
        t = tpl - tpl.mean()
        tn = np.sqrt((t * t).sum())
        if tn < 1e-6:
            return None
        corr = np.fft.irfft2(self.fft * np.conj(np.fft.rfft2(t, (128, 128))), (128, 128))
        corr = corr[: H - h + 1, : W - w + 1]
        ii, ii2 = self.ii, self.ii2
        s = ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w]
        s2 = ii2[h:, w:] - ii2[:-h, w:] - ii2[h:, :-w] + ii2[:-h, :-w]
        var = s2 - s * s / (h * w)
        ok = var > 1e-3 * h * w
        if not ok.any():
            return None
        score = np.where(ok, corr / np.sqrt(np.maximum(var, 1e-9)) / tn, -1.0)
        return float(score.max())


CROP_MIN_SCALE = 0.45
_COARSE = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
_FINE = [round(1.0 - 0.05 * i, 2) for i in range(12)]


def _template_gray(img):
    g = img.convert("L")
    g.thumbnail((128, 128), Image.Resampling.LANCZOS)
    return g


def _score_at(container, tg, scales):
    ah, aw = container.c.shape
    bw, bh = tg.size
    best = -1.0
    for s in scales:
        L = s * max(aw, ah)
        if bw >= bh:
            tw, th = L, L * bh / bw
        else:
            th, tw = L, L * bw / bh
        tw, th = int(round(tw)), int(round(th))
        if min(tw, th) < 6 or tw > aw or th > ah:
            continue
        t = np.asarray(tg.resize((tw, th), Image.Resampling.LANCZOS), dtype=np.float64)
        v = container.ncc(t)
        if v is not None and v > best:
            best = v
    return best


def crop_score(container, tpl_img, gate):
    """tpl_img 是否作为局部出现在 container 中，返回最佳归一化互相关。"""
    tg = _template_gray(tpl_img)
    coarse = [s for s in _COARSE if s >= CROP_MIN_SCALE]
    best = _score_at(container, tg, coarse)
    if best < gate:
        return best
    fine = [s for s in _FINE if s >= CROP_MIN_SCALE]
    return max(best, _score_at(container, tg, fine))
