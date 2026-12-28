; Builds dist\AmazingRace-Setup.exe from dist\AmazingRace:
;   iscc /DAppVersion=0.1.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
; Never change AppId: Windows uses it to find the installed version when a new one is installed.
AppId={{7B0F6C52-3E0B-4C0E-9C55-2F6B0A9D41E7}
AppName=The Amazing Race
AppVersion={#AppVersion}
AppPublisher=Maayan Cohen and Talya Elmaliah
AppPublisherURL=https://github.com/maayancohen-coder/amazing-race-rc
; only for this user: no administrator password
PrivilegesRequired=lowest
DefaultDirName={autopf}\AmazingRace
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=app.ico
UninstallDisplayIcon={app}\AmazingRace.exe
OutputDir=..\dist
OutputBaseFilename=AmazingRace-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[InstallDelete]
; files of an older version must not stay next to the new ones
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\AmazingRace\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\The Amazing Race"; Filename: "{app}\AmazingRace.exe"
Name: "{autodesktop}\The Amazing Race"; Filename: "{app}\AmazingRace.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AmazingRace.exe"; Description: "Start The Amazing Race"; Flags: nowait postinstall skipifsilent
