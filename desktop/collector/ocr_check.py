# -*- coding: utf-8 -*-
"""
OCR 模块（核心）
================================
只提供函数，供 by_pool.py / main.py 调用。

对外函数：
    get_ocr() -> 预热并返回 OCR 模型
    ocr_page_count(img) -> 页码区域的数字或 None
    ocr_all(files) -> {文件名: [(y坐标, 原始文本), ...]}
        多进程识别，失败自动回退单进程。

单独运行本文件 = 识别 shots 全部截图并输出 ocr_result.csv（调试用）。
"""
import os
import re
import csv
import logging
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

# 直接运行调试入口时使用 PaddleX 的默认缓存；桌面入口单独指定程序缓存。
import sys as _sys
# 每进程单线程，避免多进程抢 CPU
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

_ocr = None
log = logging.getLogger("azur")


def imread_any(path):
    """支持中文路径的读图"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


def make_ocr():
    """创建 PaddleOCR 引擎"""
    if getattr(_sys, "frozen", False):
        # PyInstaller 模式下 PaddleX 可能找不到已打包的依赖元数据。
        try:
            import paddlex.utils.deps as deps
            deps.is_dep_available = lambda dep, /, check_version=False: True
            deps.is_extra_available = lambda extra: True
            deps.require_extra = lambda extra, **kwargs: None
            deps.require_deps = lambda *args, **kwargs: None
        except Exception as error:
            log.warning("跳过 paddlex 依赖检查失败: %s", error)
    from paddleocr import PaddleOCR
    kw = {}
    if USE_MOBILE:
        kw["text_detection_model_name"] = "PP-OCRv5_mobile_det"
        kw["text_recognition_model_name"] = "PP-OCRv5_mobile_rec"
        if model_dir := os.environ.get("AZUR_OCR_DET_DIR"):
            kw["text_detection_model_dir"] = model_dir
        if model_dir := os.environ.get("AZUR_OCR_REC_DIR"):
            kw["text_recognition_model_dir"] = model_dir
    return PaddleOCR(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        **kw,
    )


def get_ocr():
    """在当前进程预热并复用页码识别模型。"""
    global _ocr
    if _ocr is None:
        log.info("加载 OCR 模型...")
        started_at = time.time()
        _ocr = make_ocr()
        log.info("OCR 就绪，耗时 %.1fs", time.time() - started_at)
    return _ocr


def ocr_page_count(img, retries=2):
    """识别一张页码图，返回页数或 None。"""
    engine = get_ocr()
    big = cv2.resize(img, None, fx=4, fy=4, interpolation=cv2.INTER_LANCZOS4)
    for attempt in range(retries):
        texts = []
        for result in engine.predict(big):
            for text, score in zip(result["rec_texts"], result["rec_scores"]):
                if score >= 0.6:
                    texts.append(text.strip())
        page_numbers = [int(text) for text in texts if text.isdigit()]
        if page_numbers:
            return max(page_numbers)
        log.warning("页码识别重试 %d/%d，文本=%s", attempt + 1, retries, texts)
        time.sleep(0.1)
    return None


def read_uid(img):
    """只接受带 UID 标记的数字，避免把截图里的其他数值当成账号。"""
    enlarged = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_LANCZOS4)
    found = set()
    for result in get_ocr().predict(enlarged):
        lines = [text.strip() for text, score in zip(result["rec_texts"], result["rec_scores"]) if score >= 0.65]
        found.update(re.findall(r"(?i)\bUID\s*[:：]?\s*([0-9]{4,32})(?![0-9])", "\n".join(lines)))
    return next(iter(found)) if len(found) == 1 else None


def _init_worker():
    """多进程 worker 初始化"""
    global _ocr
    _ocr = make_ocr()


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
        make_ocr()
        print(f"模型就绪 {time.time()-t0:.1f}s，启动 {WORKERS} 进程...")

        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker) as ex:
            results = dict(ex.map(_work, files))
        print(f"多进程识别完成 {time.time()-t0:.1f}s")
        return results

    except Exception as exc:
        print(f"多进程失败（{type(exc).__name__}: {exc}），回退单进程...")
        ocr = make_ocr()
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
        rows.append({"pool": pool, "seq": seq, "file": base, "raw_text": raw})

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["pool", "seq", "file", "raw_text"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n写入 {OUT_CSV}，{len(rows)} 行")


if __name__ == "__main__":
    main()
