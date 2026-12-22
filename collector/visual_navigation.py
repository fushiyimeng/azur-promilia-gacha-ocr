"""Find the history dialog and translate its reference layout into screen pixels."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


@lru_cache(maxsize=None)
def template(name):
    path = Path(__file__).resolve().parent / "data" / "templates" / (name + ".png")
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise RuntimeError(f"界面定位模板无法读取：{path.name}")
    return image


class SearchFrame:
    def __init__(self, image, origin, client_width):
        self.origin = origin
        self.factor = min(1, 1100 / image.shape[1])
        self.scale = client_width / 2560 * self.factor
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        self.gray = gray
        self.image = cv2.resize(gray, None, fx=self.factor, fy=self.factor, interpolation=cv2.INTER_AREA)

    def find(self, name, threshold=0.76, *, quick=False):
        original = template(name)
        best = (threshold, None)
        image = self.image
        factor, base_scale = self.factor, self.scale
        if name == "anchor_end" and quick:
            # Locate the click target directly in physical pixels, once per run.
            image = self.gray
            factor, base_scale = 1, self.scale / self.factor
        ratios = (1, .95, 1.05, .9, 1.1, .85, 1.15, .8, 1.2, .75, 1.25, .7, 1.3, .65, 1.35, .6, 1.4, .55, 1.45, 1.5)
        dx = dy = 0
        if quick:
            h, w = image.shape
            left, top, right, bottom = {
                "anchor_origin": (0, 0, .48, .52),
                "anchor_end": (.52, .48, 1, 1),
                "details": (0, .55, .56, 1),
                "history": (.25, 0, .85, .58),
            }[name]
            dx, dy = int(w * left), int(h * top)
            image = image[dy:int(h * bottom), dx:int(w * right)]
            ratios = ratios[:9]
        sizes = set()
        for stretch in ((1,) if quick else (1, .9, 1.1, .85, 1.18, .8, 1.25, .7, 1.4)):
            for ratio in ratios:
                scale = base_scale * ratio
                width = round(original.shape[1] * scale)
                height = round(original.shape[0] * scale * stretch)
                if (width, height) in sizes or not (14 <= width <= image.shape[1] and 6 <= height <= image.shape[0]):
                    continue
                sizes.add((width, height))
                scaled = cv2.resize(original, (width, height), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
                _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(image, scaled, cv2.TM_CCOEFF_NORMED))
                if score > best[0]:
                    best = (score, (round(self.origin[0] + (dx + x + width / 2) / factor),
                                    round(self.origin[1] + (dy + y + height / 2) / factor)))
                if score >= .91:
                    return best[1]
            if best[1] is not None:
                break
        return best[1]


@dataclass(frozen=True)
class HistoryLayout:
    origin: tuple[int, int]
    end: tuple[int, int]
    scale_x: float
    scale_y: float

    # Centers of 定位1 and 定位2 measured in the 2560×1440 reference crop.
    REFERENCE_ORIGIN = (103, 96)
    REFERENCE_END = (1884, 770)

    @classmethod
    def find(cls, frame, *, quick=False):
        first = frame.find("anchor_origin", threshold=.78, quick=quick)
        if first is None:
            return None
        last = frame.find("anchor_end", threshold=.78, quick=quick)
        if last is None or last[0] <= first[0] or last[1] <= first[1]:
            return None
        ref_left, ref_top = cls.REFERENCE_ORIGIN
        ref_right, ref_bottom = cls.REFERENCE_END
        return cls(first, last, (last[0] - first[0]) / (ref_right - ref_left),
                   (last[1] - first[1]) / (ref_bottom - ref_top))

    def point(self, x, y):
        ref_x, ref_y = self.REFERENCE_ORIGIN
        return (round(self.origin[0] + (x - ref_x) * self.scale_x),
                round(self.origin[1] + (y - ref_y) * self.scale_y))

    def region(self, left, top, right, bottom):
        return (*self.point(left, top), *self.point(right, bottom))

    def pool(self, index):
        return self.point(245, 270 + 84.5 * index)

    def next_page(self):
        return self.end

    def page_region(self):
        return self.region(1174, 742, 1240, 793)

    def record_region(self):
        return self.region(600, 332, 1121, 680)
