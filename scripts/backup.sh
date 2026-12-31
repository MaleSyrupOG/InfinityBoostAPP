#!/bin/sh
# A copy of what cannot be made again: every database, the ones of the copies for clients too, and the files that people sent.
#
#   sudo sh scripts/backup.sh        every night, and before each update (README.md)
#
# Each copy is a folder with its hour in BACKUP_DIR, only for its owner. It has that name once all of it has been read back, and only then
# are the ones of more than BACKUP_DAYS days deleted: a copy that fails deletes none. The monitoring says when there is no good one of today.
set -eu
umask 077
cd "$(dirname "$0")/.."
days=${BACKUP_DAYS:-30}

new='' good=''
trap 'rm -rf "$new"; [ "$good" ] || echo "The copy was NOT made, and no other was deleted" >&2' EXIT
trap 'exit 1' HUP INT TERM  # so that the line of above runs too
fail() { echo "$*" >&2; exit 1; }
in_db() { docker compose exec -T db "$@"; }
with_uploads() { program=$1; shift; docker compose run --rm --no-deps -T --entrypoint "$program" backend "$@" < /dev/null; }

folder=${BACKUP_DIR:-/var/backups/infinityboost}
mkdir -p "$folder"
folder=$(cd "$folder" && pwd -P)
case "$folder/" in "$(pwd -P)"/*) fail "$folder is inside the repository, and it could be published with it" ;; esac
chmod 700 "$folder"
# What is left of a copy that was cut, as when the server goes off. It has everything of everybody, and nothing else takes it away
find "$folder" -mindepth 1 -maxdepth 1 -type d -name '.new.*' -mtime +0 -exec rm -rf {} +
new=$(mktemp -d "$folder/.new.XXXXXX")

databases=$(in_db psql -U postgres -Atc "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'" < /dev/null)
for name in wow_pos $(echo "$databases" | grep -vx wow_pos); do
    in_db pg_dump -U postgres -Fc "$name" < /dev/null > "$new/$name.dump"
    in_db pg_restore -f /dev/null < "$new/$name.dump"  # it reads all of it, so one that was cut fails here
    in_db pg_restore -l < "$new/$name.dump" | grep -q 'TABLE DATA public alembic_version' && continue
    [ "$name" != wow_pos ] || fail "The database wow_pos has no tables"
    echo "The database $name has no tables yet, and is copied so" >&2  # whitelabel/cli.sh create stopped half way
done

# The users of the copies for clients, with their passwords as PostgreSQL keeps them. Ours are made with .env
in_db pg_dumpall -U postgres --roles-only < /dev/null > "$new/users.all"
grep -q 'database cluster dump complete' "$new/users.all" || fail "The users of the database could not be read"
grep -vE 'ROLE (postgres|app_user)[ ;]' "$new/users.all" > "$new/users.sql"
rm "$new/users.all"

# tar ends with 1 if a file changed or went away while it was read. What it wrote is read below, whatever it was
with_uploads tar -C /app/uploads --exclude=./.last-copy -czf - . > "$new/uploads.tar.gz" || [ $? -eq 1 ]
image=$(docker inspect -f '{{.Config.Image}}' "$(docker compose ps -q db)")
# Of the copies for clients whose database is in this server: the volumes that Docker has can be of another one (local/server_check.py)
for name in $(echo "$databases" | sed -n 's/_db$//p'); do
    volume=generated_${name}_uploads  # tenant_uploads in whitelabel/lib/common.sh
    docker volume ls -q | grep -qx "$volume" || continue
    docker run --rm --network none -v "$volume:/from:ro" "$image" tar -C /from -czf - . < /dev/null > "$new/$volume.tar.gz" || [ $? -eq 1 ]
done
for files in "$new"/*.tar.gz; do
    tar -tzf "$files" > /dev/null || fail "$(basename "$files") cannot be read"
done

sync
name=$(date -u +%Y-%m-%dT%H%M%SZ)
mv "$new" "$folder/$name"
good=yes
find "$folder" -mindepth 1 -maxdepth 1 -type d -name '????-??-??T??????Z' -mtime +"$days" -exec rm -rf {} +
echo "Copied and read back: $folder/$name ($(du -sh "$folder/$name" | cut -f1))"
with_uploads sh -c 'date +%s > /app/uploads/.last-copy' || fail "The copy is good, but the monitoring could not be told: it will say that there is none"
