# -*- coding: utf-8 -*-
"""
蓝色星原：旅谣 抽卡记录采集。

等待玩家在游戏中按 F3，同时后台预热 OCR。随后依次截取各卡池页码、识别页数、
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Thread, current_thread

import cv2
import mss
import numpy as np

from game_window import bounds, enable_dpi_awareness, foreground, is_game_window, set_cursor, to_pixels
from ocr_check import ocr_page_count, prewarm_record_workers, read_uid, start_warmup
from visual_navigation import HistoryLayout, SearchFrame

# 路径与采集配置
FROZEN = getattr(sys, "frozen", False)
BASE_DIR = os.environ.get("AZUR_CAPTURE_RUN_DIR") or os.path.dirname(
    sys.executable if FROZEN else os.path.abspath(__file__)
)
LOG_FILE = None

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

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    datefmt="%H:%M:%S",
)
log = logging.getLogger("azur")


class CaptureCancelled(Exception):
    pass


_controls = None


class CaptureControls:
    """Watch key edges independently of capture delays and OCR work."""
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.owner = current_thread()
        self.done = Event()
        self.paused = Event()
        self.stopped = Event()
        self.revision = 0
        self.worker = Thread(target=self.watch, daemon=True, name="capture-keys")

    def watch(self):
        f3_down = True  # The start press must be released first.
        f4_down = bool(user32.GetAsyncKeyState(VK_F4) & 0x8000)
        while not self.done.is_set():
            f3 = bool(user32.GetAsyncKeyState(VK_F3) & 0x8000)
            f4 = bool(user32.GetAsyncKeyState(VK_F4) & 0x8000)
            if foreground() == self.hwnd:
                if f4 and not f4_down:
                    self.stopped.set()
                    log.info("F4 已请求停止采集")
                    return
                if f3 and not f3_down:
                    if self.paused.is_set():
                        self.paused.clear()
                        log.info("F3 已继续采集")
                    else:
                        self.revision += 1
                        self.paused.set()
                        log.info("F3 已暂停采集，再按 F3 继续，F4 停止")
            f3_down, f4_down = f3, f4
            self.done.wait(.01)

    def close(self):
        self.done.set()
        self.worker.join()


def check_cancelled():
    controls = _controls
    while True:
        if (controls and controls.stopped.is_set()) or (Path(BASE_DIR) / "cancel.request").exists():
            raise CaptureCancelled()
        if not controls or current_thread() is not controls.owner or not controls.paused.is_set():
            return
        time.sleep(.02)


def pause(seconds, check=check_cancelled):
    end = time.monotonic() + seconds
    while True:
        check()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.1, remaining))

# Windows 输入
user32 = ctypes.windll.user32
_game_hwnd = None
_game_bounds = None
_visible_bounds = None

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_F3 = 0x72
VK_F4 = 0x73

def wait_f3(timeout=120):
    """全局等待用户按 F3，再等待配置的页面刷新时间。"""
    started_at = time.time()
    # 先等待启动时可能已按住的 F3 松开。
    while user32.GetAsyncKeyState(VK_F3) & 0x8000:
        pause(0.05)
        if time.time() - started_at > timeout:
            return False

    while time.time() - started_at < timeout:
        if user32.GetAsyncKeyState(VK_F3) & 0x8000:
            hwnd = foreground()
            if is_game_window(hwnd):
                log.info("检测到游戏窗口中按下 F3")
                return hwnd
            log.warning("请切到游戏窗口，再按 F3")
            while user32.GetAsyncKeyState(VK_F3) & 0x8000 and time.time() - started_at < timeout:
                pause(0.05)
        pause(0.01)
    log.warning("等待 F3 超时（%d 秒）", timeout)
    return False


def active_game_bounds():
    check_cancelled()
    if not _game_hwnd or foreground() != _game_hwnd or bounds(_game_hwnd) != _game_bounds:
        raise RuntimeError("游戏窗口已切走或位置、大小已改变，请恢复游戏窗口后重新采集")
    return _game_bounds


def click_at(x, y):
    active_game_bounds()
    validate_visible(x, y, x + 1, y + 1)
    while True:
        revision = _controls.revision if _controls else 0
        if not set_cursor(x, y):
            raise RuntimeError("无法将鼠标移到游戏窗口内")
        pause(0.02)
        active_game_bounds()
        if not _controls or revision == _controls.revision:
            break
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


# 截图


def grab_region_percent(x1, y1, x2, y2):
    """按游戏客户区百分比截取画面。"""
    frame = active_game_bounds()
    return grab_region(*to_pixels(frame, x1, y1, edge=True), *to_pixels(frame, x2, y2, edge=True))


def validate_visible(left, top, right, bottom):
    x1, y1, x2, y2 = _visible_bounds
    if not (x1 <= left < right <= x2 and y1 <= top < bottom <= y2):
        raise RuntimeError("目标超出屏幕可见的游戏区域，请移动或缩小游戏窗口后重试")


def grab_region(left, top, right, bottom):
    active_game_bounds()
    validate_visible(left, top, right, bottom)
    with mss.mss() as sct:

        raw = np.array(sct.grab({
            "left": left,
            "top": top,
            "width": right - left,
            "height": bottom - top,
        }))
    return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)


def wait_for_image(*markers, timeout=6):
    started = time.monotonic()
    deadline = started + timeout
    candidate = None
    stable_since = None
    tracking_layout = False
    last_text = float("-inf")
    while time.monotonic() < deadline:
        left, top, _, _ = _visible_bounds
        frame = SearchFrame(grab_region(*_visible_bounds), (left, top), _game_bounds[2])
        for quick in (True, False):
            if (not quick and not tracking_layout and time.monotonic() - last_text >= .5
                    and any(m != "layout" for m in markers)):
                from localized_buttons import find_button
                first_text = last_text < 0
                hit = find_button(frame, markers, check_cancelled)
                if hit:
                    log.info("OCR button: %s %s", *hit)
                    return hit
                last_text = time.monotonic()
                if first_text:
                    deadline = max(deadline, last_text + 2)
            if not quick and time.monotonic() - started < .25:
                break
            for marker in markers:
                check_cancelled()
                if tracking_layout and marker != "layout":
                    continue
                if marker == "layout":
                    found = HistoryLayout.find(frame, quick=quick)
                elif not quick and time.monotonic() >= deadline:
                    return None, None
                else:
                    found = frame.find(marker, quick=quick)
                if found is not None:
                    if marker == "layout":
                        tracking_layout = True
                        now = time.monotonic()
                        # Compare with the first frame of this stable interval so
                        # a slowly moving dialog cannot drift into the cache.
                        if candidate is None or max(
                            abs(a-b) for a, b in zip(candidate.origin + candidate.end,
                                                    found.origin + found.end)
                        ) > 2:
                            candidate = found
                            stable_since = now
                            log.info("等待历史页稳定：定位1 %s，定位2 %s", found.origin, found.end)
                        if now - stable_since < .16:
                            break
                        log.info("历史页稳定，锁定定位1 %s，翻页中心 %s", found.origin, found.end)
                    log.info("找到 %s，%s搜索耗时 %.0f ms", marker,
                             "局部" if quick else "扩展", (time.monotonic()-started)*1000)
                    return marker, found
            else:
                if not quick:
                    candidate = None
                continue
            break
        pause(0.08)
    return None, None


def open_history():
    marker, found = wait_for_image("layout", "history", "details")
    if marker == "layout":
        return found
    if marker == "details":
        log.info("看图定位「观测详情」：%s", found)
        click_at(*found)
        pause(_settings["delays"]["afterObservation"])
        marker, found = wait_for_image("layout", "history")
        if marker == "layout":
            return found
    if marker != "history":
        raise RuntimeError("找不到「观测详情」或「历史记录」，请直接打开历史记录页后按 F3")
    log.info("看图定位「历史记录」：%s", found)
    click_at(*found)
    pause(_settings["delays"]["afterHistory"])
    _, layout = wait_for_image("layout")
    if layout is None:
        raise RuntimeError("未找到左上或右下定位图，请确认历史记录页完整可见")
    return layout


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


def capture_page_counts(layout):
    """为每个卡池截取一张页码图，保存到 pages/。"""
    log_section("[阶段1] 截取各卡池页码")
    pages_dir = Path(BASE_DIR) / "pages"
    for name in _selected_pools:
        pool_x, pool_y = layout.pool(tuple(_DEFAULT_SETTINGS["pools"]).index(name))
        click_at(pool_x, pool_y)
        pause(_settings["delays"]["afterPool"])
        img = grab_region(*layout.page_region())
        path = save_shot(img, pages_dir, name)
        height, width = img.shape[:2]
        log.info(
            "  %-6s 点击 (%d, %d) px → 截图 %dx%d → %s",
            name, pool_x, pool_y, width, height, os.path.basename(path),
        )


def read_page_counts():
    """识别 pages/ 中的页码图，返回各卡池的页数和识别失败的卡池名。"""
    log_section("[阶段2] 识别页数")
    counts = {}
    failed = []
    for name in _selected_pools:
        check_cancelled()
        path = Path(BASE_DIR) / "pages" / f"{name}.png"
        try:
            img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
            page_count = None if img is None else ocr_page_count(img, check_cancelled=check_cancelled)
        except CaptureCancelled:
            raise
        except Exception:
            log.exception("无法读取或识别「%s」页码截图", name)
            page_count = None
        counts[name] = page_count
        if page_count == 0:
            log.info("  %-6s → 空卡池，跳过", name)
        elif page_count is not None:
            log.info("  %-6s → %d 页", name, page_count)
        else:
            log.warning("  %-6s → 页码识别失败，跳过并保留已有记录", name)
            failed.append(name)
    return counts, failed


def read_page_frame(layout):
    # Capture the current number and names together, without a second MSS grab.
    l, t, r, b = layout.record_region()
    x, y, right, bottom = layout.region(1090, 730, 1175, 790)
    frame = grab_region(l, t, right, bottom)
    return frame[:b-t, :r-l], cv2.cvtColor(frame[y-t:, x-l:], cv2.COLOR_BGR2GRAY)


def capture_all_pages(counts, layout):
    """每截完一个卡池，就交出该池的完整截图清单。"""
    log_section("[阶段3] 逐页截图")
    shots_dir = Path(BASE_DIR) / "shots"
    for name in _selected_pools:
        page_count = counts.get(name)
        if not page_count:
            continue

        click_at(*layout.pool(tuple(_DEFAULT_SETTINGS["pools"]).index(name)))
        pause(_settings["delays"]["afterPool"])
        log.info("  %s: 共 %d 页", name, page_count)

        files = []
        previous = None
        for page_index in range(page_count):
            if page_index > 0:
                click_at(*layout.end)
                pause(_settings["delays"]["afterNext"])
            img, number = read_page_frame(layout)
            if previous is not None:
                for attempt in range(6):
                    if np.mean(cv2.absdiff(number, previous) > 40) > .008:
                        break
                    if attempt == 5:
                        log.error("%s 第 %d 页页码未变化，停止该池，保留旧记录", name, page_index+1)
                        counts[name] = None
                        break
                    pause(.10)
                    img, number = read_page_frame(layout)
                if counts[name] is None:
                    break
            previous = number
            path = save_shot(img, shots_dir, f"{name}{page_index}")
            files.append(path)
            log.info("    [%d/%d] → %s", page_index + 1, page_count, os.path.basename(path))
            if page_index == page_count - 1:
                yield name, files
            pause(_settings["delays"]["afterScreenshot"])


def capture_and_recognize(counts, keep_ocr, layout):
    from by_pool import main as organize_records

    aborted = Event()

    def check_background():
        if aborted.is_set():
            raise CaptureCancelled()
        check_cancelled()

    def recognize(pool, files):
        try:
            pause(_settings["delays"]["beforeRecordOcr"], check_background)
            log.info("[后台 OCR] 开始识别 %s（%d 张）", pool, len(files))
            failed = organize_records(BASE_DIR, files=files, reuse_ocr=keep_ocr,
                                      check_cancelled=check_background)
            if failed:
                log.error("[后台 OCR] %s 未能完成整理，保留已有记录", pool)
                return False
            log.info("[后台 OCR] %s 识别及词库校准完成", pool)
            return True
        except CaptureCancelled:
            raise
        except Exception:
            log.exception("[后台 OCR] %s 识别失败，保留已有记录", pool)
            return False

    pending = {}
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="pool-ocr") as worker:
        try:
            for pool, files in capture_all_pages(counts, layout):
                pending[pool] = worker.submit(recognize, pool, files)
            if _controls:
                _controls.close()
                _controls.paused.clear()
                check_cancelled()
            log.info("名称截图完成，等待剩余卡池整理")
            return {pool: task.result() for pool, task in pending.items()}
        except BaseException:
            aborted.set()
            for task in pending.values():
                task.cancel()
            raise


def run_macro(*, keep_ocr=False):
    global _game_hwnd, _game_bounds, _visible_bounds, _controls
    log.info("=" * 50)
    log.info("蓝色星原抽卡记录采集 开始")
    log.info("日志文件: %s", LOG_FILE)
    log.info("=" * 50)

    check_cancelled()

    # 游戏需要用户手动按 F3。
    print()
    print("=" * 60)
    print("  请在游戏里按 F3 刷新历史记录页")
    print("  检测到 F3 后自动继续（后续全自动）")
    print("=" * 60)
    start_warmup()

    _game_hwnd = wait_f3()
    if not _game_hwnd:
        log.error("等待 F3 超时，采集已退出。请回到游戏并重新采集。")
        return None
    _controls = CaptureControls(_game_hwnd)
    _controls.worker.start()
    log.info("采集快捷键：F3 暂停或继续，F4 停止")
    _game_bounds = bounds(_game_hwnd)
    left, top, width, height = _game_bounds
    with mss.mss() as sct:
        clipped = [(max(left, mon["left"]), max(top, mon["top"]),
                    min(left + width, mon["left"] + mon["width"]),
                    min(top + height, mon["top"] + mon["height"])) for mon in sct.monitors[1:]]
        def area(rect):
            return max(0, rect[2] - rect[0]) * max(0, rect[3] - rect[1])
        _visible_bounds = max(clipped, key=area, default=None)
        if _visible_bounds is None or not area(_visible_bounds):
            raise RuntimeError("游戏窗口当前不在可见屏幕内")
    log.info("游戏客户区: %dx%d，屏幕坐标 (%d, %d)", width, height, left, top)
    pause(_settings["delays"]["afterF3"])
    log.info("开始自动流程")
    from ocr_check import use_korean_records
    from localized_buttons import detect_history_language
    use_korean_records(False)
    layout = open_history()
    (Path(BASE_DIR) / "navigation.json").write_text(json.dumps({
        "origin": layout.origin, "endAnchor": layout.end,
        "scaleX": layout.scale_x, "scaleY": layout.scale_y,
        "pools": {pool: layout.pool(index) for index, pool in enumerate(_DEFAULT_SETTINGS["pools"])},
        "nextPage": layout.next_page(), "pageRegion": layout.page_region(), "recordRegion": layout.record_region(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("历史记录实际坐标：卡池起点 %s，下一页 %s，页码区域 %s，名称区域 %s",
             layout.pool(0), layout.next_page(), layout.page_region(), layout.record_region())

    uid_image = None
    try:
        uid_image = grab_region_percent(*_settings["points"]["uidRegion"])
        save_shot(uid_image, BASE_DIR, "uid")
    except CaptureCancelled:
        raise
    except Exception as error:
        log.warning("UID 截图失败，采集完成后可手动输入：%s", error)

    capture_page_counts(layout)
    pause(_settings["delays"]["beforePageOcr"])
    counts, failed = read_page_counts()

    if failed:
        log.warning("跳过页码识别失败的卡池：%s。请检查 pages/ 中的截图后重试。", "、".join(failed))

    total_pages = sum(count or 0 for count in counts.values())
    outcomes = {}
    if total_pages:
        detect_history_language(layout, grab_region, check_cancelled)
        prewarm_record_workers(total_pages)
        outcomes = capture_and_recognize(counts, keep_ocr, layout)
    check_cancelled()
    if uid_image is not None and any(outcomes.values()):
        try:
            uid = read_uid(uid_image)
            if uid:
                (Path(BASE_DIR) / "uid.txt").write_text(uid, encoding="utf-8")
                log.info("已识别 UID：%s", uid)
            else:
                log.info("未识别到 UID，采集完成后可手动输入。")
        except Exception as error:
            log.warning("UID 识别失败，采集完成后可手动输入：%s", error)

    log.info("=" * 50)
    log.info("采集完成: %s", counts)
    log.info("=" * 50)
    return {
        "completed": [pool for pool, success in outcomes.items() if success],
        "empty": [pool for pool, count in counts.items() if count == 0],
        "failed": [pool for pool in counts if counts[pool] is None or outcomes.get(pool) is False],
    }


def main(run_directory=None, *, keep_ocr=False):
    # PyInstaller 打包后多进程需要这个（by_pool 用了 ProcessPoolExecutor）
    multiprocessing.freeze_support()

    global BASE_DIR, LOG_FILE, _controls
    if run_directory is not None:
        BASE_DIR = str(run_directory)
    log_dir = Path(BASE_DIR) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    LOG_FILE = log_dir / time.strftime("run_%Y%m%d_%H%M%S.log")
    handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt="%H:%M:%S"))
    logger = logging.getLogger()
    logger.addHandler(handler)
    try:
        result = run_macro(keep_ocr=keep_ocr)

        if result is None:
            log.error("采集流程已终止，请查看上方日志")
            raise SystemExit(1)

        check_cancelled()
        (Path(BASE_DIR) / "capture-result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        log.info("全部完成，结果在 by_pool/ 目录")

    except CaptureCancelled:
        log.info("采集已停止")
        raise
    except Exception:
        log.error("运行出错:\n%s", traceback.format_exc())
        log.error("日志已保存: %s", LOG_FILE)
        raise
    finally:
        if _controls:
            _controls.close()
            _controls = None
        logger.removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    enable_dpi_awareness()
    main()
