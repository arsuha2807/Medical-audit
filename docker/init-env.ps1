$ErrorActionPreference = 'Stop'
function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    [Convert]::ToBase64String($bytes)
}
$initialKeys = @('INITIAL_DOCTOR_PASSWORD','INITIAL_CHIEF_PASSWORD','INITIAL_ADMIN_PASSWORD')
if (Test-Path '.env') {
    $existing = Get-Content '.env' -Raw
    foreach ($name in @('APP_KEY','DB_PASSWORD','PYTHON_API_TOKEN','WEB_DB_PASSWORD','ANALYZER_DB_PASSWORD','KNOWLEDGE_DB_PASSWORD')) {
        if ($existing -notmatch ('(?m)^'+$name+'=.+$')) { throw "Missing $name in .env. Restore the original configuration." }
    }
    foreach ($key in $initialKeys) {
        if ($existing -notmatch ('(?m)^'+$key+'=')) {
            [System.IO.File]::AppendAllText((Join-Path (Get-Location) '.env'), [Environment]::NewLine + "$key=$(New-Secret)" + [Environment]::NewLine)
        }
    }
    exit 0
}
$project = $env:COMPOSE_PROJECT_NAME
if (-not $project) { $project = 'medical-audit' }
$volumes = docker volume ls -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.volume=postgres_data"
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Docker volumes.' }
if ($volumes) { throw 'Existing PostgreSQL volume found. Restore the original .env before starting.' }
$lines = @(
    "APP_KEY=base64:$(New-Secret)"
    "DB_PASSWORD=$(New-Secret)"
    "WEB_DB_PASSWORD=$(New-Secret)"
    "ANALYZER_DB_PASSWORD=$(New-Secret)"
    "KNOWLEDGE_DB_PASSWORD=$(New-Secret)"
    "PYTHON_API_TOKEN=$(New-Secret)"
    'APP_URL=http://localhost:18081'
    'BIND_ADDRESS=127.0.0.1'
    'WEB_PORT=18081'
)
foreach ($key in $initialKeys) { $lines += "$key=$(New-Secret)" }
[System.IO.File]::WriteAllLines((Join-Path (Get-Location) '.env'), $lines, [System.Text.Encoding]::ASCII)
