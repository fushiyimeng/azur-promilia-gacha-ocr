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
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, TimeoutError
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import cv2
import numpy as np

# ============ 配置 ============
SHOT_DIR = "./shots"
OUT_CSV = "ocr_result.csv"
USE_MOBILE = True           # True=mobile轻量模型(快) / False=medium(准)
# ==============================

# 直接运行调试入口时使用 PaddleX 的默认缓存；桌面入口单独指定程序缓存。
import sys as _sys
# 每进程单线程，避免多进程抢 CPU
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

_ocr = None
_device = "cpu"
_warmup = None
_loader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr-warmup")
_cpu_pool = None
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


GAME_LANGUAGE = os.environ.get("AZUR_GAME_LANGUAGE", "auto")
_korean = None
_korean_records = False


def use_korean_records(enabled):
    global _korean_records
    _korean_records = enabled and GAME_LANGUAGE == "auto"


def korean_ocr():
    global _korean
    if GAME_LANGUAGE == "ko":
        return get_ocr()
    if _korean is None:
        _korean = make_ocr(korean=True)
    return _korean


def paddle_model_path(path):
    # Paddle opens model files through narrow Windows APIs. ASCII paths relative
    # to the collector also work when the installation directory contains Chinese.
    absolute = Path(path).resolve()
    if os.name == "nt":
        try:
            relative = os.path.relpath(absolute)
            if relative.isascii():
                return relative
        except ValueError:
            pass  # A custom model can be on a different drive.
    return str(absolute)


def make_ocr(device="cpu", *, korean=False):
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
            kw["text_detection_model_dir"] = paddle_model_path(model_dir)
        if model_dir := os.environ.get("AZUR_OCR_REC_DIR"):
            kw["text_recognition_model_dir"] = paddle_model_path(model_dir)
    if korean or GAME_LANGUAGE == "ko":
        model = "korean_PP-OCRv5_mobile_rec"
        path = Path(__file__).resolve().parents[1] / "models" / "official_models" / model
        if not (path / "inference.yml").is_file():
            raise RuntimeError("Missing Korean OCR model: " + model)
        kw["text_recognition_model_name"] = model
        kw["text_recognition_model_dir"] = paddle_model_path(path)
    return PaddleOCR(
        device=device,
        cpu_threads=1,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        **kw,
    )


def _load_primary():
    log.info("后台加载 OCR 模型...")
    started_at = time.monotonic()
    import paddle

    if os.environ.get("AZUR_OCR_DEVICE", "cpu") == "gpu" and paddle.is_compiled_with_cuda():
        try:
            if paddle.device.cuda.device_count() > 0:
                engine = make_ocr("gpu:0")
                # 让 CUDA 初始化和模型兼容性检查也发生在预热阶段。
                list(engine.predict(np.zeros((64, 128, 3), dtype=np.uint8)))
                log.info("OCR 就绪：GPU，耗时 %.1f 秒", time.monotonic() - started_at)
                return engine, "gpu:0"
        except Exception as error:
            log.warning("GPU OCR 不可用，回退 CPU：%s", error)
    engine = make_ocr()
    log.info("OCR 就绪：CPU，耗时 %.1f 秒", time.monotonic() - started_at)
    return engine, "cpu"


def start_warmup():
    """异步加载。常驻进程复用未结束的预热或已加载的模型。"""
    global _warmup
    if _ocr is None and (_warmup is None or (_warmup.done() and _warmup.exception() is not None)):
        _warmup = _loader.submit(_load_primary)


def get_ocr(check_cancelled=None):
    """需要识别时才等待后台模型。"""
    global _ocr, _device, _warmup
    if _ocr is None:
        if _warmup is None:
            start_warmup()
        _ocr, _device = _wait(_warmup, check_cancelled)
        _warmup = None
    return _ocr


def _wait(future, check_cancelled):
    while True:
        if check_cancelled is not None:
            check_cancelled()
        if future.done():
            return future.result()
        try:
            return future.result(timeout=0.1)
        except TimeoutError:
            if future.done():
                return future.result()


def isolate_page_digits(img):
    """Keep the total's digit band, excluding the slash and footer glyphs."""
    h = img.shape[0]
    top, bottom = round(.29*h), round(.84*h)
    if bottom <= top:
        return None
    # Measure before trimming: a long diagonal cut in half can resemble a "1".
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 160).astype(np.uint8))
    # Adjacent digits sometimes touch at low resolution. Keep the whole group.
    ids = [i for i, (x, y, width, height, area) in enumerate(stats[1:], 1)
           if .22*h <= y <= .49*h and .26*h <= height <= .55*h
           and .58*h <= y + height <= .86*h and width >= .06*h]
    if not ids:
        return None
    mask = np.isin(labels, ids).astype(np.uint8)
    x, y, width, height = cv2.boundingRect(mask)
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    clean = np.where(mask[:, :, None] != 0, img, 235)
    return clean[max(top, y-1):min(bottom, y+height+1), max(0, x-1):x+width+1]


