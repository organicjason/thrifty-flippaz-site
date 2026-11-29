# Thrifty Flippaz - DeepSeek worker setup for Jay's Windows laptop.
# Run by double-clicking setup-deepseek.bat (same folder). Safe to run again: it skips what's done.
#
# What it sets up (all in your user account, nothing system-wide changed):
#   - Git, Node, Python, VS Code (via winget, only if missing)
#   - Claude Code, run on DeepSeek through the "DeepSeek Agent" shortcut only
#     (your normal Claude stays on Claude - the DeepSeek settings live in the shortcut, not globally)
#   - Cline extension for VS Code (optional extra)
#   - Browser Use (Python) + a separate "DeepSeek Chrome" profile it can drive
#   - The repo cloned to %USERPROFILE%\thrifty-flippaz-site
#   - "DeepSeek Marketplace" shortcut + a daily scheduled task: lists up to 8 items a day,
#     3-10 minutes apart, never restricted designs.
# Your DeepSeek key is asked once (hidden) and saved to your Windows user env as DEEPSEEK_API_KEY.

$ErrorActionPreference = 'Stop'
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Has($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function RefreshPath { $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') }

$U     = $env:USERPROFILE
$HOMEW = Join-Path $U 'tf-deepseek'
$REPO  = Join-Path $U 'thrifty-flippaz-site'
$PROF  = Join-Path $env:LOCALAPPDATA 'DeepSeekChrome'
$DESK  = [Environment]::GetFolderPath('Desktop')
New-Item -ItemType Directory -Force $HOMEW | Out-Null

Step '1/7 Installing Git, Node, Python, VS Code (skipping what you already have)'
if (-not (Has winget)) { throw 'winget missing. Install "App Installer" from the Microsoft Store, then run this again.' }
$pkgs = [ordered]@{ git = 'Git.Git'; node = 'OpenJS.NodeJS.LTS'; py = 'Python.Python.3.12'; code = 'Microsoft.VisualStudioCode' }
foreach ($k in $pkgs.Keys) {
  if (Has $k) { Write-Host "  $k ok" } else {
    Write-Host "  installing $($pkgs[$k])"
    winget install -e --id $pkgs[$k] --accept-source-agreements --accept-package-agreements --silent | Out-Host
  }
}
RefreshPath
$npmBin = Join-Path $env:APPDATA 'npm'
if ($env:Path -notlike "*$npmBin*") { $env:Path += ";$npmBin" }

Step '2/7 DeepSeek key'
$key = [Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','User')
if (-not $key) {
  Write-Host '  Get it at https://platform.deepseek.com/api_keys'
  $s = Read-Host '  Paste your DeepSeek API key (hidden), then Enter' -AsSecureString
  $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)).Trim()
  [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $key, 'User')
}
$env:DEEPSEEK_API_KEY = $key
try {
  $ids = (Invoke-RestMethod 'https://api.deepseek.com/models' -Headers @{ Authorization = "Bearer $key" }).data.id
} catch { throw "DeepSeek rejected the key ($($_.Exception.Message)). Delete it with:  [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY',`$null,'User')  and run again." }
$MODEL = @('deepseek-flash','deepseek-v4-flash','deepseek-chat') | Where-Object { $ids -contains $_ } | Select-Object -First 1
if (-not $MODEL) { $MODEL = $ids[0] }
[Environment]::SetEnvironmentVariable('TF_DS_MODEL', $MODEL, 'User'); $env:TF_DS_MODEL = $MODEL
Write-Host "  key works - model: $MODEL"

Step '3/7 Claude Code (DeepSeek-powered via shortcut)'
if (-not (Has claude)) { npm install -g @anthropic-ai/claude-code | Out-Host }
@"
@echo off
rem Claude Code running on DeepSeek. Only this window uses DeepSeek.
set ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
set ANTHROPIC_AUTH_TOKEN=%DEEPSEEK_API_KEY%
set ANTHROPIC_MODEL=%TF_DS_MODEL%
set ANTHROPIC_SMALL_FAST_MODEL=%TF_DS_MODEL%
set API_TIMEOUT_MS=600000
set CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
cd /d "$REPO"
git pull --ff-only
claude %*
"@ | Set-Content -Encoding ASCII (Join-Path $HOMEW 'deepseek-agent.cmd')

Step '4/7 Cline for VS Code (optional extra)'
if (Has code) { code --install-extension saoudrizwan.claude-dev --force | Out-Null; Write-Host '  installed' } else { Write-Host '  VS Code not on PATH yet - skipped' }

Step '5/7 Repo'
if (-not (Test-Path (Join-Path $REPO '.git'))) {
  Write-Host '  cloning (a GitHub sign-in window may open - sign in as organicjason)'
  git clone https://github.com/organicjason/thrifty-flippaz-site $REPO | Out-Host
} else { git -C $REPO pull --ff-only | Out-Host }

Step '6/7 Browser Use + DeepSeek Chrome'
py -m pip install --user --upgrade browser-use | Out-Host
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) { throw 'Chrome not found.' }
[Environment]::SetEnvironmentVariable('TF_CHROME', $chrome, 'User'); $env:TF_CHROME = $chrome
Copy-Item -Force (Join-Path $PSScriptRoot 'marketplace.py') (Join-Path $HOMEW 'marketplace.py')
@"
@echo off
cd /d "$HOMEW"
py marketplace.py %*
pause
"@ | Set-Content -Encoding ASCII (Join-Path $HOMEW 'deepseek-marketplace.cmd')

$sh = New-Object -ComObject WScript.Shell
function Shortcut($name, $target, $arguments, $dir) {
  $l = $sh.CreateShortcut((Join-Path $DESK "$name.lnk")); $l.TargetPath = $target; $l.Arguments = $arguments; $l.WorkingDirectory = $dir; $l.Save()
}
Shortcut 'DeepSeek Chrome' $chrome "--remote-debugging-port=9222 --user-data-dir=`"$PROF`" https://www.facebook.com/marketplace/you/selling" $HOMEW
Shortcut 'DeepSeek Agent' (Join-Path $HOMEW 'deepseek-agent.cmd') '' $REPO
Shortcut 'DeepSeek Marketplace' (Join-Path $HOMEW 'deepseek-marketplace.cmd') '' $HOMEW

Step '7/7 Daily Marketplace run (Task Scheduler, 11:37 am, only while you are logged in)'
$act = New-ScheduledTaskAction -Execute 'py' -Argument "`"$HOMEW\marketplace.py`" --scheduled" -WorkingDirectory $HOMEW
$trg = New-ScheduledTaskTrigger -Daily -At '11:37'
$set = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName 'TF DeepSeek Marketplace' -Action $act -Trigger $trg -Settings $set -Force | Out-Null

Write-Host "`nALL SET." -ForegroundColor Green
Write-Host 'Last step (once): double-click "DeepSeek Chrome" on your desktop and log in to Facebook (Jay Sunshine) and eBay.'
Write-Host 'Then double-click "DeepSeek Marketplace" to watch the first run.'
Read-Host 'Press Enter to close'
