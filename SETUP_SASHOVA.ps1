# Sashova - one-time setup on Windows.
# Downloads Sashova from GitHub into D:\sashova, installs it, removes the old
# play_with_document folders (only after you type DELETE), sets it to start
# when you log in, starts it and opens it in your browser.
#
# Run in PowerShell (as Administrator):
#   Set-ExecutionPolicy -Scope Process Bypass -Force
#   & .\SETUP_SASHOVA.ps1

$ErrorActionPreference = 'Stop'
$Target     = 'D:\sashova'
$Port       = 3462
$ZipUrl     = 'https://github.com/sagarkerhalkar/Play-with-Document/archive/refs/heads/main.zip'
$OldFolders = @('D:\play_with_document_v4', 'D:\play_with_document_v5', 'D:\play_with_document_v6')
$OldTask    = 'NextTopperStudio_Autoboot'
$NewTask    = 'Sashova_Autoboot'

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Ok($text)   { Write-Host "   $text" -ForegroundColor Green }
function Warn($text) { Write-Host "   $text" -ForegroundColor Yellow }

# ---------------------------------------------------------------- 1
Step '1/6  Stopping the old app'
$old = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'play_with_document|launch_studio' -and $_.ProcessId -ne $PID }
foreach ($p in $old) { try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop; Ok "Stopped $($p.Name) (PID $($p.ProcessId))" } catch { } }
Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
  try { Stop-Process -Id $_.OwningProcess -Force -ErrorAction Stop; Ok "Freed port $Port (PID $($_.OwningProcess))" } catch { }
}
if (Get-ScheduledTask -TaskName $OldTask -ErrorAction SilentlyContinue) {
  Unregister-ScheduledTask -TaskName $OldTask -Confirm:$false
  Ok "Removed old startup task $OldTask"
}
Start-Sleep -Seconds 2

# ---------------------------------------------------------------- 2
Step "2/6  Downloading Sashova into $Target"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$zip = Join-Path $env:TEMP 'sashova_download.zip'
$tmp = Join-Path $env:TEMP 'sashova_download'
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Invoke-WebRequest -Uri $ZipUrl -OutFile $zip -UseBasicParsing
Expand-Archive -Path $zip -DestinationPath $tmp -Force
$src = Get-ChildItem $tmp -Directory | Select-Object -First 1
if (-not (Test-Path (Join-Path $src.FullName 'server.py'))) { throw 'The download does not contain server.py. Make sure Sashova is merged into the main branch on GitHub.' }
New-Item -ItemType Directory -Force -Path $Target | Out-Null
Copy-Item -Path (Join-Path $src.FullName '*') -Destination $Target -Recurse -Force
Remove-Item $zip -Force; Remove-Item $tmp -Recurse -Force
Ok "Files copied to $Target"

# ---------------------------------------------------------------- 3
Step '3/6  Installing (this can take a few minutes the first time)'
Push-Location $Target
cmd.exe /c "INSTALL_WINDOWS.bat < nul"
$installCode = $LASTEXITCODE
Pop-Location
if ($installCode -ne 0 -or -not (Test-Path (Join-Path $Target '.venv\Scripts\python.exe'))) {
  throw 'Installation failed. Scroll up to see the error, fix it, then run this script again.'
}
$envFile = Join-Path $Target '.env'
if (Test-Path $envFile) {
  (Get-Content $envFile) -replace '^SITE_NAME=.*', 'SITE_NAME=Sashova' -replace '^COMPANY_NAME=.*', 'COMPANY_NAME=Sashova' | Set-Content $envFile -Encoding UTF8
}
Ok 'Installed'

# ---------------------------------------------------------------- 4
Step '4/6  Removing the old play_with_document folders'
$existing = $OldFolders | Where-Object { Test-Path $_ }
if (-not $existing) {
  Ok 'No old folders found.'
} else {
  Write-Host '   These folders will be PERMANENTLY deleted:' -ForegroundColor Yellow
  $existing | ForEach-Object { Write-Host "     $_" -ForegroundColor Yellow }
  $answer = Read-Host '   Type DELETE to delete them, or press Enter to keep them'
  if ($answer -ceq 'DELETE') {
    foreach ($f in $existing) {
      try { Remove-Item -LiteralPath $f -Recurse -Force -ErrorAction Stop; Ok "Deleted $f" }
      catch { Warn "Could not fully delete $f (a file is in use). Restart the PC and delete it by hand." }
    }
  } else {
    Warn 'Kept the old folders.'
  }
}

# ---------------------------------------------------------------- 5
Step '5/6  Starting Sashova automatically when you log in'
$action   = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$Target\launch_studio.bat`"" -WorkingDirectory $Target
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $NewTask -Action $action -Trigger $trigger -Settings $settings -Description 'Starts Sashova on port 3462' -Force | Out-Null
Ok "Startup task $NewTask created"
try { Set-NetFirewallRule -DisplayName 'Next Topper Studio 3462' -NewDisplayName 'Sashova 3462' -ErrorAction Stop; Ok 'Renamed firewall rule to Sashova 3462' } catch { }

# ---------------------------------------------------------------- 6
Step '6/6  Starting Sashova'
Start-Process -FilePath 'cmd.exe' -ArgumentList "/c `"$Target\launch_studio.bat`"" -WorkingDirectory $Target -WindowStyle Minimized
$up = $false
for ($i = 0; $i -lt 60 -and -not $up; $i++) {
  Start-Sleep -Seconds 2
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 5; if ($h.ok) { $up = $true } } catch { }
}
if ($up) {
  Ok "Sashova $($h.version) is running: http://localhost:$Port"
  Start-Process "http://localhost:$Port"
} else {
  Warn "Sashova did not answer yet. Check $Target\logs\server.log for the error."
}
Write-Host ''
Write-Host 'Done.' -ForegroundColor Cyan
