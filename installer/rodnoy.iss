; Built by build.ps1, which passes Version and Build (the folder with rodnoy.exe and uv.exe).
[Setup]
AppId={{6C0B5B0E-4C8E-4F0B-9B7B-3E6C1C7A52D1}
AppName=rodnoy
AppVersion={#Version}
AppPublisher=live-miracles
AppPublisherURL=https://github.com/live-miracles/rodnoy
; Per user, so neither installing nor updating asks for an administrator.
PrivilegesRequired=lowest
; Programs started by the installer would inherit this guard, which keeps uv from following its own
; links to Python. It only protects installers that run as an administrator.
RedirectionGuard=no
DefaultDirName={localappdata}\Programs\rodnoy
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile=..\src\rodnoy\rodnoy.ico
UninstallDisplayIcon={app}\rodnoy.exe
OutputDir={#Build}
OutputBaseFilename=rodnoy-setup-{#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[InstallDelete]
; Files an update no longer has.
Type: filesandordirs; Name: "{app}\src"

[Files]
Source: "{#Build}\rodnoy.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Build}\uv.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\src\*"; DestDir: "{app}\src"; Excludes: "__pycache__"; Flags: ignoreversion recursesubdirs
Source: "..\piper\pyproject.toml"; DestDir: "{app}\piper"; Flags: ignoreversion
Source: "..\piper\uv.lock"; DestDir: "{app}\piper"; Flags: ignoreversion
Source: "..\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\uv.lock"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\.python-version"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "uv-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\rodnoy"; Filename: "{app}\rodnoy.exe"; AppUserModelID: "rodnoy"

[Run]
Filename: "{app}\rodnoy.exe"; Description: "Start rodnoy"; Flags: nowait postinstall skipifsilent
; An update installs silently, and then the app opens again.
Filename: "{app}\rodnoy.exe"; Flags: nowait; Check: IsUpdate

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
const
  { Held by the running app: see single_instance.py. }
  Running = 'rodnoy';

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|no}') = 'yes';
end;

{ An update starts while rodnoy is still closing, so it waits; otherwise the Operator is asked. }
function IsClosed: Boolean;
var
  Tenths: Integer;
begin
  for Tenths := 1 to 300 do
  begin
    if not CheckForMutexes(Running) then
      Break;
    if not IsUpdate then
    begin
      if SuppressibleMsgBox('Close rodnoy first, then click OK.', mbError, MB_OKCANCEL,
          IDCANCEL) = IDCANCEL then
        Break;
    end;
    Sleep(100);
  end;
  Result := not CheckForMutexes(Running);
end;

function InitializeSetup: Boolean;
begin
  Result := IsClosed;
end;

function InitializeUninstall: Boolean;
begin
  Result := IsClosed;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  if Step <> usPostUninstall then
    Exit;
  Data := ExpandConstant('{localappdata}\rodnoy');
  if not DirExists(Data) then
    Exit;
  { The settings and the Term list stay either way. }
  if SuppressibleMsgBox('Also delete the downloaded models and Voices, about 5 GB? ' +
      'Your settings and Term list are kept.', mbConfirmation, MB_YESNO, IDNO) = IDYES then
  begin
    DelTree(Data + '\env', True, True, True);
    DelTree(Data + '\python', True, True, True);
    DelTree(Data + '\cache', True, True, True);
    DelTree(Data + '\cache-piper', True, True, True);
    DelTree(Data + '\parts', True, True, True);
    DelTree(Data + '\voices', True, True, True);
  end;
end;
