; Piquet's Windows installer (Inno Setup 6, free: https://jrsoftware.org/isdl.php). Build it on Windows with
;   tools\windows\build-installer.ps1 [repository URL]
; which passes the repository as /DRepo. The installer holds no copy of Piquet: it runs setup-piquet.ps1, which gets
; Python and Git with winget when they are missing, clones Piquet into %LOCALAPPDATA%\Piquet\watch so it updates as
; any git copy does, installs pywebview and pystray, and makes the Start menu and desktop shortcuts. It is unsigned,
; so SmartScreen warns on first open: More info, Run anyway.
#ifndef Repo
  #error Build with /DRepo=https://github.com/you/piquet.git (build-installer.ps1 does it)
#endif

[Setup]
AppId={{6C1E2B7A-4F0D-4E2A-9A3B-5D1C0E7A9F21}
AppName=Piquet
AppVersion=1.0
AppPublisher=Piquet
DefaultDirName={localappdata}\Programs\Piquet
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\build
OutputBaseFilename=Piquet-Setup
SetupIconFile=piquet.ico
UninstallDisplayIcon={app}\piquet.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "setup-piquet.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "piquet.ico"; DestDir: "{app}"; Flags: ignoreversion

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-piquet.ps1"" -Repo ""{#Repo}"" -Icon ""{app}\piquet.ico"""; StatusMsg: "Getting Python, Git and Piquet (a few minutes the first time)..."; Flags: waituntilterminated
Filename: "{userprograms}\Piquet.lnk"; Description: "Open Piquet"; Flags: postinstall shellexec nowait skipifsilent skipifdoesntexist

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-piquet.ps1"" -Remove"; RunOnceId: "PiquetShortcuts"; Flags: runhidden waituntilterminated
