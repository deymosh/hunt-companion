; The installer of a release, compiled by installer\build.ps1. Per user: no admin rights are asked for (only
; winget asks, to install OBS Studio). The folder is fixed because an upgrade empties parts of it.
; Silent options of our own, used by the app's updates and by CI:
;   /TOOLS=0   leave ffmpeg, OBS, the wiki data and the start with Windows alone
;   /OPEN=1    open the app afterwards, and the watcher if it was running
#define AppName "Hunt Companion"
#define Exe "Hunt Companion.exe"

[Setup]
AppId={{6F0C5C7E-2C0B-4C0E-9B57-3D0B7B0E4A18}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
AppPublisherURL=https://github.com/deymosh/hunt-companion
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=HuntCompanion-Setup
SetupIconFile={#Stage}\assets\icon.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; PrepareToInstall stops the app itself: it lives in the tray, where Windows can't ask it to close
CloseApplications=no

[Messages]
ConfirmUninstall=Remove %1? Your clips, settings and match history stay on this PC.

[Tasks]
Name: "obs"; Description: "Set up OBS Studio, installing it if it's missing: game, Discord and mic on separate tracks"
Name: "desktop"; Description: "Desktop shortcut (Ctrl+Alt+H opens it)"

[InstallDelete]
; files an older version had and this one doesn't
Type: filesandordirs; Name: "{app}\hunt_companion"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Stage}\scripts\stop_app.ps1"; Flags: dontcopy

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#Exe}"; Parameters: "-m hunt_companion app"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; AppUserModelID: "HuntCompanion.App"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#Exe}"; Parameters: "-m hunt_companion app"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; AppUserModelID: "HuntCompanion.App"; HotKey: "ctrl+alt+h"; Tasks: desktop

[Registry]
; written by the app for its notifications
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\HuntCompanion.App"; Flags: dontcreatekey uninsdeletekey

[Run]
Filename: "{app}\{#Exe}"; Parameters: "-m hunt_companion app"; WorkingDir: "{app}"; Description: "Open Hunt Companion"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\stop_app.ps1"" -App ""{app}"""; Flags: runhidden; RunOnceId: "StopApp"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\hunt_companion"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\tools"
Type: files; Name: "{userstartup}\{#AppName}.lnk"

[Code]
var
  WatcherWasOn: Boolean;

function PowerShell(const Args: String; Show: Integer; var Code: Integer): Boolean;
begin
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass ' + Args, '', Show, ewWaitUntilTerminated, Code);
end;

{ Files in use can't be replaced. A copy run from a checkout is stopped too: only one app runs at a time. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  ExtractTemporaryFile('stop_app.ps1');
  if PowerShell('-File "' + ExpandConstant('{tmp}\stop_app.ps1') + '" -App "' + ExpandConstant('{app}') + '" -Any', SW_HIDE, Code) then
    WatcherWasOn := Code = 10;
end;

procedure SetUpTools;
var
  Args: String;
  Code: Integer;
begin
  WizardForm.StatusLabel.Caption := 'Getting ffmpeg and the rest, in a window of its own. This can take a few minutes...';
  Args := '-File "' + ExpandConstant('{app}\scripts\setup.ps1') + '"';
  if not WizardIsTaskSelected('obs') then
    Args := Args + ' -NoObs';
  if not PowerShell(Args, SW_SHOWNORMAL, Code) or (Code <> 0) then
    SuppressibleMsgBox('Hunt Companion is installed, but ffmpeg or OBS could not be set up. Run this installer again to retry.'
      + #13#10#13#10 + 'What happened is in ' + ExpandConstant('{localappdata}\HuntCompanion\logs\setup.log'),
      mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and (ExpandConstant('{param:TOOLS|1}') = '1') then
    SetUpTools;
  if (CurStep = ssDone) and (ExpandConstant('{param:OPEN|0}') = '1') then
  begin
    if WatcherWasOn then
      Exec(ExpandConstant('{app}\{#Exe}'), '-m hunt_companion watcher', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, Code);
    Exec(ExpandConstant('{app}\{#Exe}'), '-m hunt_companion app', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;
