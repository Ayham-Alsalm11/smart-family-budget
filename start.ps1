# يشغّل النظام كله بأمر واحد (الخطوة 10b): ChromaDB على 8001، والخادم على 8000، والويب على 5173، كل منها في نافذة.
#
#     .\start.ps1        ثم     .\stop.ps1     لإغلاق النوافذ الثلاث
#
# لا يشغّل Ollama بنفسه بل يتحقق منه، لأنه قد يكون يعمل لبرامج أخرى. ولا يقرأ backend\.env، بل يتأكد من وجوده فقط.
# أرقام العمليات تُحفظ في backend\data\start_windows.json (غير متتبَّع في git)، ليغلق stop.ps1 ما فُتح هنا وحده.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$web = Join-Path $root 'web'
$stateFile = Join-Path $backend 'data\start_windows.json'
$site = 'http://localhost:5173'
$healthUrl = 'http://localhost:8000/health'
$waitSeconds = 120

function Stop-WithMessage([string]$message) {
    Write-Host "Stopped: $message" -ForegroundColor Red
    exit 1
}

function Test-PortInUse([int]$port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}

# ---------- الفحوص قبل فتح أي نافذة ----------

try {
    $tags = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 5
} catch {
    Stop-WithMessage "Ollama is not running. Open the Ollama app, or run 'ollama serve' in another window, then try again."
}
if (-not ($tags.models | Where-Object { $_.name -like 'bge-m3*' })) {
    Stop-WithMessage "Ollama has no bge-m3 model. Run 'ollama pull bge-m3' once, then try again."
}

if (-not (Test-Path (Join-Path $backend '.env'))) {
    Stop-WithMessage 'backend\.env is missing. Copy backend\.env.example to backend\.env and fill in GROQ_API_KEY and JWT_SECRET.'
}
if (-not (Test-Path (Join-Path $backend '.venv\Scripts\python.exe'))) {
    Stop-WithMessage 'backend\.venv is missing. Create it and install backend\requirements.txt.'
}
if (-not (Test-Path (Join-Path $web 'node_modules'))) {
    Stop-WithMessage "web\node_modules is missing. Run 'npm ci' inside the web folder."
}
foreach ($port in 8001, 8000, 5173) {
    if (Test-PortInUse $port) {
        Stop-WithMessage "port $port is already in use. If the system is already running, run .\stop.ps1 first."
    }
}

# ---------- النوافذ الثلاث ----------

$windows = @()

# وقت البدء يُحفظ مع رقم العملية، لأن Windows يعيد استعمال الأرقام، ويجب ألا يغلق stop.ps1 برنامجاً آخر أخذ الرقم.
function Open-Window([string]$title, [string]$folder, [string]$command) {
    # تبقى النافذة مفتوحة إذا توقف البرنامج (-NoExit)، فيُقرأ الخطأ
    $process = Start-Process powershell.exe -PassThru -WorkingDirectory $folder -ArgumentList @(
        '-NoProfile', '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command',
        "`$Host.UI.RawUI.WindowTitle = '$title'; $command")
    $script:windows += [pscustomobject]@{
        title = $title; id = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks
    }
    ConvertTo-Json -InputObject @($script:windows) | Set-Content -Path $stateFile -Encoding UTF8
    Write-Host "Opened: $title"
}

New-Item -ItemType Directory -Force (Split-Path $stateFile) | Out-Null
Open-Window 'Mizan - ChromaDB 8001' $backend '.\.venv\Scripts\chroma.exe run --path data\chroma --port 8001'
Open-Window 'Mizan - server 8000' $backend '.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000'
Open-Window 'Mizan - web 5173' $web 'npm.cmd run dev'

# ---------- الانتظار حتى يجيب /health وتعمل صفحة الويب ----------

Write-Host "Waiting for the server (up to $waitSeconds seconds)..."
$deadline = (Get-Date).AddSeconds($waitSeconds)
$health = $null
while ((Get-Date) -lt $deadline) {
    # نافذة أُغلقت أثناء الانتظار: لا فائدة من انتظار بقية المهلة
    foreach ($window in $windows) {
        if (-not (Get-Process -Id $window.id -ErrorAction SilentlyContinue)) {
            Stop-WithMessage "the window '$($window.title)' was closed. Run .\stop.ps1, then .\start.ps1 again."
        }
    }
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 10
        # قد يسبق الخادمُ ChromaDB في الإقلاع، فننتظر الخدمات كلها
        if ($health.status -eq 'ok' -and (Test-PortInUse 5173)) { break }
    } catch { }
    Start-Sleep -Seconds 1
}
if ($null -eq $health -or -not (Test-PortInUse 5173)) {
    Stop-WithMessage 'the server or the web page did not start. Read the error in its window, then run .\stop.ps1.'
}
if ($health.status -ne 'ok') {
    Write-Host 'Warning: /health is "degraded". The app works, but search by meaning may be unavailable.' -ForegroundColor Yellow
}
if (-not $health.groq_api_key_present) {
    Write-Host 'Warning: GROQ_API_KEY is empty in backend\.env, so the chat cannot answer.' -ForegroundColor Yellow
}

Start-Process $site
Write-Host "Ready: $site" -ForegroundColor Green
Write-Host 'To close the three windows, run:  .\stop.ps1'
