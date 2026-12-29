# يغلق النوافذ التي فتحها start.ps1 وحدها، مع البرامج التي تعمل داخلها (الخطوة 10b). لا يلمس Ollama ولا المتصفح.
#
# لا تُغلق العملية إلا إذا طابق رقمها ووقت بدئها ما سجّله start.ps1: قد يكون Windows أعطى الرقم لبرنامج آخر.
$ErrorActionPreference = 'Stop'
$stateFile = Join-Path $PSScriptRoot 'backend\data\start_windows.json'

if (-not (Test-Path $stateFile)) {
    Write-Host 'Nothing to close: start.ps1 has not opened any window.'
    exit 0
}

$failed = $false
$windows = Get-Content -Path $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($window in $windows) {
    $process = Get-Process -Id $window.id -ErrorAction SilentlyContinue
    if ($null -eq $process -or $process.StartTime.ToUniversalTime().Ticks -ne $window.started) {
        Write-Host "Already closed: $($window.title)"
        continue
    }
    # /T يغلق أيضاً البرامج التي بدأت من النافذة (chroma وpython وnode)
    & taskkill.exe /PID $window.id /T /F | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Closed: $($window.title)"
    } else {
        Write-Host "Could not close: $($window.title). Close its window by hand." -ForegroundColor Red
        $failed = $true
    }
}

if ($failed) { exit 1 }
Remove-Item $stateFile
