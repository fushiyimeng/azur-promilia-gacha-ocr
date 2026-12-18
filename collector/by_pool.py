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
import json
import os
import re
import sys

import cv2
import numpy as np

from ocr_check import ocr_all          # OCR 用 ocr_check 的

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
    t = text.strip().replace(" ", "").replace("　", "")
    t = t.replace("（", "(").replace("）", ")")
    star = None
    m = re.search(r"([345])星", t)
    if m:
        star = int(m.group(1))
    name = re.sub(r"\(.*?\)", "", t)
    name = re.sub(r"[345]星", "", name)
    return name, star


def load_lib():
    """词库：名称 -> 星级"""
    lib = json.load(open(LIB_FILE, encoding="utf-8"))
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


def main():
    files = sorted(glob.glob(os.path.join(SHOT_DIR, "*.png")))
    print(f"共 {len(files)} 张图")
    if not files:
        return

    star_of = load_lib()

    # OCR（调用 ocr_check）
    results = ocr_all(files)

    # 按卡池分组
    pools = {}
    for f in files:
        pool, seq = parse_filename(os.path.basename(f))
        pools.setdefault(pool, []).append((seq, os.path.basename(f)))
    print(f"卡池: {list(pools.keys())}\n")

    os.makedirs(OUT_DIR, exist_ok=True)
    for pool, items in pools.items():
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
                raise ValueError(f"{base} 未识别到抽卡记录，请检查该页截图后重试")

        # 输出 JSON
        with open(os.path.join(OUT_DIR, f"{pool}.json"), "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=1)

        # 输出 TXT
        with open(os.path.join(OUT_DIR, f"{pool}.txt"), "w", encoding="utf-8") as f:
            f.write(f"# {pool}  共 {len(records)} 条（新 → 旧）\n")
            for i, r in enumerate(records, 1):
                f.write(f"{i:3d}. {r['name']}({r['star']}星)\n")

        print(f"{pool}: {len(items)} 张图 → {len(records)} 条")

    print(f"\n输出目录: {os.path.abspath(OUT_DIR)}")


if __name__ == "__main__":
    main()
