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
# App Hub (D:\timetable-intelligence-platform) restarts the old app. Point it to the new folder.
$hubRoots = @('D:\timetable-intelligence-platform\hub_core', 'D:\timetable-intelligence-platform\hub_data') | Where-Object { Test-Path $_ }
if ($hubRoots) {
  $hubFiles = Get-ChildItem $hubRoots -Recurse -File -Include *.py,*.json,*.yaml,*.yml,*.ini,*.toml,*.txt,*.bat,*.cmd -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\(backups?|[^\\]*backup[^\\]*|__pycache__|tests?)\\' } |
    Where-Object { Select-String -LiteralPath $_.FullName -Pattern 'play_with_document_v5' -Quiet }
  foreach ($f in $hubFiles) {
    Copy-Item -LiteralPath $f.FullName -Destination ($f.FullName + '.before-sashova') -Force
    $text = [IO.File]::ReadAllText($f.FullName)
    $text = [regex]::Replace($text, '(D:[\\/]+)play_with_document_v5', '${1}sashova')
    [IO.File]::WriteAllText($f.FullName, $text)
    Ok "App Hub now points to D:\sashova in $($f.FullName)"
  }
  $hubDb = Get-ChildItem $hubRoots -Recurse -File -Include *.db,*.sqlite,*.sqlite3 -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch 'backup' -and (Select-String -LiteralPath $_.FullName -Pattern 'play_with_document_v5' -Quiet) }
  foreach ($d in $hubDb) { Warn "App Hub database $($d.FullName) still mentions the old folder. Change the Next Topper Studio entry in App Hub to D:\sashova\launch_studio.bat" }
  $hubProcs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'app_hub' }
  if ($hubProcs) { Warn 'Restart App Hub (or restart the PC) so it uses the new folder.' }
}
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'play_with_document' -and $_.ProcessId -ne $PID } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch { } }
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
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'play_with_document' -and $_.ProcessId -ne $PID } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch { } }
    Start-Sleep -Seconds 2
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
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 5; if ($h.ok -and $h.app -eq 'Sashova') { $up = $true } } catch { }
}
if ($up) {
  Ok "Sashova $($h.version) is running: http://localhost:$Port"
  Start-Process "http://localhost:$Port"
} else {
  $other = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($other) { Warn "Another program is using port $Port (PID $($other.OwningProcess)). It may be the old app started by App Hub. Stop it with STOP_PORT_3462.bat and run this script again." }
  else { Warn "Sashova did not answer yet. Check $Target\logs\server.log for the error." }
}
Write-Host ''
Write-Host 'Done.' -ForegroundColor Cyan
