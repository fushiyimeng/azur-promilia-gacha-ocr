# 抽卡数据管理工具

Windows x64 桌面程序，本版界面和采集支持简体中文。用 WPF 展示采集和导入的抽卡数据，用 Python、OpenCV、PaddleOCR 处理截图。首次启动显示空白分析页，可导入 JSON 或开始采集。程序申请管理员权限，以便与以管理员身份运行的游戏窗口交互。

## 选择版本

| 版本 | 运行方式 |
| --- | --- |
| 源码版 | 安装 .NET 10 SDK 和 x64 Python 3.13，按下面的步骤构建 |
| 轻量版 | 安装微软 .NET 10 Desktop Runtime（x64）和 Python 3.13（x64），再安装 `requirements.txt`。首次采集需要联网取得 OCR 模型 |
| 完整版 | 解压整个目录后双击 `Start.cmd`。它会检查并在需要时安装包内的微软 VC++ x64 运行时，再打开程序。附带目录内的 .NET Desktop Runtime、嵌入式 Python、OCR 依赖和模型 |

解压到英文路径后运行，例如 `C:\Games\GachaDesktop`。Paddle 的 Windows 模型加载器在含中文的路径下可能读取失败。EXE 在 Windows 显示来自未知发布者时，可先比对发布提供的 SHA-256。支持仍受 .NET 10 和 Python 3.13 支持的 Windows 11 x64，以及具备所需系统组件的受支持 Windows 10 x64 环境。Windows N 版运行 OpenCV 可能需要安装系统的 Media Feature Pack。

## 源码构建和轻量版依赖

```powershell
py -3.13 -m pip install -r requirements.txt
dotnet publish .\GachaDesktop.csproj -c Release
```

若使用 `python.exe`，用该环境的完整路径代替 `py -3.13`。在程序「抽卡采集」页可选择指定的 Python。

## 本地文件

`local-state/` 在运行时建立，包含 UID 文件夹、导入后保存的账号数据、采集截图和用户配置。发布项目时排除该目录。

游戏头像、灵子图标和立绘独立放在程序旁的 `resources/`，程序从该目录加载。资源来源见 `resources/来源.md`。

## 上游组件

- [.NET](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [Windows Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)，相关许可和声明随运行时提供。
- [Microsoft Visual C++ x64 Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)，完整包附微软签名的原版安装器，按安装器显示的许可条款使用。
- [Python](https://www.python.org/)，许可证随嵌入式运行时提供。Python wheel 由 [PyPI](https://pypi.org/) 分发，保留各 wheel 的许可和发行元数据。
- PaddleOCR 的 [PP-OCRv5_mobile_det](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det) 和 [PP-OCRv5_mobile_rec](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec) 模型采用 Apache-2.0，完整包附上游模型说明及许可。

项目源码采用 [MIT 许可证](LICENSE)。第三方组件和游戏资源按各自许可使用。
