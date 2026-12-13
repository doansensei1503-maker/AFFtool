Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
[StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
public class WinCap {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
}
"@
$p = Get-Process -Name AFFtool | Where-Object { $_.MainWindowTitle -like 'AFFtool*' } | Select-Object -First 1
[WinCap]::ShowWindow($p.MainWindowHandle, 9) | Out-Null
[WinCap]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 700
$rect = New-Object RECT
[WinCap]::GetWindowRect($p.MainWindowHandle, [ref]$rect) | Out-Null
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$x = [Math]::Max($b.X, $rect.Left); $y = [Math]::Max($b.Y, $rect.Top)
$w = [Math]::Min($rect.Right, $b.Right) - $x; $h = [Math]::Min($rect.Bottom, $b.Bottom) - $y
$bmp = New-Object System.Drawing.Bitmap($w, $h)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($x, $y, 0, 0, $bmp.Size)
$bmp.Save("D:\appfilate\tool\evidence\commercial-acceptance\runtime-installed-final.png", [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
"SCREENSHOT=evidence/commercial-acceptance/runtime-installed-final.png"
