# 抽卡数据管理工具

Windows x64 桌面程序，界面支持简体中文、繁體中文、日本語、한국어、English。用 WPF 展示采集和导入的抽卡数据，支持**从网络获取**（本机监听游戏通信，自动读取历史）与 **OCR 截图识别**两种采集方式。首次启动显示空白分析页，可导入 JSON 或开始采集。程序申请管理员权限，以便与以管理员身份运行的游戏窗口交互，并用于本机网络监听。

当前版本：**v1.4.1**

## 界面预览

| 抽卡分析 | 抽卡采集 · 从网络获取 |
| --- | --- |
| ![抽卡分析](docs/preview/1.png) | ![抽卡采集 · 从网络获取](docs/preview/2.png) |

## 选择版本

| 版本 | 运行方式 |
| --- | --- |
| 源码版 | 安装 .NET 10 SDK 和 x64 Python 3.13，按下面的步骤构建 |
| 轻量版 | 使用系统中的微软 .NET 10 Desktop Runtime（x64）和 Python 3.13（x64），再安装 `requirements.txt`（含网络获取依赖）。解压后打开 `GachaDesktop.exe` |
| 完整版 | 解压整个目录后双击 `Start.cmd`。它会检查并在需要时安装包内的微软 VC++ x64 运行时，再打开程序。附带目录内的 .NET Desktop Runtime、嵌入式 Python、OCR 与网络获取依赖和模型 |

把 ZIP 完整解压到可写的文件夹后启动。路径可以包含中文和空格，例如 `D:\游戏工具\抽卡记录`。三个版本均附带 OCR 模型。EXE 在 Windows 显示来自未知发布者时，可先比对发布提供的 SHA-256。支持仍受 .NET 10 和 Python 3.13 支持的 Windows 11 x64，以及具备所需系统组件的受支持 Windows 10 x64 环境。Windows N 版运行 OpenCV 可能需要安装系统的 Media Feature Pack。

## 源码构建和轻量版依赖

```powershell
py -3.13 -m pip install -r requirements.txt
dotnet publish .\GachaDesktop.csproj -c Release
```

若使用 `python.exe`，用该环境的完整路径代替 `py -3.13`。程序会自动寻找装有依赖的 Python。`requirements.txt` 同时包含 OCR 依赖与网络获取依赖（pydivert、cryptography、lz4、protobuf）。

## 从网络获取（v1.4 新增）

打开软件时，程序会**自动加载网络获取**（在本机启动 WinDivert 监听）。使用顺序必须是：**先打开本软件，再打开游戏并登录**。

1. 先打开本软件。状态栏会显示「网络获取已加载就绪，等待游戏启动…（请先打开游戏并登录）」。
2. 打开游戏并登录，等游戏加载完成。登录约 10 秒后，程序会通过游戏已经建立的连接自动请求 5 个 gacha_type 的抽卡历史；状态栏显示 `正在获取，进度：<卡池> - <已取>/<总数>，总进度 <百分比>%`。
3. 抓取完成后会显示「网络获取已完成：5 个卡池、545 条记录。请点击「从网络获取」保存到账号。」。到「抽卡采集」页点第一个按钮「从网络获取」，或在「抽卡分析」页点「一键采集」，即可保存到当前 UID 账号。

「抽卡分析」页的「一键采集」= 优先尝试网络获取（最多等待 20 秒）；等待失败只显示原因，**不会自动启动 OCR**。网络获取与「OCR采集」相互独立，只有你点击「OCR采集」才会启动截图识别。

状态检测：

- 如果游戏（含启动器）在打开本软件之前就已经在运行，软件会提示「检测到游戏已在运行：网络获取无法接管已建立的连接…」。请完全退出游戏（包括游戏启动器），再打开本软件并进入游戏。
- 如果点击获取时游戏还没打开，会提示「网络获取已加载就绪，等待游戏启动…」。
- 如果软件先开、游戏后开仍然获取失败，会提示「仍未获取到网络数据。请等待游戏完全加载完成后再点击「从网络获取」；如果仍然失败，请提交问题，并改用「OCR采集」模式。」。
- 启动时默认关闭 OCR 预热（`keepOcrLoaded=false`、`preloadOcrOnStartup=false`），默认加载网络获取。

「从网络获取」仅限个人学习、研究、本人账号数据备份和统计等非商业用途，详见 [DISCLAIMER.md](DISCLAIMER.md)。

## UID 脱敏与本地缓存

- 设置（左下角齿轮）中的「显示完整 UID」默认关闭。关闭时，界面上的 UID 只显示前 3 位和后 2 位，中间用 * 代替（例如 `145******39`）；账户列表、提示和采集日志中的 UID 同样脱敏。
- 导出内容（Excel、CSV、TXT、JSON、记录 PNG、完整页面 PNG）和导出文件名**始终脱敏**，不受「显示完整 UID」设置影响。脱敏过的 JSON 仍可导入预览，但不会绑定账号；需要保存时重新输入完整 UID。
- 每次 OCR 采集只保留本次的 `local-state/runs/` 目录：开始新采集时旧目录自动删除；软件启动时也会清理遗留的旧目录，只保留最新一份。账号记录和最近一次网络获取的数据不受影响。

