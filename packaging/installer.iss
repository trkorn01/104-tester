; 104 Tester kurulum programı (Inno Setup 6)
; Derleme: ISCC.exe /DAppVersion=0.3.0 packaging\installer.iss
; Girdi: dist\104Tester\  ·  Çıktı: dist\104Tester-Setup-<sürüm>.exe

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "104 Tester"
#define AppExe "104Tester.exe"

[Setup]
AppId={{6B0C9E1E-3F21-4C1A-9B6E-104104104104}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=104 Tester
AppPublisherURL=https://github.com/
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Yönetici yetkisi gerekmez; kullanıcı isterse tüm kullanıcılar için kurabilir
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=104Tester-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Uygulama açıkken kurulum/kaldırma kapatmasını ister
AppMutex=Global\Tester104SingleInstance
CloseApplications=yes
LicenseFile=..\LICENSE

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne kısayol oluştur"; GroupDescription: "Kısayollar:"
Name: "autostart"; Description: "Windows açılınca başlat (sistem tepsisinde)"; GroupDescription: "Başlangıç:"; Flags: unchecked

[Files]
Source: "..\dist\104Tester\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} kaldır"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "--no-browser"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#AppName} uygulamasını başlat"; Flags: nowait postinstall skipifsilent

; Ayarlar %APPDATA%\104 Tester içinde kalır; kaldırınca silinmez (yeniden kurulumda korunur).
