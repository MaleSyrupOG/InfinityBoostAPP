#!/usr/bin/env bash
# whitelabel/lib/update.sh — rebuild and redeploy a tenant
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/generate.sh"

update_tenant() {
  local tenant_id="$1"
  local run_migrations="${2:-false}"

  log_info "=== Updating tenant '$tenant_id' ==="

  validate_tenant_id "$tenant_id"
  validate_tenant_dir "$tenant_id"

  # Regenerate configs (picks up any tenant.yaml changes + new code)
  generate_configs "$tenant_id"

  local gen_dir="$TENANTS_DIR/$tenant_id/.generated"
  local yaml="$TENANTS_DIR/$tenant_id/tenant.yaml"

  # Run migrations if requested
  if [[ "$run_migrations" == "true" ]]; then
    log_info "Running migrations..."
    local db_name="${tenant_id}_db"
    docker run --rm --network whitelabel_net \
      -e DATABASE_URL="postgresql+asyncpg://postgres:${DB_PASSWORD}@wow_pos_db:5432/${db_name}" \
      -v "${REPO_ROOT}/backend:/app" \
      -w /app \
      python:3.12-slim \
      bash -c "pip install -q alembic asyncpg sqlalchemy && alembic upgrade head"
    log_ok "Migrations complete"
  fi

  # Inject assets into build contexts
  local inject_dir="$REPO_ROOT/frontend/.tenant-inject"
  mkdir -p "$inject_dir"
  cp "$TENANTS_DIR/$tenant_id/assets/"* "$inject_dir/"
  cp "$gen_dir/index.html" "$inject_dir/"
  cp "$gen_dir/manifest.json" "$inject_dir/"
  cp "$gen_dir/brand_config.py" "$REPO_ROOT/bot/brand_config.py"

  # Rebuild and restart
  ensure_network
  log_info "Rebuilding Docker images..."
  docker compose -f "$gen_dir/docker-compose.yml" build --no-cache

  # Clean up injected files
  rm -rf "$inject_dir"
  rm -f "$REPO_ROOT/bot/brand_config.py"

  log_info "Restarting containers..."
  docker compose -f "$gen_dir/docker-compose.yml" up -d

  # Health check
  local backend_port
  backend_port="$(yq eval '.ports.backend' "$yaml")"
  log_info "Waiting for health check..."
  local attempts=0
  while [[ $attempts -lt 30 ]]; do
    sleep 2
    if curl -sf "http://localhost:${backend_port}/health" >/dev/null 2>&1; then
      break
    fi
    attempts=$((attempts + 1))
  done

  if [[ $attempts -ge 30 ]]; then
    log_error "Health check failed for '$tenant_id'"
    exit 1
  fi

  log_ok "Tenant '$tenant_id' updated ($(tenant_containers_running "$tenant_id"))"
}

update_all() {
  log_info "=== Updating all tenants ==="
  local count=0
  for dir in "$TENANTS_DIR"/*/; do
    [[ -d "$dir" ]] || continue
    local tid
    tid="$(basename "$dir")"
    [[ -f "$dir/tenant.yaml" ]] || continue
    update_tenant "$tid" "${1:-false}"
    count=$((count + 1))
  done
  log_ok "Updated $count tenant(s)"
}
