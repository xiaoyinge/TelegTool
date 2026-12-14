# TelegTool

TelegTool 是一款 Windows 桌面版 Telegram 会话管理器。你可以找出长期没有新消息的群组和频道，批量归档或静音，再对比两次扫描，核对哪些会话发生了变化。

**[下载 Windows x64 版](https://github.com/xiaoyinge/TelegTool/releases/latest)** · [查看所有版本](https://github.com/xiaoyinge/TelegTool/releases) · [从源码运行](#从源码运行) · [MIT 许可证](LICENSE)

在发布页的 **Assets** 中选择 `TelegTool.exe`，下载后双击即可运行，无需安装 Python。首次打开时，点击 **查看示例** 即可试用，无需登录 Telegram。

![TelegTool 的离线示例，展示会话分类、搜索、标签、未读数和最后消息时间](docs/screenshots/desktop.png)

## 先用示例整理一次会话

离线示例包含 26 个虚构会话和两次扫描记录。操作只修改内存中的示例数据，退出示例后会丢弃这些修改。主动导出的文件会保留。

1. 在左侧选择 **频道**，将时间筛选设为 **超过 30 天**。双击任意一行查看详情，两个符合条件的频道都已经归档。
2. 切回 **全部时间**，点击表头的全选框，再点 **批量管理 → 归档**。预览会跳过已归档或不可用的项目，列出 4 个可归档的频道。核对账号和名称后确认。
3. 点击 **历史**，对比操作前后的记录。选择 **查看记录** 可以回到当时的会话列表。
4. 点击 **导出**，选择 Excel、CSV 或 JSON。已勾选时仅导出勾选项，未勾选时导出当前筛选结果。

![扫描历史窗口，显示两次扫描之间有四个频道的归档状态发生变化](docs/screenshots/history.png)

## 登录自己的账号

1. 在 [Telegram 应用管理页面](https://my.telegram.org/apps) 登录，创建或查看自己的应用，取得 `API ID` 和 `API Hash`。可参考 [Telegram 官方说明](https://core.telegram.org/api/obtaining_api_id)。
2. 在 TelegTool 中点击 **登录 Telegram**，填写这两项配置和带 `+` 及国家或地区代码的手机号。
3. 输入 Telegram 发送的验证码。如果账号启用了两步验证，按提示输入密码。登录成功后会自动扫描会话。
4. 以后点击 **扫描会话** 刷新列表。需要切换账号时，先在 **账号与设置** 中退出登录。不同账号的历史和标签分别保存。

TelegTool 使用独立的 Telethon 登录会话。无需安装 Telegram Desktop，也无需提供其本地数据目录。

## 哪些操作会同步到 Telegram

| 操作 | 影响范围 |
| --- | --- |
| 搜索和筛选 | 只改变当前列表。可按名称、用户名、ID、会话类型、最后消息时间、状态和标签组合筛选。 |
| 自动分类和自定义标签 | 只保存在本机。自动分类按会话名称和用户名匹配关键词。清空自定义标签可恢复自动分类。 |
| 查看历史、比较和导出 | 使用本地记录。历史对比显示新增、移除和变更字段。修改标签后，同一账号的旧记录也会显示新标签。 |
| 归档、取消归档、静音、开启通知、取消置顶 | 在真实账号模式下，确认预览后逐项提交到 Telegram。停止批量任务会阻止后续操作，已经成功的修改不会自动撤销。 |

**批量管理按钮不可用时**，请先完成一次当前账号的扫描，再勾选适用的会话。历史记录和不完整的扫描结果不能用于批量修改。取消扫描或结果不完整时，原有历史会保留。

**长期未活跃** 表示最后一条消息距扫描时间超过 30 天。时间未知的会话单独列出。界面使用本地时间，导出文件使用 UTC。

## 本地数据与隐私

在 Windows 资源管理器地址栏输入 `%LOCALAPPDATA%\TelegTool` 即可打开数据目录。

| 文件 | 内容 |
| --- | --- |
| `config.dpapi` | 通过当前 Windows 用户的 DPAPI 加密保存的 API 配置。 |
| `telegram.session` | Telethon 登录会话，包含可维持登录状态的敏感数据。 |
| `history.sqlite` | SQLite 扫描历史和本地标签，包含会话名称、ID、用户名、未读数和状态等元数据。 |

验证码和两步验证密码不会写入配置。历史和导出报告不保存消息正文。**退出登录会保留本地历史**。登录会话、历史数据库和导出文件不受上述 API 配置加密保护，请勿将它们上传到仓库或附在问题反馈中。

## 从源码运行

开发和打包在 Windows 11 x64、Python 3.13 上验证。以下命令在项目根目录的 PowerShell 中执行。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe desktop.py --demo
```

去掉 `--demo` 可正常启动桌面版。界面使用 PySide6，Telegram 接口使用 Telethon，Excel 导出使用 openpyxl。依赖版本见 [requirements.txt](requirements.txt)。

### 命令行

命令行与桌面版共用本地配置、登录会话和历史。运行命令行任务前建议先关闭桌面版，避免同时写入会话文件。

```powershell
.\.venv\Scripts\python.exe tg.py login
.\.venv\Scripts\python.exe tg.py scan
.\.venv\Scripts\python.exe tg.py classify --output classification.json
```

`login` 使用交互式登录。`scan` 和 `classify` 都会联网扫描，后者按输出文件的 `.json`、`.csv` 或 `.xlsx` 扩展名选择导出格式。命令行也支持同时设置 `TG_API_ID` 和 `TG_API_HASH` 环境变量。

### 测试与打包

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe build.py
.\.venv\Scripts\python.exe tests\package_smoke.py
```

`build.py` 使用 PyInstaller 生成 `dist\TelegTool.exe`。打包测试将 EXE 复制到临时目录，验证离线自检、普通启动、示例模式和退出后的数据隔离。可单独运行 `TelegTool.exe --self-test` 检查界面渲染、筛选和三种格式的导出。

自动化测试使用模拟数据，不会登录真实 Telegram 账号。真实登录、网络连接和服务端批量操作需要在实际使用环境中验证。

## 许可证

TelegTool 的原创代码和文档采用 [MIT 许可证](LICENSE)。你可以使用、修改、分发和商用。分发软件副本或其重要部分时，请保留版权声明和许可声明。

第三方依赖和资源各自遵循原有许可证。界面图标来自 [Lucide](https://lucide.dev/)，许可声明见 [assets/icons/LICENSE](assets/icons/LICENSE)。

TelegTool 是使用 Telegram API 的第三方客户端，与 Telegram 官方无隶属关系。
