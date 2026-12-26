; The installer. Compiled by packaging/build.py, which passes Version, Numbers, Source and InstalledSize.
;
; Installs for the current user, without administrator rights. For all users, start it with /ALLUSERS.
; Without windows: /VERYSILENT /SUPPRESSMSGBOXES /DIR="..." /TASKS="desktopicon,associate" /LOG="..."
; The uninstaller keeps AI components and results, unless they are ticked or /COMPONENTS /DATA are given.

#define AppId "{{3E1C6F0B-6B0B-4C43-9E0F-6C1B8E1F6A52}"
#define Repo "https://github.com/Ralkero/CleanFrame"

[Setup]
AppId={#AppId}
AppName=CleanFrame
AppVersion={#Version}
AppVerName=CleanFrame {#Version}
AppPublisher=CleanFrame contributors
AppPublisherURL={#Repo}
AppSupportURL={#Repo}/issues
AppUpdatesURL={#Repo}/releases
VersionInfoVersion={#Numbers}
VersionInfoProductTextVersion={#Version}
VersionInfoDescription=CleanFrame Setup
DefaultDirName={autopf}\CleanFrame
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=CleanFrameIsRunning
SetupMutex=CleanFrameSetup
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=CleanFrame.ico
WizardSmallImageFile=Wizard.png
UninstallDisplayIcon={app}\CleanFrame.exe
UninstallDisplayName=CleanFrame
UninstallDisplaySize={#InstalledSize}
SetupLogging=yes
#ifdef Sign
SignTool=sign
SignedUninstaller=yes
#endif

[Messages]
WelcomeLabel2=This installs [name/ver] on your computer.%n%nThe AI engine for your graphics card and the AI models are not part of it. CleanFrame offers to download them when you start it for the first time.%n%nVideos, projects and finished previews are never changed by installing or updating.

[Tasks]
Name: desktopicon; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked
Name: associate; Description: "Open &project files (.cleanframe) with CleanFrame"; GroupDescription: "Files:"

[InstallDelete]
; What an older version had and this one does not. Data is kept elsewhere.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\licenses"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "Project.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\CleanFrame"; Filename: "{app}\CleanFrame.exe"; AppUserModelID: "Ralkero.CleanFrame"; Comment: "Remove text, logos and objects from video"
Name: "{autodesktop}\CleanFrame"; Filename: "{app}\CleanFrame.exe"; AppUserModelID: "Ralkero.CleanFrame"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.cleanframe"; ValueType: string; ValueData: "CleanFrame.Project"; Flags: uninsdeletevalue uninsdeletekeyifempty; Tasks: associate
Root: HKA; Subkey: "Software\Classes\CleanFrame.Project"; ValueType: string; ValueData: "CleanFrame project"; Flags: uninsdeletekey; Tasks: associate
Root: HKA; Subkey: "Software\Classes\CleanFrame.Project\DefaultIcon"; ValueType: string; ValueData: "{app}\Project.ico"; Tasks: associate
Root: HKA; Subkey: "Software\Classes\CleanFrame.Project\shell\open\command"; ValueType: string; ValueData: """{app}\CleanFrame.exe"" ""%1"""; Tasks: associate

[Run]
Filename: "{app}\CleanFrame.exe"; Description: "Start CleanFrame"; Flags: nowait postinstall skipifsilent

[Code]
var
  ForgetComponents, ForgetData: Boolean;

function Given(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

function InitializeUninstall: Boolean;
var
  Form: TSetupForm;
  Text: TNewStaticText;
  Components, Data: TNewCheckBox;
  Go, Stop: TNewButton;
begin
  ForgetComponents := Given('/COMPONENTS');
  ForgetData := Given('/DATA');
  Result := True;
  if UninstallSilent then
    Exit;
  Form := CreateCustomForm(ScaleX(440), ScaleY(196), False, True);
  try
    Form.Caption := 'Remove CleanFrame';
    Text := TNewStaticText.Create(Form);
    Text.Parent := Form;
    Text.SetBounds(ScaleX(16), ScaleY(14), ScaleX(408), ScaleY(52));
    Text.AutoSize := False;
    Text.WordWrap := True;
    Text.Caption := 'What CleanFrame downloaded and made is kept, so that a later installation finds it again. ' +
      'Other copies of CleanFrame on this computer may use it too. Your videos and project files are never deleted.';
    Components := TNewCheckBox.Create(Form);
    Components.Parent := Form;
    Components.SetBounds(ScaleX(16), ScaleY(76), ScaleX(408), ScaleY(20));
    Components.Caption := 'Also delete the AI engines and &models';
    Data := TNewCheckBox.Create(Form);
    Data.Parent := Form;
    Data.SetBounds(ScaleX(16), ScaleY(102), ScaleX(408), ScaleY(20));
    Data.Caption := 'Also delete finished &previews, settings and logs';
    Go := TNewButton.Create(Form);
    Go.Parent := Form;
    Go.SetBounds(ScaleX(246), ScaleY(154), ScaleX(86), ScaleY(26));
    Go.Caption := '&Remove';
    Go.ModalResult := mrOk;
    Stop := TNewButton.Create(Form);
    Stop.Parent := Form;
    Stop.SetBounds(ScaleX(340), ScaleY(154), ScaleX(86), ScaleY(26));
    Stop.Caption := 'Cancel';
    Stop.ModalResult := mrCancel;
    Stop.Cancel := True;
    Form.ActiveControl := Stop;
    Result := Form.ShowModal = mrOk;
    ForgetComponents := Components.Checked;
    ForgetData := Data.Checked;
  finally
    Form.Free;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Options: String;
  Code: Integer;
begin
  if Step <> usUninstall then
    Exit;
  Options := '';
  if ForgetComponents then
    Options := Options + ' --components';
  if ForgetData then
    Options := Options + ' --data';
  if Options <> '' then
    if not Exec(ExpandConstant('{app}\CleanFrameWorker.exe'), 'forget' + Options, '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Log('CleanFrameWorker.exe could not be started: ' + SysErrorMessage(Code));
end;
