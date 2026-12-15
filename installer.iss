; Urdu Unicode Extractor - MEEM ONLINE ACADEMY - Inno Setup 6 script
; Proper installer (v1.0.6): per-user install, no admin needed,
; Start Menu + Desktop shortcut, uninstaller. App files are the
; PyInstaller --onedir output (fast start, no temp extraction).
[Setup]
AppId={{8F3A2C41-6B7D-4E9A-9C15-2D4E6F8A1B03}
AppName=Urdu Unicode Extractor
AppVersion=1.0.6
AppPublisher=MEEM ONLINE ACADEMY
AppPublisherURL=https://meemhub.emaktab.net
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Urdu Unicode Extractor
DefaultGroupName=MEEM ONLINE ACADEMY
DisableProgramGroupPage=yes
OutputDir=dist-installer
OutputBaseFilename=UrduUnicodeExtractor-Setup-v1.0.6
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\UrduUnicodeExtractor.exe
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Desktop par shortcut banayein"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\UrduUnicodeExtractor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Urdu Unicode Extractor"; Filename: "{app}\UrduUnicodeExtractor.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Urdu Unicode Extractor"; Filename: "{app}\UrduUnicodeExtractor.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\UrduUnicodeExtractor.exe"; Description: "Urdu Unicode Extractor abhi kholein"; Flags: nowait postinstall skipifsilent
