; Inno Setup script — packages one PyInstaller build of TranPose Studio into a
; standard Windows installer (Start Menu shortcuts, optional desktop
; shortcut, entry in "Apps & Features", clean uninstaller).
;
; Built automatically by BUILD.bat, once per edition:
;   ISCC.exe /DEdition=Lite installer.iss
;   ISCC.exe /DEdition=Pro  installer.iss
; With no /DEdition it builds Lite. Lite and Pro have their own AppId, so
; both can be installed side by side.

#ifndef Edition
  #define Edition "Lite"
#endif
#if Edition != "Lite" && Edition != "Pro"
  #error Edition must be Lite or Pro
#endif

#define MyAppName "TranPose Studio " + Edition
#define MyAppVersion "1.1.0"
#define MyAppExeName MyAppName + ".exe"
#define MyManual "TranPose_Studio_" + Edition + "_Manual.pdf"

[Setup]
#if Edition == "Pro"
AppId={{AAF3A6DC-0353-4390-B3F5-AB0F2A71CCB6}
#else
AppId={{4DC664B6-59B5-4FD4-85A4-0B373A0D9214}
#endif
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Soumyadip Mitra
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=TranPoseStudio-{#Edition}-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
#if FileExists(AddBackslash(SourcePath) + "app\assets\icon_" + LowerCase(Edition) + ".ico")
SetupIconFile=app\assets\icon_{#LowerCase(Edition)}.ico
#else
SetupIconFile=app\assets\icon.ico
#endif
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
; Pulls in everything PyInstaller produced (the exe plus its _internal
; folder: ffmpeg, the Whisper model, the user manual, licences and all libraries).
Source: "dist\{#Edition}\{#MyAppName}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} user manual"; Filename: "{app}\_internal\docs\{#MyManual}"; Check: ManualInstalled
Name: "{group}\Third-party licences"; Filename: "{app}\_internal\docs\THIRD_PARTY_NOTICES.md"; Check: NoticesInstalled
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
function ManualInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\_internal\docs\{#MyManual}'));
end;

function NoticesInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\_internal\docs\THIRD_PARTY_NOTICES.md'));
end;
