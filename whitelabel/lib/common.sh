#!/usr/bin/env bash
# whitelabel/lib/common.sh — shared helpers for the white-label CLI
set -euo pipefail
umask 077  # what is written here has the secrets of the tenants

# ── Paths ──────────────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WL_ROOT="$(dirname "$SCRIPT_DIR")"
REPO_ROOT="$(dirname "$WL_ROOT")"
TEMPLATES_DIR="$WL_ROOT/templates"
TENANTS_DIR="$WL_ROOT/tenants"

# ── Logging ────────────────────────────────────────────────────────────
log_info()  { echo -e "\033[0;36m[INFO]\033[0m  $*"; }
log_ok()    { echo -e "\033[0;32m[OK]\033[0m    $*"; }
log_warn()  { echo -e "\033[0;33m[WARN]\033[0m  $*"; }
log_error() { echo -e "\033[0;31m[ERROR]\033[0m $*" >&2; }
log_fatal() { log_error "$@"; exit 1; }

# ── YAML Parsing (requires yq) ────────────────────────────────────────
require_yq() {
  if ! command -v yq &>/dev/null; then
    log_fatal "yq is required but not installed. whitelabel/README.md says how"
  fi
}

yaml_get() {
  local tenant_id="$1" path="$2"
  local yaml_file="$TENANTS_DIR/$tenant_id/tenant.yaml"
  yq eval "$path" "$yaml_file"
}

# ── Secret Resolution ─────────────────────────────────────────────────
resolve_secret() {
  local value="$1"
  if [[ "$value" =~ ^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$ ]]; then
    local var_name="${BASH_REMATCH[1]}"
    if [[ -z "${!var_name+x}" ]]; then
      log_fatal "Environment variable '$var_name' is not set (required by tenant.yaml)"
    fi
    echo "${!var_name}"
  else
    echo "$value"
  fi
}

