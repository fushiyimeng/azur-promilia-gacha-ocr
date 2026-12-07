# -*- coding: utf-8 -*-
"""
蓝色星原：旅谣 抽卡记录采集
================================
流程：
    1. 预热 OCR 模型
    2. 进入历史记录页
    3. 【阶段1】遍历 5 个卡池，各截一张页码图 → pages/
    4. 【阶段2】OCR 识别这 5 张页码图，得到每个池的页数
    5. 【阶段3】再遍历 5 个卡池，按页数逐页截名称列 → shots/
    6. 【阶段4】调用 by_pool 做 OCR + 词库校准 + 整理

日志：logs/run_年月日_时分秒.log（每次运行一个文件，同时输出到控制台）
"""
import sys
import time
import ctypes
import logging
import traceback
import mss
import numpy as np
import cv2
import os

# ================= 冻结模式（PyInstaller 打包后）检测 =================
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    # 打包后：所有文件都在 exe 同目录
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ================= 日志 =================
LOG_DIR = os.path.join(BASE_DIR, "logs")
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

# ================= 获取系统底层信息 =================
user32 = ctypes.windll.user32
screen_w = user32.GetSystemMetrics(0)
screen_h = user32.GetSystemMetrics(1)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE = 0x0001
VK_F3 = 0x72

# ================= 配置 =================
PAGES_DIR = os.path.join(BASE_DIR, "pages")   # 页码截图（单独放）
SHOTS_DIR = os.path.join(BASE_DIR, "shots")   # 名称列截图

POOL_Y = [37.6, 43.3, 49.2, 55.3, 60.8]
POOL_NAMES = ['弦定观测', '羁点观测', '新手观测', '角色常驻', '灵子常驻']

PAGE_REGION = (55.391, 71.319, 57.8, 73.2)    # 页码区域（只截总页数）
CAPTURE_REGION = (33, 41.8, 53.3, 65.8)       # 名称列区域
NEXT_BTN = (83, 71.7)                          # 下一页按钮

SWITCH_DELAY = 0.4    # 切卡池后等待
PAGE_DELAY = 0.35     # 翻页后等待

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

if FROZEN:
    # 打包版：模型放在 exe 旁边的 models 目录
    os.environ["PADDLE_PDX_CACHE_HOME"] = os.path.join(BASE_DIR, "models")
else:
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", r"D:\paddlex_cache")
# ========================================


# ================= 核心控制函数 =================
VK_F3 = 0x72
SCAN_F3 = 0x3D          # F3 的硬件扫描码
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong),
                ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT),
                ("ki", _KEYBDINPUT),
                ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong),
                ("u", _INPUTUNION)]


def press_key(vk, scan):
    """用 SendInput + 扫描码模拟物理按键（游戏能识别）"""
    down = _INPUT(type=INPUT_KEYBOARD)
    down.u.ki = _KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=KEYEVENTF_SCANCODE,
                            time=0, dwExtraInfo=None)
    user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT))
    time.sleep(0.05)

    up = _INPUT(type=INPUT_KEYBOARD)
    up.u.ki = _KEYBDINPUT(wVk=vk, wScan=scan,
                          dwFlags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP,
                          time=0, dwExtraInfo=None)
    user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))


def press_f3():
    """模拟按下并松开 F3 键（扫描码方式）"""
    press_key(VK_F3, SCAN_F3)


def click_at_percent(pct_x, pct_y):
    """根据百分比坐标点击（支持 3 位小数，round 取整）"""
    if pct_x > 1:
        pct_x /= 100
    if pct_y > 1:
        pct_y /= 100

    target_px = round(screen_w * pct_x)
    target_py = round(screen_h * pct_y)
    abs_x = round(target_px * 65535 / (screen_w - 1))
    abs_y = round(target_py * 65535 / (screen_h - 1))

    user32.mouse_event(MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE, abs_x, abs_y, 0, 0)
    time.sleep(0.02)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def grab_region_percent(x1, y1, x2, y2):
    """按百分比区域截图，返回 BGR ndarray（round 取整，3 位小数精度）"""
    with mss.mss() as sct:
        mon = sct.monitors[1]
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
    if ok:
        buf.tofile(path)
    return path


