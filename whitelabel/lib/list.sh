#!/usr/bin/env bash
# whitelabel/lib/list.sh — list all tenants and their status
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
require_yq

list_tenants() {
  printf "%-15s %-25s %-10s %-15s %-15s\n" "TENANT" "DOMAIN" "STATUS" "CONTAINERS" "DATABASE"
  printf "%-15s %-25s %-10s %-15s %-15s\n" "------" "------" "------" "----------" "--------"

  local found=false
  for dir in "$TENANTS_DIR"/*/; do
    [[ -d "$dir" ]] || continue
    local tid
    tid="$(basename "$dir")"
    [[ -f "$dir/tenant.yaml" ]] || continue
    found=true

    local domain status containers db_name db_size
    domain="$(yq eval '.domain.frontend' "$dir/tenant.yaml" 2>/dev/null)" || domain="unknown"
    containers="$(tenant_containers_running "$tid")"

    if [[ "$containers" == "0/3" ]]; then
      status="stopped"
    elif [[ "$containers" == "3/3" ]]; then
      status="running"
    else
      status="partial"
    fi

    db_name="${tid}_db"
    db_size="$(docker exec wow_pos_db psql -U postgres -t -c "SELECT pg_size_pretty(pg_database_size('${db_name}'));" 2>/dev/null | tr -d ' ')" || db_size="N/A"

    printf "%-15s %-25s %-10s %-15s %-15s\n" "$tid" "$domain" "$status" "$containers" "${db_name} (${db_size})"
  done

  if [[ "$found" == "false" ]]; then
    echo "  No tenants found. Create one with: ./cli.sh create <tenant_id>"
  fi
}
