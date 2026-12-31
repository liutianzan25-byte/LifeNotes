# LifeNotes Jupiter 工程说明

## 技术栈

| 层 | 实现 |
| --- | --- |
| 原生窗口 | `tao 0.38`（Win32 窗口、事件循环、DPI、窗口图标） |
| 系统 WebView | `wry 0.58` + 系统 WebView2（`WebView2Loader.dll` 随 exe 分发） |
| Rust 核心 | `src/config.rs` 路径/配置迁移；`src/db.rs` SQLite；`src/api.rs` 命令；`src/main.rs` 窗口 + 内嵌资源协议 |
| 数据库 | `rusqlite 0.44`（bundled SQLite），schema v5，直接兼容 LifeNotes 2.x；另有可选 `edit_records` 表 |
| 界面 | 无框架的原生 HTML/CSS/ES2020，`ui/` 全部由 `include_bytes!` 内嵌进 exe |
| 原生对话框 | `rfd 0.18`（打开/保存/选择文件夹） |
| 压缩 | `zip 0.6.6`（仅用于 ZIP 备份） |

没有 Node/Electron 运行时；没有 Python/PySide6。WebView2 使用 Windows 10/11 自带运行时，不在安装包里重复分发 Chromium。

## 目录

```
src/
  config.rs     数据目录解析、旧 settings.ini 迁移、jupiter.json
  db.rs         schema v5、文件夹树、搜索、图片/图片行/文字集、编辑时间记录、JSON 导入导出、清理
  api.rs        本地 JSON 命令：bootstrap/get_note/save_note/...；ZIP 备份；rfd 对话框
  lib.rs        模块导出（供 ln-selftest 复用）
  main.rs       窗口、自定义协议 lifenotes://app/、静态资源、关闭握手、重启
  bin/ln_selftest.rs   无界面回归测试（80 项）
ui/
  index.html    应用壳
  css/style.css 木星设计系统（颜色、排版、工具栏、弹层、富文本、图片行、响应式）
  js/app.js     状态、导航、文件库、标签、弹层、设置、批处理导出
  js/editor.js  富文本 contenteditable、HTML 清洗/调和、撤销、表格、文字集、粘贴/拖放
  js/image-row.js  图片行几何、拖动、八向缩放、高度把手、右键入口
  js/exporters.js  HTML / Markdown / DOCX 生成 + 纯 JS ZIP(writer)
assets/          木星图标：app.ico、icon.png、icon.rgba、icon-master.png
installer/       Inno Setup 安装脚本 LifeNotes.iss 与简体中文提示
docs/screenshots/ v2.0.1 与 v3.1.1 的 README 对比图
tools/make_icon.py   Pillow+numpy 生成图标（可复现）
tools/make_comparison.py  Pillow 合成旧/新版对比图（可复现）
ui/assets/logo.svg   首页页头、空状态与引导页使用的木星矢量标志
```

## 运行与测试

```powershell
# 开发构建（默认 debug，推荐在 PowerShell 里为本次会话设置 PATH）
$env:PATH = "C:\Users\<you>\.cargo\bin;$env:PATH"
cargo build --manifest-path .\jupiter\Cargo.toml --bin LifeNotes --bin ln-selftest

# 后端回归测试（不会碰真实库）
.\jupiter\target\debug\ln-selftest.exe --data-dir D:\temp\lifenotes-selftest
# 输出：木星书房后端自检：共 80 项，失败 0 项 / SELFTEST_OK

# 运行（隔离的数据目录）
.\jupiter\target\release\LifeNotes.exe --data-dir D:\temp\lifenotes-demo
```

运行目录里需要 `WebView2Loader.dll`（从 `webview2-com-sys` 的 `x64/` 复制，`build.ps1` 自动处理）。  
本机（无 Visual Studio）使用 GNU 工具链：Rust 的 `rust-mingw` 自带 `dlltool`，它需要真实的 GNU `as`。`build.ps1` 说明了本机用 Zig 提供汇编器、用 Zig cc 编译 bundled SQLite 的方式；普通有 MSVC 或 MSYS2 的环境可以直接用标准工具链。

## Windows 安装程序

`installer\LifeNotes.iss` 由 Inno Setup 6.7+ 编译，`build.ps1` 默认在生成免安装目录后调用 `ISCC.exe`，输出 `dist\LifeNotes-Setup-3.1.1.exe`。脚本会自动查找 `%LOCALAPPDATA%\Programs\Inno Setup 6`、`C:\Program Files (x86)\Inno Setup 6` 等常见位置，也可以用环境变量 `ISCC` 指定；没有安装 Inno Setup 时，可加 `-SkipInstaller` 只构建免安装版。

