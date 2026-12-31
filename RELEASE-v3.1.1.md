# LifeNotes v3.1.1 · 木星书房

一款完全本地运行的 Windows 桌面笔记应用：Rust 原生窗口 + SQLite + 系统 WebView2，暖纸木色界面，不联网、不需要账号、不依赖 Electron 或 Python 运行时。

这是 LifeNotes 2.x 之后第一次以 **标准 Windows 安装程序** 发布的版本，同时保留免安装压缩包与完整源码包。

## 下载

| 文件 | 说明 |
| --- | --- |
| `LifeNotes-Setup-3.1.1.exe` | **推荐**：Windows 10/11 x64 安装程序，中文向导、开始菜单、可选桌面快捷方式、卸载入口 |
| `LifeNotes-v3.1.1-jupiter-win64.zip` | 免安装版，解压后运行 `LifeNotes.exe` |
| `LifeNotes-v3.1.1-jupiter-source.zip` | 完整源码、安装脚本、测试、文档与对比图 |
| `SHA256SUMS-v3.1.1.txt` | 发布文件 SHA-256 校验值 |

## 安装

1. 下载 `LifeNotes-Setup-3.1.1.exe`，双击运行。
2. 跟随中文安装向导；默认安装到 `C:\Program Files\LifeNotes`，也可以选择仅为当前用户安装或更改位置。
3. 从开始菜单（或桌面快捷方式）启动 LifeNotes。
4. 在“设置 → 应用 → 已安装的应用”中找到 LifeNotes 即可卸载；**卸载不会删除笔记和配置**。

系统要求：Windows 10 1703+ 或 Windows 11 x64，以及 Microsoft Edge WebView2 Runtime（Windows 11 和多数 Windows 10 已自带，安装程序会检测并引导下载）。

> 安装包未做商业代码签名，首次运行可能出现 SmartScreen“未知发布者”提示。请先核对 `SHA256SUMS-v3.1.1.txt`；若哈希一致且来源为本仓库，可选择“更多信息 → 仍要运行”。

## 本版亮点

- **标准 Windows 安装版**：中文安装向导、开始菜单、可选桌面快捷方式、卸载入口、WebView2 Runtime 检测。
- **安装安全**：WebView2 缓存写入 `%LOCALAPPDATA%\LifeNotes\WebView2`，不会尝试写入只读的 `Program Files`；便携版仍在 exe 旁保存缓存。
- **木星书房界面**：暖纸、赭红与木色；原深色左栏移除，首页为大文件夹卡片与未归档文档；编辑工具条固定 720px 且无长空白。
- **编辑时间多条记录**：右键“记录/查看编辑时间…”，可连续新增、逐条编辑、逐条删除；旧 v3.1.0 单条记录自动迁移；卡片显示最新日期与记录数。
- **细节修复**：顺时针旋转图标、颜色选择的即时工具栏/色板提示、有序列表 1/2/3 图标（16×16，与相邻图标一致）。
- **完整保留既有功能**：无限层级文件夹、多标签自动保存、富文本/表格/文字集、图片行画布、Markdown / Word / HTML 导出、批量导出、ZIP 备份、JSON 导入导出与全局搜索。

![v2.0.1 与 v3.1.1 主界面对比](https://raw.githubusercontent.com/liutianzan25-byte/LifeNotes/v3.1.1/jupiter/docs/screenshots/compare-v2.0.1-v3.1.1-home.png)

![v2.0.1 与 v3.1.1 编辑页对比](https://raw.githubusercontent.com/liutianzan25-byte/LifeNotes/v3.1.1/jupiter/docs/screenshots/compare-v2.0.1-v3.1.1-editor.png)

## 数据兼容

- 沿用 LifeNotes 2.x / v3.1.0 的 SQLite schema v5、`lnimg / lnrow / lnset` 占位格式和数据目录 `文档\LifeNotes\lifenotes.db`；
- 首次运行读取旧库，不移动或覆盖原有笔记；
- 旧 `edit_records` 单条表自动迁移为多条表，保留日期、说明和时间戳；
- 升级/覆盖安装和卸载都不会删除笔记和配置；
- 建议升级前在“设置 → 数据与备份”中做一次 ZIP 备份。

## 验证

- `ln-selftest`：**80 项，失败 0**（原有 77 项 + 新增 3 项安装版/便携版 WebView2 缓存目录检查）。
- `LifeNotes.exe` 已嵌入木星图标与 3.1.1.0 版本资源；安装程序 Setup 文件版本 3.1.1.0。
- 安装文件装载和 WebView2 检测通过隔离目录的 QA 安装验证；更多技术细节与当前自动化会话的限制说明见 [`UPGRADE-v3.1.1.md`](https://github.com/liutianzan25-byte/LifeNotes/blob/v3.1.1/UPGRADE-v3.1.1.md)。
- 真实用户数据库未在测试中写入。

完整修订说明、数据迁移、构建方式与对比图源文件均在仓库中。MIT License。
