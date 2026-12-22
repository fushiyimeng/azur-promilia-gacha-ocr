"""Physical screen coordinates for the foreground game's client area."""

import ctypes
from ctypes import wintypes
from pathlib import PureWindowsPath


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = args
    return function


foreground = bind(user32, "GetForegroundWindow", wintypes.HWND)
client_rect = bind(user32, "GetClientRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
screen_point = bind(user32, "ClientToScreen", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.POINT))
window_process = bind(user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
open_process = bind(kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
process_image = bind(kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
close_handle = bind(kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
set_cursor = bind(user32, "SetCursorPos", wintypes.BOOL, ctypes.c_int, ctypes.c_int)


def enable_dpi_awareness():
    # Match MSS physical pixels even when the game is on a mixed-DPI monitor.
    if not user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        user32.SetProcessDPIAware()


def is_game_window(hwnd):
    pid = wintypes.DWORD()
    if not hwnd or not window_process(hwnd, ctypes.byref(pid)):
        return False
    process = open_process(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return False
    try:
        length = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(length.value)
        return (bool(process_image(process, 0, path, ctypes.byref(length)))
                and PureWindowsPath(path.value).name.casefold() == "azurpromilia.exe")
    finally:
        close_handle(process)


def bounds(hwnd):
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not client_rect(hwnd, ctypes.byref(rect)) or not screen_point(hwnd, ctypes.byref(origin)):
        raise RuntimeError("无法读取游戏窗口的客户区")
    width, height = rect.right, rect.bottom
    if width <= 0 or height <= 0:
        raise RuntimeError("请恢复游戏窗口后重新采集")
    return origin.x, origin.y, width, height


def to_pixels(frame, percent_x, percent_y, *, edge=False):
    left, top, width, height = frame
    inset = 0 if edge else 1
    return (left + min(width - inset, round(width * percent_x / 100)),
            top + min(height - inset, round(height * percent_y / 100)))