# ── Validation ─────────────────────────────────────────────────────────
validate_tenant_id() {
  local tenant_id="$1"
  if [[ ! "$tenant_id" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    log_fatal "Invalid tenant_id '$tenant_id' — must be lowercase alphanumeric with hyphens"
  fi
}

validate_tenant_dir() {
  local tenant_id="$1"
  local tenant_dir="$TENANTS_DIR/$tenant_id"
  [[ -d "$tenant_dir" ]] || log_fatal "Tenant directory not found: $tenant_dir"
  [[ -f "$tenant_dir/tenant.yaml" ]] || log_fatal "Missing tenant.yaml in $tenant_dir"
  [[ -d "$tenant_dir/assets" ]] || log_fatal "Missing assets/ directory in $tenant_dir"
  for asset in logo.png favicon.ico og-image.png pwa-192.png pwa-512.png; do
    [[ -f "$tenant_dir/assets/$asset" ]] || log_fatal "Missing required asset: $tenant_dir/assets/$asset"
  done
}

validate_port_available() {
  local port="$1" tenant_id="$2"
  for dir in "$TENANTS_DIR"/*/; do
    [[ -d "$dir" ]] || continue
    local other_id
    other_id="$(basename "$dir")"
    [[ "$other_id" == "$tenant_id" ]] && continue
    [[ -f "$dir/tenant.yaml" ]] || continue
    local other_backend other_frontend
    other_backend="$(yq eval '.ports.backend' "$dir/tenant.yaml" 2>/dev/null)" || continue
    other_frontend="$(yq eval '.ports.frontend' "$dir/tenant.yaml" 2>/dev/null)" || continue
    if [[ "$port" == "$other_backend" || "$port" == "$other_frontend" ]]; then
      log_fatal "Port $port conflicts with tenant '$other_id'"
    fi
  done
}

# ── Redis Database ─────────────────────────────────────────────────────
# The numbers that a tenant has: the one of its tenant.yaml, 0 if it chooses none, and the one that it was made with.
redis_dbs_of() {
  local dir="$TENANTS_DIR/$1"
  [[ -f "$dir/tenant.yaml" ]] && yq eval '.ports.redis_db // 0' "$dir/tenant.yaml"
  [[ -f "$dir/.generated/.env" ]] && sed -n 's|^REDIS_URL=.*/\([0-9]*\)$|\1|p' "$dir/.generated/.env"
  return 0
}

# All the tenants share one Redis, and its keys do not say whose they are: with the number of another, a tenant would show its
# catalogue. An update keeps the number, because the sessions are in it. 0 is the one of Infinity Boost, and Redis has 16.
tenant_redis_db() {
  local tenant_id="$1" of_others=" " dir other chosen number
  for dir in "$TENANTS_DIR"/*/; do
    other="$(basename "$dir")"
    [[ "$other" == "$tenant_id" ]] || of_others+="$(redis_dbs_of "$other" | tr '\n' ' ')"
  done

  chosen="$(yaml_get "$tenant_id" '.ports.redis_db // 0')"
  if [[ "$chosen" != "0" ]]; then
    [[ "$of_others" != *" $chosen "* ]] \
      || log_fatal "Redis database $chosen is of another tenant. Write another one in ports.redis_db of '$tenant_id', or none"
    echo "$chosen"
    return
  fi
  for number in $(redis_dbs_of "$tenant_id") {1..15}; do
    if [[ "$number" -ge 1 && "$number" -le 15 && "$of_others" != *" $number "* ]]; then
      echo "$number"
      return
    fi
  done
  log_fatal "No Redis database is left for '$tenant_id': 1 to 15 are of other tenants. Give 'databases' of Redis a bigger number, and" \
    "write one over 15 in ports.redis_db"
}

# Remove what a tenant left in the shared Redis: the sessions of its people and its catalogue. The next tenant with that number would
# show it. One that is of another tenant too stays as it is, because the keys do not say whose they are, and so does the one of
# Infinity Boost.
empty_redis_of() {
  local tenant_id="$1" env_file="$TENANTS_DIR/$1/.generated/.env" url number password dir other
  [[ -f "$env_file" ]] || return 0
  url="$(sed -n 's|^REDIS_URL=redis://:||p' "$env_file")"
  number="${url##*/}"
  password="${url%@*}"
  [[ "$number" =~ ^[1-9][0-9]*$ ]] || return 0
  for dir in "$TENANTS_DIR"/*/; do
    other="$(basename "$dir")"
    [[ "$other" == "$tenant_id" ]] && continue
    if [[ " $(redis_dbs_of "$other" | tr '\n' ' ')" == *" $number "* ]]; then
      log_warn "Redis database $number is also of '$other', so what '$tenant_id' left there stays"
      return 0
    fi
  done
  # In the environment, because the arguments of a command are seen by everybody in the server
  if [[ "$(REDISCLI_AUTH="$password" docker exec -e REDISCLI_AUTH wow_pos_redis redis-cli -n "$number" FLUSHDB 2>/dev/null)" == "OK" ]]; then
    log_ok "Redis database $number emptied"
  else
    log_warn "Could not empty Redis database $number. Do it before another tenant gets it: redis-cli -n $number FLUSHDB"
  fi
}

# ── Docker Helpers ─────────────────────────────────────────────────────
ensure_network() {
  if ! docker network inspect whitelabel_net &>/dev/null; then
    log_info "Creating shared Docker network 'whitelabel_net'..."
    docker network create whitelabel_net
    log_ok "Network 'whitelabel_net' created"
  fi
  # Each time: when Compose makes one of the two again, it joins it only to the network of Infinity Boost. It fails if they are in already
  docker network connect whitelabel_net wow_pos_db 2>/dev/null || true
  docker network connect whitelabel_net wow_pos_redis 2>/dev/null || true
}

# Each tenant is a Compose project of its own, and only here is it said which one: every script goes through tenant_compose.
# Without a name Compose takes the one of the folder, which is .generated for all of them, and then the containers of one
# tenant are the ones to replace, or to remove, when another is updated or destroyed.
tenant_project() {
  echo "whitelabel-$1"
}

tenant_compose() {
  local tenant_id="$1"
  shift
  docker compose -p "$(tenant_project "$tenant_id")" -f "$TENANTS_DIR/$tenant_id/.generated/docker-compose.yml" "$@"
}

# The volume with the uploads of a tenant. templates/docker-compose.tenant.yml has the same name: the one that Compose gave it
# when all the tenants were one project. With another one, a tenant from then would start without its files.
tenant_uploads() {
  echo "generated_$1_uploads"
}

# Made here and not by Compose, which removes only what it made: destroy.sh is the only one that removes it.
ensure_uploads() {
  docker volume create "$(tenant_uploads "$1")" >/dev/null
}

# A tenant from before tenant_project has containers of the old project with the names of the new ones, and Compose can neither
# take them nor make others. Its uploads and its database are not in them.
remove_containers_of_before() {
  local tenant_id="$1" svc project
  for svc in backend bot frontend; do
    project="$(docker container inspect -f '{{ index .Config.Labels "com.docker.compose.project" }}' "${tenant_id}_${svc}" 2>/dev/null)" || continue
    [[ "$project" == "$(tenant_project "$tenant_id")" ]] && continue
    log_info "Removing ${tenant_id}_${svc}, from before each tenant was a project of its own..."
    docker rm -f "${tenant_id}_${svc}" >/dev/null
  done
}

# The user of a tenant, which its backend goes in with, reads and writes rows and nothing more, as the one of Infinity Boost
# (postgres/init-user.sql): what makes and changes the tables is migrate_tenant. Every update says it again, for the tenants that exist
# already: whatever else the user had goes, and its tables are of postgres. All at once, so a backend that is running does not notice.
#
# It goes before anything else that is done as postgres there, and postgres only gets what the app makes. Its migrations make tables, indexes,
# sequences and types, all of them in public, and nothing that runs by itself when somebody uses a table: if there is any, this stops, says what
# it is, and all stays as it was.
# - It is looked for after REASSIGN, so what is made at the same time is not missed.
# - What an extension brought is fine, unless the extension was of the user, who can add to it.
# - A default or a check can call the functions of PostgreSQL that always give the same, and the ones that the app uses: an id, a number, and
#   now() with or without its time zone. An operator is one more way to call them. An index can only call the first ones, so it is not looked at.
# - A table in another schema can go before the one of public with its name, so no schema is right, also an empty one.
# - What PostgreSQL brings has a number under 16384.
#
# One PostgreSQL is for all of them and for Infinity Boost, so each user goes in the database that is theirs and in no other, and takes no more
# connections than its backend: the 70 of backend/app/database.py, and some more for the ones of before that are still closing. PostgreSQL lets
# everybody in a database until somebody says another thing, so this says it of every database that there is. app_user has its own permission.
COPY_CONNECTIONS=80
limit_database_user() {
  local tenant_id="$1" db_name="\"${1}_db\"" db_user="\"${1}_user\""
  docker exec -i wow_pos_db psql -U postgres -q -v ON_ERROR_STOP=1 -1 -d "${tenant_id}_db" <<SQL
SET LOCAL search_path = pg_catalog;
REASSIGN OWNED BY ${db_user} TO postgres;
DO \$\$
DECLARE
  others text;
BEGIN
  SELECT string_agg(regexp_replace(what.type || ' ' || what.identity, '[[:cntrl:]]', '?', 'g'), ', ' ORDER BY id) INTO others
  FROM (
    SELECT tableoid, oid, 0::oid, NULL::text FROM pg_proc
    UNION ALL SELECT tableoid, oid, 0, NULL FROM pg_operator
    UNION ALL SELECT tableoid, oid, 0, NULL FROM pg_namespace WHERE nspname <> 'public' AND nspname !~ '^pg_'  -- only PostgreSQL makes pg_ ones
    UNION ALL SELECT tableoid, oid, tgrelid, NULL FROM pg_trigger WHERE NOT tgisinternal
    UNION ALL SELECT tableoid, oid, ev_class, NULL FROM pg_rewrite WHERE ev_type <> '1'  -- 1 is what a view says, and it has its own line
    UNION ALL SELECT tableoid, oid, oid, NULL FROM pg_class WHERE relkind IN ('v', 'm')
    UNION ALL SELECT tableoid, oid, polrelid, NULL FROM pg_policy
    UNION ALL SELECT tableoid, oid, stxrelid, NULL FROM pg_statistic_ext
    UNION ALL SELECT tableoid, oid, 0, NULL FROM pg_type WHERE typtype = 'd'
    UNION ALL SELECT tableoid, oid, adrelid, adbin::text FROM pg_attrdef
    UNION ALL SELECT tableoid, oid, conrelid, conbin::text FROM pg_constraint WHERE conbin IS NOT NULL
    UNION ALL SELECT tableoid, oid, 0, NULL FROM pg_extension WHERE xmin = pg_current_xact_id()::xid  -- it was of the user until now
  ) AS made (kind, id, of_table, says), pg_identify_object(kind, id, 0) AS what
  WHERE id >= 16384
    AND NOT EXISTS (
      SELECT FROM pg_depend
      WHERE deptype = 'e' AND (classid = kind AND objid = id OR classid = 'pg_class'::regclass AND objid = of_table)
    )
    AND (says IS NULL OR EXISTS (
      SELECT FROM regexp_matches(says, ':(?:op)?funcid (\d+)', 'g') AS calls (number) JOIN pg_proc ON oid = number[1]::oid
      WHERE provolatile <> 'i' AND proname NOT IN ('gen_random_uuid', 'nextval', 'now', 'timestamp')
    ));
  IF others IS NOT NULL THEN
    RAISE EXCEPTION '% has what the app does not make: %', current_database(), others
      USING HINT = 'Nothing was changed. Read each one with \sf, \d+, \do+ or \dn+, without using it, drop it, and run this again.';
  END IF;
END
\$\$;
DO \$\$
DECLARE
  name text;
BEGIN
  FOR name IN SELECT datname FROM pg_database LOOP
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', name);
  END LOOP;
END
\$\$;
ALTER ROLE ${db_user} CONNECTION LIMIT ${COPY_CONNECTIONS};
-- From everybody too: what PostgreSQL gives to all of them, and what the user gave when the tables were theirs
REVOKE ALL ON DATABASE ${db_name} FROM ${db_user};
GRANT CONNECT ON DATABASE ${db_name} TO ${db_user};
REVOKE ALL ON SCHEMA public FROM PUBLIC, ${db_user};
GRANT USAGE ON SCHEMA public TO ${db_user};
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, ${db_user};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ${db_user};
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, ${db_user};
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ${db_user};
REVOKE ALL ON ALL ROUTINES IN SCHEMA public FROM PUBLIC, ${db_user};
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM ${db_user};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ${db_user};
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM ${db_user};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ${db_user};
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON ROUTINES FROM ${db_user};
-- In every schema: PostgreSQL gives a function to everybody, and does not take that back in only one. The app needs no extension
ALTER DEFAULT PRIVILEGES REVOKE ALL ON ROUTINES FROM PUBLIC;
SQL
  log_ok "The user of '${tenant_id}' reads and writes rows in its database, and nothing more"
}

# Bring the database of a tenant up to date with the backend that was just built, before it starts: it has the packages and the
# settings that the migrations need. They are not in its image (backend/.dockerignore), so it reads the ones of the repository.
# As postgres, because the user of the tenant does not own the tables, and after limit_database_user, which looks at what is there.
migrate_tenant() {
  local tenant_id="$1"
  log_info "Running migrations..."
  # In the environment, as in empty_redis_of
  DATABASE_URL="postgresql+asyncpg://postgres:${DB_PASSWORD:?DB_PASSWORD must be set in environment}@wow_pos_db:5432/${tenant_id}_db" \
    tenant_compose "$tenant_id" run --rm --no-deps -T \
    -v "$REPO_ROOT/backend/alembic:/app/alembic:ro" \
    -e DATABASE_URL \
    backend alembic upgrade head
  log_ok "Migrations complete"
}

tenant_containers_running() {
  local tenant_id="$1"
  local running=0
  local total=3
  for svc in backend bot frontend; do
    if docker ps --format '{{.Names}}' | grep -q "^${tenant_id}_${svc}$"; then
      running=$((running + 1))
    fi
  done
  echo "$running/$total"
}

ensure_generated_dir() {
  local tenant_id="$1"
  mkdir -p "$TENANTS_DIR/$tenant_id/.generated"
}
