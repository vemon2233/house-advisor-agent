# 好居智检Agent —— PPT 演示手机窗一键启动
# 用途：讲 PPT 时在屏幕右侧常驻一个手机比例的"纯浏览器窗口"（应用模式：无地址栏、
#       无标签页、无开发者工具），加载本机 127.0.0.1:8000 的手机版页面，并自动置顶。
# 入口：双击 demo_phone_window.bat，或桌面「好居智检Agent 演示手机窗」快捷方式。
#
# 可调参数（按需改这里）：
#   $ScreenIndex —— 窗口放在哪块屏：0=主屏（默认）；接投影仪扩展屏后可改 1
#   $WindowW/H   —— 手机窗尺寸（逻辑像素；390x844 ≈ iPhone 14）
#   $WantTopmost —— 是否自动置顶（True=左侧翻 PPT 不会盖住右侧手机窗；
#                   运行后也可用 PowerToys 快捷键 Win+Ctrl+T 手动切换）
#   $Url         —— 演示页面地址（默认本机后端）

$ErrorActionPreference = 'Stop'

$ScreenIndex = 0
$WindowW     = 390
$WindowH     = 844
$WantTopmost = $true
$Url         = 'http://127.0.0.1:8000/'
$PageTitle   = '好居智检Agent'   # 应用模式窗口标题 = 页面 title，置顶兜底定位用

Add-Type -AssemblyName System.Windows.Forms

# DPI 感知：缩放屏（如 150%）上逻辑/物理像素不一致，精确摆位必须用物理像素。
# Chrome 对 --window-position/--window-size 的 DPI 解释不可靠，故 CLI 参数只当初值，
# 窗口出现后用 SetWindowPos 以物理像素强制摆到精确位置。
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace Native -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[Native.Dpi]::SetProcessDPIAware() | Out-Null
$g = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero)
$Scale = $g.DpiX / 96.0
$g.Dispose()
if ($Scale -lt 1.0) { $Scale = 1.0 }

# 项目根 = 本脚本所在 demo/ 的上一级（04_program），后端从那里起
$Root = Split-Path -Parent $PSScriptRoot

function Fail([string]$msg) {
    [System.Windows.Forms.MessageBox]::Show($msg, '演示手机窗', 'OK', 'Warning') | Out-Null
    exit 1
}

# ---- 1. 浏览器：优先 Chrome（应用模式窗口最干净），没有则退回 Edge ----
$Chrome = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
$Edge   = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$Edge2  = "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
if (Test-Path $Chrome)      { $Browser = $Chrome; $ProcName = 'chrome' }
elseif (Test-Path $Edge)    { $Browser = $Edge;   $ProcName = 'msedge' }
elseif (Test-Path $Edge2)   { $Browser = $Edge2;  $ProcName = 'msedge' }
else { Fail '未找到 Chrome 或 Edge，请先安装其中之一。' }

# ---- 2. 后端：健康检查；没起就自动拉起开发服务器（最小化控制台，演讲完可在任务栏关掉）----
$Health = $Url + 'api/health'
$Up = $false
try {
    $r = Invoke-WebRequest -Uri $Health -TimeoutSec 2 -UseBasicParsing
    $Up = ($r.StatusCode -eq 200)
} catch { }

if (-not $Up) {
    $Py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path $Py)) { $Py = 'python' }
    Start-Process -FilePath $Py -ArgumentList '-m','uvicorn','api.app:app','--port','8000' `
        -WorkingDirectory $Root -WindowStyle Minimized | Out-Null
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        try {
            $r = Invoke-WebRequest -Uri $Health -TimeoutSec 2 -UseBasicParsing
            $Up = ($r.StatusCode -eq 200)
        } catch { }
        if ($Up) { break }
    }
    if (-not $Up) { Fail ("后端 30 秒内未就绪（" + $Url + "）。请手动确认后重试：在 04_program 目录运行 python -m uvicorn api.app:app --port 8000") }
}

# ---- 3. 屏幕：手机窗贴屏幕右侧、竖直居中（物理像素；高度不够自动缩到屏高）----
$Screens = [System.Windows.Forms.Screen]::AllScreens
if ($ScreenIndex -ge $Screens.Count) { $ScreenIndex = 0 }
$wa = $Screens[$ScreenIndex].WorkingArea                 # 物理像素
$WPh = [int]($WindowW * $Scale)                          # 手机尺寸放大到物理像素
$HPh = [int]($WindowH * $Scale)
if ($HPh -gt $wa.Height - 12) { $HPh = $wa.Height - 12 }
$XPh = $wa.Right - $WPh - 12
$YPh = $wa.Top + [int](($wa.Height - $HPh) / 2)

# ---- 4. 启动应用模式窗口：独立配置目录（不碰主浏览器）+ iPhone UA + 初始尺寸位置 ----
$Profile = Join-Path $env:LOCALAPPDATA 'HouseAdvisorDemoBrowserProfile'
$UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
$Xl = [int]($XPh / $Scale); $Yl = [int]($YPh / $Scale)   # CLI 初值用逻辑像素（接近即可，随后校正）
$ArgLine = '--user-data-dir="{0}" --app="{1}" --user-agent="{2}" --window-size={3},{4} --window-position={5},{6} --no-first-run --no-default-browser-check --hide-crash-restore-bubble' -f `
    $Profile, $Url, $UA, $WindowW, $WindowH, $Xl, $Yl
$proc = Start-Process -FilePath $Browser -ArgumentList $ArgLine -PassThru

# ---- 5. 精确摆位 + 置顶：拿到窗口句柄后按物理像素贴右缘、竖直居中；$WantTopmost 时同时设 HWND_TOPMOST ----
Add-Type -Namespace Native -Name Win32 -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndAfter, int X, int Y, int cx, int cy, uint uFlags);
'@
$after = [IntPtr](-1); $zflags = 0                                   # TOPMOST
if (-not $WantTopmost) { $after = [IntPtr]::Zero; $zflags = 0x4 }    # SWP_NOZORDER：不置顶只摆位
$h = [IntPtr]::Zero
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 250
    $proc.Refresh()
    if ($proc.HasExited) { break }
    if ($proc.MainWindowHandle -ne 0) { $h = $proc.MainWindowHandle; break }
}
if ($h -eq [IntPtr]::Zero) {
    # 重复启动时新窗口由常驻进程代开、启动器进程即退，按窗口标题兜底找句柄
    $w = Get-Process -Name $ProcName -ErrorAction SilentlyContinue |
         Where-Object { $_.MainWindowTitle -eq $PageTitle } | Select-Object -First 1
    if ($w) { $h = $w.MainWindowHandle }
}
if ($h -ne [IntPtr]::Zero) {
    [Native.Win32]::SetWindowPos($h, $after, $XPh, $YPh, $WPh, $HPh, $zflags) | Out-Null
}