# ================= OCR =================
_ocr = None


def get_ocr():
    """加载 PaddleOCR（只加载一次，启动时预热）"""
    global _ocr
    if _ocr is None:
        if FROZEN:
            # 打包版：PyInstaller 环境里 importlib.metadata 读不到包信息，
            # paddlex 的依赖检查会全部失败，这里直接放行
            try:
                import paddlex.utils.deps as _deps
                _deps.is_dep_available = lambda dep, /, check_version=False: True
                _deps.is_extra_available = lambda extra: True
                _deps.require_extra = lambda extra, **kw: None
                _deps.require_deps = lambda *a, **kw: None
            except Exception as e:
                log.warning("跳过 paddlex 依赖检查失败: %s", e)

        from paddleocr import PaddleOCR
        log.info("加载 OCR 模型...")
        t0 = time.time()
        _ocr = PaddleOCR(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            enable_mkldnn=False,
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="PP-OCRv5_mobile_rec",
        )
        log.info("OCR 就绪，耗时 %.1fs", time.time() - t0)
    return _ocr


def ocr_page_count(img, retries=2):
    """识别一张页码图，返回页数（int）或 None"""
    ocr = get_ocr()
    big = cv2.resize(img, None, fx=4, fy=4, interpolation=cv2.INTER_LANCZOS4)
    for attempt in range(retries):
        texts = []
        for res in ocr.predict(big):
            for t, s in zip(res["rec_texts"], res["rec_scores"]):
                if s >= 0.6:
                    texts.append(t.strip())
        nums = [int(t) for t in texts if t.isdigit()]
        if nums:
            return max(nums)
        log.warning("页码识别重试 %d/%d，文本=%s", attempt + 1, retries, texts)
        time.sleep(0.1)
    return None


def wait_f3(timeout=120):
    """等待用户按下 F3（全局检测），按下后延迟 0.5s 再返回。

    用 GetAsyncKeyState 轮询，不管前台是哪个窗口都能检测到。
    timeout 秒内没按返回 False。
    """
    t0 = time.time()
    # 先等 F3 松开（防止启动瞬间残留的按键状态）
    while user32.GetAsyncKeyState(VK_F3) & 0x8000:
        time.sleep(0.05)
        if time.time() - t0 > timeout:
            return False

    while time.time() - t0 < timeout:
        if user32.GetAsyncKeyState(VK_F3) & 0x8000:
            log.info("检测到 F3 按下")
            time.sleep(0.5)      # 等页面刷新
            return True
        time.sleep(0.01)
    log.warning("等待 F3 超时（%d 秒）", timeout)
    return False


# ================= 阶段1：截 5 个卡池的页码 =================
def capture_page_counts():
    """遍历 5 个卡池，各截一张页码图 → pages/"""
    log.info("=" * 50)
    log.info("[阶段1] 截取各卡池页码")
    log.info("=" * 50)
    os.makedirs(PAGES_DIR, exist_ok=True)
    for y, name in zip(POOL_Y, POOL_NAMES):
        click_at_percent(19, y)
        time.sleep(SWITCH_DELAY)
        img = grab_region_percent(*PAGE_REGION)
        path = save_shot(img, PAGES_DIR, name)
        h, w = img.shape[:2]
        log.info("  %-6s 点击 (19%%, %.1f%%) → 截图 %dx%d → %s",
                 name, y, w, h, os.path.basename(path))