## 语言和名称对照

左下角齿轮打开「设置」，可分别选择显示语言和游戏语言。界面默认简体中文，游戏默认自动识别。OCR 采集前可直接在游戏内打开历史记录，按 F3 开始。开发者模式也在设置中。诊断日志保留原始语言。

简中、繁中、日文、英文共用 PP-OCRv5_mobile_rec。韩语可手动指定，使用 [korean_PP-OCRv5_mobile_rec](https://huggingface.co/PaddlePaddle/korean_PP-OCRv5_mobile_rec)。自动模式在需要时才尝试韩语。模型文件位于 models/official_models/korean_PP-OCRv5_mobile_rec。

名称表 `collector/data/names.json` 按游戏 ID 对齐简中、繁中、日文、英文和韩文，覆盖现有的 24 个角色与 78 个灵子。简中、繁中、日文和英文来自 Azur Promilia Wiki 的[角色](https://azurpromiliawiki.net/zh-cn/characters/)和[灵子](https://azurpromiliawiki.net/zh-cn/spirits/)列表。

韩文主名称按 ID 核对自 Azur Vibe 的[角色图鉴](https://azur.vibeattic.com/heroes)和[灵子图鉴](https://azur.vibeattic.com/souls)。洛卿使用 [AP.DB 双语条目](https://azurpromilia.kr/character/%EB%82%99%EA%B2%BD)的 `낙경`。部分社区写法和带角色前缀的灵子名作为别名，来自 AP.DB 的[角色](https://azurpromilia.kr/character)和[装备](https://azurpromilia.kr/equip)列表。星临者的男女写法都映射到已有的星临者条目。

新增译名时填写对应语言字段，其他已核实写法可添加到 `aliases`。未收录的韩文名称保留原文和能识别的星级。用于自动选择 OCR 模型的历史页标题候选在 `collector/data/buttons.json`。修改后重启软件。

## OCR 采集与本地文件

OCR 采集支持全屏和窗口化。首次使用时勾选要采集的卡池，选项会自动保存。点击「OCR采集」后切到游戏按 F3。采集过程中按 F3 暂停或继续，按 F4 停止本轮。程序用历史页上的两个图标定位，请保持历史记录界面可见，采集时保持游戏窗口的位置和大小。

采集入口也根据图标定位。程序从观测主页的兑换图标换算详情按钮，再通过概率说明图标和右上角关闭图标找到历史记录标签。历史页加载后，从原有双锚点定位卡池，翻页直接点击右下图标中心。

识别到 `0/0` 的空池会跳过。页码或名称截图识别失败的池也会单独跳过，日志会给出原因。本次仅更新成功采集的卡池，已有的其他卡池记录继续保留。

`local-state/` 在运行时建立，包含 UID 文件夹、导入后保存的账号数据、采集截图和用户配置，也包括 `local-state/net/` 里的网络获取日志、快照。发布项目时排除该目录。

游戏头像、灵子图标和立绘独立放在程序旁的 `resources/`，程序从该目录加载。资源来源见 `resources/来源.md`。

## 上游组件

- [.NET](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [Windows Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)，相关许可和声明随运行时提供。
- [Microsoft Visual C++ x64 Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)，完整包附微软签名的原版安装器，按安装器显示的许可条款使用。
- [Python](https://www.python.org/)，许可证随嵌入式运行时提供。Python wheel 由 [PyPI](https://pypi.org/) 分发，保留各 wheel 的许可和发行元数据。
- 网络获取使用 [pydivert](https://github.com/GreatFruitOmsk/pydivert)、[cryptography](https://cryptography.io/)、[lz4](https://github.com/python-lz4/python-lz4)、[protobuf](https://protobuf.dev/)；许可随对应 Python 包一并提供。
- PaddleOCR 的三个识别和检测模型采用 Apache-2.0，模型说明和许可位于 `models/official_models/`。[通用检测](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det) · [通用识别](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec) · [韩语识别](https://huggingface.co/PaddlePaddle/korean_PP-OCRv5_mobile_rec)

项目源码采用 [MIT 许可证](LICENSE)。第三方组件和游戏资源按各自许可使用。

## 免责声明

「从网络获取」功能仅限个人学习、研究、技术交流，以及本人账号的数据备份和统计等非商业用途。使用时必须遵守所在地法律法规及游戏用户协议；因使用本功能产生的账号处罚、数据丢失或其他任何损失，均由使用者自行承担。完整条款见 [DISCLAIMER.md](DISCLAIMER.md)。