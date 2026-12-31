#!/bin/sh
# Brings back a copy of scripts/backup.sh, into a place that has nothing: a new server, or this one without its volumes (README.md).
#
#   sudo sh scripts/restore.sh /var/backups/infinityboost/2026-12-31T030000Z
#
# It reads the whole copy before it writes anything, and writes over nothing. Afterwards, `docker compose up -d --build --wait` starts the app.
set -eu
umask 077
good=''
trap '[ "$good" ] || echo "The copy was NOT brought back" >&2' EXIT
fail() { echo "$*" >&2; exit 1; }
[ $# -eq 1 ] || fail "Say which copy: scripts/restore.sh /var/backups/infinityboost/<its hour>"
[ -f "$1/wow_pos.dump" ] && [ -f "$1/uploads.tar.gz" ] && [ -f "$1/users.sql" ] || fail "$1 is not a copy of scripts/backup.sh"
copy=$(cd "$1" && pwd -P)
cd "$(dirname "$0")/.."

in_db() { docker compose exec -T db "$@"; }
with_uploads() { program=$1; shift; docker compose run --rm --no-deps -T --user root --entrypoint "$program" backend "$@"; }

docker compose build db backend
docker compose up -d --wait db

for dump in "$copy"/*.dump; do in_db pg_restore -f /dev/null < "$dump" || fail "$dump cannot be read"; done
for files in "$copy"/*.tar.gz; do tar -tzf "$files" > /dev/null || fail "$files cannot be read"; done

tables=$(in_db psql -U postgres -d wow_pos -Atc "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'" < /dev/null)
[ "$tables" = 0 ] || fail "This server has a database already. README.md says how to go back to a copy"
there=$(with_uploads find /app/uploads -type f ! -name .last-copy < /dev/null)
[ -z "$there" ] || fail "This server has files already. README.md says how to go back to a copy"
image=$(docker inspect -f '{{.Config.Image}}' "$(docker compose ps -q db)")
for volume in $(docker volume ls -q | grep '^generated_.*_uploads$'); do  # of the copies for clients: they stay when the ones of Compose go
    [ -f "$copy/$volume.tar.gz" ] || continue
    there=$(docker run --rm --network none -v "$volume:/there:ro" "$image" find /there -type f < /dev/null)
    [ -z "$there" ] || fail "The volume $volume has files already. README.md says how to go back to a copy"
done

in_db psql -q -U postgres -v ON_ERROR_STOP=1 -f - < "$copy/users.sql"
in_db pg_restore -U postgres -d wow_pos --exit-on-error --single-transaction < "$copy/wow_pos.dump"
with_uploads tar -C /app/uploads -xzf - < "$copy/uploads.tar.gz"

# The copies for clients. Their .env is made again by whitelabel/cli.sh update, with the same passwords
for dump in "$copy"/*.dump; do
    name=$(basename "$dump" .dump)
    [ "$name" = wow_pos ] && continue
    in_db createdb -U postgres "$name" < /dev/null
    in_db pg_restore -U postgres -d "$name" --exit-on-error --single-transaction < "$dump"
done
for files in "$copy"/generated_*.tar.gz; do
    [ -f "$files" ] || continue
    docker run --rm -i --network none -v "$(basename "$files" .tar.gz):/to" "$image" tar -C /to -xzf - < "$files"
done

good=yes
echo "Brought back: $copy. Start the app with: docker compose up -d --build --wait"
