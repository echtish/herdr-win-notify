# Show or remove a herdr-win-notify toast.
# Called from WSL as: powershell.exe -File toast.ps1 <base64 UTF-8 JSON>
#
# JSON fields:
#   mode            "show" | "remove"
#   tag, group      toast identity; a new toast with the same tag replaces the old one
#   title, body, attribution   text lines (show)
#   launch          URI opened when the toast is clicked (show)
#   silent          true to suppress the toast sound (show)
#   skip_if_terminal_foreground  true to skip when Windows Terminal is the foreground window (show)
param([Parameter(Mandatory = $true)][string]$Payload)

$ErrorActionPreference = 'Stop'
$p = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Payload)) | ConvertFrom-Json

# Use the "herdr" identity registered by the install-handler action; fall back
# to Windows PowerShell's built-in identity if it has not been installed.
$appId = 'Herdr.WinNotify'
if (-not (Test-Path "HKCU:\Software\Classes\AppUserModelId\$appId")) {
    $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
}

[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]

if ($p.mode -eq 'remove') {
    [Windows.UI.Notifications.ToastNotificationManager]::History.Remove($p.tag, $p.group, $appId)
    exit 0
}

if ($p.skip_if_terminal_foreground) {
    Add-Type -Namespace HerdrWinNotify -Name Win32 -MemberDefinition @'
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
'@
    $fgPid = [uint32]0
    [void][HerdrWinNotify.Win32]::GetWindowThreadProcessId([HerdrWinNotify.Win32]::GetForegroundWindow(), [ref]$fgPid)
    $fg = Get-Process -Id $fgPid -ErrorAction SilentlyContinue
    if ($fg -and $fg.ProcessName -eq 'WindowsTerminal') {
        'skipped: Windows Terminal is in the foreground'
        exit 0
    }
}

function Esc([string]$s) { [Security.SecurityElement]::Escape($s) }

$lines = "<text>$(Esc $p.title)</text>"
if ($p.body) { $lines += "<text>$(Esc $p.body)</text>" }
if ($p.attribution) { $lines += "<text placement=`"attribution`">$(Esc $p.attribution)</text>" }
$audio = if ($p.silent) { '<audio silent="true"/>' } else { '' }

$xml = @"
<toast activationType="protocol" launch="$(Esc $p.launch)">
  <visual><binding template="ToastGeneric">$lines</binding></visual>
  $audio
</toast>
"@

$doc = [Windows.Data.Xml.Dom.XmlDocument]::new()
$doc.LoadXml($xml)
$toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
$toast.Tag = $p.tag
$toast.Group = $p.group
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
'shown'
