#!/usr/bin/env bash
# whitelabel/lib/destroy.sh — tear down a tenant
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
require_yq

drop_database() {
  local tenant_id="$1" confirm
  log_warn "Dropping database '${tenant_id}_db'..."
  read -p "Are you sure? This cannot be undone. [y/N] " confirm
  if [[ "$confirm" == "y" || "$confirm" == "Y" ]]; then
    docker exec wow_pos_db psql -U postgres -c "DROP DATABASE IF EXISTS \"${tenant_id}_db\";"
    docker exec wow_pos_db psql -U postgres -c "DROP USER IF EXISTS \"${tenant_id}_user\";"
    log_ok "Database dropped"
  else
    log_info "Database preserved"
  fi
}

destroy_tenant() {
  local tenant_id="$1"
  local drop_db="${2:-false}"

  log_info "=== Destroying tenant '$tenant_id' ==="
  validate_tenant_id "$tenant_id"

  local gen_dir="$TENANTS_DIR/$tenant_id/.generated"

  # Stop and remove its containers and its uploads, and nothing of another tenant
  log_info "Stopping containers..."
  remove_containers_of_before "$tenant_id"
  if [[ -f "$gen_dir/docker-compose.yml" ]]; then
    tenant_compose "$tenant_id" down --remove-orphans 2>/dev/null || true
  else
    # Try stopping by container name
    for svc in backend bot frontend; do
      docker rm -f "${tenant_id}_${svc}" 2>/dev/null || true
    done
  fi
  docker volume rm "$(tenant_uploads "$tenant_id")" >/dev/null 2>&1 || true
  log_ok "Containers stopped"

  # Now that its backend does not write there any more, and while its .env still says which one it is
  empty_redis_of "$tenant_id"

  # Remove images
  for svc in backend bot frontend; do
    docker rmi "$(tenant_project "$tenant_id")-${svc}" 2>/dev/null || true
  done

  # Drop database if requested
  if [[ "$drop_db" == "true" ]]; then
    drop_database "$tenant_id"
  fi

  # Clean up generated files
  if [[ -d "$gen_dir" ]]; then
    rm -rf "$gen_dir"
    log_ok "Generated files removed"
  fi

  log_ok "Tenant '$tenant_id' destroyed"
}
