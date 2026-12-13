import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image, ImageEnhance, ImageOps  # noqa: E402

from figdup.core import Options, find_groups, scan  # noqa: E402
from figdup.demo import scene  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "figdup", *args], cwd=ROOT,
                          capture_output=True, text=True)


def group_names(items, groups):
    return sorted(sorted(os.path.basename(items[i].path) for i in g["members"]) for g in groups)


class FigDupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="figdup-")
        cls.dir = os.path.join(cls.tmp, "imgs")
        os.makedirs(os.path.join(cls.dir, "sub"))
        a = scene(101)
        a.save(os.path.join(cls.dir, "a.png"))
        shutil.copyfile(os.path.join(cls.dir, "a.png"), os.path.join(cls.dir, "sub", "a_copy.png"))
        a.resize((240, 180), Image.Resampling.LANCZOS).save(os.path.join(cls.dir, "a_small.jpg"), quality=30)
        ImageEnhance.Brightness(a).enhance(1.2).save(os.path.join(cls.dir, "a_bright.webp"), quality=60)
        ImageOps.mirror(a).save(os.path.join(cls.dir, "a_mirror.png"))
        b = scene(202)
        b.save(os.path.join(cls.dir, "b.jpg"), quality=90)
        b.rotate(90, expand=True).save(os.path.join(cls.dir, "b_rot90.png"))
        b.crop((30, 20, 440, 330)).save(os.path.join(cls.dir, "sub", "b_crop.png"))
        scene(303).save(os.path.join(cls.dir, "c.png"))
        scene(404).save(os.path.join(cls.dir, "d.png"))
        icon = scene(505, 20, 20)
        icon.save(os.path.join(cls.dir, "icon.png"))
        icon.save(os.path.join(cls.dir, "icon_copy.png"))
        with open(os.path.join(cls.dir, "notes.txt"), "w") as f:
            f.write("not an image")
        with open(os.path.join(cls.dir, "broken.png"), "wb") as f:
            f.write(b"\x89PNG broken")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def analyze(self, **kw):
        opt = Options(**kw)
        items, skipped = scan([self.dir], opt)
        return items, skipped, find_groups(items, opt)

    def kinds(self, groups):
        return {m["kind"] for g in groups for m in g["matches"]}

    def test_exact_duplicates(self):
        items, _, groups = self.analyze()
        exact = [(items[m["i"]].path, items[m["j"]].path) for g in groups for m in g["matches"] if m["kind"] == "exact"]
        names = sorted(tuple(sorted(os.path.basename(p) for p in pair)) for pair in exact)
        self.assertEqual(names, [("a.png", "a_copy.png"), ("icon.png", "icon_copy.png")])
        self.assertIn(sorted(["icon.png", "icon_copy.png"]), group_names(items, groups))

    def test_near_duplicates(self):
        items, _, groups = self.analyze(flip=False)
        self.assertIn(sorted(["a.png", "a_copy.png", "a_bright.webp", "a_small.jpg"]), group_names(items, groups))
        near = [m for g in groups for m in g["matches"] if m["kind"] == "near"]
        self.assertTrue(near)
        for m in near:
            self.assertLessEqual(m["distance"], 8)

    def test_flip_detected_and_can_be_disabled(self):
        items, _, groups = self.analyze()
        self.assertIn(sorted(["a.png", "a_copy.png", "a_bright.webp", "a_mirror.png", "a_small.jpg"]),
                      group_names(items, groups))
        flip_pairs = [m for g in groups for m in g["matches"] if m["kind"] == "flip"]
        self.assertTrue(flip_pairs)
        involved = {os.path.basename(items[k].path) for m in flip_pairs for k in (m["i"], m["j"])}
        self.assertEqual(involved, {"a.png", "a_copy.png", "a_bright.webp", "a_mirror.png", "a_small.jpg"})

        items, _, groups = self.analyze(flip=False)
        names = {n for s in group_names(items, groups) for n in s}
        self.assertNotIn("a_mirror.png", names)
        self.assertNotIn("flip", self.kinds(groups))

    def test_unrelated_images_not_grouped(self):
        items, _, groups = self.analyze(rotations=True, crops=True)
        for s in group_names(items, groups):
            self.assertNotIn("c.png", s)
            self.assertNotIn("d.png", s)
            prefixes = {n[0] for n in s}
            self.assertEqual(len(prefixes), 1, s)

    def test_rotation_optional(self):
        items, _, groups = self.analyze()
        names = {n for s in group_names(items, groups) for n in s}
        self.assertNotIn("b_rot90.png", names)
        items, _, groups = self.analyze(rotations=True)
        self.assertIn(sorted(["b.jpg", "b_rot90.png"]), group_names(items, groups))
        self.assertIn("rotate", self.kinds(groups))

    def test_crop_optional(self):
        items, _, groups = self.analyze()
        names = {n for s in group_names(items, groups) for n in s}
        self.assertNotIn("b_crop.png", names)
        items, _, groups = self.analyze(crops=True)
        self.assertIn(sorted(["b.jpg", "b_crop.png"]), group_names(items, groups))
        self.assertIn("crop", self.kinds(groups))

    def test_threshold(self):
        items, _, groups = self.analyze(threshold=0, flip=False)
        self.assertEqual(group_names(items, groups),
                         [sorted(["a.png", "a_copy.png"]), sorted(["icon.png", "icon_copy.png"])])

    def test_min_size_and_skipped(self):
        items, skipped, groups = self.analyze(min_size=32)
        names = {os.path.basename(i.path) for i in items}
        self.assertNotIn("icon.png", names)
        reasons = {os.path.basename(s["path"]): s["reason"] for s in skipped}
        self.assertIn("icon.png", reasons)
        self.assertIn("broken.png", reasons)
        self.assertNotIn("notes.txt", reasons)

    def test_no_recursive(self):
        items, _ = scan([self.dir], Options(recursive=False))
        self.assertFalse(any("sub" in os.path.relpath(i.path, self.dir).split(os.sep) for i in items))
        self.assertEqual(len(items), 10)

    def test_json_output(self):
        r = run_cli(self.dir, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["scanned"], 12)
        self.assertEqual(data["group_count"], 2)
        g = data["groups"][0]
        self.assertEqual(len(g["files"]), 5)
        self.assertIn("sha256", g["files"][0])
        self.assertTrue(all("dhash" in m and "phash" in m and "label" in m for m in g["matches"]))
        self.assertEqual(len(data["skipped"]), 1)
        self.assertIn("kinds", g)

    def test_text_output(self):
        r = run_cli(self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("组 1", r.stdout)
        self.assertIn("完全相同", r.stdout)
        self.assertIn("水平翻转", r.stdout)
        self.assertIn("扫描 12 张", r.stdout)

    def test_html_report(self):
        out = os.path.join(self.tmp, "report.html")
        r = run_cli(self.dir, "--crops", "--html", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, encoding="utf-8") as f:
            page = f.read()
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertGreaterEqual(page.count("data:image/jpeg;base64,"), 7)
        self.assertIn("a_mirror.png", page)
        self.assertIn("b_crop.png", page)
        self.assertIn("水平翻转", page)
        self.assertIn("dHash", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("<link", page)

    def test_demo_command(self):
        out = os.path.join(self.tmp, "demo")
        r = run_cli("demo", "-o", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli(out, "--rotations", "--crops", "--min-size", "32", "--json")
        data = json.loads(r.stdout)
        self.assertEqual(sorted(len(g["files"]) for g in data["groups"]), [3, 5])

    def test_bad_threshold(self):
        r = run_cli(self.dir, "-t", "99")
        self.assertNotEqual(r.returncode, 0)

    def test_missing_path(self):
        r = run_cli(os.path.join(self.tmp, "nope"))
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
