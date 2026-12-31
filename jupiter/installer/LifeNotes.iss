; LifeNotes Windows installer (Inno Setup 6.7+)
; Build from the repository with:  .\jupiter\build.ps1
; The staged application is produced by build.ps1 before this script runs.

#define MyAppName "LifeNotes"
#define MyAppVersion "3.1.1"
#define MyAppPublisher "LifeNotes"
#define MyAppURL "https://github.com/liutianzan25-byte/LifeNotes"
#define MyAppExeName "LifeNotes.exe"
#define StageDir "..\dist\LifeNotes-v3.1.1-jupiter"

[Setup]
AppId={{1EDF0116-6DB2-4D22-B17B-17E0A8E7F085}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\LifeNotes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.15063
OutputDir=..\dist
OutputBaseFilename=LifeNotes-Setup-{#MyAppVersion}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes
AllowNoIcons=yes
SetupLogging=yes
VersionInfoVersion=3.1.1.0
VersionInfoProductVersion=3.1.1
VersionInfoProductName={#MyAppName}
VersionInfoDescription=LifeNotes Setup
VersionInfoCompany={#MyAppPublisher}
VersionInfoCopyright=Copyright (C) 2026 LifeNotes

[Languages]
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
Source: "{#StageDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\WebView2Loader.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\UPGRADE-v3.1.1.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\使用说明.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\LifeNotes"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "LifeNotes · 本地笔记"
Name: "{autodesktop}\LifeNotes"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "LifeNotes · 本地笔记"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 LifeNotes"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
function HasWebView2Runtime(): Boolean;
var
  Version: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM64, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0') then
    Result := True
  else if DirExists(ExpandConstant('{commonpf32}\Microsoft\EdgeWebView\Application')) or
          DirExists(ExpandConstant('{commonpf64}\Microsoft\EdgeWebView\Application')) or
          DirExists(ExpandConstant('{localappdata}\Microsoft\EdgeWebView\Application')) then
    Result := True;
end;

function InitializeSetup(): Boolean;
var
  ErrorCode: Integer;
begin
  Result := True;
  if not HasWebView2Runtime() then
  begin
    if MsgBox('LifeNotes 需要 Microsoft Edge WebView2 Runtime。' + #13#10 +
              'Windows 11 和大多数 Windows 10 电脑已经自带它。' + #13#10#13#10 +
              '点击“是”打开微软官方下载页面；安装 Runtime 后请重新运行本安装程序。',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://go.microsoft.com/fwlink/p/?LinkId=2124703', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
    Result := False;
  end;
end;
