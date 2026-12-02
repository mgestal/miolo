; Instalador de Miolo para Windows (Inno Setup 6). Lo compila la compilación automática:
;   iscc /DAppVersion=1.2.3 desktop\windows\miolo.iss
; Se instala para el usuario actual, sin pedir permisos de administrador. Al desinstalar se conservan los datos
; (%LOCALAPPDATA%\Miolo: sesiones, memoria, claves y modelos descargados).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8F3C2A51-6B7E-4E2B-9C1D-5A0F3E7B9D21}
AppName=Miolo
AppVersion={#AppVersion}
AppVerName=Miolo {#AppVersion}
AppPublisher=Miolo
AppPublisherURL=https://github.com/mgestal/miolo
AppSupportURL=https://github.com/mgestal/miolo/issues
DefaultDirName={localappdata}\Programs\Miolo
DefaultGroupName=Miolo
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Miolo-{#AppVersion}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=miolo.ico
UninstallDisplayIcon={app}\Miolo.exe
UninstallDisplayName=Miolo
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\Miolo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; versiones anteriores de llama.cpp (cambian los nombres de sus DLL)
Type: filesandordirs; Name: "{app}\llama"

[Icons]
Name: "{autoprograms}\Miolo"; Filename: "{app}\Miolo.exe"
Name: "{autodesktop}\Miolo"; Filename: "{app}\Miolo.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Miolo.exe"; Description: "{cm:LaunchProgram,Miolo}"; Flags: nowait postinstall skipifsilent