def ocr_page_count(img, retries=3, *, check_cancelled=None):
    """识别一张页码图，返回页数或 None。"""
    digits = isolate_page_digits(img)
    if digits is None:
        return None
    engine = get_ocr(check_cancelled)
    for attempt in range(retries):
        if check_cancelled is not None:
            check_cancelled()
        scale = (80, 56, 112)[min(attempt, 2)] / digits.shape[0]
        big = cv2.resize(digits, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4)
        sample = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_CONSTANT,
                                    value=(235, 235, 235))
        texts = []
        for result in engine.predict(sample):
            for text, score in zip(result["rec_texts"], result["rec_scores"]):
                if score >= 0.9:
                    texts.append(text.strip())
        page_count = parse_page_count(texts)
        if page_count is not None:
            return page_count
        log.warning("页码识别重试 %d/%d，文本=%s", attempt + 1, retries, texts)
    return None


def parse_page_count(texts):
    # 默认截图只含总页数，校准后的区域也可能包含完整页码。
    values = [re.sub(r"\s+", "", text) for text in texts]
    fraction = re.fullmatch(r"([0-9]+)[/／]([0-9]+)", "".join(values))
    if fraction:
        current, total = map(int, fraction.groups())
        return total if (current == total == 0 or 1 <= current <= total) else None
    numbers = [int(value) for value in values if re.fullmatch(r"[0-9]+", value)]
    if numbers and max(numbers) > 0:
        return max(numbers)
    return 0 if values == ["0"] else None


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


def _work(path, engine=None):
    """识别一张图，返回 (文件名, [(y, 文本), ...])"""
    img = imread_any(path)
    rows = []
    if img is not None:
        for res in (engine if engine is not None else _ocr).predict(img):
            for text, box in zip(res["rec_texts"], res["rec_boxes"]):
                y = (float(box[1]) + float(box[3])) / 2
                rows.append((y, text))
    return os.path.basename(path), rows


def cpu_workers():
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    # 每个工作进程都有独立模型。为桌面留出一个逻辑核心并限制内存开销。
    return max(1, min(6, count - 1))


def _worker_ready():
    # A submitted job starts a process and runs its model initializer first.
    return None


def prewarm_record_workers(expected_pages):
    """模型已就绪后，在翻页截图期间预热名称识别所需的 CPU 进程。"""
    global _cpu_pool
    width = min(cpu_workers(), expected_pages)
    if _korean_records or _device != "cpu" or width < 2 or _cpu_pool is not None:
        return
    try:
        _cpu_pool = ProcessPoolExecutor(max_workers=cpu_workers(), initializer=_init_worker)
        for _ in range(width):
            _cpu_pool.submit(_worker_ready)
    except (BrokenProcessPool, OSError) as error:
        log.warning("CPU 工作进程预热失败：%s", error)
        if _cpu_pool is not None:
            _cpu_pool.shutdown(wait=False, cancel_futures=True)
            _cpu_pool = None


def _parallel_records(pool, files, width, check_cancelled):
    results = {}
    for start in range(0, len(files), width):
        if check_cancelled is not None:
            check_cancelled()
        pending = [pool.submit(_work, path) for path in files[start:start + width]]
        try:
            for future in pending:
                name, rows = _wait(future, check_cancelled)
                results[name] = rows
        finally:
            for future in pending:
                future.cancel()
    return results


def ocr_all(files, *, keep_workers=False, check_cancelled=None):
    """GPU 复用单个模型，CPU 按可用核心并行识别。"""
    global _cpu_pool
    if not files:
        return {}
    get_ocr(check_cancelled)
    width = min(cpu_workers(), len(files))
    if not _korean_records and _device == "cpu" and width > 1:
        try:
            log.info("CPU 并行 OCR：本批最多 %d 个进程", width)
            if keep_workers or _cpu_pool is not None:
                if _cpu_pool is None:
                    _cpu_pool = ProcessPoolExecutor(max_workers=cpu_workers(), initializer=_init_worker)
                return _parallel_records(_cpu_pool, files, width, check_cancelled)
            with ProcessPoolExecutor(max_workers=width, initializer=_init_worker) as pool:
                return _parallel_records(pool, files, width, check_cancelled)
        except (BrokenProcessPool, OSError) as error:
            log.warning("CPU 并行 OCR 不可用，复用当前 CPU 模型：%s", error)
            if _cpu_pool is not None:
                _cpu_pool.shutdown(wait=False, cancel_futures=True)
                _cpu_pool = None
    results = {}
    for index, path in enumerate(files, 1):
        if check_cancelled is not None:
            check_cancelled()
        name, rows = _work(path, korean_ocr() if _korean_records else None)
        results[name] = rows
        print(f"  [{index}/{len(files)}] {name}")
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
