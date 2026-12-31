#requires -Version 5.1
<#
.SYNOPSIS
  构建 LifeNotes · 木星书房 (Rust + WebView2)，生成 Windows 安装程序与免安装 win64 压缩包。
.DESCRIPTION
  默认 release。会先构建 ln-selftest 并在隔离目录运行 80 项后端自检，再构建 LifeNotes。
  本机没有 Visual Studio，采用 Rust GNU 工具链；脚本自动加入 Cargo 与 rust-mingw 的 PATH。
  如果存在 D:\tools\ln-gnu-tools\gcc.exe（Zig cc 包装器），则用它将 bundled SQLite 编译为
  COFF 目标；普通已有 MSVC/MSYS2 工具链的机器可忽略这些路径。
  可选资源嵌入：设置环境变量 RESEDIT_CLI 为 resedit-cli 的 dist/cli.js（npm i resedit-cli），
  或让脚本通过 npx 调用它，为 exe 写入木星图标与版本信息。
  Windows 安装程序由 Inno Setup 6.7+ 编译（脚本位于 installer\LifeNotes.iss）。
  默认查找 ISCC.exe 的常见安装位置，可用环境变量 ISCC 指定；缺少 Inno Setup 时可加
  -SkipInstaller 只生成免安装目录和压缩包。
#>
param(
    [switch]$DebugBuild,
    [switch]$SkipSelfTest,
    [switch]$SkipResourceEmbed,
    [switch]$SkipInstaller
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = $PSScriptRoot
$project = Join-Path $root 'Cargo.toml'
$profile = if ($DebugBuild) { 'debug' } else { 'release' }
$targetDir = Join-Path $root "target\$profile"

# ---- toolchain environment -------------------------------------------------
$cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe'
if (-not (Test-Path $cargo)) { $cargo = 'cargo' }
$toolchain = Join-Path $env:USERPROFILE '.rustup\toolchains\stable-x86_64-pc-windows-gnu'
$selfContained = Join-Path $toolchain 'lib\rustlib\x86_64-pc-windows-gnu\bin\self-contained'
$toolsBin = Join-Path $toolchain 'lib\rustlib\x86_64-pc-windows-gnu\bin'
$pathParts = @((Split-Path $cargo -Parent), $selfContained, $toolsBin, 'D:\tools\ln-gnu-tools', 'D:\tools\zig-x86_64-windows-0.17.1') | Where-Object { $_ -and (Test-Path $_) }
$env:PATH = ($pathParts -join ';') + ';' + $env:PATH
if (Test-Path 'D:\tools\ln-gnu-tools\gcc.exe') {
    $env:CC = 'D:\tools\ln-gnu-tools\gcc.exe'
    $env:CC_x86_64_pc_windows_gnu = $env:CC
    $llvmAr = Join-Path $toolsBin 'llvm-ar.exe'
    if (Test-Path $llvmAr) { $env:AR = $llvmAr; $env:AR_x86_64_pc_windows_gnu = $llvmAr }
}
foreach ($d in '.zig-cache\global', '.zig-cache\local') { New-Item -ItemType Directory -Path (Join-Path $root $d) -Force | Out-Null }

Set-Location $root
Write-Host "== 1/6 构建后端自检（$profile）" -ForegroundColor DarkYellow
& $cargo build --manifest-path $project --bin ln-selftest @(if (-not $DebugBuild) { '--release' })
if ($LASTEXITCODE -ne 0) { throw 'ln-selftest 构建失败' }
$selftest = Join-Path $targetDir 'ln-selftest.exe'
if (-not $SkipSelfTest) {
    $scratch = Join-Path $root '_devtest\selftest'
    if (Test-Path $scratch) { Remove-Item -LiteralPath $scratch -Recurse -Force }
    New-Item -ItemType Directory -Path (Split-Path $scratch -Parent) -Force | Out-Null
    & $selftest --data-dir $scratch
    if ($LASTEXITCODE -ne 0) { throw '后端自检未通过，已停止打包' }
}

Write-Host "== 2/6 构建 LifeNotes（$profile）" -ForegroundColor DarkYellow
& $cargo build --manifest-path $project --bin LifeNotes @(if (-not $DebugBuild) { '--release' })
if ($LASTEXITCODE -ne 0) { throw 'LifeNotes 构建失败' }

Write-Host '== 3/6 准备免安装目录与依赖 DLL' -ForegroundColor DarkYellow
$stage = Join-Path $root 'dist\LifeNotes-v3.1.1-jupiter'
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $targetDir 'LifeNotes.exe') -Destination (Join-Path $stage 'LifeNotes.exe') -Force
$loaderCandidates = Get-ChildItem -Path (Join-Path $env:USERPROFILE '.cargo\registry\src') -Recurse -Filter 'WebView2Loader.dll' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match 'webview2-com-sys-[^\\]+\\x64\\WebView2Loader\.dll$' } | Sort-Object LastWriteTime -Descending
$loader = $loaderCandidates | Select-Object -First 1
if (-not $loader) { throw '未在 Cargo registry 中找到 webview2-com-sys 的 x64/WebView2Loader.dll' }
Copy-Item -LiteralPath $loader.FullName -Destination (Join-Path $stage 'WebView2Loader.dll') -Force
foreach ($doc in 'README.md', 'UPGRADE-v3.1.1.md', 'LICENSE') {
    $candidate = Join-Path (Split-Path $root -Parent) $doc
    if (-not (Test-Path $candidate)) { throw "缺少发布文档：$candidate" }
    $destName = if ($doc -eq 'LICENSE') { 'LICENSE.txt' } else { $doc }
    Copy-Item -LiteralPath $candidate -Destination (Join-Path $stage $destName) -Force
}
$usage = Join-Path (Split-Path $root -Parent) '使用说明.txt'
if (-not (Test-Path $usage)) { throw "缺少发布文档：$usage" }
Copy-Item -LiteralPath $usage -Destination (Join-Path $stage '使用说明.txt') -Force

