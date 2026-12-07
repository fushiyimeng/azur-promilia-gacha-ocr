# -*- coding: utf-8 -*-
"""
OCR 模块（核心）
================================
只提供函数，供 by_pool.py / main.py 调用。

对外函数：
    ocr_all(files) -> {文件名: [(y坐标, 文本), ...]}
        多进程识别，失败自动回退单进程。

单独运行本文件 = 识别 shots 全部截图并输出 ocr_result.csv（调试用）。
"""
import os
import re
import csv
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

# ============ 配置 ============
SHOT_DIR = "./shots"
OUT_CSV = "ocr_result.csv"
WORKERS = 6                 # 进程数
USE_MOBILE = True           # True=mobile轻量模型(快) / False=medium(准)
# ==============================

# 模型缓存目录：打包版用 exe 旁 models/，脚本版用 D 盘
import sys as _sys
if getattr(_sys, "frozen", False):
    _base = os.path.dirname(_sys.executable)
    os.environ["PADDLE_PDX_CACHE_HOME"] = os.path.join(_base, "models")
else:
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", r"D:\paddlex_cache")
# 每进程单线程，避免多进程抢 CPU
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

_ocr = None


def imread_any(path):
    """支持中文路径的读图"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


def _make_ocr():
    """创建 PaddleOCR 引擎"""
    from paddleocr import PaddleOCR
    kw = {}
    if USE_MOBILE:
        kw["text_detection_model_name"] = "PP-OCRv5_mobile_det"
        kw["text_recognition_model_name"] = "PP-OCRv5_mobile_rec"
    return PaddleOCR(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        **kw,
    )


def _init_worker():
    """多进程 worker 初始化"""
    global _ocr
    _ocr = _make_ocr()


def _work(path):
    """识别一张图，返回 (文件名, [(y, 文本), ...])"""
    img = imread_any(path)
    rows = []
    if img is not None:
        for res in _ocr.predict(img):
            for text, box in zip(res["rec_texts"], res["rec_boxes"]):
                y = (float(box[1]) + float(box[3])) / 2
                rows.append((y, text))
    return os.path.basename(path), rows


def ocr_all(files):
    """识别所有图片，返回 {文件名: [(y, 文本), ...]}。

    先试多进程，失败自动退回单进程。
    """
    t0 = time.time()
    try:
        # 主进程先初始化一次，确保模型已下载完（避免多进程同时下载冲突）
        _make_ocr()
        print(f"模型就绪 {time.time()-t0:.1f}s，启动 {WORKERS} 进程...")

        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker) as ex:
            results = dict(ex.map(_work, files))
        print(f"多进程识别完成 {time.time()-t0:.1f}s")
        return results

    except Exception as exc:
        print(f"多进程失败（{type(exc).__name__}: {exc}），回退单进程...")
        ocr = _make_ocr()
        results = {}
        for i, f in enumerate(files, 1):
            img = imread_any(f)
            rows = []
            if img is not None:
                for res in ocr.predict(img):
                    for text, box in zip(res["rec_texts"], res["rec_boxes"]):
                        y = (float(box[1]) + float(box[3])) / 2
                        rows.append((y, text))
            results[os.path.basename(f)] = rows
            print(f"  [{i}/{len(files)}] {os.path.basename(f)}")
        print(f"单进程识别完成 {time.time()-t0:.1f}s")
        return results


# ============ 单独运行时：输出 CSV 调试 ============
def _parse_file(fname):
    stem = os.path.splitext(fname)[0]
    stem = re.sub(r"^\d+_\d+_", "", stem)
    m = re.search(r"^(.*?)(\d+)$", stem)
    return (m.group(1), int(m.group(2))) if m else (stem, 10 ** 9)


def _parse_line(text):
    t = text.strip().replace(" ", "").replace("　", "")
    t = t.replace("（", "(").replace("）", ")")
    star = ""
    m = re.search(r"([345])星", t)
    if m:
        star = m.group(1) + "星"
    name = re.sub(r"\(.*?\)", "", t)
    name = re.sub(r"[345]星", "", name)
    return name, star


def main():
    import glob
    files = sorted(glob.glob(os.path.join(SHOT_DIR, "*.png")))
    if not files:
        print(f"{SHOT_DIR} 下没有截图")
        return
    print(f"共 {len(files)} 张")

    results = ocr_all(files)

    rows = []
    for f in files:
        base = os.path.basename(f)
        pool, seq = _parse_file(base)
        texts = [t for _, t in sorted(results.get(base, []))]
        raw = " | ".join(texts)
        parsed = [_parse_line(t) for t in texts]
        rows.append({
            "pool": pool, "seq": seq, "file": base, "raw_text": raw,
            "names": ";".join(n for n, _ in parsed if n),
            "stars": ";".join(s for _, s in parsed if s),
        })

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["pool", "seq", "file", "raw_text", "names", "stars"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n写入 {OUT_CSV}，{len(rows)} 行")


if __name__ == "__main__":
    main()
