# -*- coding: utf-8 -*-
"""
蓝色星原：旅谣 抽卡记录采集。

预热 OCR 后，等待玩家在游戏中按 F3。随后依次截取各卡池页码、识别页数、
逐页截取名称列，再调用 by_pool 识别和整理记录。
"""

import ctypes
import json
import logging
import math
import multiprocessing
import os
import sys
import time
import traceback
from pathlib import Path

import cv2
import mss
import numpy as np

from ocr_check import get_ocr, ocr_page_count, read_uid

# 路径与采集配置
FROZEN = getattr(sys, "frozen", False)
BASE_DIR = os.environ.get("AZUR_CAPTURE_RUN_DIR") or os.path.dirname(
    sys.executable if FROZEN else os.path.abspath(__file__)
)
LOG_DIR = os.path.join(BASE_DIR, "logs")
PAGES_DIR = os.path.join(BASE_DIR, "pages")
SHOTS_DIR = os.path.join(BASE_DIR, "shots")

_DEFAULT_SETTINGS = json.loads(
    (Path(__file__).resolve().parent / "data" / "capture-defaults.json").read_text(encoding="utf-8")
)
_settings = _DEFAULT_SETTINGS
_selected_pools = tuple(_settings["pools"])


def configure_capture(request):
    """验证桌面程序保存的本次采集参数。"""
    global _settings, _selected_pools
    settings = request["profile"]
    selected = request["selectedPools"]
    if not isinstance(selected, list) or not selected or len(set(selected)) != len(selected):
        raise ValueError("至少选择一个卡池，且每个卡池只能采集一次")
    if any(pool not in _DEFAULT_SETTINGS["pools"] for pool in selected):
        raise ValueError("包含未知卡池")
    for key in _DEFAULT_SETTINGS["delays"]:
        value = settings["delays"][key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f"延迟 {key} 必须为 0 或更大")
    for group in ("points", "pools"):
        for key, default in _DEFAULT_SETTINGS[group].items():
            coords = settings[group][key]
            if not isinstance(coords, list) or len(coords) != len(default) or any(
                type(value) not in (int, float) or not 0 <= value <= 100 for value in coords
            ):
                raise ValueError(f"坐标 {key} 必须介于 0% 和 100% 之间")
            if len(coords) == 4 and (coords[0] >= coords[2] or coords[1] >= coords[3]):
                raise ValueError(f"截图区域 {key} 的右下角必须在左上角的右下方")
    _settings = settings
    _selected_pools = tuple(pool for pool in _DEFAULT_SETTINGS["pools"] if pool in selected)

# 日志
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, time.strftime("run_%Y%m%d_%H%M%S.log"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("azur")

# Windows 输入
user32 = ctypes.windll.user32
screen_w = user32.GetSystemMetrics(0)
screen_h = user32.GetSystemMetrics(1)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE = 0x0001
VK_F3 = 0x72

def wait_f3(timeout=120):
    """全局等待用户按 F3，再等待配置的页面刷新时间。"""
    started_at = time.time()
    # 先等待启动时可能已按住的 F3 松开。
    while user32.GetAsyncKeyState(VK_F3) & 0x8000:
        time.sleep(0.05)
        if time.time() - started_at > timeout:
            return False

    while time.time() - started_at < timeout:
        if user32.GetAsyncKeyState(VK_F3) & 0x8000:
            log.info("检测到 F3 按下")
            time.sleep(_settings["delays"]["afterF3"])
            return True
        time.sleep(0.01)
    log.warning("等待 F3 超时（%d 秒）", timeout)
    return False


def click_at_percent(pct_x, pct_y):
    """按 0–100 的百分比点击主屏幕坐标。"""
    target_px = min(screen_w - 1, round(screen_w * pct_x / 100))
    target_py = min(screen_h - 1, round(screen_h * pct_y / 100))
    abs_x = round(target_px * 65535 / (screen_w - 1))
    abs_y = round(target_py * 65535 / (screen_h - 1))

    user32.mouse_event(MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE, abs_x, abs_y, 0, 0)
    time.sleep(0.02)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


# 截图


def grab_region_percent(x1, y1, x2, y2):
    """按百分比区域截图，返回 BGR ndarray（round 取整，3 位小数精度）"""
    with mss.mss() as sct:
        mon = next((monitor for monitor in sct.monitors[1:] if monitor["left"] == monitor["top"] == 0), None)
        if mon is None:
            raise RuntimeError("无法定位主显示器")
        sw, sh = mon["width"], mon["height"]

        left = round(sw * x1 / 100)
        top = round(sh * y1 / 100)
        right = round(sw * x2 / 100)
        bottom = round(sh * y2 / 100)

        raw = np.array(sct.grab({
            "left": mon["left"] + left,
            "top": mon["top"] + top,
            "width": right - left,
            "height": bottom - top,
        }))
    return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)


def save_shot(img, folder, tag):
    """保存截图（支持中文路径）"""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{tag}.png")
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise OSError(f"截图编码失败：{path}")
    buf.tofile(path)
    return path


# 采集流程


def log_section(message):
    log.info("=" * 50)
    log.info(message)
    log.info("=" * 50)


