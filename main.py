# -*- coding: utf-8 -*-
"""
蓝色星原：旅谣 抽卡记录 OCR - 总入口
================================
流程：
    1. 截图采集（点卡池 → 翻页 → 截「名称列」）→ shots/
    2. OCR + 词库校准 + 按卡池整理 → by_pool/

用法：
    1. 游戏打开「观测 → 观测详情 → 概率说明 → 历史记录」
    2. 数好各卡池页数，填到下方 N_INT
    3. python main.py

注意：
    - 需要管理员权限运行（游戏是管理员进程时，普通权限的模拟点击会被系统拦截）
    - 截图前请把游戏窗口置于最前
"""
import time
import ctypes
import os

import mss
import numpy as np
import cv2

# ================= 配置 =================
# 各卡池页数（手动数好填这里）
# 顺序：弦定观测 / 羁点观测 / 新手观测 / 角色常驻 / 灵子常驻
N_INT = [12, 14, 6, 18, 18]

# 卡池点击位置（屏幕百分比，0~100）
POOL_Y = [37.6, 43.3, 49.2, 55.3, 60.8]
POOL_NAMES = ['弦定观测', '羁点观测', '新手观测', '角色常驻', '灵子常驻']

# 名称列截图区域（屏幕百分比，左上角 x1,y1 右下角 x2,y2）
CAPTURE_REGION = (33.0, 41.8, 53.3, 65.8)

# 翻页按钮位置（屏幕百分比）
NEXT_BTN = (83, 71.7)

# 延迟（秒）
CLICK_DELAY = 0.35      # 每次点击后等待
SWITCH_DELAY = 0.35     # 切卡池后等待

# 输出目录
SHOTS_DIR = "shots"
# =======================================

user32 = ctypes.windll.user32
screen_w = user32.GetSystemMetrics(0)
screen_h = user32.GetSystemMetrics(1)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE = 0x0001
VK_F3 = 0x72


def press_f3():
    """模拟按下 F3"""
    user32.keybd_event(VK_F3, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(VK_F3, 0, 2, 0)


def click_at_percent(pct_x, pct_y):
    """按屏幕百分比点击"""
    if pct_x > 1:
        pct_x /= 100
    if pct_y > 1:
        pct_y /= 100

    target_px = int(screen_w * pct_x)
    target_py = int(screen_h * pct_y)
    abs_x = int(target_px * 65535 / screen_w)
    abs_y = int(target_py * 65535 / screen_h)

    user32.mouse_event(MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE, abs_x, abs_y, 0, 0)
    time.sleep(0.02)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def grab_region_percent(x1, y1, x2, y2):
    """按屏幕百分比区域截图，返回 BGR"""
    with mss.mss() as sct:
        mon = sct.monitors[1]
        sw, sh = mon["width"], mon["height"]

        left = int(sw * x1 / 100)
        top = int(sh * y1 / 100)
        width = int(sw * (x2 - x1) / 100)
        height = int(sh * (y2 - y1) / 100)

        raw = np.array(sct.grab({
            "left": mon["left"] + left,
            "top": mon["top"] + top,
            "width": width,
            "height": height,
        }))
    return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)


def save_shot(img, folder, tag):
    """保存截图（用 imencode + tofile 支持中文路径）"""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{tag}.png")
    ok, buf = cv2.imencode(".png", img)
    if ok:
        buf.tofile(path)
    return path


def capture_page(pool_name, index):
    """截当前页的名称列"""
    img = grab_region_percent(*CAPTURE_REGION)
    path = save_shot(img, SHOTS_DIR, f"{pool_name}{index}")
    print(f"  截图: {path}")
    return img


def scan_pool(pages, pool_y, pool_name):
    """翻完一个卡池的所有页"""
    time.sleep(SWITCH_DELAY)
    print(f"点击卡池 {pool_name}（{19}%, {pool_y}%）")
    click_at_percent(19, pool_y)
    time.sleep(SWITCH_DELAY)

    # 第 1 页
    capture_page(pool_name, 0)
    time.sleep(0.15)

    # 后面 pages-1 页
    for i in range(1, pages):
        click_at_percent(*NEXT_BTN)
        time.sleep(CLICK_DELAY)
        capture_page(pool_name, i)
        time.sleep(0.15)


def run_capture():
    print("2 秒后开始采集，请把游戏窗口置于最前...")
    time.sleep(2.0)

    print("按 F3 刷新页面")
    press_f3()
    time.sleep(1.0)

    # 打开概率说明页面（这一步的坐标因版本可能不同，按需调整）
    print("点击左上角进入观测")
    click_at_percent(13, 94)
    time.sleep(0.5)

    print("点击概率说明")
    click_at_percent(60, 26.6)
    time.sleep(0.5)

    for pages, pool_y, pool_name in zip(N_INT, POOL_Y, POOL_NAMES):
        scan_pool(pages, pool_y, pool_name)


if __name__ == "__main__":
    print(f"当前屏幕分辨率: {screen_w}x{screen_h}")

    # 第一步：采集
    run_capture()

    # 第二步：OCR + 词库校准 + 整理
    print("\n" + "=" * 60)
    print("采集完成，开始 OCR + 词库校准 + 整理...")
    print("=" * 60)
    from by_pool import main as organize_records
    organize_records()

    print("\n全部完成，结果在 by_pool/ 目录")
