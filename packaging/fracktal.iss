; Inno Setup script for the Fracktal Windows beta installer.
; Build after PyInstaller created ..\dist\fracktal.exe and after
; scripts/write_iss_version.py generated packaging\version.iss:
;   python scripts/write_iss_version.py
;   ISCC.exe packaging\fracktal.iss
; Output: packaging\output\Fracktal-Setup-<display version>.exe

#include "version.iss"

#define MyAppName "Fracktal"
#define MyAppPublisher "Larity Labs"
#define MyAppURL "https://github.com/LarityLabs/FRACKTAL"
#define MyAppExeName "fracktal.exe"
#define MyAppTagline "Infinite projects. Finite context."

[Setup]
AppId={{7E6B2A9C-4D3F-4A61-9F0B-3C2D8E5A1F44}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}
VersionInfoVersion={#MyAppFileVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} - {#MyAppTagline}
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppFileVersion}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=output
OutputBaseFilename=Fracktal-Setup-{#MyAppVersion}
LicenseFile=LICENSE.txt
SetupIconFile=..\branding\fracktal-icon.ico
WizardImageFile=..\packaging\fracktal-wizard.bmp
WizardSmallImageFile=..\packaging\fracktal-wizard-small.bmp
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} (a Larity Labs product)
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "addtopath"; Description: "Add Fracktal to my &PATH (lets agents and terminals run `fracktal`)"; GroupDescription: "Integration:"

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\NOTICE"; DestDir: "{app}"; DestName: "NOTICE.txt"; Flags: ignoreversion
Source: "..\docs\beta\quickstart.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\install_windows.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\troubleshooting.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\known_limitations.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\backup_recovery.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\agent_compatibility.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\beta\branding.md"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName} - Agent setup wizard"; Filename: "{app}\{#MyAppExeName}"; Parameters: "onboard"; Comment: "Set up a project and connect your AI agent with Fracktal"
Name: "{group}\{#MyAppName} Desktop"; Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"; Comment: "Open Fracktal Desktop"
Name: "{group}\{#MyAppName} Diagnostics"; Filename: "{app}\{#MyAppExeName}"; Parameters: "diagnostics"; Comment: "Check the Fracktal installation"
Name: "{group}\{#MyAppName} Quick Start"; Filename: "{app}\docs\quickstart.md"; Comment: "Fracktal quick-start guide"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"; Comment: "Open Fracktal Desktop"; Tasks: desktopicon

[Registry]
; Add the install directory to the per-user PATH when the task is selected.
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Check: NeedsAddPath('{app}') and IsTaskSelected('addtopath')

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "diagnostics"; Description: "Run Fracktal diagnostics after install"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"; Description: "Open Fracktal Desktop"; Flags: nowait postinstall skipifsilent unchecked

[Code]
function NeedsAddPath(Param: string): boolean;
var
  OrigPath: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
  begin
    Result := true;
    exit;
  end;
  Result := Pos(';' + ExpandConstant(Param) + ';', ';' + OrigPath + ';') = 0;
end;
