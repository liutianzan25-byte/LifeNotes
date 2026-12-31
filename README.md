# LifeNotes · 木星书房 v3.1.1

一个**完全本地运行**的生活点滴 / 经验笔记软件（Windows 桌面程序）。
**Rust** 原生窗口 + SQLite 数据层，界面资源全部内嵌，在系统 WebView2 中渲染。

> **不基于 Electron**；也不再需要 Python 或 PySide6。运行时只有 `LifeNotes.exe`（约 3.3 MB）和系统 WebView2。

![木星书房编辑器](jupiter/docs/editor-jupiter.png)

## v3.1.1 本次修订

- **编辑工具条不再留长空白**：取消伸缩 spacer，把固定宽度从 920px 调到 720px；缩放组紧接导出图标，普通与图片行编辑仍保持同一宽度。
- **修正顺时针旋转图标**：成对的逆/顺时针圆形箭头现在形状正确；修正“有序列表”图标，使用与相邻图标同为 16×16 的真实 `1 / 2 / 3` 加横线字形。
- **颜色指示立即切换**：光标折叠未打字时点选颜色，工具栏 A 的颜色条和颜色面板高亮框也立刻更新；移动光标或输入文字后正常跟随实际文字颜色。
- **编辑时间支持多条记录**：右键 →“记录/查看编辑时间…”打开记录管理器，可连续新增、逐条编辑、逐条删除；旧 v3.1.0 的单条记录在首次启动时自动迁移保留。卡片显示最新记录日期，多条时显示记录数量。新增记录默认今天，第一次记录仍默认卡片原有日期。

完整记录见 [UPGRADE-v3.1.1.md](UPGRADE-v3.1.1.md)；v3.1.0 的修改见 [UPGRADE-v3.1.0.md](UPGRADE-v3.1.0.md)。

## v3.1.0 这一版改了什么

- **左栏彻底移除**：原来的深色导航列删掉。“图片行”“文字集”右边依次是单张图片、搜索、导出三个仅图标按钮（搜索/导出不显示中文；单张图片图标向左移两格，紧挨文字集）；顶部“新建文件 +”“快捷键”“设置”都是同样的圆形图标按钮，不显示中文，顶部木星小装饰也已去掉。
- **减少左右留白**：默认纸张宽度由 820px 调到 960px，旧配置中较窄的一次性迁移到 960px（之后仍可在设置里改回）；纸张内左右 padding 由最多 66px 收紧到最多 44px；窗口变窄时纸张自动按可用宽度缩放显示，不会出现横向滚动。
- **更紧凑的阅读节奏**：正文行距与段间距、以及文件夹/文档卡片里的标题与摘要行距都略微收紧。
- **图片说明回到极简自动保存**：只有标题、一个输入框和右上角 ×；去掉图标、副标题、说明文字、提示、取消/保存按钮。点 ×、按 Esc 或点遮罩关闭时自动保存，清空即删除说明。
- **新建文件的保护流程**：点 + 创建的全新空白文件，在未编辑、未手动保存（Ctrl+S）时关闭标签或关闭窗口，会询问“保存 / 不保存 / 取消”。选择“不保存”会同时删除这条新建的空文件；选择“保存”则保留文件并关闭。已有内容的笔记仍自动保存。
- **修复删除**：笔记右键菜单、标签右键菜单、文件夹删除的确认对话框全部恢复正常。标签右键菜单新增了“删除笔记”。
- **清理工具条**：移除“橡皮擦/清除格式”按钮和“已保存”按钮；保存状态改为文件标签上的小圆点（绿色=已保存，琥珀色=正在保存/有改动/新文件未保存）。
- **复制、粘贴修复**：Ctrl+C 与右键“复制”均复制纯文本；粘贴（Ctrl+V 或右键“粘贴”）会丢弃网页/办公软件的字号、字体、颜色、粗体、标题、链接等格式，统一为木星墨色 `#2f2118` 的正文。
- **颜色选中提示**：颜色面板里当前文字颜色用赭红粗圆框 + 勾号高亮；修好了 `rgb()` 与十六进制色值无法匹配的问题。
- **固定工具条宽度**：普通编辑、选中文字、进入图片行编辑等状态下，工具条都保持同一宽度；窗口最小宽度改为按屏幕逻辑宽度约 46%（1920 屏幕约 883px）。
- **移除“最近文档”与首页大木星插画**：首页只保留大文件夹卡片；未归档文档单独列在“未归档文档”中，仍可打开和整理。
- **新增编辑时间记录**：右键文档卡片或标签 → “记录/查看编辑时间…”。默认日期取卡片当前显示的日期（例如旧笔记的 11月12日），不会自动改成今天；可填写说明、修改日期/说明、删除记录。卡片会用小时钟和“记”标记展示已记录的日期。

