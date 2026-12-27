# Installs what build.py made, opens it from the Start menu, uses it, closes it and removes it. For a computer that is thrown
# away afterwards, as GitHub's are: it uses the real Start menu, and the real place GPU Lab keeps its data.
$ErrorActionPreference = 'Stop'
$setup = (Resolve-Path dist/GPU-Lab-Windows.exe).Path
$app = Join-Path $env:LOCALAPPDATA 'Programs\GPU Lab'
$quiet = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
$looks = New-Item -ItemType Directory -Force looks
$links = 'Programs', 'Desktop' | ForEach-Object { Join-Path ([Environment]::GetFolderPath($_)) 'GPU Lab.lnk' }
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

function Picture($name) {
    $all = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $image = New-Object System.Drawing.Bitmap $all.Width, $all.Height
    [System.Drawing.Graphics]::FromImage($image).CopyFromScreen(0, 0, 0, 0, $image.Size)
    $image.Save((Join-Path $looks $name))
}
function Check($what, $true_) { if ($true_) { "ok: $what" } else { Picture 'failed.png'; throw "No: $what" } }

# What a person sees first, looked at and left
$seen = Start-Process $setup -PassThru
Start-Sleep 6; Picture 'setup.png'
Get-Process | Where-Object { $_.Path -like '*GPU-Lab-Windows*' } | Stop-Process -Force

$ran = Start-Process $setup ($quiet + '/TASKS=desktop', "/LOG=$looks\setup.log") -Wait -PassThru
Check "setup ends well ($($ran.ExitCode))" ($ran.ExitCode -eq 0)
Check 'it is in the Start menu and on the Desktop' (-not ($links | Where-Object { -not (Test-Path $_) }))
$before = (Get-ChildItem $app -Recurse -File).Count

Start-Process $links[0]
curl.exe --silent --show-error --fail --retry 40 --retry-delay 1 --retry-connrefused --output NUL http://127.0.0.1:8710/api/state
Check 'the lab answers' ($LASTEXITCODE -eq 0)
$tools = curl.exe --silent --show-error -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8710/api/mcp/practice/look
Check 'its practice shop starts' ("$tools" -like '*find_products*')
function Middle { # how light the middle of the screen is: the window is dark until its page is drawn
    $dot = New-Object System.Drawing.Bitmap 1, 1
    $all = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    [System.Drawing.Graphics]::FromImage($dot).CopyFromScreen($all.Width / 2, $all.Height / 2, 0, 0, $dot.Size)
    $dot.GetPixel(0, 0).GetBrightness()
}
foreach ($try in 1..60) { if ((Middle) -gt 0.7) { break }; Start-Sleep 1 }
"its page took $try s more to show"
Check 'its page shows' ((Middle) -gt 0.7)
Picture 'open.png'
$open = Get-Process 'GPU Lab'
Check "it runs under its own name ($($open.MainWindowTitle))" ($open.MainWindowTitle -eq 'GPU Lab' -and $open.Path -like "$app*")

$again = Start-Process $setup $quiet -Wait -PassThru
Check "setup won't touch it while it's open ($($again.ExitCode))" ($again.ExitCode -ne 0 -and -not $open.HasExited)
$null = $open.CloseMainWindow()
Check 'it closes' ($open.WaitForExit(30000))

$again = Start-Process $setup $quiet -Wait -PassThru
Check "it installs over itself ($($again.ExitCode))" ($again.ExitCode -eq 0)
Check 'and holds the same files' ((Get-ChildItem $app -Recurse -File).Count -eq $before)

Start-Process (Join-Path $app 'unins000.exe') $quiet -Wait
foreach ($try in 1..30) { if (-not (Test-Path $app)) { break }; Start-Sleep 1 }
if (Test-Path $app) { Get-ChildItem $app -Recurse -File | Select-Object -First 20 -ExpandProperty FullName }
Check 'removing it leaves nothing' (-not (Test-Path $app) -and -not ($links | Where-Object { Test-Path $_ }))
Check 'except what a person did in it' (Test-Path (Join-Path $HOME '.gpulab'))
