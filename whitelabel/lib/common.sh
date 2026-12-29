#!/usr/bin/env bash
# whitelabel/lib/common.sh — shared helpers for the white-label CLI
set -euo pipefail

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
    log_fatal "yq is required but not installed. Install with: sudo wget -qO /usr/local/bin/yq https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 && sudo chmod +x /usr/local/bin/yq"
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

# ── Docker Helpers ─────────────────────────────────────────────────────
ensure_network() {
  if ! docker network inspect whitelabel_net &>/dev/null; then
    log_info "Creating shared Docker network 'whitelabel_net'..."
    docker network create whitelabel_net
    docker network connect whitelabel_net wow_pos_db 2>/dev/null || true
    docker network connect whitelabel_net wow_pos_redis 2>/dev/null || true
    log_ok "Network 'whitelabel_net' created"
  fi
}

# Bring the database of a tenant up to date with the backend that was just built, before it starts: it has the packages and the
# settings that the migrations need. They are not in its image (backend/.dockerignore), so it reads the ones of the repository.
# As postgres, because the user of the tenant does not own the tables.
migrate_tenant() {
  local tenant_id="$1"
  log_info "Running migrations..."
  docker compose -f "$TENANTS_DIR/$tenant_id/.generated/docker-compose.yml" run --rm --no-deps -T \
    -v "$REPO_ROOT/backend/alembic:/app/alembic:ro" \
    -e DATABASE_URL="postgresql+asyncpg://postgres:${DB_PASSWORD:?DB_PASSWORD must be set in environment}@wow_pos_db:5432/${tenant_id}_db" \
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
