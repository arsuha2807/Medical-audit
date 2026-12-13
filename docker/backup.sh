#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
if [ "$#" -ne 1 ]; then echo "Usage: sh docker/backup.sh /secure/path/backup-directory" >&2; exit 2; fi
mkdir -p "$1"
out=$(cd "$1" && pwd)
if [ -e "$out/database.dump" ] || [ -e "$out/documents.tar" ] || [ -e "$out/guidelines.tar" ] || [ -e "$out/models.tar" ]; then
    echo "Choose a new backup directory." >&2; exit 1
fi
# Stop admission, worker and any running import before using this script. It does not stop or restart services automatically.
if docker compose ps --status running --services | grep -Eq '^(web|worker|knowledge)$'; then
    echo 'Stop web, worker and knowledge before backup.' >&2; exit 1
fi
docker compose exec -T db pg_dump -U medaudit -d medaudit -Fc > "$out/database.dump.part"
docker compose run --rm --no-deps -T --entrypoint tar web -C /var/www/html/storage/app/private -cf - . > "$out/documents.tar.part"
docker compose run --rm --no-deps -T --entrypoint tar knowledge -C /var/lib/medaudit/guidelines -cf - . > "$out/guidelines.tar.part"
docker compose run --rm --no-deps -T --entrypoint tar model-setup -C /models -cf - . > "$out/models.tar.part"
for name in database.dump documents.tar guidelines.tar models.tar; do mv "$out/$name.part" "$out/$name"; done
(cd "$out" && sha256sum database.dump documents.tar guidelines.tar models.tar > SHA256SUMS)
echo 'Backup written. Store .env separately and test restore in an isolated project.'
