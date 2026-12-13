#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker info >/dev/null
if [ ! -f .env ]; then
    project=${COMPOSE_PROJECT_NAME:-medical-audit}
    if [ -n "$(docker volume ls -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.volume=postgres_data)" ]; then
        echo 'Existing PostgreSQL volume found. Restore the original .env.' >&2
        exit 1
    fi
    umask 077
    {
        printf 'APP_KEY=base64:%s\n' "$(openssl rand -base64 32)"
        for key in DB_PASSWORD WEB_DB_PASSWORD ANALYZER_DB_PASSWORD KNOWLEDGE_DB_PASSWORD PYTHON_API_TOKEN; do
            printf '%s=%s\n' "$key" "$(openssl rand -base64 32)"
        done
        printf 'APP_URL=http://localhost:18081\nWEB_PORT=18081\nBIND_ADDRESS=127.0.0.1\n'
    } > .env
fi
for key in APP_KEY DB_PASSWORD WEB_DB_PASSWORD ANALYZER_DB_PASSWORD KNOWLEDGE_DB_PASSWORD PYTHON_API_TOKEN; do
    grep -Eq "^${key}=.+$" .env || { echo "Missing $key. Restore original .env." >&2; exit 1; }
done
for key in INITIAL_DOCTOR_PASSWORD INITIAL_CHIEF_PASSWORD INITIAL_ADMIN_PASSWORD; do
    if ! grep -q "^$key=" .env; then
        printf '\n%s=%s\n' "$key" "$(openssl rand -base64 32)" >> .env
    fi
done
docker compose config --quiet
docker compose build migrate model-setup
docker compose up -d --no-deps --no-recreate --wait --wait-timeout 120 db
docker compose run --rm --no-deps permissions psql -tAc 'SELECT 1'
docker compose run --rm --no-deps model-setup
docker compose stop worker web analyzer knowledge
docker compose run --rm --no-deps migrate
docker compose run --rm --no-deps permissions
docker compose up -d --no-deps --wait --wait-timeout 300 analyzer web
docker compose up -d --no-deps worker knowledge
printf 'MedAudit HTTP address: http://%s\n' "$(docker compose port web 80)"
docker compose ps
