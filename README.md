# LifeNotes · 木星书房

一款**完全本地运行**的生活点滴 / 经验笔记软件（Windows 桌面应用）。

**Rust** 原生窗口 + SQLite 数据层，界面资源全部内嵌，在系统 WebView2 中渲染。不基于 Electron，不需要安装 Python、Node.js 或其它运行时；不联网、不需要账号，所有内容都保存在你自己的电脑上。

[![最新版本](https://img.shields.io/badge/version-v3.1.1-b25832)](https://github.com/liutianzan25-byte/LifeNotes/releases/latest)
[![平台](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-2f2118)](#系统要求)
[![许可证](https://img.shields.io/badge/license-MIT-776552)](LICENSE)

**[下载 Windows 安装程序](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/LifeNotes-Setup-3.1.1.exe)** · [全部 Release](https://github.com/liutianzan25-byte/LifeNotes/releases/latest) · [源码包](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/LifeNotes-v3.1.1-jupiter-source.zip)

![LifeNotes v3.1.1 编辑界面](jupiter/docs/editor-jupiter.png)

## 安装到 Windows（推荐）

1. 打开 [GitHub Releases](https://github.com/liutianzan25-byte/LifeNotes/releases/latest)，下载 **`LifeNotes-Setup-3.1.1.exe`**。
2. 双击安装程序，按中文向导操作：选择安装位置 → 安装 → 完成时可勾选立即启动。
3. 安装后可从 **开始菜单 → LifeNotes** 启动；安装向导默认勾选**创建桌面快捷方式**。
4. 升级时直接运行新版安装程序覆盖安装即可。需要移除时，在 **设置 → 应用 → 已安装的应用 → LifeNotes → 卸载**（Windows 10 为“应用和功能”）中卸载。

安装程序会：

- 默认安装到 `C:\Program Files\LifeNotes`（所有用户）；也可以在向导中选择仅为当前用户安装，或自行更换位置；
- 注册标准的 Windows 卸载入口，并提供开始菜单与桌面快捷方式；
- 检测 Microsoft Edge WebView2 Runtime；缺少时可直接打开微软官方下载页；
- 升级/覆盖时保留已有笔记、配置和数据库。

> **关于 Windows SmartScreen**：当前安装包没有购买商业代码签名证书，从网络下载后首次运行时，Windows 可能显示“Windows 已保护你的电脑 / 未知发布者”。请核对 Release 附件与 [SHA-256 校验清单](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/SHA256SUMS-v3.1.1.txt)；若哈希一致且来源为本仓库，可选择“更多信息 → 仍要运行”。

### 系统要求

- Windows 10 1703+ 或 Windows 11，x64
- Microsoft Edge WebView2 Runtime（Windows 11 与绝大多数 Windows 10 已自带；安装器会检查并引导补装）
- 不需要联网，不需要 Python / Node.js / Electron

### 数据放在哪里

| 内容 | 位置 |
| --- | --- |
| 笔记、图片、编辑时间记录（单个 SQLite） | `文档\LifeNotes\lifenotes.db` |
| 窗口/页宽/标签等配置 | `%APPDATA%\LifeNotes\jupiter.json` |
| WebView2 运行缓存（安装版） | `%LOCALAPPDATA%\LifeNotes\WebView2` |
| 免责声明与许可 | 安装目录内 `LICENSE.txt` |

**卸载不会删除作品。** 笔记数据库、配置与缓存不会被卸载程序移除；如需彻底清理，请先自行备份，再手动删除上述目录。

### 还可以用免安装版

不便运行安装程序时，下载 `LifeNotes-v3.1.1-jupiter-win64.zip`，解压后双击 `LifeNotes.exe` 即可；同目录保留 `WebView2Loader.dll`。在程序旁放置 `portable.txt`（或创建 `LifeNotesData` 文件夹）即可进入便携模式：配置和数据库都保存在程序旁。

## 与旧版的界面对比

### 主界面：从冷灰面板，到一张暖纸

![LifeNotes v2.0.1 与 v3.1.1 主界面对比](jupiter/docs/screenshots/compare-v2.0.1-v3.1.1-home.png)

### 编辑页：从基础格式，到完整的木星书房

![LifeNotes v2.0.1 与 v3.1.1 编辑页对比](jupiter/docs/screenshots/compare-v2.0.1-v3.1.1-editor.png)

两张对比图均使用各版本真实界面截图合成：旧版来自 v2.0.1 原始截图，新版由 v3.1.1 发布版实际运行截取。对比图源文件见 [`jupiter/docs/screenshots`](jupiter/docs/screenshots)，合成脚本见 [`jupiter/tools/make_comparison.py`](jupiter/tools/make_comparison.py)。

### 一张表看懂变化

| | v2.0.1（旧版） | v3.1.1（当前） |
| --- | --- | --- |
| 界面 | 冷灰色，左侧固定功能栏，最近文档总览 | 木星书房暖纸色，无深色导航栏，目录与大文件夹卡片并排 |
| 技术 | Python + PySide6 | Rust + tao/wry + 系统 WebView2，SQLite 内嵌 |
| 安装 | 解压压缩包后运行 | 标准 Windows 安装向导：开始菜单、桌面快捷方式、卸载入口 |
| 编辑器 | 基础工具栏，固定左栏占宽 | 720px 富文本工具条，正文无遮挡，宽度稳定，支持文字颜色即时指示、表格、图片行、文字集 |
| 编辑时间 | 无 | 右键“记录/查看编辑时间…”，可保存多条日期与说明 |
| 主题 | 冷灰白纸 | 暖纸、赭红、琥珀金与柔和选中色 |
| 数据 | 本地 `lifenotes.db`（schema v5） | 同一文件、同一 schema v5；可直接打开旧版数据 |
| 卸载 | 手动删除文件夹 | Windows“已安装的应用”中可卸载，笔记与配置保留 |

## 功能亮点

- **本地优先**：所有文字、图片与编辑记录都在一个 `lifenotes.db` 中；没有云端、没有遥测。
- **书房式整理**：大文件夹卡片、无限层级文件夹、拖放整理、未归档文档区、全局搜索。
- **多标签与自动保存**：同时打开多篇；保存状态以标签上的小圆点提示；新建空白文档关闭时有“保存 / 不保存 / 取消”保护。
- **完整的编辑体验**：富文本、表格、有序/无序列表、文字集卡片、文字颜色、纯文本复制/粘贴。
- **图片行画布**：在正文中直接摆放多张图片，移动、八向缩放、90° 旋转、图层顺序、说明、独立撤销/重做和高度把手。
- **编辑时间记录**：一篇笔记可记录多条编辑时间与说明；卡片显示最新日期，多条时显示数量。
- **导出与备份**：Markdown / Word (.docx) / HTML 导出、批量导出、ZIP 备份、全部 JSON 导出与合并导入。
- **为安装版考虑**：升级覆盖不丢数据；WebView2 缓存写入用户目录而非 `Program Files`；便携模式仍然可用。

## v3.1.1 修订内容

v3.1.1 是在 v3.1.0 上的五项反馈修订，并补充了标准 Windows 安装程序：

1. **编辑工具条不再留长空白**：固定宽度从 920px 调整为 720px，移除伸缩 spacer，缩放组紧跟导出按钮；普通/图片行编辑宽度一致。
2. **旋转图标修正**：顺、逆时针圆形箭头已换成正确的一对镜像图标。
3. **颜色选择立即生效**：光标未选中文字时点选颜色，工具栏 A 的颜色条与色板高亮立即切换。
4. **多条编辑时间记录**：管理器支持连续新增、逐条编辑、逐条删除；旧 v3.1.0 的单条记录自动迁移；卡片显示最新日期与记录数。
5. **有序列表图标**：真实 `1 / 2 / 3` 加三横线，尺寸与相邻无序列表图标同为 16×16px。
6. **Windows 安装程序**：中文安装向导、开始菜单与桌面快捷方式、标准卸载、WebView2 检测；修复安装到受保护目录时 WebView2 缓存无权限的问题。

完整细节见 [v3.1.1 修订说明](UPGRADE-v3.1.1.md)、[v3.1.0 说明](UPGRADE-v3.1.0.md) 和 [v3.0.0 重写说明](UPGRADE-v3.0.0.md)。

## 下载文件

| 文件 | 说明 |
| --- | --- |
| [`LifeNotes-Setup-3.1.1.exe`](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/LifeNotes-Setup-3.1.1.exe) | **推荐**：Windows 安装程序（x64） |
| [`LifeNotes-v3.1.1-jupiter-win64.zip`](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/LifeNotes-v3.1.1-jupiter-win64.zip) | 免安装文件夹版：解压后运行 `LifeNotes.exe` |
| [`LifeNotes-v3.1.1-jupiter-source.zip`](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/LifeNotes-v3.1.1-jupiter-source.zip) | 完整源码、界面、测试、安装脚本与文档 |
| [`SHA256SUMS-v3.1.1.txt`](https://github.com/liutianzan25-byte/LifeNotes/releases/download/v3.1.1/SHA256SUMS-v3.1.1.txt) | 发布文件的 SHA-256 校验值 |

## 数据兼容

新版直接读写 LifeNotes 2.x 的 `lifenotes.db`，**数据库 schema 保持 v5**，没有强制转档步骤：

- `notes.content_html` 仍是 HTML；`image_rows` / `text_sets` 仍以 `lnrow://id`、`lnset://id`、`lnimg://id` 引用；
- v3.1.0 新增可选表 `edit_records`；v3.1.1 会将旧单条表在首次启动时自动迁移为多条，保留原日期、说明与时间戳；
- 旧 `settings.ini` 中的 `zoom / page_width / open_tabs / active_note_id / restore_tabs` 会在首次启动时迁移到 `jupiter.json`，原文件不改写；
- 命令行 `--data-dir`、环境变量 `LIFENOTES_DATA_DIR` / `LIFENOTES_CONFIG_DIR` / `LIFENOTES_WEBVIEW_DIR` 和同目录 `portable.txt` / `LifeNotesData\` 便携模式继续有效；
- 建议升级前在应用内做一次“设置 → 数据与备份 → 备份数据（ZIP）”。

## 常用快捷键

| 操作 | 快捷键 |
| --- | --- |
| 新建 / 保存 / 关闭标签 | `Ctrl+N` / `Ctrl+S` / `Ctrl+W` |
| 切换标签 / 跳到第 1–9 个标签 | `Ctrl+Tab` / `Ctrl+1…9` |
| 粗体 / 斜体 / 下划线 | `Ctrl+B` / `Ctrl+I` / `Ctrl+U` |
| 撤销 / 重做 | `Ctrl+Z` / `Ctrl+Y` |
| 复制 / 粘贴纯文本 | `Ctrl+C` / `Ctrl+V` |
| 查找本文 / 全局搜索 | `Ctrl+F` / `Ctrl+K`（文件页） |
| 插入表格 / 图片行 / 文字集 | `Ctrl+T` / `Ctrl+Shift+I` / `Ctrl+Shift+K` |
| 整页缩放 | `Ctrl+滚轮`、`Ctrl+=`、`Ctrl+-`、`Ctrl+0` |
| 图片行编辑 | 选中后 `Delete` 删除；`Ctrl+Z/Y` 撤销/重做；`Esc` 退出 |
| 快捷键说明 | `F1` |

## 从源码构建

主程序源码位于 [`jupiter/`](jupiter/)，需要的环境：

- Rust 1.85+（本机验证：Rust 1.100.1，`stable-x86_64-pc-windows-gnu`）
- MinGW-w64 GNU binutils（`dlltool` / GNU `as`；本机 Rust 自带的 `rust-mingw` 配合 Zig cc 完成，见 [`jupiter/build.ps1`](jupiter/build.ps1) 注释）
- [Inno Setup 6.7+](https://jrsoftware.org/isdl.php)（编译 Windows 安装程序；也可加 `-SkipInstaller` 只构建免安装版）
- 可选：Node.js + `resedit-cli`，用于把 `app.ico` 与版本信息嵌入 exe
- 不需要 Visual Studio、MSVC 或 Python

```powershell
git clone https://github.com/liutianzan25-byte/LifeNotes.git
cd LifeNotes\jupiter

# release 构建：80 项后端自检 → 依赖 DLL → 图标/版本资源 → 免安装 zip → Windows 安装程序
.\build.ps1

# 只生成免安装版
.\build.ps1 -SkipInstaller
```

产物位于 `jupiter\dist\`：

- `LifeNotes-Setup-3.1.1.exe`：Windows 安装程序
- `LifeNotes-v3.1.1-jupiter-win64.zip`：免安装包
- `LifeNotes-v3.1.1-jupiter\`：免安装目录

需要生成或更新 README 对比图时，使用 Python + Pillow 运行 `python jupiter\tools\make_comparison.py`。

更详细的架构、命令 API、数据层说明、测试方式见 [`jupiter/README.md`](jupiter/README.md)。

## 仓库结构

```text
LifeNotes/
├─ jupiter/                          # v3.1.1 木星书房：Rust + WebView2 工程
│  ├─ src/                           # config.rs / db.rs / api.rs / main.rs + ln-selftest
│  ├─ ui/                            # index.html / style.css / js/...
│  ├─ assets/                        # 木星图标（app.ico、icon.png 等）
│  ├─ installer/                     # Inno Setup 安装脚本与简体中文提示
│  ├─ docs/                          # 当前界面截图、旧新对比图、自检结果
│  ├─ tools/                         # 图标与 README 对比图生成脚本
│  └─ build.ps1 / Cargo.toml
├─ assets/                           # v2.0.1 旧版原始截图与图标（对比图来源）
├─ app/ · main.py · selftest.py      # v2.0.1 Python 源码（历史参考，不参与现行构建）
├─ README.md                         # 本文件
├─ 使用说明.txt                      # 安装后随附的简明使用说明
├─ UPGRADE-v3.1.1.md                 # v3.1.1 修订、验证与交付记录
├─ UPGRADE-v3.1.0.md / UPGRADE-v3.0.0.md
├─ LICENSE                           # MIT
└─ sample_data/                      # 合成样例数据库
```

## 许可证

本项目采用 [MIT License](LICENSE)。旧版 Python 源码仅作历史参考保留。
