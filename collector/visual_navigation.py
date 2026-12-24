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


@dataclass(frozen=True)
class IconMatch:
    center: tuple[int, int]
    scale_x: float
    scale_y: float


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
        if name in ("anchor_end", "observation_icon", "dialog_close") and quick:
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
                "observation_icon": (0, .74, .27, 1),
                "dialog_close": (.65, 0, 1, .52),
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
                    center = (round(self.origin[0] + (dx + x + width / 2) / factor),
                              round(self.origin[1] + (dy + y + height / 2) / factor))
                    best = (score, IconMatch(center, width / (original.shape[1] * factor),
                                             height / (original.shape[0] * factor)))
                if score >= .91:
                    return best[1]
            if best[1] is not None:
                break
        return best[1]

    def brightness(self, center, radius_x, radius_y):
        x = center[0] - self.origin[0]
        y = center[1] - self.origin[1]
        left, top, right, bottom = x - radius_x, y - radius_y, x + radius_x, y + radius_y
        if left < 0 or top < 0 or right > self.gray.shape[1] or bottom > self.gray.shape[0]:
            return None
        return float(np.median(self.gray[top:bottom, left:right]))


def find_observation_details(frame, *, quick):
    # Reference full-client screenshot: exchange icon (135, 1334.5),
    # details button center (329, 1349.5).
    icon = frame.find("observation_icon", threshold=.84, quick=quick)
    if icon is None:
        return None
    brightness = frame.brightness(icon.center, max(1, round(24 * icon.scale_x)),
                                  max(1, round(24 * icon.scale_y)))
    if brightness is None or brightness < 155:
        return None  # A dimmed home icon beneath an overlay is not clickable.
    x, y = icon.center
    target = (round(x + 194 * icon.scale_x), round(y + 15 * icon.scale_y))
    local_x = target[0] - frame.origin[0]
    local_y = target[1] - frame.origin[1]
    h, w = frame.gray.shape
    if 0 < local_x < .26 * w and .76 * h < local_y < h:
        return target
    return None


def selected_dialog_tab(frame, point, scale_x, scale_y):
    # Sample the inside of both tabs, away from their translated labels.
    radii = (max(1, round(34 * scale_x)), max(1, round(8 * scale_y)))
    details = frame.brightness(point(641, 120), *radii)
    history = frame.brightness(point(1444, 120), *radii)
    if details is None or history is None:
        return None
    if details < 125 and history - details > 45:
        return "details"
    if history < 125 and details - history > 45:
        return "history"
    return None


@dataclass(frozen=True)
class HistoryDialog:
    """The probability dialog before or after selecting its history tab."""

    emblem: IconMatch
    close: IconMatch

    @classmethod
    def find(cls, frame, *, quick):
        emblem = frame.find("anchor_origin", threshold=.78, quick=quick)
        if emblem is None:
            return None
        close = frame.find("dialog_close", threshold=.84, quick=quick)
        if close is None:
            return None
        dialog = cls(emblem, close)
        if not .80 * close.scale_x <= dialog.scale_x <= 1.20 * close.scale_x:
            return None
        if abs((close.center[1] - emblem.center[1]) + 24 * dialog.scale_y) > 30 * dialog.scale_y:
            return None
        return dialog

    @property
    def scale_x(self):
        return (self.close.center[0] - self.emblem.center[0]) / (1996.5 - 103.5)

    @property
    def scale_y(self):
        # The upper anchors are almost level, so their measured height gives
        # a more stable vertical scale than dividing their small Y separation.
        return (self.emblem.scale_y + self.close.scale_y) / 2

    def point(self, x, y):
        fraction = (x - 103.5) / (1996.5 - 103.5)
        left_x, left_y = self.emblem.center
        right_x, right_y = self.close.center
        baseline = 95.5 - 24 * fraction
        return (round(left_x + fraction * (right_x - left_x)),
                round(left_y + fraction * (right_y - left_y) + (y - baseline) * self.scale_y))

    def selected_tab(self, frame):
        return selected_dialog_tab(frame, self.point, self.scale_x, self.scale_y)

    def history_button(self):
        return self.point(1279, 120)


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
    def find(cls, frame, *, quick=False, emblem=None):
        first = emblem or frame.find("anchor_origin", threshold=.78, quick=quick)
        if first is None:
            return None
        last = frame.find("anchor_end", threshold=.78, quick=quick)
        if last is None or last.center[0] <= first.center[0] or last.center[1] <= first.center[1]:
            return None
        first, last = first.center, last.center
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
