#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{A7FDC9EE-2A37-4A91-8599-242DA0B2D39D}
AppName=Tradutor Visual de RPG
AppVersion={#AppVersion}
AppPublisher=andre-s-nascimento
DefaultDirName={localappdata}\Programs\Tradutor Visual de RPG
DefaultGroupName=Tradutor Visual de RPG
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64
OutputDir=dist\installer
OutputBaseFilename=tradutor-rpg-setup-v{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\tradutor_rpg_gui.exe

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "dist\portable\tradutor_rpg_gui.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\portable\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\portable\ms-playwright\*"; DestDir: "{app}\ms-playwright"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Tradutor Visual de RPG"; Filename: "{app}\tradutor_rpg_gui.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Tradutor Visual de RPG"; Filename: "{app}\tradutor_rpg_gui.exe"; WorkingDir: "{app}"; Tasks: desktopicon
