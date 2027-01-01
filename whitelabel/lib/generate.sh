#!/usr/bin/env bash
# whitelabel/lib/generate.sh — renders templates into .generated/
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
require_yq

generate_configs() {
  local tenant_id="$1"
  local tenant_dir="$TENANTS_DIR/$tenant_id"
  local gen_dir="$tenant_dir/.generated"
  local yaml="$tenant_dir/tenant.yaml"

  log_info "Generating configs for tenant '$tenant_id'..."
  mkdir -p "$gen_dir"

  # ── Read all values from tenant.yaml ──────────────────────────────
  local brand_name brand_short brand_tagline support_email discord_invite
  brand_name="$(yq eval '.brand.name' "$yaml")"
  brand_short="$(yq eval '.brand.short_name' "$yaml")"
  brand_tagline="$(yq eval '.brand.tagline' "$yaml")"
  support_email="$(yq eval '.brand.support_email' "$yaml")"
  discord_invite="$(yq eval '.brand.discord_invite' "$yaml")"

  local frontend_domain api_domain
  frontend_domain="$(yq eval '.domain.frontend' "$yaml")"
  api_domain="$(yq eval '.domain.api' "$yaml")"

  local primary_color accent_color bg_color card_color gold_color theme_color
  primary_color="$(yq eval '.theme.primary_color' "$yaml")"
  accent_color="$(yq eval '.theme.accent_color' "$yaml")"
  bg_color="$(yq eval '.theme.bg_color' "$yaml")"
  card_color="$(yq eval '.theme.card_color' "$yaml")"
  gold_color="$(yq eval '.theme.gold_color' "$yaml")"
  theme_color="$(yq eval '.theme.theme_color' "$yaml")"

  # Discord
  local bot_token client_id client_secret guild_id
  bot_token="$(resolve_secret "$(yq eval '.discord.bot_token' "$yaml")")"
  client_id="$(yq eval '.discord.client_id' "$yaml")"
  client_secret="$(resolve_secret "$(yq eval '.discord.client_secret' "$yaml")")"
  guild_id="$(yq eval '.discord.guild_id' "$yaml")"

  # The Discord ID of whoever owns this copy. Without it nobody can give permissions to its admins, nor change its Rates & Rewards.
  local owner_id
  owner_id="$(yq eval '.discord.owner_id // ""' "$yaml")"
  [[ -n "$owner_id" ]] || log_warn "discord.owner_id is missing in tenant.yaml: nobody will be the owner of '$tenant_id', so nobody can give permissions to its admins nor change its Rates & Rewards"

  local admin_role booster_role advertiser_role
  admin_role="$(yq eval '.discord.admin_role_id' "$yaml")"
  booster_role="$(yq eval '.discord.booster_role_id' "$yaml")"
  advertiser_role="$(yq eval '.discord.advertiser_role_id' "$yaml")"

  # Channels
  local ch_orders ch_tickets ch_apps ch_payout ch_status ch_raids
  ch_orders="$(yq eval '.discord.channels.orders // "0"' "$yaml")"
  ch_tickets="$(yq eval '.discord.channels.tickets_category // "0"' "$yaml")"
  ch_apps="$(yq eval '.discord.channels.applications // "0"' "$yaml")"
  ch_payout="$(yq eval '.discord.channels.payout // "0"' "$yaml")"
  ch_status="$(yq eval '.discord.channels.order_status // "0"' "$yaml")"
  ch_raids="$(yq eval '.discord.channels.raids // "0"' "$yaml")"

  # Optional channels (default to 0)
  local ch_audit ch_transcript ch_adv_apps ch_create_order ch_dispute
  ch_audit="$(yq eval '.discord.channels.audit_log // "0"' "$yaml")"
  ch_transcript="$(yq eval '.discord.channels.transcript // "0"' "$yaml")"
  ch_adv_apps="$(yq eval '.discord.channels.advertiser_applications // "0"' "$yaml")"
  ch_create_order="$(yq eval '.discord.channels.create_order // "0"' "$yaml")"
  ch_dispute="$(yq eval '.discord.channels.dispute_category // "0"' "$yaml")"

  # Secrets
  local db_password secret_key bot_api_key vapid_private vapid_public
  db_password="$(resolve_secret "$(yq eval '.secrets.db_password' "$yaml")")"
  secret_key="$(resolve_secret "$(yq eval '.secrets.secret_key' "$yaml")")"
  bot_api_key="$(resolve_secret "$(yq eval '.secrets.bot_api_key' "$yaml")")"
  vapid_private="$(resolve_secret "$(yq eval '.secrets.vapid_private_key' "$yaml")")"
  vapid_public="$(resolve_secret "$(yq eval '.secrets.vapid_public_key' "$yaml")")"

  # Ports
  local backend_port frontend_port
  backend_port="$(yq eval '.ports.backend' "$yaml")"
  frontend_port="$(yq eval '.ports.frontend' "$yaml")"

  local redis_db
  redis_db="$(tenant_redis_db "$tenant_id")"

  # Redis password (from host env, shared with Infinity Boost)
  local redis_password="${REDIS_PASSWORD:?REDIS_PASSWORD must be set in environment}"

  # ── Render templates ──────────────────────────────────────────────

  # What goes in each place. sed reads it from here and not from its arguments, which everybody in the server can see
  local values
  values="$(printf '%s\n' \
    "s|__TENANT_ID__|${tenant_id}|g" \
    "s|__BRAND_NAME__|${brand_name}|g" \
    "s|__BRAND_SHORT__|${brand_short}|g" \
    "s|__BRAND_TAGLINE__|${brand_tagline}|g" \
    "s|__SUPPORT_EMAIL__|${support_email}|g" \
    "s|__DISCORD_INVITE__|${discord_invite}|g" \
    "s|__FRONTEND_DOMAIN__|${frontend_domain}|g" \
    "s|__API_DOMAIN__|${api_domain}|g" \
    "s|__PRIMARY_COLOR__|${primary_color}|g" \
    "s|__ACCENT_COLOR__|${accent_color}|g" \
    "s|__BG_COLOR__|${bg_color}|g" \
    "s|__CARD_COLOR__|${card_color}|g" \
    "s|__GOLD_COLOR__|${gold_color}|g" \
    "s|__THEME_COLOR__|${theme_color}|g" \
    "s|__DISCORD_BOT_TOKEN__|${bot_token}|g" \
    "s|__DISCORD_CLIENT_ID__|${client_id}|g" \
    "s|__DISCORD_CLIENT_SECRET__|${client_secret}|g" \
    "s|__DISCORD_GUILD_ID__|${guild_id}|g" \
    "s|__OWNER_DISCORD_ID__|${owner_id}|g" \
    "s|__ADMIN_ROLE_ID__|${admin_role}|g" \
    "s|__BOOSTER_ROLE_ID__|${booster_role}|g" \
    "s|__ADVERTISER_ROLE_ID__|${advertiser_role}|g" \
    "s|__ORDER_CHANNEL_ID__|${ch_orders}|g" \
    "s|__TICKET_CATEGORY_ID__|${ch_tickets}|g" \
    "s|__BOOSTER_APPLICATIONS_CHANNEL_ID__|${ch_apps}|g" \
    "s|__ADVERTISER_APPLICATIONS_CHANNEL_ID__|${ch_adv_apps}|g" \
    "s|__WFPAYMENT_CATEGORY_ID__|${ch_payout}|g" \
    "s|__ORDER_STATUS_CHANNEL_ID__|${ch_status}|g" \
    "s|__RAIDS_CHANNEL_ID__|${ch_raids}|g" \
    "s|__AUDIT_LOG_CHANNEL_ID__|${ch_audit}|g" \
    "s|__TRANSCRIPT_CHANNEL_ID__|${ch_transcript}|g" \
    "s|__CREATE_ORDER_CHANNEL_ID__|${ch_create_order}|g" \
    "s|__DISPUTE_CATEGORY_ID__|${ch_dispute}|g" \
    "s|__DB_PASSWORD__|${db_password}|g" \
    "s|__SECRET_KEY__|${secret_key}|g" \
    "s|__BOT_API_KEY__|${bot_api_key}|g" \
    "s|__VAPID_PRIVATE_KEY__|${vapid_private}|g" \
    "s|__VAPID_PUBLIC_KEY__|${vapid_public}|g" \
    "s|__BACKEND_PORT__|${backend_port}|g" \
    "s|__FRONTEND_PORT__|${frontend_port}|g" \
    "s|__REDIS_DB__|${redis_db}|g" \
    "s|__REDIS_PASSWORD__|${redis_password}|g" \
    "s|__REPO_ROOT__|${REPO_ROOT}|g" \
    "s|__GENERATED_DIR__|${gen_dir}|g")"

  render_template() {
    local src="$1" dst="$2"
    install -m 600 "$src" "$dst"  # over one of before too, which everybody could read
    sed -i -f <(printf '%s\n' "$values") "$dst"
  }

  render_template "$TEMPLATES_DIR/env.template" "$gen_dir/.env"
  # The bot gets only what it reads: neither the key of the sessions nor the password of the database
  local of_the_bot
  of_the_bot="$(grep -oE '"[A-Z_]+"' "$REPO_ROOT/bot/config.py" | tr -d '"' | sort -u | paste -sd'|')"
  grep -E "^($of_the_bot)=" "$gen_dir/.env" > "$gen_dir/bot.env"
  render_template "$TEMPLATES_DIR/docker-compose.tenant.yml" "$gen_dir/docker-compose.yml"
  render_template "$TEMPLATES_DIR/Dockerfile.frontend" "$gen_dir/Dockerfile.frontend"
  render_template "$TEMPLATES_DIR/Dockerfile.backend" "$gen_dir/Dockerfile.backend"
  render_template "$TEMPLATES_DIR/Dockerfile.bot" "$gen_dir/Dockerfile.bot"
  render_template "$TEMPLATES_DIR/brand_config.py.template" "$gen_dir/brand_config.py"
  render_template "$TEMPLATES_DIR/index.html.template" "$gen_dir/index.html"
  render_template "$TEMPLATES_DIR/manifest.json.template" "$gen_dir/manifest.json"

  log_ok "Generated configs in $gen_dir"
}
