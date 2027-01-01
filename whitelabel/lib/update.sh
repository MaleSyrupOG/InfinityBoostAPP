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

  # First, because it can stop here: then the old version goes on running, with everything as it was
  limit_database_user "$tenant_id"

  # Regenerate configs (picks up any tenant.yaml changes + new code)
  generate_configs "$tenant_id"

  local gen_dir="$TENANTS_DIR/$tenant_id/.generated"
  local yaml="$TENANTS_DIR/$tenant_id/tenant.yaml"

  # Inject assets into build contexts
  local inject_dir="$REPO_ROOT/frontend/.tenant-inject"
  mkdir -p "$inject_dir"
  cp "$TENANTS_DIR/$tenant_id/assets/"* "$inject_dir/"
  cp "$gen_dir/index.html" "$inject_dir/"
  cp "$gen_dir/manifest.json" "$inject_dir/"
  cp "$gen_dir/brand_config.py" "$REPO_ROOT/bot/brand_config.py"

  # Rebuild and restart
  ensure_network
  ensure_uploads "$tenant_id"
  log_info "Rebuilding Docker images..."
  tenant_compose "$tenant_id" build --no-cache

  # Clean up injected files
  rm -rf "$inject_dir"
  rm -f "$REPO_ROOT/bot/brand_config.py"

  if [[ "$run_migrations" == "true" ]]; then
    # Again, because the build takes minutes and the migrations go over what there is now
    limit_database_user "$tenant_id"
    migrate_tenant "$tenant_id"
  fi

  log_info "Restarting containers..."
  remove_containers_of_before "$tenant_id"
  tenant_compose "$tenant_id" up -d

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
    [[ "$tid" == "example" ]] && continue  # the one to copy: it has no assets, and the update would stop there
    update_tenant "$tid" "${1:-false}"
    count=$((count + 1))
  done
  log_ok "Updated $count tenant(s)"
}