备份、验证结果与回退方式见 [UPGRADE-v3.1.1.md](UPGRADE-v3.1.1.md)、[UPGRADE-v3.1.0.md](UPGRADE-v3.1.0.md) 与 [UPGRADE-v3.0.0.md](UPGRADE-v3.0.0.md)。

## 下载与运行

| 文件 | 说明 |
| --- | --- |
| `dist/LifeNotes-v3.1.1-jupiter-win64.zip` | 免安装文件夹版：解压后运行 `LifeNotes.exe`，同目录需保留 `WebView2Loader.dll` |
| `dist/LifeNotes-v3.1.1-jupiter-source.zip` | 完整 Rust 源码、界面、测试、构建脚本与说明 |

**系统要求**：Windows 10 1703+ / Windows 11 x64。需要系统自带的 **Microsoft Edge WebView2 Runtime**（Windows 11 默认已安装；Windows 10 若缺少会提示，可从微软官网安装 Evergreen Runtime）。不需要联网、不需要账号。

## 数据兼容

新版本直接读写旧版 LifeNotes 2.x 的 `lifenotes.db`，**数据库 schema 保持 v5**，没有强制升级步骤。原有表结构与内容格式完全沿用：

- `notes.content_html` 仍是 HTML；`image_rows` / `text_sets` 仍以 `lnrow://id`、`lnset://id`、`lnimg://id` 引用；
- v3.1.0 仅新增可选表 `edit_records`（保存文档编辑时间记录）；旧程序会忽略它，不影响旧版读取原有笔记；
- 旧版 `settings.ini` 中的 `zoom / page_width / open_tabs / active_note_id / restore_tabs` 会在首次启动时自动迁移到新的 `jupiter.json`，旧文件不被改写；
- 升级前的源码和安装包已在桌面保留独立压缩备份，详见 [升级说明](UPGRADE-v3.1.1.md) 与 [v3.0.0 升级说明](UPGRADE-v3.0.0.md)。

默认数据目录仍是 `C:\Users\<用户名>\Documents\LifeNotes\`。命令行 `--data-dir`、环境变量 `LIFENOTES_DATA_DIR`、`LIFENOTES_CONFIG_DIR` 和同目录 `portable.txt` / `LifeNotesData\` 便携模式继续有效。便携模式下配置也保存在 exe 旁的 `.lifenotes_config\`。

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
| 图片行编辑：选中后 Delete 删除；`Ctrl+Z/Y` 画布撤销/重做；Esc 退出 | — |
| 快捷键说明 | `F1` |

## 从源码构建

源码位于 [jupiter/](jupiter/)，需要的环境：

- Rust 1.85+（本机使用 `stable-x86_64-pc-windows-gnu`，Rust 1.100.1）
- MinGW-w64 GNU binutils（`dlltool` / GNU `as`；本机 Rust 自带的 `rust-mingw` 配合 Zig cc 完成，见 `jupiter/build.ps1` 注释）
- 可选：Node.js + `resedit-cli` 用于把 `app.ico` 与版本信息嵌入 exe（未安装时生成的 exe 仍可在运行时显示窗口图标）
- 不需要 MSVC / Visual Studio，也不需要 Python

```powershell
cd jupiter
.\build.ps1                 # 默认 release：构建 → 运行 77 项自检 → 嵌入图标 → 打包
.\build.ps1 -DebugBuild     # 可选：debug 构建
```

详细架构、数据层 API、导出与测试说明见 [jupiter/README.md](jupiter/README.md)。

## 仓库结构

```
LifeNotes/
├─ jupiter/                 # v3.1.1 木星书房：Rust + WebView2 工程
│  ├─ src/                  # config.rs / db.rs / api.rs / main.rs + ln-selftest
│  ├─ ui/                   # index.html / style.css / app.js / editor.js / image-row.js / exporters.js
│  ├─ assets/               # 木星图标（app.ico、icon.png、icon.rgba）
│  ├─ tools/make_icon.py    # 可复现的图标生成脚本
│  ├─ docs/                 # 界面截图与自检结果
│  └─ build.ps1 / Cargo.toml
├─ dist/                    # 新旧版本交付压缩包
├─ README.md                # 本文件（v3.1.1）
├─ README-v2.0.1.md         # 旧版 README，原样保留作参考
├─ UPGRADE-v3.1.1.md        # 本次修订说明
├─ UPGRADE-v3.1.0.md        # v3.1.0 修改、验证与回退说明
├─ UPGRADE-v3.0.0.md        # v3.0.0 重写说明与桌面备份记录
└─ app/ main.py …           # 旧版 v2.0.1 Python 源码（仅作历史参考，新版本不再使用）
```

> 旧版 Python 目录与旧版自检保留用于对照；新的构建、运行和打包只使用 `jupiter/`。
> 数据文件仍是单个 `lifenotes.db`：复制它或使用“设置 → 数据与备份”即可迁移。