安装程序提供简体中文向导、默认安装到 `{autopf}\LifeNotes`、当前用户/所有用户选择、开始菜单与可选桌面快捷方式、标准卸载登记、WebView2 Runtime 检测。卸载程序不会删除笔记、配置或缓存。

安装版运行时，WebView2 使用 `%LOCALAPPDATA%\LifeNotes\WebView2` 作为用户数据目录（由 `config::resolve_webview_data_dir` 决定），避免在只读的程序目录里创建缓存；便携版继续使用 exe 旁的 `LifeNotes.exe.WebView2`。测试时可用 `LIFENOTES_WEBVIEW_DIR` 指向临时目录，避免触碰真实缓存。

需要重新生成 README 的旧/新版对比图时，在仓库根目录运行 `python jupiter\tools\make_comparison.py`（需要 Pillow 与 Windows 微软雅黑字体；输入为 `assets/` 中的 v2.0.1 原始截图，以及 `jupiter/docs/` 中由 v3.1.1 实际运行截取的界面）。

### 调试辅助（仅用于开发/验货）

- 环境变量 `LIFENOTES_UI_DIR=<...>\jupiter\ui`：自定义协议会从磁盘实时读取界面文件，修改 CSS/JS 后重新加载页面即可生效；发布版不设置时不读取外部文件。
- 环境变量 `LIFENOTES_DEVTOOLS=1`：允许 WebView2 开发者工具/远程调试。
- 设置 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333 --remote-allow-origins=*` 可在隔离测试中用 CDP 做页面验货；本次交付未依赖该变量运行。

## 自定义协议 API

页面 URL：`lifenotes://app/index.html`（在 Windows WebView2 内映射为 `https://lifenotes.app/index.html`，安全上下文以使用剪贴板 API）。请求都在进程内完成，没有本地端口。

- `POST /api/<command>`，JSON 入/JSON 出：`{ok:true,...}` 或 `{ok:false,error:"中文原因"}`。
- 命令：`bootstrap`、`get_note`、`save_note`、`create_note`、`delete_note`、`move_note`、`create_folder`、`rename_folder`、`move_folder`、`delete_folder`、`search`、`add_image`、`create_image_row`、`save_image_row`、`delete_image_row`、`save_text_set`、`delete_text_set`、`create_edit_record`、`update_edit_record`、`delete_edit_record`、`save_ui`、`choose_export_save`、`choose_folder`、`write_export_bundle`、`backup_zip`、`export_json`、`import_json`、`cleanup_unused`、`choose_data_dir`、`open_data_dir`、`open_config_dir`、`open_url`、`request_close`、`cancel_close`、`request_restart`。
- `GET /media/<image_id>`：从 SQLite `images` 表读取二进制并返回原始 MIME（图片 id 是随机 UUID，内容不可变，因此可长期缓存）。
- CSP 只允许 `'self'`、`data:`、`blob:` 图片；不加载任何远程脚本或外部字体。

## 数据兼容细节

- `groups`、`notes`、`images`、`image_rows`、`text_sets`、`meta` 表名、列名与旧版一致；`schema_version` 仍写 `5`。
- 可选表 `edit_records(id INTEGER PRIMARY KEY AUTOINCREMENT, note_id INTEGER, edited_at 'YYYY-MM-DD', description, created_at, updated_at)`。`create_edit_record` / `update_edit_record` 校验日期，`delete_edit_record` 按 id 只删除一条；删除笔记时同步清理。v3.1.0 的旧单条表（`note_id PRIMARY KEY`）在打开数据库时自动在事务中重建并迁移记录。bootstrap/get_note/search 的每篇笔记带 `edit_records` 数组；JSON 导出为新数组格式，导入同时兼容 v3.1.0 的对象格式。
- 旧库若没有 `parent_id`，启动时原地升级前会写同目录 `.before-v2` 备份（与旧版相同）。
- 旧 `settings.ini` 的 `zoom/page_width/open_tabs/active_note_id/restore_tabs` 只迁移一次到配置目录的 `jupiter.json`；不覆盖旧文件。
- v3.1.0 的布局修订：`layout_revision` 首次（<1）时把旧配置里小于 960 的 `page_width` 一次性迁到 960；前端在同一缩放/窗口下计算 `effectivePageWidth`，窄窗口自动缩到可用宽度，避免横向滚动。之后用户手动选择的页宽会保留。
- 旧版 `notes.content_html` 是 Qt 生成的完整 HTML。前端清洗层会：
  - 只取 `<body>`，丢弃 `<head>/<style>/<script>/<iframe>` 等非内容/不安全节点；
  - 保留段落、标题、列表、表格、链接、图片以及有限的字符样式；
  - 把 `#000000` 映射为默认墨色 `#2f2118`，把旧亮蓝 `#1a73e8` → 柔和蓝灰 `#3c6c80`、亮红 `#d0021b` → 砖红 `#a64536`、亮绿 `#1e8e3e` → 苔绿 `#55715b`；
  - 把 `lnrow://` / `lnset://` 占位图渲染成页面内画布/卡片；保存时再序列化回原来三种占位 `<img>` 格式，旧版仍可读取（新版生成的文字集占位为 158×96）。
