"""OCR fallback for localized buttons. Anchors remain independent of text."""
import json
from pathlib import Path
import re
import unicodedata

import cv2

from ocr_check import GAME_LANGUAGE, get_ocr, korean_ocr, use_korean_records


LABELS = json.loads((Path(__file__).parent / "data" / "buttons.json").read_text(encoding="utf-8"))


def key(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def read_labels(engine, image, origin, scale):
    sample = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    for result in engine.predict(sample):
        for text, score, box in zip(result["rec_texts"], result["rec_scores"], result["rec_boxes"]):
            if score < .78:
                continue
            x1, y1, x2, y2 = map(float, box)
            yield key(text), (round(origin[0] + (x1+x2)/(2*scale)), round(origin[1] + (y1+y2)/(2*scale)))


def find_button(frame, markers, check):
    # Only search the two expected button areas. Never click fuzzy text matches.
    h, w = frame.gray.shape
    regions = {"history": (.31, .10, .82, .52), "details": (0, .60, .49, 1)}
    for korean in ([False, True] if GAME_LANGUAGE == "auto" else [GAME_LANGUAGE == "ko"]):
        check()
        engine = korean_ocr() if korean else get_ocr(check)
        for marker in markers:
            if marker not in regions:
                continue
            check()
            l,t,r,b = regions[marker]
            x,y = int(l*w),int(t*h)
            crop = frame.gray[y:int(b*h), x:int(r*w)]
            image = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
            origin = (frame.origin[0]+x, frame.origin[1]+y)
            allowed = {key(s) for lang, strings in LABELS[marker].items()
                       if (lang == GAME_LANGUAGE or GAME_LANGUAGE == "auto") and (lang == "ko") == korean
                       for s in strings}
            hits = [center for label,center in read_labels(engine, image, origin, max(1, 1920/w))
                    if label in allowed]
            if len(hits) == 1:
                if korean:
                    use_korean_records(True)
                return marker, hits[0]
    return None


def detect_history_language(layout, grab, check):
    """Also handle starting directly on the history screen."""
    if GAME_LANGUAGE != "auto":
        return
    check()
    image = grab(*layout.region(990, 80, 1510, 164))
    scale = max(1, 1/layout.scale_y)
    labels = LABELS["history"]
    known = {key(s) for lang, strings in labels.items() if lang != "ko" for s in strings}
    if any(text in known for text,_ in read_labels(get_ocr(check), image, (0,0), scale)):
        use_korean_records(False)
        return
    korean = {key(s) for s in labels["ko"]}
    if any(text in korean for text,_ in read_labels(korean_ocr(), image, (0,0), scale)):
        use_korean_records(True)
