; The Windows installer. Run by build.ps1, which passes AppVersion.
; Tests can pass DataArgs, so that the uninstaller deletes a test folder instead of the
; user's own data.

#ifndef AppVersion
  #error Run build.ps1 instead of compiling this file directly
#endif
#ifndef DataArgs
  #define DataArgs ""
#endif
; Windows wants numbers only: 1.5.0 and not 1.5.0-beta.1
#define Numbers (Pos("-", AppVersion) ? Copy(AppVersion, 1, Pos("-", AppVersion) - 1) : AppVersion)

[Setup]
; Never change this ID. It is how a new version finds and replaces the old one.
AppId={{3D297664-4411-4F5D-8E5D-A036969843FF}
AppName=Kurakani
AppVersion={#AppVersion}
AppVerName=Kurakani {#AppVersion}
AppPublisher=diwashleo
AppPublisherURL=https://github.com/diwashleo/kurakani
AppSupportURL=https://github.com/diwashleo/kurakani
AppUpdatesURL=https://github.com/diwashleo/kurakani/releases/latest
VersionInfoVersion={#Numbers}
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Kurakani
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=..\build\kurakani.ico
UninstallDisplayIcon={app}\Kurakani.exe
UninstallDisplayName=Kurakani
OutputDir=..\dist
OutputBaseFilename=KurakaniSetup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: desktopicon; Description: "Create a &desktop shortcut"; Flags: unchecked

[InstallDelete]
; Otherwise files that a new version no longer has would stay.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Kurakani\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Kurakani"; Filename: "{app}\Kurakani.exe"
Name: "{autodesktop}\Kurakani"; Filename: "{app}\Kurakani.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Kurakani.exe"; Description: "Launch Kurakani"; Flags: postinstall nowait skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ApprovedKey = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run';
  EventModifyState = 2;
  QuitSeconds = 20;

function OpenEvent(Access: LongWord; Inherit: BOOL; Name: String): THandle;
  external 'OpenEventW@kernel32.dll stdcall';
function SetEvent(Event: THandle): BOOL;
  external 'SetEvent@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

// These names are in kurakani\desktop.py too.
function IsRunning: Boolean;
begin
  Result := CheckForMutexes('Local\KurakaniDictation' + GetEnv('KURAKANI_TEST_COPY'));
end;

// Asks Kurakani to quit, so that it can finish a dictation. Ends it if it does not.
procedure CloseKurakani;
var
  Event: THandle;
  I, ResultCode: Integer;
begin
  if not IsRunning then
    Exit;
  Event := OpenEvent(
    EventModifyState, False, 'Local\KurakaniQuit' + GetEnv('KURAKANI_TEST_COPY'));
  if Event <> 0 then
  begin
    Log('Asking Kurakani to quit');
    SetEvent(Event);
    CloseHandle(Event);
    for I := 1 to QuitSeconds * 10 do
    begin
      if not IsRunning then
        Break;
      Sleep(100);
    end;
  end;
  if IsRunning then
  begin
    Log('Kurakani did not quit, ending it');
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Kurakani.exe', '', SW_HIDE,
      ewWaitUntilTerminated, ResultCode);
  end;
  Sleep(500);  // until Windows lets go of the files
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  CloseKurakani;
  // A copy that was started from the source code may still be there.
  while IsRunning do
    if SuppressibleMsgBox(
      'Kurakani is still running. Right-click its icon in the system tray and choose ' +
      'Quit. Then click Retry.', mbError, MB_RETRYCANCEL, IDCANCEL) = IDCANCEL then
    begin
      Result := 'Kurakani is still running. Quit it, then start the installer again.';
      Exit;
    end;
end;

procedure RemoveLoginEntry;
var
  Command: String;
begin
  // Not if it starts another copy, such as one from the source code.
  if RegQueryStringValue(HKEY_CURRENT_USER, RunKey, 'Kurakani', Command) and
    (Pos(Lowercase(ExpandConstant('{app}\Kurakani.exe')), Lowercase(Command)) > 0) then
  begin
    RegDeleteValue(HKEY_CURRENT_USER, RunKey, 'Kurakani');
    RegDeleteValue(HKEY_CURRENT_USER, ApprovedKey, 'Kurakani');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep <> usUninstall then
    Exit;
  CloseKurakani;
  RemoveLoginEntry;
  if SuppressibleMsgBox(
    'Do you also want to delete your Kurakani settings, the saved keys, the logs ' +
    'and the downloaded speech models?' + #13#10#13#10 +
    'Choose No to keep them for a later installation.',
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    if not Exec(ExpandConstant('{app}\Kurakani.exe'), '--delete-user-data {#DataArgs}',
      '', SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
      SuppressibleMsgBox(
        'Some of your Kurakani data could not be deleted. It is in ' +
        ExpandConstant('{localappdata}\kurakani') + '.', mbError, MB_OK, IDOK);
  end;
end;
