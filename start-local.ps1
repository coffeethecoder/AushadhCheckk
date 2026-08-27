param(
    [switch]$SkipFrontend,
    [switch]$SkipBackend,
    [switch]$SkipMl
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-ListeningPort([int]$Port) {
    return $null -ne (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

function Start-ServiceWindow([string]$Name, [string]$WorkingDirectory, [string]$Command) {
    Start-Process powershell.exe -WorkingDirectory $WorkingDirectory -ArgumentList @(
        '-NoExit',
        '-Command',
        "Write-Host '$Name'; $Command"
    ) | Out-Null
}

function Wait-ForMlReady {
    $deadline = (Get-Date).AddMinutes(3)
    do {
        try {
            $response = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8001/ready -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                $payload = $response.Content | ConvertFrom-Json
                if ($payload.status -eq 'ready' -and $payload.ocr -eq $true) {
                    Write-Host 'ML service is ready (OCR engine loaded).'
                    return
                }
            }
        } catch {
            # The child process may still be starting.
        }
    } while ((Get-Date) -lt $deadline)

    throw 'ML service did not become OCR-ready within 3 minutes. Check the ML service window for its startup error.'
}

if (-not $SkipBackend) {
    if (Test-ListeningPort 8000) {
        Write-Warning 'Port 8000 is already in use. Stop the existing process before starting the backend.'
    } else {
        $backendDir = Join-Path $root 'backend'
        $backendPython = Join-Path $backendDir '.venv\Scripts\python.exe'
        if (-not (Test-Path $backendPython)) { throw "Backend Python not found: $backendPython" }
        Start-ServiceWindow 'AushadhCheck backend :8000' $backendDir "& '$backendPython' -m alembic upgrade head; if (`$LASTEXITCODE -ne 0) { throw 'Database migration failed; backend was not started.' }; & '$backendPython' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
    }
}

if (-not $SkipMl) {
    if (Test-ListeningPort 8001) {
        Write-Host 'ML service already running on port 8001.'
    } else {
        $mlDir = Join-Path $root 'ml-service'
        $mlPython = Join-Path $mlDir '.venv\Scripts\python.exe'
        if (-not (Test-Path $mlPython)) { throw "ML Python not found: $mlPython" }
        Start-ServiceWindow 'AushadhCheck ML service :8001' $mlDir "& '$mlPython' -m uvicorn app.main:app --host 127.0.0.1 --port 8001"
    }
    Wait-ForMlReady
}

if (-not $SkipFrontend) {
    if (Test-ListeningPort 5173) {
        Write-Host 'Frontend already running on port 5173.'
    } else {
        $frontendDir = Join-Path $root 'frontend'
        Start-ServiceWindow 'AushadhCheck frontend :5173' $frontendDir 'npm run dev'
    }
}

Write-Host ''
Write-Host 'Use http://localhost:5173'
Write-Host 'Backend: http://127.0.0.1:8000/health'
Write-Host 'ML:      http://127.0.0.1:8001/health'
Write-Host ''
Write-Host 'A port warning means an existing process must be stopped; this launcher never kills it automatically.'
