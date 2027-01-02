#!/usr/bin/env bash
# whitelabel/cli.sh — White-label scaffold CLI for tenant management
set -euo pipefail

CLI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<EOF
Usage: $(basename "$0") <command> [args]

Commands:
  create  <tenant_id>              Create and deploy a new tenant
  update  <tenant_id> [--migrate]  Rebuild and redeploy a tenant
  update-all [--migrate]           Rebuild and redeploy all tenants
  destroy <tenant_id> [--drop-db]  Tear down a tenant
  list                             List all tenants and status

Examples:
  $(basename "$0") create larkspire
  $(basename "$0") update larkspire --migrate
  $(basename "$0") update-all
  $(basename "$0") destroy larkspire --drop-db
  $(basename "$0") list
EOF
  exit 1
}

[[ $# -ge 1 ]] || usage

command="$1"
shift

case "$command" in
  create)
    [[ $# -ge 1 ]] || { echo "Usage: cli.sh create <tenant_id>"; exit 1; }
    source "$CLI_DIR/lib/create.sh"
    create_tenant "$1"
    ;;
  update)
    [[ $# -ge 1 ]] || { echo "Usage: cli.sh update <tenant_id> [--migrate]"; exit 1; }
    source "$CLI_DIR/lib/update.sh"
    migrate="false"
    [[ "${2:-}" == "--migrate" ]] && migrate="true"
    update_tenant "$1" "$migrate"
    ;;
  update-all)
    source "$CLI_DIR/lib/update.sh"
    migrate="false"
    [[ "${1:-}" == "--migrate" ]] && migrate="true"
    update_all "$migrate"
    ;;
  destroy)
    [[ $# -ge 1 ]] || { echo "Usage: cli.sh destroy <tenant_id> [--drop-db]"; exit 1; }
    source "$CLI_DIR/lib/destroy.sh"
    drop="false"
    [[ "${2:-}" == "--drop-db" ]] && drop="true"
    destroy_tenant "$1" "$drop"
    ;;
  list)
    source "$CLI_DIR/lib/list.sh"
    list_tenants
    ;;
  *)
    echo "Unknown command: $command"
    usage
    ;;
esac
