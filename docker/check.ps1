$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
function Assert-Exit { if ($LASTEXITCODE -ne 0) { throw 'Проверка завершилась ошибкой' } }
docker compose config --quiet
Assert-Exit
docker compose ps -a
Assert-Exit
docker compose exec -T db psql -U medaudit -d medaudit -v ON_ERROR_STOP=1 -c 'SELECT current_database(), version();'
Assert-Exit
docker compose exec -T db psql -U medaudit -d medaudit -v ON_ERROR_STOP=1 -c 'SELECT count(*) AS runs FROM analysis_runs; SELECT count(*) AS sources FROM clinical_guidelines; SELECT count(*) AS published_versions FROM clinical_rule_sets; SELECT count(*) AS drafts FROM clinical_rule_drafts;'
Assert-Exit
docker compose exec -T web curl -fsS http://localhost/health
Assert-Exit
docker compose exec -T analyzer python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/live',timeout=5).read().decode())"
Assert-Exit
docker compose exec -T analyzer python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health',timeout=5).read().decode())"
Assert-Exit
docker compose exec -T worker php artisan queue:monitor database:default --max=100
Assert-Exit
Write-Host 'Проверены БД, интерфейс и готовность модели. analysis_ready=false означает отсутствие утверждённых действующих правил.'
