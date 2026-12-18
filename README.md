# 蓝色星原：旅谣 抽卡记录 OCR

## Windows 桌面版（简体中文）

桌面版支持按 UID 分开保存账号记录、单卡池补采、JSON 导入，以及 Excel、CSV、TXT、JSON 和完整页面 PNG 导出。首次启动显示空白分析页，用户记录保存在运行时创建的本地目录。游戏头像、图标和立绘从独立的资源目录加载。

- [Windows 版本下载](https://github.com/fushiyimeng/azur-promilia-gacha-ocr/releases)
- [桌面版依赖、运行和源码构建说明](desktop/README.md)

### 原有脚本和网页界面

从游戏截图里提取抽卡记录，自动识别页数、OCR 识别、词库校准，输出结构化 JSON + 分析界面。

## 快速开始

1. 装 Python 3.10+
2. `pip install -r requirements.txt`
3. 打开游戏到「历史记录」页
4. 管理员权限运行 `python main.py`（游戏是管理员进程时必须）
5. 在游戏里按 F3，脚本检测到后自动开始
6. 采集完打开 `ui/index.html` 看结果

首次运行会自动下载 PaddleOCR 模型（约 21 MB）。

## 为什么做这个

《蓝色星原：旅谣》没有官方的抽卡记录导出功能，只能翻历史记录页面一页一页看。
这个工具做的事：

1. 自动识别每个卡池有多少页
2. 自动翻页截图（只截「名称」列）
3. 批量 OCR 识别
4. 用游戏资源表里的标准名称做**词库校准**，修正 OCR 错字
5. 按卡池分组，按时间顺序整理成 JSON
6. 生成一个纯前端的分析界面

不修改游戏、不读内存、不抓包，只是模拟点击 + 截图 + OCR。

## 原理

```
启动 → 预热 OCR 模型
    ↓
[阶段1] 遍历 5 个卡池，各截一张页码图 → pages/
    ↓
[阶段2] OCR 识别页码 → 每个池的页数（如 12/14/6/18/18）
    ↓
[阶段3] 再遍历 5 个卡池，按页数逐页截名称列 → shots/
    ↓
[阶段4] OCR + 词库校准 + 排序 → by_pool/*.json
    ↓
[阶段5] 生成分析界面数据 → ui/data.js
```

### 页码识别

只截「斜杠右边」的总页数区域（61x27 像素），放大 4 倍后 OCR：

```
页面显示：1/12
截取区域：12
OCR 结果：12（置信度 1.00）
```

这样比识别整个「1/12」可靠，因为斜杠经常被 OCR 吞掉。

### 排序规则

游戏的历史记录页是从新到旧排列的：

- 第 0 页最新，页数越大越旧
- 单页内从上到下，上面是新的

所以整合后每个卡池的记录都是 **新 → 旧** 排列。

## 使用（源码模式）

### 1. 安装依赖

```powershell
pip install -r requirements.txt
```

首次运行会自动下载 PaddleOCR 模型（约 21 MB）。

### 2. 打开游戏历史记录页

`观测 → 观测详情 → 概率说明 → 历史记录`

### 3. 运行

**需要管理员权限**（游戏是管理员进程时，普通权限的模拟点击会被 Windows 拦截）：

```powershell
python main.py
```

启动后会：
1. 预热 OCR（约 1 秒）
2. 提示你在游戏里按 F3
3. 检测到 F3 后自动开始
4. 全程自动，日志实时打印

### 4. 看结果

- `by_pool/` — 各卡池的 JSON + TXT
- `ui/index.html` — 分析界面（双击用浏览器打开）
- `logs/` — 每次运行的日志

## 输出

`by_pool/` 目录，每池一个 json + txt：

```json
[
  {"name": "五谷丰登", "star": 3, "seq": 0},
  {"name": "折纸寄情", "star": 4, "seq": 0},
  {"name": "魂引", "star": 3, "seq": 1}
]
```

txt 版本是给人看的：

```
# 角色常驻  共 90 条（新 → 旧）
  1. 往事(3星)
  2. 分道扬镳(3星)
  3. 怀疑(3星)
```

## 分析界面

`ui/index.html` 是一个纯前端页面（不需要服务器），包含：

- 总览：总抽数、五星数、平均出金
- 5 个卡池的扇形图（星级构成）
- 各卡池统计（含垫抽进度条）
- 五星时间线（欧非配色：绿=欧、黄=平、红=非）
- 五星记录墙
- 卡池详情页 + 完整抽卡记录

欧非判定标准：

| 卡池 | 期望 | 欧（≤） | 非（≥） |
|---|---|---|---|
| 角色池 | 58 抽 | 44 | 81 |
| 灵子池 | 47 抽 | 35 | 66 |

## 配置

### 屏幕坐标

全部用**屏幕百分比**（支持 3 位小数，精确到像素）。如果点击位置不准，用 `weizhi.py` 工具实时看鼠标百分比：

```powershell
python weizhi.py
```

然后改 `main.py` 顶部的配置：

```python
POOL_Y = [37.6, 43.3, 49.2, 55.3, 60.8]      # 5 个卡池的点击 Y 坐标
PAGE_REGION = (55.391, 71.319, 57.8, 73.2)   # 页码区域（只截总页数）
CAPTURE_REGION = (33, 41.8, 53.3, 65.8)      # 名称列截图区域
NEXT_BTN = (83, 71.7)                        # 下一页按钮
```

### 延迟

翻页有动画，延迟太短会截到半渲染的页面：

```python
SWITCH_DELAY = 0.4    # 切卡池后等待
PAGE_DELAY = 0.35     # 翻页后等待
```

如果出现重复页或漏页，适当加大。

## 词库

`data/词库_完整.json` 是从游戏资源表提取的完整名称表（99 个，按星级和类型分组）：

```json
{
  "5星角色": ["佩佩", "兰香子", ...],
  "5星灵子": ["一梦千约", ...],
  "4星角色": [...],
  "4星灵子": [...],
  "3星灵子": [...]
}
```

OCR 出来的名字如果不在词库里，会按相似度匹配到最近的名称。
这样「分道扬镳」不会被「分道扬镀」这种错字污染。

### 游戏数据

`data/` 目录还可以放（打包版已包含）：

| 文件/目录 | 内容 |
|---|---|
| `characters.json` | 24 个角色：星级、是否限定、发布日期、头像/立绘路径 |
| `souls.json` | 75 个灵子：星级、类型、属性、图标路径 |
| `卡池规则.json` | 5 个卡池的概率和保底规则 |
| `avatars/` | 角色头像（24 张） |
| `art/` | 角色立绘（23 张，2320x1695） |
| `soul_icons/` | 灵子图标（75 张） |

数据来源：游戏资源解包 + B站游戏 Wiki。

## 打包（exe）

用 PyInstaller 打包成免安装版本：

```powershell
pyinstaller --onedir --name AzurGacha `
  --exclude-module onnxruntime --exclude-module av --exclude-module pypdfium2 --exclude-module yt_dlp `
  --collect-all chardet --collect-data paddlex --collect-data paddleocr `
  --copy-metadata paddlex --copy-metadata paddleocr --copy-metadata paddlepaddle `
  --copy-metadata opencv-contrib-python --copy-metadata opencv-python `
  --copy-metadata numpy --copy-metadata pandas --copy-metadata scipy `
  main.py
```

打包后需要手动补充：
1. `models/official_models/` — OCR 模型（从 `~/.paddlex` 或 `D:\paddlex_cache` 复制）
2. `data/` — 词库和资源
3. `_internal/paddle/libs/` — paddle 的 DLL（PyInstaller 收集不全）
4. `ui/` — 分析界面

## 已知限制

1. **必须管理员权限** — Windows UIPI 会拦截普通进程对管理员窗口的模拟点击
2. **F3 需要手动按** — 脚本模拟的按键游戏不认（DirectInput），所以脚本检测你按的 F3
3. **坐标是 2560x1440 校准的** — 其他分辨率用 `weizhi.py` 重新校准
4. **只识别名称和星级** — 抽卡时间不在名称列里

## 其他工具

- `ocr_check.py` — 单独跑 OCR，输出 CSV（调试用）
- `to_apurl.py` — 把 by_pool 数据转成 [AP-Url](https://github.com/33kurumi/AP-Url) 的 records.json 格式
- `weizhi.py` — 坐标工具

## 致谢

- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) — OCR 引擎
- [mss](https://github.com/BoboTiG/python-mss) — 截图
- [AP-Url](https://github.com/33kurumi/AP-Url) — 思路参考
- 词库和游戏数据来自游戏资源解包 + B站游戏 Wiki

## License

MIT
