# -*- coding: utf-8 -*-
"""
按卡池整理抽卡记录
================================
依赖 ocr_check.py 提供 OCR（不重复实现）。

规则：
    - 文件名序号越小越新：角色常驻0 = 最新，角色常驻17 = 最早
    - 单张图内从上往下，上面是新的，下面是旧的
    - 按卡池分组，组内按 序号升序 → 图内 y 坐标升序（新 → 旧）

输出：by_pool/ 目录，每池一个 json + txt
"""
import glob
import unicodedata
from functools import lru_cache
import json
import os
import re
import sys

import cv2
import numpy as np

from ocr_check import ocr_all

# 打包后（exe）用 exe 所在目录，脚本模式用脚本目录
_BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
    else os.path.dirname(os.path.abspath(__file__))

_RUN_DIR = os.environ.get("AZUR_CAPTURE_RUN_DIR", _BASE)
SHOT_DIR = os.path.join(_RUN_DIR, "shots")
OUT_DIR = os.path.join(_RUN_DIR, "by_pool")
LIB_FILE = os.path.join(_BASE, "data", "词库_完整.json")


def parse_filename(fname):
    """角色常驻0.png -> ('角色常驻', 0)"""
    stem = os.path.splitext(fname)[0]
    m = re.match(r"^(.*?)(\d+)$", stem)
    if m:
        return m.group(1), int(m.group(2))
    return stem, 10 ** 9


def parse_line(text):
    """OCR 一行 -> (名称, 星级)"""
    t = unicodedata.normalize("NFKC", text).strip()
    m = re.search(r"\s*[(【\[]?\s*(?:([345])\s*(?:星|つ星|성|★|☆|[-‐‑– ]*stars?)|(?:星|★|☆|レア度)\s*([345])|([★☆]{3,5}))\s*[)】\]]?\s*$", t, re.I)
    if m:
        star = len(m[3]) if m[3] else int(m[1] or m[2])
        t = t[:m.start()].strip()
    else:
        star = None
    return (t if re.search("[a-zA-Z가-힣]", t) else re.sub(r"\s+", "", t)), star


def name_key(name):
    normalized = unicodedata.normalize("NFKC", name).casefold()
    if re.search(r"[가-힣]", normalized):
        return "".join(char for char in normalized if not char.isspace()
                       and not unicodedata.category(char).startswith("P"))
    return re.sub(r"[\s!！、,，·・「」『』]", "", normalized)


@lru_cache(maxsize=1)
def aliases():
    with open(os.path.join(_BASE, "data", "names.json"), encoding="utf-8") as source:
        data = json.load(source)
    result = {}
    for canonical, entry in data.items():
        for alias in [canonical, entry["zh-TW"], entry["ja"], entry["ko"], entry["en"], *entry.get("aliases", [])]:
            key = name_key(alias)
            if key:
                result.setdefault(key, set()).add(canonical)
    return result


def load_lib():
    """词库：名称 -> 星级"""
    with open(LIB_FILE, encoding="utf-8") as source:
        lib = json.load(source)
    star_of = {}
    for group, items in lib.items():
        star = int(group[0])
        for n in items:
            star_of[n] = star
    return star_of


def fix_name(name, star_of, ocr_star=None):
    """词库校准：先精确、再包含、最后相似度"""
    import difflib
    if name in star_of:
        return name, star_of[name]
    key = name_key(name)
    candidates = aliases().get(key, set()) & star_of.keys()
    if len(candidates) == 1:
        canonical = next(iter(candidates))
        return canonical, star_of[canonical]
    # Avoid applying the Simplified Chinese substring heuristic to foreign names.
    if re.search(r"[a-zA-Zぁ-ヿ가-힣]", name) or os.environ.get("AZUR_GAME_LANGUAGE") in ("ja", "ko", "zh-TW"):
        if len(key) >= 4:
            close = {c for k, names in aliases().items() if abs(len(k)-len(key)) <= 1
                     and difflib.SequenceMatcher(None, key, k).ratio() >= .82
                     for c in names if c in star_of and (not ocr_star or star_of[c] == ocr_star)}
            if len(close) == 1:
                canonical = next(iter(close))
                return canonical, star_of[canonical]
        return name, None
    for cand in star_of:
        if cand in name or name in cand:
            return cand, star_of[cand]
    scored = [(difflib.SequenceMatcher(None, name, c).ratio(), c) for c in star_of]
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 0.7:
        return scored[0][1], star_of[scored[0][1]]
    # 三字词错一个字时相似度只有 2/3。星级一致且词库只有一个候选时再校准。
    if len(name) == 3 and ocr_star is not None:
        candidates = [candidate for candidate, star in star_of.items()
                      if star == ocr_star and len(candidate) == len(name)
                      and sum(left != right for left, right in zip(name, candidate)) == 1]
        if len(candidates) == 1:
            return candidates[0], ocr_star
    return name, None


def main(run_directory=None, *, files=None, reuse_ocr=False, check_cancelled=None):
    shot_dir = SHOT_DIR if run_directory is None else os.path.join(run_directory, "shots")
    out_dir = OUT_DIR if run_directory is None else os.path.join(run_directory, "by_pool")
    if files is None:
        files = sorted(glob.glob(os.path.join(shot_dir, "*.png")))
    print(f"共 {len(files)} 张图")
    if not files:
        return

    star_of = load_lib()

    # OCR（调用 ocr_check）
    results = ocr_all(files, keep_workers=reuse_ocr, check_cancelled=check_cancelled)

    # 按卡池分组
    pools = {}
    for f in files:
        pool, seq = parse_filename(os.path.basename(f))
        pools.setdefault(pool, []).append((seq, os.path.basename(f)))
    print(f"卡池: {list(pools.keys())}\n")

    os.makedirs(out_dir, exist_ok=True)
    failed = []
    for pool, items in pools.items():
        if check_cancelled is not None:
            check_cancelled()
        # 组内按序号升序（0 最新 → 数字大 最早）
        items.sort(key=lambda x: x[0])

        records = []
        for seq, base in items:
            start = len(records)
            rows = results.get(base, [])
            # 图内按 y 升序（上 → 下 = 新 → 旧）
            rows = sorted(rows, key=lambda x: x[0])
            for y, text in rows:
                name, ocr_star = parse_line(text)
                if not name:
                    continue
                fixed, lib_star = fix_name(name, star_of, ocr_star)
                records.append({
                    "name": fixed,
                    "star": lib_star or ocr_star,
                    "seq": seq,
                })
            if len(records) == start:
                print(f"{base} 未识别到抽卡记录，跳过整个卡池「{pool}」，请检查该页截图后重试")
                failed.append(pool)
                break
        if pool in failed:
            continue

        # 输出 JSON
        with open(os.path.join(out_dir, f"{pool}.json"), "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=1)

        # 输出 TXT
        with open(os.path.join(out_dir, f"{pool}.txt"), "w", encoding="utf-8") as f:
            f.write(f"# {pool}  共 {len(records)} 条（新 → 旧）\n")
            for i, r in enumerate(records, 1):
                f.write(f"{i:3d}. {r['name']}({r['star']}星)\n")

        print(f"{pool}: {len(items)} 张图 → {len(records)} 条")

    print(f"\n输出目录: {os.path.abspath(out_dir)}")
    return failed


if __name__ == "__main__":
    main()
