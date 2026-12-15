; Urdu Unicode Extractor - MEEM ONLINE ACADEMY - Inno Setup 6 script
[Setup]
AppName=Urdu Unicode Extractor
AppVersion=1.0.5
AppPublisher=MEEM ONLINE ACADEMY
DefaultDirName={autopf}\Urdu Unicode Extractor
DefaultGroupName=MEEM ONLINE ACADEMY
OutputBaseFilename=UrduUnicodeExtractor_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico

[Files]
Source: "dist\UrduUnicodeExtractor.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Urdu Unicode Extractor"; Filename: "{app}\UrduUnicodeExtractor.exe"
Name: "{autodesktop}\Urdu Unicode Extractor"; Filename: "{app}\UrduUnicodeExtractor.exe"
