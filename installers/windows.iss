; GPU Lab's setup program, made by build.py with Inno Setup (https://jrsoftware.org/isinfo.php).
; It installs for the person who runs it, so it never asks for an administrator.

[Setup]
AppId={{6D0F0C0B-5C0E-4B52-9C1C-3E0E5A0B7A61}
AppName=GPU Lab
AppVersion={#Version}
AppVerName=GPU Lab {#Version}
AppPublisher=Recking Ball Research
AppPublisherURL=https://github.com/ReckingBallResearch/gpu_lab
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\GPU Lab
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=GPULabApp
WizardStyle=modern
SetupIconFile={#Icon}
WizardSmallImageFile={#Picture}
UninstallDisplayIcon={app}\GPU Lab.exe
Compression=lzma2/max
SolidCompression=yes
OutputBaseFilename=GPU-Lab-Windows

[Tasks]
Name: desktop; Description: "Put GPU Lab on the Desktop as well as in the Start menu"; Flags: unchecked

[InstallDelete]
; The version before this one, and only where GPU Lab really is
Type: filesandordirs; Name: "{app}\Lib"; Check: Before
Type: filesandordirs; Name: "{app}\DLLs"; Check: Before

[Files]
Source: "{#Tree}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\GPU Lab"; Filename: "{app}\GPU Lab.exe"
Name: "{autodesktop}\GPU Lab"; Filename: "{app}\GPU Lab.exe"; Tasks: desktop

[Run]
Filename: "{app}\GPU Lab.exe"; Description: "Open GPU Lab"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function Before: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\GPU Lab.exe'));
end;

function InitializeSetup: Boolean;
var
  Found: String;
begin
  Result := True;
  if not (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\' + WebView, 'pv', Found) or
          RegQueryStringValue(HKCU, 'Software\' + WebView, 'pv', Found)) then
    SuppressibleMsgBox('GPU Lab shows its window with Microsoft Edge WebView2, which this computer doesn''t seem to have. ' +
      'Windows 11 comes with it. If GPU Lab doesn''t open, get it from:' + #13#10#13#10 +
      'https://developer.microsoft.com/microsoft-edge/webview2', mbInformation, MB_OK, IDOK);
end;
