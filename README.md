# 抽卡数据管理工具

Windows x64 桌面程序，界面支持简体中文、繁體中文、日本語、한국어、English。用 WPF 展示采集和导入的抽卡数据，用 Python、OpenCV、PaddleOCR 处理截图。首次启动显示空白分析页，可导入 JSON 或开始采集。程序申请管理员权限，以便与以管理员身份运行的游戏窗口交互。

## 选择版本

| 版本 | 运行方式 |
| --- | --- |
| 源码版 | 安装 .NET 10 SDK 和 x64 Python 3.13，按下面的步骤构建 |
| 轻量版 | 使用系统中的微软 .NET 10 Desktop Runtime（x64）和 Python 3.13（x64），再安装 `requirements.txt`。解压后打开 `GachaDesktop.exe` |
| 完整版 | 解压整个目录后双击 `Start.cmd`。它会检查并在需要时安装包内的微软 VC++ x64 运行时，再打开程序。附带目录内的 .NET Desktop Runtime、嵌入式 Python、OCR 依赖和模型 |

把 ZIP 完整解压到可写的文件夹后启动。路径可以包含中文和空格，例如 `D:\游戏工具\抽卡记录`。三个版本均附带 OCR 模型。EXE 在 Windows 显示来自未知发布者时，可先比对发布提供的 SHA-256。支持仍受 .NET 10 和 Python 3.13 支持的 Windows 11 x64，以及具备所需系统组件的受支持 Windows 10 x64 环境。Windows N 版运行 OpenCV 可能需要安装系统的 Media Feature Pack。

## 源码构建和轻量版依赖

```powershell
py -3.13 -m pip install -r requirements.txt
dotnet publish .\GachaDesktop.csproj -c Release
```

若使用 `python.exe`，用该环境的完整路径代替 `py -3.13`。在程序「抽卡采集」页可选择指定的 Python。

## 语言和名称对照

左下角齿轮打开「设置」，可分别选择显示语言和游戏语言。界面默认简体中文，游戏默认自动识别。采集前可直接在游戏内打开历史记录，按 F3 开始。开发者模式也在设置中。诊断日志保留原始语言。

简中、繁中、日文、英文共用 PP-OCRv5_mobile_rec。韩语可手动指定，使用 [korean_PP-OCRv5_mobile_rec](https://huggingface.co/PaddlePaddle/korean_PP-OCRv5_mobile_rec)。自动模式在需要时才尝试韩语。模型文件位于 models/official_models/korean_PP-OCRv5_mobile_rec。

名称表 `collector/data/names.json` 按游戏 ID 对齐简中、繁中、日文、英文和韩文，覆盖现有的 24 个角色与 78 个灵子。简中、繁中、日文和英文来自 Azur Promilia Wiki 的[角色](https://azurpromiliawiki.net/zh-cn/characters/)和[灵子](https://azurpromiliawiki.net/zh-cn/spirits/)列表。

韩文主名称按 ID 核对自 Azur Vibe 的[角色图鉴](https://azur.vibeattic.com/heroes)和[灵子图鉴](https://azur.vibeattic.com/souls)。洛卿使用 [AP.DB 双语条目](https://azurpromilia.kr/character/%EB%82%99%EA%B2%BD)的 `낙경`。部分社区写法和带角色前缀的灵子名作为别名，来自 AP.DB 的[角色](https://azurpromilia.kr/character)和[装备](https://azurpromilia.kr/equip)列表。星临者的男女写法都映射到已有的星临者条目。

新增译名时填写对应语言字段，其他已核实写法可添加到 `aliases`。未收录的韩文名称保留原文和能识别的星级。用于自动选择 OCR 模型的历史页标题候选在 `collector/data/buttons.json`。修改后重启软件。

## 本地文件

采集支持全屏和窗口化。首次使用时勾选要采集的卡池，选项会自动保存。点击「一键采集」后切到游戏按 F3。采集过程中按 F3 暂停或继续，按 F4 停止本轮。程序用历史页上的两个图标定位，请保持历史记录界面可见，采集时保持游戏窗口的位置和大小。

采集入口也根据图标定位。程序从观测主页的兑换图标换算详情按钮，再通过概率说明图标和右上角关闭图标找到历史记录标签。历史页加载后，从原有双锚点定位卡池，翻页直接点击右下图标中心。

识别到 `0/0` 的空池会跳过。页码或名称截图识别失败的池也会单独跳过，日志会给出原因。本次仅更新成功采集的卡池，已有的其他卡池记录继续保留。

`local-state/` 在运行时建立，包含 UID 文件夹、导入后保存的账号数据、采集截图和用户配置。发布项目时排除该目录。

游戏头像、灵子图标和立绘独立放在程序旁的 `resources/`，程序从该目录加载。资源来源见 `resources/来源.md`。

## 上游组件

- [.NET](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [Windows Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)，相关许可和声明随运行时提供。
- [Microsoft Visual C++ x64 Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)，完整包附微软签名的原版安装器，按安装器显示的许可条款使用。
- [Python](https://www.python.org/)，许可证随嵌入式运行时提供。Python wheel 由 [PyPI](https://pypi.org/) 分发，保留各 wheel 的许可和发行元数据。
- PaddleOCR 的三个识别和检测模型采用 Apache-2.0，模型说明和许可位于 `models/official_models/`。[通用检测](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det) · [通用识别](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec) · [韩语识别](https://huggingface.co/PaddlePaddle/korean_PP-OCRv5_mobile_rec)

项目源码采用 [MIT 许可证](LICENSE)。第三方组件和游戏资源按各自许可使用。
