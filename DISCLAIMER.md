# 免责声明（从网络获取功能）

本项目的「从网络获取」功能仅面向**个人学习、研究、技术交流，以及本人账号的数据备份和统计**等非商业用途。使用本功能即表示你已阅读、理解并同意以下全部条款；如不同意，请勿使用该功能（仍可使用 OCR 截图识别等其他功能）。

1. **仅限个人、非商业用途。** 不得将本功能用于商业运营、代练、代抽、账号交易、工作室批量操作、付费服务，或以任何方式向他人出售、出租、传播基于本功能的数据或服务。
2. **仅限本人账号。** 仅可对本人合法拥有或有权使用的游戏账号使用本功能；不得用于获取他人账号、设备或数据，不得侵犯他人隐私或合法权益。
3. **遵守法律法规与游戏规则。** 使用者应自行确认并遵守所在地法律法规、游戏用户协议及运营方规则。若相关条款不允许本地流量分析、第三方工具或自动化，请勿使用本功能。因使用本功能造成的账号处罚、封禁、数据丢失、服务中断或其他任何损失，均由使用者自行承担。
4. **仅在本机处理，不修改游戏数据。** 本功能通过本机 WinDivert 捕获本机游戏客户端与游戏服务器之间的 UDP 2001（Gate）通信，在本机内存中完成握手代理和解密，仅读取抽卡历史相关协议并用于本机展示与统计。本功能不破解账号密码，不冒充游戏服务器，不修改游戏数据，不向作者或任何第三方上传、发送捕获到的数据；捕获结果仅保存在本机 `local-state` 目录，由使用者自行保管。
5. **按「现状」提供。** 本功能及本项目不提供任何明示或暗示的担保，包括但不限于可用性、准确性、不中断、不侵权。作者与贡献者不对使用或无法使用本功能造成的任何直接、间接、附带、特殊或后果性损失承担责任。
6. **禁止恶意使用。** 不得用于破坏游戏服务、DoS、逆向攻击、绕过付费或权限、侵犯他人隐私、传播恶意软件，以及其他违法或侵权活动。
7. **不得再分发受限数据。** 不得公开、传播、出售通过本功能获取的他人数据或游戏未公开的数据；因使用、传播本功能产生的一切法律责任由使用者自行承担。

本免责声明适用于项目中「从网络获取」及相关的本地网络监听、握手代理、历史解析与导入实现（包括但不限于 `collector/gate_mitm_local.py`、`collector/net_import.py`、`NetworkCapture.cs` 及其调用链）。项目代码按 [MIT 许可证](LICENSE) 提供，MIT 许可证中的免责条款继续适用。

> 本项目与游戏运营方、发行方不存在隶属、合作或认可关系；游戏名称、角色、图像等权利归其各自权利人所有。

---

## Disclaimer (English Summary)

The "Get from network" feature is provided **solely for personal, non-commercial study, research, technical exchange, and backup/statistics of your own account**. By using it you agree to use it at your own risk and in compliance with applicable laws and the game's Terms of Service. You must not use it for commercial purposes, account trading, cheating services, or against other people's accounts or data. The feature captures and decrypts only your own local game client's traffic in memory for the purpose of reading your own gacha history; it does not modify game data or upload captured data. The software is provided "AS IS", without warranties of any kind. The authors and contributors are not liable for any account penalties, data loss, or other damages arising from its use. See the Chinese text above for the full disclaimer.
