"""Offline checks. Run python -B tests/test_locales.py from the project."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))
import by_pool


class Locales(unittest.TestCase):
    def test_dictionary(self):
        stars = by_pool.load_lib()
        names = json.loads((ROOT / "collector/data/names.json").read_text(encoding="utf-8"))
        self.assertEqual(set(stars), set(names))
        for canonical, data in names.items():
            for text in [canonical, data["zh-TW"], data["ja"], data["en"], data["ko"]]:
                if text:
                    s = stars[canonical]
                    name, rating = by_pool.parse_line(f"{text} (★{s})")
                    self.assertEqual(by_pool.fix_name(name, stars, rating), (canonical, s))

    def test_ratings(self):
        for text, name, star in [("Luo Qing (5-Star)", "Luo Qing", 5),
                                 ("In Training (4 Stars)", "In Training", 4),
                                 ("星臨者（４星）", "星臨者", 4),
                                 ("カタル(★4)", "カタル", 4),
                                 ("별의 노래 (5성)", "별의 노래", 5)]:
            self.assertEqual(by_pool.parse_line(text), (name, star))
        self.assertEqual(by_pool.fix_name("未登録テスト", by_pool.load_lib()), ("未登録テスト", None))

    def test_resources(self):
        ui = json.loads((ROOT / "bundled/data/ui.json").read_text(encoding="utf-8"))
        ids = {entry["id"] for entry in ui.values()}
        self.assertEqual(len(ids), len(ui))
        xaml = (ROOT / "MainWindow.xaml").read_text(encoding="utf-8")
        self.assertFalse(set(re.findall(r"DynamicResource (L\d+)", xaml)) - ids)
        for key, row in ui.items():
            for lang in ("zh-TW", "en", "ja", "ko"):
                self.assertTrue(row[lang].strip())
                self.assertEqual(sorted(re.findall(r"\{(\d+)", row[lang])), sorted(re.findall(r"\{(\d+)", key)))


if __name__ == "__main__":
    unittest.main()