Write-Host '== 4/6 嵌入木星图标与版本信息（可选）' -ForegroundColor DarkYellow
$resedit = $env:RESEDIT_CLI
if (-not $SkipResourceEmbed -and -not $DebugBuild) {
    if (-not $resedit -or -not (Test-Path $resedit)) { $resedit = $null }
    if (-not $resedit) {
        # npx 会按需下载 resedit-cli；失败时保留可运行的普通 exe，仅文件图标使用默认资源。
        try { $npx = Get-Command npx -ErrorAction Stop; $resedit = 'npx' } catch { $resedit = $null }
    }
    if ($resedit) {
        $exe = Join-Path $stage 'LifeNotes.exe'
        $tmp = Join-Path $stage 'LifeNotes.resource.exe'
        if (Test-Path $tmp) { Remove-Item -LiteralPath $tmp -Force }
        $icon = Join-Path $root 'assets\app.ico'
        if ($resedit -eq 'npx') { $reseditArgs = @('--yes', 'resedit-cli@3.1.1') } else { $reseditArgs = @($resedit) }
        $reseditArgs += @($exe, '--out', $tmp, '--icon', "1,$icon", '--product-name', 'LifeNotes · 木星书房', '--product-version', '3.1.1.0', '--file-version', '3.1.1.0', '--original-filename', 'LifeNotes.exe', '--internal-name', 'LifeNotes', '--file-description', 'LifeNotes · 木星书房 — 本地笔记', '--company-name', 'LifeNotes', '--allow-shrink')
        if ($resedit -eq 'npx') {
            $npxCmd = (Get-Command npx.cmd -ErrorAction SilentlyContinue).Source
            if (-not $npxCmd) { $npxCmd = 'npx' }
            & $npxCmd @reseditArgs
        } else {
            & node @reseditArgs
        }
        if ($LASTEXITCODE -eq 0 -and (Test-Path $tmp)) { Move-Item -LiteralPath $tmp -Destination $exe -Force; Write-Host '   已写入图标与版本资源' -ForegroundColor Green }
        else { Write-Warning 'resedit-cli 未成功执行，跳过 exe 图标嵌入（不影响运行）。' }
    }
}
$zip = Join-Path $root 'dist\LifeNotes-v3.1.1-jupiter-win64.zip'
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
$exeInfo = Get-Item (Join-Path $stage 'LifeNotes.exe')
$zipInfo = Get-Item $zip
Write-Host ("免安装包：{0} ({1:N1} MB)" -f $zipInfo.FullName, ($zipInfo.Length / 1MB)) -ForegroundColor Green

Write-Host '== 5/6 编译 Windows 安装程序 ==' -ForegroundColor DarkYellow
$installerInfo = $null
if ($SkipInstaller) {
    Write-Warning '已按 -SkipInstaller 跳过 Windows 安装程序。'
} else {
    $iscc = $env:ISCC
    if (-not $iscc -or -not (Test-Path -LiteralPath $iscc)) {
        $candidates = @(
            (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
            'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
            'C:\Program Files\Inno Setup 6\ISCC.exe',
            'D:\tools\Inno Setup 6\ISCC.exe'
        )
        $iscc = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if (-not $iscc) {
        throw '未找到 Inno Setup 6 的 ISCC.exe。请安装 Inno Setup 6.7+ 后重试，或加 -SkipInstaller。'
    }
    $iss = Join-Path $root 'installer\LifeNotes.iss'
    & $iscc $iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败，退出码 $LASTEXITCODE" }
    $installer = Join-Path $root 'dist\LifeNotes-Setup-3.1.1.exe'
    if (-not (Test-Path -LiteralPath $installer)) { throw "安装程序未生成：$installer" }
    $installerInfo = Get-Item -LiteralPath $installer
    Write-Host ("安装程序：{0} ({1:N1} MB)" -f $installerInfo.FullName, ($installerInfo.Length / 1MB)) -ForegroundColor Green
}

Write-Host '== 6/6 完成 ==' -ForegroundColor DarkYellow
Write-Host ("LifeNotes.exe：{0} ({1:N1} MB)" -f $exeInfo.FullName, ($exeInfo.Length / 1MB)) -ForegroundColor Green
