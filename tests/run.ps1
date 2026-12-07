$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
Push-Location $taskRoot
try {
    $env:PYTHONUTF8 = '1'
    $taskResults = Join-Path $taskRoot '.cache\testing'
    New-Item -ItemType Directory -Path $taskResults -Force | Out-Null
    $taskExitCode = 0
    & "$taskRoot\.venv\Scripts\python.exe" -m pytest -p no:cacheprovider --basetemp "$taskResults\pytest" --junitxml "$taskResults\python-results.xml"
    if ($LASTEXITCODE -ne 0) { $taskExitCode = 1 }
    Push-Location "$taskRoot\backend-laravel\backend-laravel"
    try {
        php vendor/bin/phpunit --no-progress --log-junit "$taskResults\laravel-results.xml"
        if ($LASTEXITCODE -ne 0) { $taskExitCode = 1 }
        npm run build
        if ($LASTEXITCODE -ne 0) { $taskExitCode = 1 }
    } finally { Pop-Location }
    exit $taskExitCode
} finally { Pop-Location }
