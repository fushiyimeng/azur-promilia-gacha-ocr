import tkinter as tk
import ctypes

# 获取真实系统分辨率
user32 = ctypes.windll.user32
screen_w = user32.GetSystemMetrics(0)
screen_h = user32.GetSystemMetrics(1)

def update_coords(event=None):
    # 获取当前鼠标的绝对位置
    x, y = root.winfo_pointerxy()
    
    # 计算百分比
    pct_x = (x / screen_w) * 100
    pct_y = (y / screen_h) * 100
    
    # 拼接文字
    text = f"X: {x} ({pct_x:.1f}%)\nY: {y} ({pct_y:.1f}%)"
    label.config(text=text)
    
    # ================= 智能边界防遮挡算法 =================
    offset_x = 15  # 默认向右偏移
    offset_y = 15  # 默认向下偏移
    
    # 如果靠近右边边缘，强制把窗口放到鼠标左侧
    if x > screen_w - 200: 
        offset_x = -180 
        
    # 如果靠近底部边缘，强制把窗口放到鼠标上方
    if y > screen_h - 100: 
        offset_y = -70
        
    # 将窗口移动到计算好的安全位置
    root.geometry(f"+{x + offset_x}+{y + offset_y}")
    # =======================================================
    
    # 每 20 毫秒刷新一次
    root.after(20, update_coords)

root = tk.Tk()
root.overrideredirect(True)       # 去掉窗口边框
root.attributes("-topmost", True) # 永远置顶
root.attributes("-alpha", 0.85)   # 85% 透明度

# 设置窗口背景黑，字荧光绿
label = tk.Label(root, text="", font=("Consolas", 12, "bold"), 
                 bg="black", fg="#00FF00", justify="left", padx=5, pady=5)
label.pack()

# 启动刷新循环
root.after(10, update_coords)
root.mainloop()