def capture_page_counts():
    """为每个卡池截取一张页码图，保存到 pages/。"""
    log_section("[阶段1] 截取各卡池页码")
    os.makedirs(PAGES_DIR, exist_ok=True)
    for name in _selected_pools:
        pool_x, pool_y = _settings["pools"][name]
        click_at_percent(pool_x, pool_y)
        time.sleep(_settings["delays"]["afterPool"])
        img = grab_region_percent(*_settings["points"]["pageRegion"])
        path = save_shot(img, PAGES_DIR, name)
        height, width = img.shape[:2]
        log.info(
            "  %-6s 点击 (%g%%, %g%%) → 截图 %dx%d → %s",
            name, pool_x, pool_y, width, height, os.path.basename(path),
        )


def read_page_counts():
    """识别 pages/ 中的页码图，返回各卡池的页数和识别失败的卡池名。"""
    log_section("[阶段2] 识别页数")
    counts = {}
    failed = []
    for name in _selected_pools:
        path = os.path.join(PAGES_DIR, f"{name}.png")
        if not os.path.exists(path):
            log.error("  %-6s 页码图不存在: %s", name, path)
            counts[name] = None
            failed.append(name)
            continue
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        page_count = ocr_page_count(img)
        counts[name] = page_count
        if page_count:
            log.info("  %-6s → %d 页", name, page_count)
        else:
            log.error("  %-6s → 识别失败", name)
            failed.append(name)
    return counts, failed


def capture_all_pages(counts):
    """按各卡池的页数逐页截取名称列，保存到 shots/。"""
    log_section("[阶段3] 逐页截图")
    os.makedirs(SHOTS_DIR, exist_ok=True)
    for name in _selected_pools:
        page_count = counts.get(name)
        if not page_count:
            log.warning("  %-6s 页数未知，跳过", name)
            continue

        click_at_percent(*_settings["pools"][name])
        time.sleep(_settings["delays"]["afterPool"])
        log.info("  %s: 共 %d 页", name, page_count)

        for page_index in range(page_count):
            if page_index > 0:
                click_at_percent(*_settings["points"]["next"])
                time.sleep(_settings["delays"]["afterNext"])
            img = grab_region_percent(*_settings["points"]["recordRegion"])
            path = save_shot(img, SHOTS_DIR, f"{name}{page_index}")
            log.info("    [%d/%d] → %s", page_index + 1, page_count, os.path.basename(path))
            time.sleep(_settings["delays"]["afterScreenshot"])


def run_macro():
    log.info("=" * 50)
    log.info("蓝色星原抽卡记录采集 开始")
    log.info("屏幕分辨率: %dx%d", screen_w, screen_h)
    log.info("日志文件: %s", LOG_FILE)
    log.info("=" * 50)

    log.info("2 秒后开始，请把游戏窗口置于最前...")
    time.sleep(2.0)

    # 预热 OCR
    get_ocr()

    # 游戏需要用户手动按 F3。
    print()
    print("=" * 60)
    print("  请在游戏里按 F3 刷新历史记录页")
    print("  检测到 F3 后自动继续（后续全自动）")
    print("=" * 60)

    if not wait_f3():
        log.error("等待 F3 超时，采集已退出。请回到游戏并重新采集。")
        return None
    log.info("开始自动流程")
    log.info("点击进入观测")
    click_at_percent(*_settings["points"]["observation"])
    time.sleep(_settings["delays"]["afterObservation"])

    log.info("点击观测详情")
    click_at_percent(*_settings["points"]["history"])
    time.sleep(_settings["delays"]["afterHistory"])

    try:
        uid_image = grab_region_percent(*_settings["points"]["uidRegion"])
        save_shot(uid_image, BASE_DIR, "uid")
        uid = read_uid(uid_image)
        if uid:
            (Path(BASE_DIR) / "uid.txt").write_text(uid, encoding="utf-8")
            log.info("已识别 UID：%s", uid)
        else:
            log.info("未识别到 UID，采集完成后可手动输入。")
    except Exception as error:
        log.warning("UID 识别失败，采集完成后可手动输入：%s", error)

    capture_page_counts()
    time.sleep(_settings["delays"]["beforePageOcr"])
    counts, failed = read_page_counts()

    # 页数缺失时终止，避免整理不完整的数据。
    if failed:
        log.error("=" * 50)
        log.error("页码识别失败：%s", failed)
        log.error("请检查 pages/ 目录里对应的截图，确认截到的是页码")
        log.error("流程终止，未截图、未整理")
        log.error("=" * 50)
        return None

    capture_all_pages(counts)

    log.info("=" * 50)
    log.info("采集完成: %s", counts)
    log.info("=" * 50)
    return counts


def main():
    # PyInstaller 打包后多进程需要这个（by_pool 用了 ProcessPoolExecutor）
    multiprocessing.freeze_support()

    try:
        counts = run_macro()

        if counts is None:
            log.error("采集流程已终止，请查看上方日志")
            raise SystemExit(1)

        log_section("[阶段4] OCR + 词库校准 + 整理")
        from by_pool import main as organize_records

        time.sleep(_settings["delays"]["beforeRecordOcr"])
        organize_records()
        log.info("全部完成，结果在 by_pool/ 目录")

    except Exception:
        log.error("运行出错:\n%s", traceback.format_exc())
        log.error("日志已保存: %s", LOG_FILE)
        raise


if __name__ == "__main__":
    main()
