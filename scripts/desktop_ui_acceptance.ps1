Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Ui {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint f, UIntPtr e);
  public struct RECT { public int Left, Top, Right, Bottom; }
  public static void Click(int x, int y) {
    SetCursorPos(x, y);
    System.Threading.Thread.Sleep(120);
    mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
    mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
  }
  public static void Esc() {
    keybd_event(0x1B, 0, 0, UIntPtr.Zero);
    keybd_event(0x1B, 0, 0x0002, UIntPtr.Zero);
  }
}
"@
$p = Get-Process -Name AFFtool | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
[Ui]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 400
$r = New-Object Ui+RECT
[Ui]::GetWindowRect($p.MainWindowHandle, [ref]$r) | Out-Null
function Shot([string]$name) {
  $rr = New-Object Ui+RECT
  [Ui]::GetWindowRect($p.MainWindowHandle, [ref]$rr) | Out-Null
  $w = $rr.Right - $rr.Left; $h = $rr.Bottom - $rr.Top
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($rr.Left, $rr.Top, 0, 0, $bmp.Size)
  New-Item -ItemType Directory -Force -Path 'evidence\ui-hotfix' | Out-Null
  $bmp.Save("evidence\ui-hotfix\$name.png", [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
}
function ClickRel([int]$x, [int]$y) { [Ui]::Click(($r.Left + $x), ($r.Top + $y)); Start-Sleep -Milliseconds 700 }
function PressEsc { [Ui]::Esc(); Start-Sleep -Milliseconds 500 }

Shot '03-before-interaction'
# Sidebar nav: Research -> AI -> Back
ClickRel 70 190; Shot '04-research'
ClickRel 70 310; Shot '05-ai-from-research'
ClickRel 70 250; Shot '06-ai-back-to-research'
# Companion open/close cycle
ClickRel 1330 42; Shot '07-companion-open-1'
ClickRel 1315 65; Shot '08-companion-close-1'
ClickRel 1330 42; Shot '09-companion-open-2'
PressEsc; Shot '10-companion-esc-close'
# Full screen AI via companion elevate
ClickRel 1330 42; ClickRel 1240 65; Shot '11-ai-fullscreen-from-companion'
Shot '12-dual-pane-check'
# Context picker toggles
ClickRel 600 570; Shot '13-context-picker-open'
PressEsc; Shot '14-context-picker-after-esc'
# Switch modes and result panel
ClickRel 520 100; Shot '15-mode-deep'
ClickRel 480 100; Shot '16-mode-chat'
ClickRel 1250 100; Shot '17-result-toggle'
ClickRel 1230 100; Shot '18-result-fullscreen'
ClickRel 1220 100; Shot '19-result-back'
# Return to business workspace
ClickRel 70 250; Shot '20-final-back'
'Ui automation finished; screenshots saved.'
