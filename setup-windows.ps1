param(
    [switch]$SkipMl
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Assert-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name is required. Install it and run this script again."
    }
}

Assert-Command 'py'
Assert-Command 'node'
Assert-Command 'npm'

$python = (Get-Command py).Source
$pythonVersion = & $python -3.12 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'
if ($LASTEXITCODE -ne 0 -or $pythonVersion -ne '3.12') {
    throw 'Python 3.12 is required. Install it from https://www.python.org/downloads/windows/'
}

function Ensure-EnvFile([string]$Path, [string]$ExamplePath) {
    if (-not (Test-Path $Path)) {
        Copy-Item $ExamplePath $Path
        Write-Host "Created $Path"
    } else {
        Write-Host "$Path already exists; leaving it unchanged."
    }
}

Ensure-EnvFile (Join-Path $root '.env') (Join-Path $root '.env.example')
Ensure-EnvFile (Join-Path $root 'backend\.env') (Join-Path $root 'backend\.env.example')

function Ensure-JwtSecret([string]$Path) {
    $content = Get-Content $Path -Raw
    if ($content -match '(?m)^JWT_SECRET=(replace-me-with-at-least-32-bytes-of-random|)$') {
        $secret = & $python -3.12 -c 'import secrets; print(secrets.token_urlsafe(48))'
        $content = [regex]::Replace($content, '(?m)^JWT_SECRET=.*$', "JWT_SECRET=$secret", 1)
        Set-Content -Path $Path -Value $content -Encoding utf8
        Write-Host "Generated a local JWT secret in $Path"
    }
}

Ensure-JwtSecret (Join-Path $root '.env')
Ensure-JwtSecret (Join-Path $root 'backend\.env')

Push-Location (Join-Path $root 'frontend')
try { npm ci --no-audit --no-fund } finally { Pop-Location }

function Install-PythonService([string]$Service) {
    $serviceDir = Join-Path $root $Service
    $venvDir = Join-Path $serviceDir '.venv'
    if (-not (Test-Path (Join-Path $venvDir 'Scripts\python.exe'))) {
        & $python -3.12 -m venv $venvDir
    }
    $venvPython = Join-Path $venvDir 'Scripts\python.exe'
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r (Join-Path $serviceDir 'requirements.txt')
    & $venvPython -m pip install -r (Join-Path $serviceDir 'requirements-dev.txt')
}

Install-PythonService 'backend'
if (-not $SkipMl) {
    Write-Host 'Installing ML dependencies; this can take several minutes and multiple GB.'
    Install-PythonService 'ml-service'
}

Write-Host ''
Write-Host 'Setup complete.'
Write-Host 'If you use Docker Postgres, run: docker compose up -d postgres redis'
Write-Host 'Then run: powershell -ExecutionPolicy Bypass -File .\start-local.ps1'
Write-Host 'Open: http://localhost:5173'