- 图片行 `data` 仍是 `{version,width,height,background,items}`；`caption` 只是附加字段。高度改变只通过左侧高度把手；编辑/移动/缩放/旋转/图层都不会修改 `height`。
- 文字集 `plain` 不写入数据库，由后端 `strip_html` 在读取时生成；`strip_html` 会跳过旧 Qt 的 `<style>` 内容，避免 CSS 跑进卡片摘要和搜索结果。
- WebView 配置 `.with_clipboard(true)` + 仅允许 `ClipboardRead` 权限，页面使用 HTTPS 自定义协议；复制优先纯文本写剪贴板，粘贴统一转为 `#2f2118` 的普通正文 span。

## 导出实现

导出在页面内完成（字体、表格、图片行快照此时都可直接渲染），Rust 只负责选择路径与写文件：

- **HTML**：清洗后的内容 + 内联 CSS；`lnimg/lnrow/lnset` 都转成 `data:image/png;base64`，单文件可分享。
- **Markdown**：自有 DOM 遍历器（标题/粗体/斜体/下划线/删除线/颜色 span/列表/引用/围栏代码/GFM 表格/图片）。`lnimg/lnrow/lnset` 落盘到 `<文件名>_assets/`，正文写相对路径。
- **Word (.docx)**：纯 JS OOXML + 存储式 ZIP writer，`python-docx` 可正常打开；段落/标题/加粗/下划线/颜色/列表/多列表格/图片（`w:drawing`）均保留，图片行与文字集是 2× 分辨率 PNG；表格带 `<w:tblGrid>` 与 `<w:tcW>`，Word/ python-docx 均不会报需修复。
- `write_export_bundle` 会校验相对路径，拒绝绝对路径与 `..`，只写到用户选择的目录/文件下。

## 本次验货覆盖

- `ln-selftest`：80 项后端检查（见 `src/bin/ln_selftest.rs`），包含多条编辑时间记录的创建/更新/逐条删除/导出及合并导入去重检查，以及 3 项安装版/便携版 WebView2 缓存路径检查。
- 真实旧库克隆（仅在 `_qa` 隔离副本）：旧 tabs `[16,2,8]`、active 8 迁移；图片行与文字集正确渲染；编辑时间记录在旧笔记 `11月12日` 上默认使用原日期；旧库未被修改。
- v3.1.0 额外用 CDP 与原生 WM_CLOSE 实测：删除卡片/活动标签/文件夹、图片说明关闭 × 自动保存、新建空白文件关闭时的保存/不保存/取消、Ctrl+C 与右键复制到系统剪贴板、右键粘贴纯文本、富 HTML 粘贴洗清格式、颜色高亮环、工具条 920px 固定宽度、883×680 窄窗口无水平溢出。
- 在 WebView2 中用 CDP 实测：文字选择、粗体/颜色/撤销重做、表格插入/右键增删/撤销、文字集新建/编辑、图片行进入/选择/移动/缩放/旋转/高度把手/说明/撤销重做/持久化、文件夹创建/搜索/全局搜索/文件夹导航、设置、快捷键、导出弹层、关闭握手保存。
- 导出测试：对含文字集、图片行、旧表格的 3 篇笔记分别生成 HTML/Markdown/DOCX；`python-docx` 成功打开，多列表格 3×3 校验通过。
- 发布前回归通过；免安装包内含 `LifeNotes.exe` + `WebView2Loader.dll`。最终 v3.1.1 发布版在隔离 portable 目录启动并验证嵌入界面与版本 3.1.1。安装程序由 Inno Setup 6.7.3 编译成功；安装文件装载和 WebView2 检测通过隔离目录 QA 安装验证，安装后的 `LifeNotes.exe` 与发布 stage 哈希一致。当前自动化会话无权让安装器写入开始菜单与 HKCU 卸载登记，因此开始菜单/桌面快捷方式、卸载与 `ProgramFiles` 实际启动需在普通 Windows 桌面会话中双击安装程序做最终验收。真实笔记数据库未被测试写入。
