; Inno Setup script - builds Setup.exe.
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=1.0.0 packaging\installer.iss
; Does not require administrator rights; installs into the user's own folder.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{7C4E2A51-3B8D-4F2E-9A61-5D0C8E1F3B27}
AppName=Meeting Copilot
AppVersion={#AppVersion}
AppPublisher=Meeting Copilot
DefaultDirName={localappdata}\Programs\Meeting Copilot
DefaultGroupName=Meeting Copilot
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MeetingCopilot-Setup-{#AppVersion}
SetupIconFile=..\app\assets\icon.ico
UninstallDisplayIcon={app}\MeetingCopilot.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
; Upgrading: a newer Setup.exe installs over the old version (same AppId, same folder, one entry in
; Installed apps). A running copy is closed first; user data and settings are kept.
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Remove the previous version's program files before copying the new ones, so no stale library
; from an older version is left behind. User data lives elsewhere and is not touched.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\MeetingCopilot\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.tr.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Meeting Copilot"; Filename: "{app}\MeetingCopilot.exe"
Name: "{group}\Meeting Copilot README"; Filename: "{app}\README.md"
Name: "{group}\Meeting Copilot README (Turkish)"; Filename: "{app}\README.tr.md"
Name: "{group}\Uninstall Meeting Copilot"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Meeting Copilot"; Filename: "{app}\MeetingCopilot.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MeetingCopilot.exe"; Description: "{cm:LaunchProgram,Meeting Copilot}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM MeetingCopilot.exe /F"; Flags: runhidden; RunOnceId: "KillApp"

[Code]
{ During uninstall, after the user has confirmed: ask which personal data should also be deleted.
  Meeting Copilot shows the checklist itself (MeetingCopilot.exe --uninstall-dialog). Nothing is
  deleted unless the user selects it. Skipped for silent uninstalls. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  Exe: String;
begin
  if (CurUninstallStep = usUninstall) and not UninstallSilent() then
  begin
    Exe := ExpandConstant('{app}\MeetingCopilot.exe');
    if FileExists(Exe) then
    begin
      { Close a running copy first so its files (e.g. the log) are not locked }
      Exec(ExpandConstant('{cmd}'), '/C taskkill /IM MeetingCopilot.exe /F', '', SW_HIDE,
           ewWaitUntilTerminated, ResultCode);
      Exec(Exe, '--uninstall-dialog', '', SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode);
    end;
  end;
end;
