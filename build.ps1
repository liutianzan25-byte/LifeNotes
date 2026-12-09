# 一键打包脚本
#   .\build.ps1          打包「单文件 exe」+「免解压文件夹版」并压缩
#   .\build.ps1 -OneFile 只打单文件 exe
#   .\build.ps1 -OneDir  只打文件夹版
param(
    [switch]$OneFile,
    [switch]$OneDir
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$buildBoth = -not ($OneFile -or $OneDir)

Set-Location $root

if (-not (Test-Path $python)) {
    Write-Host '未找到虚拟环境，正在创建并安装依赖…'
    python -m venv (Join-Path $root '.venv')
    & $python -m pip install --upgrade pip
    & $python -m pip install PySide6-Essentials pyinstaller python-docx
}

Write-Host '1/4 生成图标…'
$iconPython = 'C:\Users\18069\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
if (Test-Path $iconPython) {
    & $iconPython (Join-Path $root 'tools\make_icon.py')
} else {
    Write-Host '  （跳过：未找到 Pillow 运行环境，沿用已有 assets\app.ico）'
}

Write-Host '2/4 自检…'
& $python (Join-Path $root 'selftest.py') (Join-Path $root '_devtest')
$selfTest = $LASTEXITCODE
if ($selfTest -ne 0) { Write-Warning '自检存在失败项，请检查 _devtest 下的报告。' }

if ($buildBoth -or $OneDir) {
    Write-Host '3/4 打包文件夹版（免解压，推荐）…'
    & $python -m PyInstaller --clean --noconfirm (Join-Path $root 'build_onedir.spec')
    $zip = Join-Path $root 'dist\LifeNotes-win64.zip'
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $root 'dist\LifeNotes\*') -DestinationPath $zip
    $size = [math]::Round((Get-Item $zip).Length / 1MB, 1)
    Write-Host "  -> dist\LifeNotes\LifeNotes.exe （压缩包 $size MB）"
}
if ($buildBoth -or $OneFile) {
    Write-Host '4/4 打包单文件 exe…'
    & $python -m PyInstaller --clean --noconfirm (Join-Path $root 'build.spec')
    $exe = Join-Path $root 'dist\LifeNotes.exe'
    if (Test-Path $exe) {
        $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
        Write-Host "  -> dist\LifeNotes.exe （$size MB）"
    }
}
