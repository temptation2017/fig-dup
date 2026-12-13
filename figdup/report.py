"""终端表格、JSON 与单文件 HTML 报告。"""
import base64
import html
import io
import json
import os
import unicodedata
from datetime import datetime

from .core import KIND_LABEL


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%d %s" % (n, unit) if unit == "B" else "%.1f %s" % (n, unit)
        n /= 1024.0


def _w(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _pad(s, width, right=False):
    fill = " " * max(0, width - _w(s))
    return fill + s if right else s + fill


def reclaimable(items, members):
    sizes = sorted((items[i].size for i in members), reverse=True)
    return sum(sizes[1:])


def relations(group):
    """每个成员相对组内其他成员的最佳匹配说明。"""
    rel = {}
    for m in group["matches"]:
        for x, y in ((m["i"], m["j"]), (m["j"], m["i"])):
            cur = rel.get(x)
            rank = (0 if m["kind"] == "exact" else 1, m["distance"])
            if cur is None or rank < cur[0]:
                rel[x] = (rank, m, y)
    return rel


def describe(m):
    label = KIND_LABEL[m["kind"]]
    if m["kind"] == "exact":
        return label
    if m["kind"] == "crop" or m["kind"] == "crop-flip":
        return "%s 相关 %.2f" % (label, m["crop_score"])
    if m["kind"] == "flip":
        return "%s 距离 %d" % (label, m["distance"])
    if m["kind"] == "rotate":
        return "%s(%s) 距离 %d" % (label, m["transform"], m["distance"])
    return "%s 距离 %d" % (label, m["distance"])


def text_report(items, groups, skipped, scanned):
    lines = []
    if not groups:
        lines.append("扫描 %d 张图片，没有发现重复或近似重复。" % scanned)
    for gi, g in enumerate(groups, 1):
        members = g["members"]
        lines.append("组 %d：%d 张，可节省约 %s" % (gi, len(members), human_size(reclaimable(items, members))))
        rel = relations(g)
        rows = []
        for k, idx in enumerate(members):
            it = items[idx]
            if k == 0:
                note = "基准"
            elif idx in rel:
                _, m, other = rel[idx]
                note = "%s ← %s" % (describe(m), os.path.basename(items[other].path))
            else:
                note = "经同组其他图片关联"
            rows.append((it.path, "%dx%d" % (it.width, it.height), human_size(it.size), note))
        widths = [max(_w(r[c]) for r in rows) for c in range(4)]
        for r in rows:
            lines.append("  " + "  ".join(_pad(r[c], widths[c], right=(c in (1, 2))) for c in range(4)).rstrip())
        lines.append("")
    dup = sum(len(g["members"]) for g in groups)
    lines.append("扫描 %d 张，%d 组疑似重复，涉及 %d 张，跳过 %d 个文件。" % (scanned, len(groups), dup, len(skipped)))
    return "\n".join(lines)


def build_result(root_paths, items, groups, skipped):
    out_groups = []
    for gi, g in enumerate(groups, 1):
        members = g["members"]
        kinds = sorted({m["kind"] for m in g["matches"]})
        out_groups.append({
            "id": gi,
            "kinds": kinds,
            "reclaimable_bytes": reclaimable(items, members),
            "files": [{
                "path": items[i].path,
                "width": items[i].width,
                "height": items[i].height,
                "bytes": items[i].size,
                "sha256": items[i].sha256,
            } for i in members],
            "matches": [{
                "a": items[m["i"]].path,
                "b": items[m["j"]].path,
                "kind": m["kind"],
                "label": KIND_LABEL[m["kind"]],
                "transform": m["transform"],
                "dhash": m["dhash"],
                "phash": m["phash"],
                "ahash": m["ahash"],
                "distance": m["distance"],
                **({"crop_score": m["crop_score"]} if "crop_score" in m else {}),
            } for m in sorted(g["matches"], key=lambda m: (m["i"], m["j"]))],
        })
    return {
        "paths": list(root_paths),
        "scanned": len(items),
        "skipped": skipped,
        "group_count": len(groups),
        "groups": out_groups,
    }


def json_report(result):
    return json.dumps(result, ensure_ascii=False, indent=2)


def thumbnail_data(img, box=320):
    im = img.copy()
    im.thumbnail((box, box))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


CSS = """
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:24px;background:#f6f7f9;color:#222}
h1{font-size:22px;margin:0 0 6px}.meta{color:#555;margin-bottom:18px}
.group{background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px 16px;margin-bottom:18px}
.group h2{font-size:17px;margin:0 0 10px}
.cards{display:flex;flex-wrap:wrap;gap:12px}
.card{border:1px solid #e3e3e3;border-radius:6px;padding:8px;width:240px;background:#fafafa}
.card img{max-width:100%;max-height:220px;display:block;margin:0 auto 6px;background:#fff}
.card .p{font-size:12px;word-break:break-all}.card .d{font-size:12px;color:#666}
table{border-collapse:collapse;margin-top:12px;font-size:13px;width:100%}
th,td{border:1px solid #e0e0e0;padding:4px 8px;text-align:left}th{background:#f0f1f3}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;background:#e8f0fe;color:#1a56b0;font-size:12px;margin-right:4px}
.exact{background:#fde8e8;color:#b42318}.flip{background:#fff4e0;color:#9a5b00}.crop,.crop-flip{background:#e7f6ec;color:#1d7a3a}
"""


def html_report(result, items, groups, title="fig-dup 报告"):
    e = html.escape
    parts = ["<!DOCTYPE html>", '<html lang="zh-CN"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             "<title>%s</title><style>%s</style></head><body>" % (e(title), CSS)]
    parts.append("<h1>%s</h1>" % e(title))
    parts.append('<div class="meta">生成时间 %s · 扫描目录 %s · 扫描 %d 张 · %d 组疑似重复 · 跳过 %d 个文件</div>' % (
        e(datetime.now().strftime("%Y-%m-%d %H:%M")), e(", ".join(result["paths"])),
        result["scanned"], result["group_count"], len(result["skipped"])))
    if not groups:
        parts.append("<p>没有发现重复或近似重复的图片。</p>")
    thumbs = {}
    for gi, g in enumerate(groups, 1):
        members = g["members"]
        kinds = "".join('<span class="tag %s">%s</span>' % (k, e(KIND_LABEL[k])) for k in sorted({m["kind"] for m in g["matches"]}))
        parts.append('<div class="group"><h2>组 %d · %d 张 · 可节省约 %s %s</h2><div class="cards">' % (
            gi, len(members), e(human_size(reclaimable(items, members))), kinds))
        for idx in members:
            it = items[idx]
            if idx not in thumbs:
                thumbs[idx] = thumbnail_data(it.image)
            parts.append('<div class="card"><img src="%s" alt="%s"><div class="p">%s</div>'
                         '<div class="d">%dx%d · %s · %s</div></div>' % (
                             thumbs[idx], e(os.path.basename(it.path)), e(it.path),
                             it.width, it.height, e(it.fmt), e(human_size(it.size))))
        parts.append("</div>")
        parts.append("<table><tr><th>图片 A</th><th>图片 B</th><th>判定</th><th>dHash</th><th>pHash</th><th>aHash</th><th>对齐变换</th><th>裁剪相关</th></tr>")
        for m in sorted(g["matches"], key=lambda m: (m["i"], m["j"])):
            parts.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%s</td><td>%s</td></tr>" % (
                e(items[m["i"]].path), e(items[m["j"]].path), e(KIND_LABEL[m["kind"]]),
                m["dhash"], m["phash"], m["ahash"], e(m["transform"]),
                ("%.3f" % m["crop_score"]) if "crop_score" in m else "-"))
        parts.append("</table></div>")
    if result["skipped"]:
        parts.append('<div class="group"><h2>跳过的文件</h2><table><tr><th>文件</th><th>原因</th></tr>')
        for s in result["skipped"]:
            parts.append("<tr><td>%s</td><td>%s</td></tr>" % (e(s["path"]), e(s["reason"])))
        parts.append("</table></div>")
    parts.append("</body></html>")
    return "\n".join(parts)