# ================= 阶段2：OCR 识别页数 =================
def read_page_counts():
    """读 pages/ 里的页码图，OCR 识别。

    返回 (counts, failed)：
        counts = {卡池名: 页数}
        failed = 识别失败的卡池列表
    """
    log.info("=" * 50)
    log.info("[阶段2] 识别页数")
    log.info("=" * 50)
    counts = {}
    failed = []
    for name in POOL_NAMES:
        path = os.path.join(PAGES_DIR, f"{name}.png")
        if not os.path.exists(path):
            log.error("  %-6s 页码图不存在: %s", name, path)
            counts[name] = None
            failed.append(name)
            continue
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        n = ocr_page_count(img)
        counts[name] = n
        if n:
            log.info("  %-6s → %d 页", name, n)
        else:
            log.error("  %-6s → 识别失败", name)
            failed.append(name)
    return counts, failed


# ================= 阶段3：逐页截名称列 =================
def capture_all_pages(counts):
    """按识别出的页数，逐池逐页截图 → shots/"""
    log.info("=" * 50)
    log.info("[阶段3] 逐页截图")
    log.info("=" * 50)
    os.makedirs(SHOTS_DIR, exist_ok=True)
    for y, name in zip(POOL_Y, POOL_NAMES):
        n = counts.get(name)
        if not n:
            log.warning("  %-6s 页数未知，跳过", name)
            continue

        click_at_percent(19, y)
        time.sleep(SWITCH_DELAY)
        log.info("  %s: 共 %d 页", name, n)

        # 第 1 页
        img = grab_region_percent(*CAPTURE_REGION)
        path = save_shot(img, SHOTS_DIR, f"{name}0")
        log.info("    [1/%d] → %s", n, os.path.basename(path))
        time.sleep(0.15)

        # 后面 n-1 页
        for x in range(1, n):
            click_at_percent(*NEXT_BTN)
            time.sleep(PAGE_DELAY)
            img = grab_region_percent(*CAPTURE_REGION)
            path = save_shot(img, SHOTS_DIR, f"{name}{x}")
            log.info("    [%d/%d] → %s", x + 1, n, os.path.basename(path))
            time.sleep(0.15)


# ================= 主流程 =================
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

    # 等待用户手动按 F3（脚本模拟不生效，交给用户）
    print()
    print("=" * 60)
    print("  请在游戏里按 F3 刷新历史记录页")
    print("  检测到 F3 后自动继续（后续全自动）")
    print("=" * 60)

    if not wait_f3():
        log.warning("没有检测到 F3，仍继续执行")
    log.info("开始自动流程")
    log.info("点击进入观测")
    click_at_percent(13, 94)
    time.sleep(0.5)

    log.info("点击概率说明")
    click_at_percent(60, 26.6)
    time.sleep(0.5)

    # 阶段1 → 阶段2 → 阶段3
    capture_page_counts()
    counts, failed = read_page_counts()

    # 有识别失败就终止，不继续跑（避免采集到不完整的数据）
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


# ================= 启动 =================
if __name__ == "__main__":
    # PyInstaller 打包后多进程需要这个（by_pool 用了 ProcessPoolExecutor）
    import multiprocessing
    multiprocessing.freeze_support()

    try:
        counts = run_macro()

        if counts is None:
            log.error("流程已终止（页码识别失败），请修正后重跑")
            raise SystemExit(1)

        # 阶段4：OCR + 词库校准 + 整理
        log.info("=" * 50)
        log.info("[阶段4] OCR + 词库校准 + 整理")
        log.info("=" * 50)
        from by_pool import main as organize_records
        organize_records()

        # 阶段5：生成分析界面数据
        log.info("=" * 50)
        log.info("[阶段5] 生成分析界面数据")
        log.info("=" * 50)
        try:
            from gen_ui_data import generate as gen_ui
            gen_ui(log=log.info)
            log.info("分析界面已就绪，双击 ui/index.html 打开")
        except Exception:
            log.warning("生成界面数据失败（不影响采集结果）:\n%s", traceback.format_exc())

        log.info("全部完成，结果在 by_pool/ 目录")

    except SystemExit:
        raise
    except Exception:
        log.error("运行出错:\n%s", traceback.format_exc())
        log.error("日志已保存: %s", LOG_FILE)
        raise
