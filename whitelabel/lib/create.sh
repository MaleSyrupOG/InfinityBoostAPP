#!/usr/bin/env bash
# whitelabel/lib/create.sh — provision and deploy a new tenant
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/generate.sh"

# The names are in quotes: a tenant_id can have a hyphen, and PostgreSQL would read a subtraction.
provision_database() {
  local tenant_id="$1" db_password="$2"
  local db_name="${tenant_id}_db" db_user="${tenant_id}_user"

  # Create database and user via the shared Postgres container
  docker exec wow_pos_db psql -U postgres -c "CREATE DATABASE \"${db_name}\";" 2>/dev/null || log_warn "Database '${db_name}' already exists"
  # Typed, because the arguments of a command are seen by everybody in the server
  docker exec -i wow_pos_db psql -U postgres -q -v ON_ERROR_STOP=1 2>/dev/null \
    <<< "CREATE USER \"${db_user}\" WITH PASSWORD '${db_password}';" || log_warn "User '${db_user}' already exists"
  docker exec wow_pos_db psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE \"${db_name}\" TO \"${db_user}\";"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "GRANT ALL ON SCHEMA public TO \"${db_user}\";"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO \"${db_user}\";"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO \"${db_user}\";"
  log_ok "Database '${db_name}' provisioned"
}

create_tenant() {
  local tenant_id="$1"

  log_info "=== Creating tenant '$tenant_id' ==="

  # ── Step 1: Validate ────────────────────────────────────────────
  validate_tenant_id "$tenant_id"
  validate_tenant_dir "$tenant_id"

  local yaml="$TENANTS_DIR/$tenant_id/tenant.yaml"
  local backend_port frontend_port
  backend_port="$(yq eval '.ports.backend' "$yaml")"
  frontend_port="$(yq eval '.ports.frontend' "$yaml")"
  validate_port_available "$backend_port" "$tenant_id"
  validate_port_available "$frontend_port" "$tenant_id"

  # Check tenant doesn't already have running containers
  local status
  status="$(tenant_containers_running "$tenant_id")"
  if [[ "$status" != "0/3" ]]; then
    log_fatal "Tenant '$tenant_id' already has running containers ($status). Use 'update' or 'destroy' first."
  fi

  log_ok "Validation passed"

  # ── Step 2: Provision Database ──────────────────────────────────
  log_info "Provisioning database..."
  local db_password
  db_password="$(resolve_secret "$(yq eval '.secrets.db_password' "$yaml")")"
  provision_database "$tenant_id" "$db_password"

  # ── Step 3: Generate Configs ────────────────────────────────────
  generate_configs "$tenant_id"

  # ── Step 4: Ensure Docker network ──────────────────────────────
  ensure_network
  ensure_uploads "$tenant_id"

  # ── Step 5: Build, Migrate and Start ────────────────────────────
  local gen_dir="$TENANTS_DIR/$tenant_id/.generated"

  # Copy tenant assets into frontend build context (Docker COPY requires files inside context)
  local inject_dir="$REPO_ROOT/frontend/.tenant-inject"
  mkdir -p "$inject_dir"
  cp "$TENANTS_DIR/$tenant_id/assets/"* "$inject_dir/"
  cp "$gen_dir/index.html" "$inject_dir/"
  cp "$gen_dir/manifest.json" "$inject_dir/"

  # Copy brand_config.py into bot build context
  cp "$gen_dir/brand_config.py" "$REPO_ROOT/bot/brand_config.py"

  log_info "Building Docker images..."
  tenant_compose "$tenant_id" build --no-cache

  # Clean up injected files from build contexts
  rm -rf "$inject_dir"
  rm -f "$REPO_ROOT/bot/brand_config.py"

  migrate_tenant "$tenant_id"

  log_info "Starting containers..."
  remove_containers_of_before "$tenant_id"
  tenant_compose "$tenant_id" up -d

  # ── Step 6: Health Check ────────────────────────────────────────
  log_info "Waiting for health checks..."
  local attempts=0
  local max_attempts=30
  while [[ $attempts -lt $max_attempts ]]; do
    sleep 2
    if curl -sf "http://localhost:${backend_port}/health" >/dev/null 2>&1; then
      break
    fi
    attempts=$((attempts + 1))
  done

  if [[ $attempts -ge $max_attempts ]]; then
    log_error "Backend health check failed after ${max_attempts} attempts"
    log_info "Check logs: docker logs ${tenant_id}_backend"
    exit 1
  fi

  # ── Step 7: Report ──────────────────────────────────────────────
  local frontend_domain
  frontend_domain="$(yq eval '.domain.frontend' "$yaml")"
  local status_now
  status_now="$(tenant_containers_running "$tenant_id")"

  echo ""
  log_ok "=== Tenant '$tenant_id' created successfully ==="
  echo ""
  echo "  Domain:     https://${frontend_domain}"
  echo "  API:        https://$(yq eval '.domain.api' "$yaml")"
  echo "  Backend:    http://localhost:${backend_port}"
  echo "  Frontend:   http://localhost:${frontend_port}"
  echo "  Database:   ${tenant_id}_db"
  echo "  Containers: ${status_now}"
  echo ""
  echo "  Next steps:"
  echo "    1. Configure Cloudflare Tunnel to route ${frontend_domain} -> localhost:${frontend_port}"
  echo "    2. Configure Cloudflare Tunnel to route $(yq eval '.domain.api' "$yaml") -> localhost:${backend_port}"
  echo "    3. Set up Discord OAuth redirect URI: https://${frontend_domain}/auth/callback"
  echo ""
}
