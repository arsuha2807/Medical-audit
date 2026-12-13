@echo off
setlocal
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 goto failed
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0docker\init-env.ps1"
if errorlevel 1 goto failed
docker compose config --quiet
if errorlevel 1 goto failed
docker compose build migrate model-setup
if errorlevel 1 goto failed
docker compose up -d --no-deps --no-recreate --wait --wait-timeout 120 db
if errorlevel 1 goto failed
docker compose run --rm --no-deps permissions psql -tAc "SELECT 1"
if errorlevel 1 goto database_failed
docker compose run --rm --no-deps model-setup
if errorlevel 1 goto failed
docker compose stop worker web analyzer knowledge
if errorlevel 1 goto failed
docker compose run --rm --no-deps migrate
if errorlevel 1 goto failed
docker compose run --rm --no-deps permissions
if errorlevel 1 goto failed
docker compose up -d --no-deps --wait --wait-timeout 300 analyzer web
if errorlevel 1 goto failed
docker compose up -d --no-deps worker knowledge
if errorlevel 1 goto failed
echo MedAudit HTTP address:
for /f "delims=" %%p in ('docker compose port web 80') do echo http://%%p
docker compose ps
exit /b 0
:database_failed
echo PostgreSQL credentials do not match. Restore the original .env. Volumes were not removed.
:failed
echo Startup stopped. Check the error above. Existing data and secrets must be preserved.
exit /b 1
