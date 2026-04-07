# White-Label Scaffold Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a CLI tool in `whitelabel/` that deploys branded clones of the Infinity Boost platform for new clients, without modifying existing app code.

**Architecture:** Shell-based CLI reads `tenant.yaml`, generates per-tenant Docker configs (.env, Dockerfiles, docker-compose, brand files), builds images, and manages container lifecycle. Tenants share the existing Postgres and Redis instances but get isolated databases, containers, and brand assets.

**Tech Stack:** Bash, Docker Compose, envsubst/sed for templating, yq for YAML parsing, existing Postgres/Redis/Alembic stack.

---

## File Structure

```
whitelabel/
├── cli.sh                              # CLI entry point — routes subcommands
├── lib/
│   ├── common.sh                       # Shared helpers: logging, yaml parsing, validation
│   ├── create.sh                       # create-tenant implementation
│   ├── update.sh                       # update-tenant / update-all implementation
│   ├── destroy.sh                      # destroy-tenant implementation
│   └── list.sh                         # list-tenants implementation
├── templates/
│   ├── docker-compose.tenant.yml       # Per-tenant compose file template
│   ├── Dockerfile.frontend             # Frontend build with brand injection
│   ├── Dockerfile.backend              # Backend build (same code, different env)
│   ├── Dockerfile.bot                  # Bot build with brand string replacement
│   ├── env.template                    # .env template with all vars
│   ├── brand_config.py.template        # Bot brand constants
│   ├── index.html.template             # Frontend HTML with SEO/OG placeholders
│   └── manifest.json.template          # PWA manifest template
├── tenants/                            # Per-tenant directories (created by users)
│   └── .gitkeep
└── README.md                           # Usage documentation
```

---

## Task 1: Shared Helpers (`lib/common.sh`)

**Files:**
- Create: `whitelabel/lib/common.sh`

This file provides all shared functions used by every CLI command: logging, YAML parsing, variable resolution, validation, and Docker helpers.

- [ ] **Step 1: Create `whitelabel/lib/common.sh`**

```bash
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

# Read a value from tenant.yaml. Usage: yaml_get <tenant_id> <path>
# Example: yaml_get oblivion '.brand.name'
yaml_get() {
  local tenant_id="$1" path="$2"
  local yaml_file="$TENANTS_DIR/$tenant_id/tenant.yaml"
  yq eval "$path" "$yaml_file"
}

# ── Secret Resolution ─────────────────────────────────────────────────
# Resolves ${VAR} references in a string from the host environment.
# Fails loudly if any referenced variable is unset.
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
    # Connect existing Infinity Boost containers to the shared network
    docker network connect whitelabel_net wow_pos_db 2>/dev/null || true
    docker network connect whitelabel_net wow_pos_redis 2>/dev/null || true
    log_ok "Network 'whitelabel_net' created"
  fi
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

# ── Generated Directory ───────────────────────────────────────────────
ensure_generated_dir() {
  local tenant_id="$1"
  mkdir -p "$TENANTS_DIR/$tenant_id/.generated"
}
```

- [ ] **Step 2: Verify the file is syntactically valid**

Run: `bash -n whitelabel/lib/common.sh`
Expected: no output (success)

- [ ] **Step 3: Commit**

```bash
git add whitelabel/lib/common.sh
git commit -m "feat(whitelabel): add shared helpers (common.sh)"
```

---

## Task 2: Templates

**Files:**
- Create: `whitelabel/templates/docker-compose.tenant.yml`
- Create: `whitelabel/templates/Dockerfile.frontend`
- Create: `whitelabel/templates/Dockerfile.backend`
- Create: `whitelabel/templates/Dockerfile.bot`
- Create: `whitelabel/templates/env.template`
- Create: `whitelabel/templates/brand_config.py.template`
- Create: `whitelabel/templates/index.html.template`
- Create: `whitelabel/templates/manifest.json.template`

All templates use `__PLACEHOLDER__` syntax for values that the scaffold replaces with sed.

- [ ] **Step 1: Create `whitelabel/templates/env.template`**

```bash
# Auto-generated by whitelabel scaffold — do not edit manually
# Tenant: __TENANT_ID__

# Database
DATABASE_URL=postgresql+asyncpg://__TENANT_ID___user:__DB_PASSWORD__@wow_pos_db:5432/__TENANT_ID___db?ssl=require
REDIS_URL=redis://:__REDIS_PASSWORD__@wow_pos_redis:6379/__REDIS_DB__

# App
APP_NAME=__BRAND_NAME__
FRONTEND_URL=https://__FRONTEND_DOMAIN__
SECRET_KEY=__SECRET_KEY__
DEBUG=false

# Discord
DISCORD_CLIENT_ID=__DISCORD_CLIENT_ID__
DISCORD_CLIENT_SECRET=__DISCORD_CLIENT_SECRET__
DISCORD_BOT_TOKEN=__DISCORD_BOT_TOKEN__
DISCORD_GUILD_ID=__DISCORD_GUILD_ID__
DISCORD_REDIRECT_URI=https://__FRONTEND_DOMAIN__/auth/callback
ADMIN_ROLE_ID=__ADMIN_ROLE_ID__
BOOSTER_ROLE_ID=__BOOSTER_ROLE_ID__
ADVERTISER_ROLE_ID=__ADVERTISER_ROLE_ID__

# Bot
BOT_API_KEY=__BOT_API_KEY__
BOT_WEBHOOK_URL=http://__TENANT_ID___bot:8080
API_URL=http://__TENANT_ID___backend:8000
ORDER_CHANNEL_ID=__ORDER_CHANNEL_ID__
TICKET_CATEGORY_ID=__TICKET_CATEGORY_ID__
AUDIT_LOG_CHANNEL_ID=__AUDIT_LOG_CHANNEL_ID__
ORDER_STATUS_CHANNEL_ID=__ORDER_STATUS_CHANNEL_ID__
TRANSCRIPT_CHANNEL_ID=__TRANSCRIPT_CHANNEL_ID__
BOOSTER_APPLICATIONS_CHANNEL_ID=__BOOSTER_APPLICATIONS_CHANNEL_ID__
ADVERTISER_APPLICATIONS_CHANNEL_ID=__ADVERTISER_APPLICATIONS_CHANNEL_ID__
WFPAYMENT_CATEGORY_ID=__WFPAYMENT_CATEGORY_ID__
CREATE_ORDER_CHANNEL_ID=__CREATE_ORDER_CHANNEL_ID__
DISPUTE_CATEGORY_ID=__DISPUTE_CATEGORY_ID__

# VAPID (Web Push)
VAPID_PRIVATE_KEY=__VAPID_PRIVATE_KEY__
VAPID_PUBLIC_KEY=__VAPID_PUBLIC_KEY__
VAPID_CLAIMS_EMAIL=__SUPPORT_EMAIL__

# Email
EMAIL_FROM_ADDRESS=noreply@__FRONTEND_DOMAIN__
EMAIL_FROM_NAME=__BRAND_NAME__

# CORS
CORS_ORIGINS=https://__FRONTEND_DOMAIN__,https://www.__FRONTEND_DOMAIN__

# Vite build args (used by Dockerfile.frontend)
VITE_API_URL=https://__API_DOMAIN__
VITE_WS_URL=wss://__API_DOMAIN__
VITE_DISCORD_CLIENT_ID=__DISCORD_CLIENT_ID__
VITE_DISCORD_REDIRECT_URI=https://__FRONTEND_DOMAIN__/auth/callback
VITE_VAPID_PUBLIC_KEY=__VAPID_PUBLIC_KEY__
VITE_ADVERTISER_ROLE_ID=__ADVERTISER_ROLE_ID__
```

- [ ] **Step 2: Create `whitelabel/templates/docker-compose.tenant.yml`**

```yaml
# Auto-generated by whitelabel scaffold — do not edit manually
# Tenant: __TENANT_ID__

services:
  backend:
    build:
      context: __REPO_ROOT__/backend
      dockerfile: __GENERATED_DIR__/Dockerfile.backend
    container_name: __TENANT_ID___backend
    restart: unless-stopped
    env_file: __GENERATED_DIR__/.env
    ports:
      - "127.0.0.1:__BACKEND_PORT__:8000"
    networks:
      - whitelabel_net
    healthcheck:
      test: ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/health')\" || exit 1"]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 30s
    volumes:
      - __TENANT_ID___uploads:/app/uploads
    deploy:
      resources:
        limits:
          memory: 512m
          cpus: "1.0"
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

  bot:
    build:
      context: __REPO_ROOT__/bot
      dockerfile: __GENERATED_DIR__/Dockerfile.bot
    container_name: __TENANT_ID___bot
    restart: unless-stopped
    env_file: __GENERATED_DIR__/.env
    networks:
      - whitelabel_net
    depends_on:
      backend:
        condition: service_healthy
    volumes:
      - __TENANT_ID___uploads:/app/uploads
    command: python main.py
    deploy:
      resources:
        limits:
          memory: 256m
          cpus: "0.5"
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

  frontend:
    build:
      context: __REPO_ROOT__/frontend
      dockerfile: __GENERATED_DIR__/Dockerfile.frontend
      args:
        - VITE_API_URL=https://__API_DOMAIN__
        - VITE_WS_URL=wss://__API_DOMAIN__
        - VITE_DISCORD_CLIENT_ID=__DISCORD_CLIENT_ID__
        - VITE_DISCORD_REDIRECT_URI=https://__FRONTEND_DOMAIN__/auth/callback
        - VITE_VAPID_PUBLIC_KEY=__VAPID_PUBLIC_KEY__
        - VITE_ADVERTISER_ROLE_ID=__ADVERTISER_ROLE_ID__
    container_name: __TENANT_ID___frontend
    restart: unless-stopped
    ports:
      - "127.0.0.1:__FRONTEND_PORT__:3000"
    networks:
      - whitelabel_net
    depends_on:
      backend:
        condition: service_healthy
    healthcheck:
      test: ["CMD-SHELL", "wget -qO /dev/null http://localhost:3000/ || exit 1"]
      interval: 15s
      timeout: 5s
      retries: 3
      start_period: 10s
    deploy:
      resources:
        limits:
          memory: 128m
          cpus: "0.25"
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

volumes:
  __TENANT_ID___uploads:

networks:
  whitelabel_net:
    external: true
```

- [ ] **Step 3: Create `whitelabel/templates/Dockerfile.frontend`**

```dockerfile
FROM node:20-alpine AS builder

WORKDIR /app

# Build args for Vite environment variables
ARG VITE_API_URL
ARG VITE_WS_URL
ARG VITE_DISCORD_CLIENT_ID
ARG VITE_DISCORD_REDIRECT_URI
ARG VITE_VAPID_PUBLIC_KEY
ARG VITE_ADVERTISER_ROLE_ID

ENV VITE_API_URL=$VITE_API_URL
ENV VITE_WS_URL=$VITE_WS_URL
ENV VITE_DISCORD_CLIENT_ID=$VITE_DISCORD_CLIENT_ID
ENV VITE_DISCORD_REDIRECT_URI=$VITE_DISCORD_REDIRECT_URI
ENV VITE_VAPID_PUBLIC_KEY=$VITE_VAPID_PUBLIC_KEY
ENV VITE_ADVERTISER_ROLE_ID=$VITE_ADVERTISER_ROLE_ID

# Install dependencies
COPY package.json ./
RUN npm install

# Copy application code
COPY . .

# Inject tenant brand assets and generated files (copied into build context by scaffold)
COPY .tenant-inject/ /tmp/tenant-inject/
RUN cp /tmp/tenant-inject/logo.png ./public/logo.png && \
    cp /tmp/tenant-inject/favicon.ico ./public/favicon.ico && \
    cp /tmp/tenant-inject/og-image.png ./public/og-image.png && \
    cp /tmp/tenant-inject/pwa-192.png ./public/pwa-192x192.png && \
    cp /tmp/tenant-inject/pwa-512.png ./public/pwa-512x512.png && \
    cp /tmp/tenant-inject/index.html ./index.html && \
    cp /tmp/tenant-inject/manifest.json ./public/manifest.json && \
    rm -rf /tmp/tenant-inject

# Build for production
RUN npm run build

# Production stage
FROM node:20-alpine

WORKDIR /app

RUN npm install -g serve
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

COPY --from=builder --chown=appuser:appgroup /app/dist ./dist
COPY --chown=appuser:appgroup serve.json ./dist/serve.json

USER appuser
EXPOSE 3000
CMD ["serve", "-s", "dist", "-l", "3000"]
```

Note: The scaffold copies tenant assets and generated files into `frontend/.tenant-inject/` before building, then cleans up after the Docker build completes. This directory is inside the build context so Docker COPY can access it. The `create.sh` and `update.sh` scripts handle this copy/cleanup automatically.

- [ ] **Step 4: Create `whitelabel/templates/Dockerfile.backend`**

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

RUN useradd -m -u 1000 appuser && mkdir -p /app/logs && chown appuser:appuser /app/logs

COPY --chown=appuser:appuser . .

USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "10"]
```

This is identical to the existing backend Dockerfile — the backend gets all its config from env vars.

- [ ] **Step 5: Create `whitelabel/templates/Dockerfile.bot`**

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

RUN useradd -m -u 1000 appuser

COPY --chown=appuser:appuser . .

# Inject tenant brand config (copied into build context by scaffold before build)
COPY --chown=appuser:appuser brand_config.py ./brand_config.py

# Replace hardcoded brand strings with tenant brand name
# This operates on the copied source inside the image, not on the repo
RUN sed -i 's/Infinity Boost/__BRAND_NAME__/g' main.py && \
    find cogs/ -name '*.py' -exec sed -i 's/Infinity Boost/__BRAND_NAME__/g' {} + && \
    sed -i 's|discord\.gg/infinityboost|__DISCORD_INVITE_PATH__|g' main.py && \
    find cogs/ -name '*.py' -exec sed -i 's|discord\.gg/infinityboost|__DISCORD_INVITE_PATH__|g' {} + && \
    sed -i 's|infinityboost\.me|__FRONTEND_DOMAIN__|g' main.py && \
    find cogs/ -name '*.py' -exec sed -i 's|infinityboost\.me|__FRONTEND_DOMAIN__|g' {} +

USER appuser
CMD ["python", "main.py"]
```

- [ ] **Step 6: Create `whitelabel/templates/brand_config.py.template`**

```python
# Auto-generated by whitelabel scaffold — do not edit manually
# Tenant: __TENANT_ID__

BRAND_NAME = "__BRAND_NAME__"
BRAND_SHORT = "__BRAND_SHORT__"
BRAND_URL = "https://__FRONTEND_DOMAIN__"
DISCORD_INVITE = "__DISCORD_INVITE__"
SUPPORT_EMAIL = "__SUPPORT_EMAIL__"
EMBED_FOOTER = "__BRAND_NAME__"
```

- [ ] **Step 7: Create `whitelabel/templates/index.html.template`**

```html
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <link rel="icon" href="/favicon.ico" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />

    <!-- Primary SEO Meta Tags -->
    <title>__BRAND_NAME__ | __BRAND_TAGLINE__</title>
    <meta name="title" content="__BRAND_NAME__ | __BRAND_TAGLINE__" />
    <meta name="description" content="__BRAND_TAGLINE__. Mythic+ dungeons, raid carries, PvP rating boost, leveling, and achievements. Pay with gold, 100% safe and legit." />
    <meta name="author" content="__BRAND_NAME__" />
    <meta name="robots" content="index, follow" />
    <link rel="canonical" href="https://__FRONTEND_DOMAIN__/" />

    <!-- Open Graph / Facebook -->
    <meta property="og:type" content="website" />
    <meta property="og:url" content="https://__FRONTEND_DOMAIN__/" />
    <meta property="og:title" content="__BRAND_NAME__ | __BRAND_TAGLINE__" />
    <meta property="og:description" content="__BRAND_TAGLINE__. Mythic+ dungeons, raid carries, PvP boost, leveling. Pay with gold, 100% safe!" />
    <meta property="og:image" content="https://__FRONTEND_DOMAIN__/og-image.png" />
    <meta property="og:image:width" content="1080" />
    <meta property="og:image:height" content="1920" />
    <meta property="og:site_name" content="__BRAND_NAME__" />
    <meta property="og:locale" content="en_US" />

    <!-- Twitter Card -->
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:url" content="https://__FRONTEND_DOMAIN__/" />
    <meta name="twitter:title" content="__BRAND_NAME__ | __BRAND_TAGLINE__" />
    <meta name="twitter:description" content="__BRAND_TAGLINE__. Mythic+ dungeons, raid carries, PvP boost, leveling. Pay with gold, 100% safe!" />
    <meta name="twitter:image" content="https://__FRONTEND_DOMAIN__/og-image.png" />

    <!-- Google Fonts -->
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@400;600;700;900&family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet" />

    <link rel="preconnect" href="https://cdn.discordapp.com" crossorigin />
    <link rel="dns-prefetch" href="https://cdn.discordapp.com" />

    <!-- PWA Meta Tags -->
    <meta name="theme-color" content="__THEME_COLOR__" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
    <meta name="apple-mobile-web-app-title" content="__BRAND_SHORT__" />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="application-name" content="__BRAND_NAME__" />
    <meta name="msapplication-TileColor" content="__THEME_COLOR__" />
    <meta name="msapplication-tap-highlight" content="no" />

    <link rel="manifest" href="/manifest.json" />
    <link rel="apple-touch-icon" href="/pwa-192x192.png" />
    <link rel="apple-touch-startup-image" href="/pwa-192x192.png" />

    <!-- Structured Data -->
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Organization",
      "name": "__BRAND_NAME__",
      "url": "https://__FRONTEND_DOMAIN__",
      "logo": "https://__FRONTEND_DOMAIN__/logo.png",
      "description": "__BRAND_TAGLINE__",
      "sameAs": ["__DISCORD_INVITE__"],
      "contactPoint": {
        "@type": "ContactPoint",
        "contactType": "customer service",
        "availableLanguage": "English"
      }
    }
    </script>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "WebSite",
      "name": "__BRAND_NAME__",
      "url": "https://__FRONTEND_DOMAIN__",
      "description": "__BRAND_TAGLINE__"
    }
    </script>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 8: Create `whitelabel/templates/manifest.json.template`**

```json
{
  "name": "__BRAND_NAME__",
  "short_name": "__BRAND_SHORT__",
  "description": "__BRAND_TAGLINE__",
  "start_url": "/",
  "display": "standalone",
  "background_color": "__BG_COLOR__",
  "theme_color": "__THEME_COLOR__",
  "id": "/",
  "orientation": "portrait-primary",
  "icons": [
    {
      "src": "/pwa-192x192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "any"
    },
    {
      "src": "/pwa-512x512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "any"
    }
  ],
  "categories": ["games", "entertainment", "shopping"],
  "shortcuts": [
    {
      "name": "My Orders",
      "short_name": "Orders",
      "url": "/orders"
    },
    {
      "name": "Browse Services",
      "short_name": "Services",
      "url": "/services"
    }
  ]
}
```

- [ ] **Step 9: Commit all templates**

```bash
git add whitelabel/templates/
git commit -m "feat(whitelabel): add all templates (compose, Dockerfiles, env, brand, HTML, manifest)"
```

---

## Task 3: Config Generator (`lib/generate.sh`)

**Files:**
- Create: `whitelabel/lib/generate.sh`

This file contains the `generate_configs` function that reads `tenant.yaml` and renders all templates into `.generated/`.

- [ ] **Step 1: Create `whitelabel/lib/generate.sh`**

```bash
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

  local admin_role booster_role advertiser_role
  admin_role="$(yq eval '.discord.admin_role_id' "$yaml")"
  booster_role="$(yq eval '.discord.booster_role_id' "$yaml")"
  advertiser_role="$(yq eval '.discord.advertiser_role_id' "$yaml")"

  # Channels
  local ch_orders ch_tickets ch_apps ch_payout ch_status
  ch_orders="$(yq eval '.discord.channels.orders // "0"' "$yaml")"
  ch_tickets="$(yq eval '.discord.channels.tickets_category // "0"' "$yaml")"
  ch_apps="$(yq eval '.discord.channels.applications // "0"' "$yaml")"
  ch_payout="$(yq eval '.discord.channels.payout // "0"' "$yaml")"
  ch_status="$(yq eval '.discord.channels.order_status // "0"' "$yaml")"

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

  # Redis DB index — assign based on tenant position
  local redis_db
  redis_db="$(yq eval '.ports.redis_db // 0' "$yaml")"
  # If not set, auto-assign based on count of existing tenants
  if [[ "$redis_db" == "0" || "$redis_db" == "null" ]]; then
    local count=1
    for d in "$TENANTS_DIR"/*/; do
      [[ -d "$d" ]] && count=$((count + 1))
    done
    redis_db="$count"
  fi

  # Redis password (from host env, shared with Infinity Boost)
  local redis_password="${REDIS_PASSWORD:?REDIS_PASSWORD must be set in environment}"

  # Discord invite path (strip https://discord.gg/ prefix for sed)
  local discord_invite_path
  discord_invite_path="$(echo "$discord_invite" | sed 's|https://||')"

  # ── Render templates ──────────────────────────────────────────────

  # Helper: replace all __PLACEHOLDERS__ in a template file
  render_template() {
    local src="$1" dst="$2"
    cp "$src" "$dst"
    sed -i \
      -e "s|__TENANT_ID__|${tenant_id}|g" \
      -e "s|__BRAND_NAME__|${brand_name}|g" \
      -e "s|__BRAND_SHORT__|${brand_short}|g" \
      -e "s|__BRAND_TAGLINE__|${brand_tagline}|g" \
      -e "s|__SUPPORT_EMAIL__|${support_email}|g" \
      -e "s|__DISCORD_INVITE__|${discord_invite}|g" \
      -e "s|__DISCORD_INVITE_PATH__|${discord_invite_path}|g" \
      -e "s|__FRONTEND_DOMAIN__|${frontend_domain}|g" \
      -e "s|__API_DOMAIN__|${api_domain}|g" \
      -e "s|__PRIMARY_COLOR__|${primary_color}|g" \
      -e "s|__ACCENT_COLOR__|${accent_color}|g" \
      -e "s|__BG_COLOR__|${bg_color}|g" \
      -e "s|__CARD_COLOR__|${card_color}|g" \
      -e "s|__GOLD_COLOR__|${gold_color}|g" \
      -e "s|__THEME_COLOR__|${theme_color}|g" \
      -e "s|__DISCORD_BOT_TOKEN__|${bot_token}|g" \
      -e "s|__DISCORD_CLIENT_ID__|${client_id}|g" \
      -e "s|__DISCORD_CLIENT_SECRET__|${client_secret}|g" \
      -e "s|__DISCORD_GUILD_ID__|${guild_id}|g" \
      -e "s|__ADMIN_ROLE_ID__|${admin_role}|g" \
      -e "s|__BOOSTER_ROLE_ID__|${booster_role}|g" \
      -e "s|__ADVERTISER_ROLE_ID__|${advertiser_role}|g" \
      -e "s|__ORDER_CHANNEL_ID__|${ch_orders}|g" \
      -e "s|__TICKET_CATEGORY_ID__|${ch_tickets}|g" \
      -e "s|__BOOSTER_APPLICATIONS_CHANNEL_ID__|${ch_apps}|g" \
      -e "s|__ADVERTISER_APPLICATIONS_CHANNEL_ID__|${ch_adv_apps}|g" \
      -e "s|__WFPAYMENT_CATEGORY_ID__|${ch_payout}|g" \
      -e "s|__ORDER_STATUS_CHANNEL_ID__|${ch_status}|g" \
      -e "s|__AUDIT_LOG_CHANNEL_ID__|${ch_audit}|g" \
      -e "s|__TRANSCRIPT_CHANNEL_ID__|${ch_transcript}|g" \
      -e "s|__CREATE_ORDER_CHANNEL_ID__|${ch_create_order}|g" \
      -e "s|__DISPUTE_CATEGORY_ID__|${ch_dispute}|g" \
      -e "s|__DB_PASSWORD__|${db_password}|g" \
      -e "s|__SECRET_KEY__|${secret_key}|g" \
      -e "s|__BOT_API_KEY__|${bot_api_key}|g" \
      -e "s|__VAPID_PRIVATE_KEY__|${vapid_private}|g" \
      -e "s|__VAPID_PUBLIC_KEY__|${vapid_public}|g" \
      -e "s|__BACKEND_PORT__|${backend_port}|g" \
      -e "s|__FRONTEND_PORT__|${frontend_port}|g" \
      -e "s|__REDIS_DB__|${redis_db}|g" \
      -e "s|__REDIS_PASSWORD__|${redis_password}|g" \
      -e "s|__REPO_ROOT__|${REPO_ROOT}|g" \
      -e "s|__GENERATED_DIR__|${gen_dir}|g" \
      -e "s|__TENANT_ASSETS_CONTEXT__|${tenant_dir}/assets|g" \
      -e "s|__TENANT_GENERATED_CONTEXT__|${gen_dir}|g" \
      -e "s|__TENANT_BRAND_CONFIG__|${gen_dir}/brand_config.py|g" \
      "$dst"
  }

  render_template "$TEMPLATES_DIR/env.template" "$gen_dir/.env"
  render_template "$TEMPLATES_DIR/docker-compose.tenant.yml" "$gen_dir/docker-compose.yml"
  render_template "$TEMPLATES_DIR/Dockerfile.frontend" "$gen_dir/Dockerfile.frontend"
  render_template "$TEMPLATES_DIR/Dockerfile.backend" "$gen_dir/Dockerfile.backend"
  render_template "$TEMPLATES_DIR/Dockerfile.bot" "$gen_dir/Dockerfile.bot"
  render_template "$TEMPLATES_DIR/brand_config.py.template" "$gen_dir/brand_config.py"
  render_template "$TEMPLATES_DIR/index.html.template" "$gen_dir/index.html"
  render_template "$TEMPLATES_DIR/manifest.json.template" "$gen_dir/manifest.json"

  log_ok "Generated configs in $gen_dir"
}
```

- [ ] **Step 2: Verify syntax**

Run: `bash -n whitelabel/lib/generate.sh`
Expected: no output (success)

- [ ] **Step 3: Commit**

```bash
git add whitelabel/lib/generate.sh
git commit -m "feat(whitelabel): add config generator (generate.sh)"
```

---

## Task 4: Create Tenant Command (`lib/create.sh`)

**Files:**
- Create: `whitelabel/lib/create.sh`

- [ ] **Step 1: Create `whitelabel/lib/create.sh`**

```bash
#!/usr/bin/env bash
# whitelabel/lib/create.sh — provision and deploy a new tenant
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/generate.sh"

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
  local db_name="${tenant_id}_db"
  local db_user="${tenant_id}_user"

  # Create database and user via the shared Postgres container
  docker exec wow_pos_db psql -U postgres -c "CREATE DATABASE ${db_name};" 2>/dev/null || log_warn "Database '${db_name}' already exists"
  docker exec wow_pos_db psql -U postgres -c "CREATE USER ${db_user} WITH PASSWORD '${db_password}';" 2>/dev/null || log_warn "User '${db_user}' already exists"
  docker exec wow_pos_db psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE ${db_name} TO ${db_user};"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "GRANT ALL ON SCHEMA public TO ${db_user};"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO ${db_user};"
  docker exec wow_pos_db psql -U postgres -d "${db_name}" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO ${db_user};"
  log_ok "Database '${db_name}' provisioned"

  # Run Alembic migrations
  log_info "Running migrations..."
  local migration_db_url="postgresql+asyncpg://postgres:${DB_PASSWORD}@localhost:5432/${db_name}?ssl=disable"
  docker exec -e DATABASE_URL="postgresql+asyncpg://postgres:${DB_PASSWORD}@localhost:5432/${db_name}" wow_pos_backend bash -c "cd /app && python -m alembic upgrade head" 2>&1 || {
    # If backend container doesn't have alembic access, run via a temp container
    log_warn "Running migrations via temp container..."
    docker run --rm --network whitelabel_net \
      -e DATABASE_URL="postgresql+asyncpg://postgres:${DB_PASSWORD}@wow_pos_db:5432/${db_name}" \
      -v "${REPO_ROOT}/backend:/app" \
      -w /app \
      python:3.12-slim \
      bash -c "pip install -q alembic asyncpg sqlalchemy psycopg2-binary && alembic upgrade head"
  }
  log_ok "Migrations complete"

  # ── Step 3: Generate Configs ────────────────────────────────────
  generate_configs "$tenant_id"

  # ── Step 4: Ensure Docker network ──────────────────────────────
  ensure_network

  # ── Step 5: Build and Start ─────────────────────────────────────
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
  docker compose -f "$gen_dir/docker-compose.yml" build --no-cache

  # Clean up injected files from build contexts
  rm -rf "$inject_dir"
  rm -f "$REPO_ROOT/bot/brand_config.py"

  log_info "Starting containers..."
  docker compose -f "$gen_dir/docker-compose.yml" up -d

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
  echo "  Database:   ${db_name}"
  echo "  Containers: ${status_now}"
  echo ""
  echo "  Next steps:"
  echo "    1. Configure Cloudflare Tunnel to route ${frontend_domain} -> localhost:${frontend_port}"
  echo "    2. Configure Cloudflare Tunnel to route $(yq eval '.domain.api' "$yaml") -> localhost:${backend_port}"
  echo "    3. Set up Discord OAuth redirect URI: https://${frontend_domain}/auth/callback"
  echo ""
}
```

- [ ] **Step 2: Verify syntax**

Run: `bash -n whitelabel/lib/create.sh`
Expected: no output (success)

- [ ] **Step 3: Commit**

```bash
git add whitelabel/lib/create.sh
git commit -m "feat(whitelabel): add create-tenant command"
```

---

## Task 5: Update & Destroy Commands (`lib/update.sh`, `lib/destroy.sh`, `lib/list.sh`)

**Files:**
- Create: `whitelabel/lib/update.sh`
- Create: `whitelabel/lib/destroy.sh`
- Create: `whitelabel/lib/list.sh`

- [ ] **Step 1: Create `whitelabel/lib/update.sh`**

```bash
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
```

- [ ] **Step 2: Create `whitelabel/lib/destroy.sh`**

```bash
#!/usr/bin/env bash
# whitelabel/lib/destroy.sh — tear down a tenant
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
require_yq

destroy_tenant() {
  local tenant_id="$1"
  local drop_db="${2:-false}"

  log_info "=== Destroying tenant '$tenant_id' ==="
  validate_tenant_id "$tenant_id"

  local gen_dir="$TENANTS_DIR/$tenant_id/.generated"

  # Stop and remove containers
  if [[ -f "$gen_dir/docker-compose.yml" ]]; then
    log_info "Stopping containers..."
    docker compose -f "$gen_dir/docker-compose.yml" down -v --remove-orphans 2>/dev/null || true
    log_ok "Containers stopped"
  else
    # Try stopping by container name
    for svc in backend bot frontend; do
      docker rm -f "${tenant_id}_${svc}" 2>/dev/null || true
    done
  fi

  # Remove images
  for svc in backend bot frontend; do
    docker rmi "${tenant_id}-${svc}" 2>/dev/null || true
  done

  # Drop database if requested
  if [[ "$drop_db" == "true" ]]; then
    log_warn "Dropping database '${tenant_id}_db'..."
    read -p "Are you sure? This cannot be undone. [y/N] " confirm
    if [[ "$confirm" == "y" || "$confirm" == "Y" ]]; then
      docker exec wow_pos_db psql -U postgres -c "DROP DATABASE IF EXISTS ${tenant_id}_db;"
      docker exec wow_pos_db psql -U postgres -c "DROP USER IF EXISTS ${tenant_id}_user;"
      log_ok "Database dropped"
    else
      log_info "Database preserved"
    fi
  fi

  # Clean up generated files
  if [[ -d "$gen_dir" ]]; then
    rm -rf "$gen_dir"
    log_ok "Generated files removed"
  fi

  log_ok "Tenant '$tenant_id' destroyed"
}
```

- [ ] **Step 3: Create `whitelabel/lib/list.sh`**

```bash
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
```

- [ ] **Step 4: Verify syntax for all three files**

Run: `bash -n whitelabel/lib/update.sh && bash -n whitelabel/lib/destroy.sh && bash -n whitelabel/lib/list.sh && echo "All OK"`
Expected: `All OK`

- [ ] **Step 5: Commit**

```bash
git add whitelabel/lib/update.sh whitelabel/lib/destroy.sh whitelabel/lib/list.sh
git commit -m "feat(whitelabel): add update, destroy, and list commands"
```

---

## Task 6: CLI Entry Point (`cli.sh`)

**Files:**
- Create: `whitelabel/cli.sh`

- [ ] **Step 1: Create `whitelabel/cli.sh`**

```bash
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
  $(basename "$0") create oblivion
  $(basename "$0") update oblivion --migrate
  $(basename "$0") update-all
  $(basename "$0") destroy oblivion --drop-db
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
```

- [ ] **Step 2: Make executable**

Run: `chmod +x whitelabel/cli.sh`

- [ ] **Step 3: Verify syntax**

Run: `bash -n whitelabel/cli.sh`
Expected: no output (success)

- [ ] **Step 4: Commit**

```bash
git add whitelabel/cli.sh
git commit -m "feat(whitelabel): add CLI entry point"
```

---

## Task 7: Gitignore, README, and Sample Tenant

**Files:**
- Create: `whitelabel/.gitignore`
- Create: `whitelabel/tenants/.gitkeep`
- Create: `whitelabel/README.md`
- Create: `whitelabel/tenants/example/tenant.yaml` (sample config)

- [ ] **Step 1: Create `whitelabel/.gitignore`**

```
# Ignore generated files (contain secrets)
tenants/*/.generated/
```

Also add to `frontend/.gitignore`:
```
.tenant-inject/
```

Also add to `bot/.gitignore` (create if it doesn't exist):
```
brand_config.py
```

- [ ] **Step 2: Create `whitelabel/tenants/.gitkeep`**

Empty file — ensures the directory exists in git.

- [ ] **Step 3: Create `whitelabel/README.md`**

```markdown
# White-Label Scaffold

Deploy branded clones of the Infinity Boost platform for new clients.

## Prerequisites

- `yq` installed: `sudo wget -qO /usr/local/bin/yq https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 && sudo chmod +x /usr/local/bin/yq`
- Docker and Docker Compose
- Access to the shared Postgres container (`wow_pos_db`)

## Quick Start

### 1. Create tenant config

```bash
mkdir -p tenants/oblivion/assets
# Copy brand assets (logo.png, favicon.ico, og-image.png, pwa-192.png, pwa-512.png)
cp ~/client-assets/* tenants/oblivion/assets/
# Edit tenant config
cp tenants/example/tenant.yaml tenants/oblivion/tenant.yaml
vim tenants/oblivion/tenant.yaml
```

### 2. Set secrets

```bash
export OBLIVION_BOT_TOKEN="..."
export OBLIVION_CLIENT_SECRET="..."
export OBLIVION_DB_PASSWORD="$(openssl rand -hex 32)"
export OBLIVION_SECRET_KEY="$(openssl rand -hex 32)"
export OBLIVION_BOT_API_KEY="$(openssl rand -hex 32)"
export OBLIVION_VAPID_PRIVATE="..."
export OBLIVION_VAPID_PUBLIC="..."
export REDIS_PASSWORD="..."  # same as existing deployment
export DB_PASSWORD="..."      # postgres superuser password
```

### 3. Deploy

```bash
./cli.sh create oblivion
```

### 4. Configure DNS

Point `oblivionboost.gg` and `api.oblivionboost.gg` to the VPS via Cloudflare Tunnel.

## Commands

| Command | Description |
|---------|-------------|
| `./cli.sh create <id>` | Create and deploy a new tenant |
| `./cli.sh update <id> [--migrate]` | Rebuild and redeploy a tenant |
| `./cli.sh update-all [--migrate]` | Rebuild and redeploy all tenants |
| `./cli.sh destroy <id> [--drop-db]` | Tear down a tenant |
| `./cli.sh list` | List all tenants |
```

- [ ] **Step 4: Create `whitelabel/tenants/example/tenant.yaml`**

```yaml
# Example tenant configuration — copy and modify for each new client
# See docs/superpowers/specs/2026-04-08-whitelabel-scaffold-design.md for full schema

tenant_id: example

brand:
  name: "Example Boost"
  short_name: "Example"
  tagline: "Premium WoW Boosting Services"
  support_email: "support@example.com"
  discord_invite: "https://discord.gg/example"

domain:
  frontend: "exampleboost.com"
  api: "api.exampleboost.com"

theme:
  primary_color: "#ff4444"
  accent_color: "#cc0000"
  bg_color: "#080812"
  card_color: "#0f0e1c"
  gold_color: "#FFD100"
  theme_color: "#d4a017"

discord:
  bot_token: "${EXAMPLE_BOT_TOKEN}"
  client_id: "000000000000000000"
  client_secret: "${EXAMPLE_CLIENT_SECRET}"
  guild_id: "000000000000000000"
  admin_role_id: "000000000000000000"
  booster_role_id: "000000000000000000"
  advertiser_role_id: "000000000000000000"
  channels:
    orders: "000000000000000000"
    tickets_category: "000000000000000000"
    applications: "000000000000000000"
    advertiser_applications: "000000000000000000"
    payout: "000000000000000000"
    order_status: "000000000000000000"
    audit_log: "000000000000000000"
    transcript: "000000000000000000"
    create_order: "000000000000000000"
    dispute_category: "000000000000000000"

secrets:
  db_password: "${EXAMPLE_DB_PASSWORD}"
  secret_key: "${EXAMPLE_SECRET_KEY}"
  bot_api_key: "${EXAMPLE_BOT_API_KEY}"
  vapid_private_key: "${EXAMPLE_VAPID_PRIVATE}"
  vapid_public_key: "${EXAMPLE_VAPID_PUBLIC}"

ports:
  backend: 8010
  frontend: 3010
```

- [ ] **Step 5: Commit**

```bash
git add whitelabel/.gitignore whitelabel/tenants/.gitkeep whitelabel/README.md whitelabel/tenants/example/tenant.yaml
git commit -m "feat(whitelabel): add gitignore, README, and example tenant config"
```

---

## Task 8: End-to-End Smoke Test

**Files:** None (testing only)

This task validates the full pipeline by doing a dry-run of config generation (without actually deploying).

- [ ] **Step 1: Install yq on the VPS**

Run:
```bash
ssh root@91.98.234.106 "wget -qO /usr/local/bin/yq https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 && chmod +x /usr/local/bin/yq && yq --version"
```
Expected: `yq (https://github.com/mikefarah/yq/) version v4.x.x`

- [ ] **Step 2: Push code to VPS and test config generation**

```bash
git push origin main
ssh root@91.98.234.106 "cd /root/InfinityBoostAPP && git pull origin main"
```

- [ ] **Step 3: Create a test tenant config on VPS**

```bash
ssh root@91.98.234.106 bash <<'REMOTE'
cd /root/InfinityBoostAPP
mkdir -p whitelabel/tenants/test-tenant/assets

# Create placeholder assets
for f in logo.png favicon.ico og-image.png pwa-192.png pwa-512.png; do
  touch whitelabel/tenants/test-tenant/assets/$f
done

# Copy example config and adjust
cp whitelabel/tenants/example/tenant.yaml whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/example/test-tenant/g' whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/EXAMPLE/TEST_TENANT/g' whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/Example Boost/Test Tenant/g' whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/Example/Test/g' whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/exampleboost.com/test.infinityboost.me/g' whitelabel/tenants/test-tenant/tenant.yaml
sed -i 's/api.test/api-test/g' whitelabel/tenants/test-tenant/tenant.yaml

# Set dummy env vars for secret resolution
export TEST_TENANT_BOT_TOKEN="dummy_token"
export TEST_TENANT_CLIENT_SECRET="dummy_secret"
export TEST_TENANT_DB_PASSWORD="dummy_db_pass"
export TEST_TENANT_SECRET_KEY="dummy_secret_key"
export TEST_TENANT_BOT_API_KEY="dummy_bot_key"
export TEST_TENANT_VAPID_PRIVATE="dummy_vapid_priv"
export TEST_TENANT_VAPID_PUBLIC="dummy_vapid_pub"
export REDIS_PASSWORD="dummy_redis"
export DB_PASSWORD="dummy_db"

# Source generate.sh and run config generation only
source whitelabel/lib/generate.sh
generate_configs test-tenant

# Verify generated files exist
echo "--- Generated files ---"
ls -la whitelabel/tenants/test-tenant/.generated/

echo "--- .env excerpt ---"
head -10 whitelabel/tenants/test-tenant/.generated/.env

echo "--- brand_config.py ---"
cat whitelabel/tenants/test-tenant/.generated/brand_config.py

# Clean up
rm -rf whitelabel/tenants/test-tenant
REMOTE
```

Expected: All generated files exist, .env shows tenant-specific values, brand_config.py shows "Test Tenant".

- [ ] **Step 4: Test CLI help**

```bash
ssh root@91.98.234.106 "cd /root/InfinityBoostAPP && chmod +x whitelabel/cli.sh && whitelabel/cli.sh"
```

Expected: Usage help text with all 5 commands listed.

- [ ] **Step 5: Test list command (should show empty)**

```bash
ssh root@91.98.234.106 "cd /root/InfinityBoostAPP && whitelabel/cli.sh list"
```

Expected: `No tenants found. Create one with: ./cli.sh create <tenant_id>`

- [ ] **Step 6: Commit (no code changes — just verifying)**

No commit needed for this task.

---

## Summary

| Task | Description | Files |
|------|-------------|-------|
| 1 | Shared helpers | `lib/common.sh` |
| 2 | All templates | 8 template files |
| 3 | Config generator | `lib/generate.sh` |
| 4 | Create command | `lib/create.sh` |
| 5 | Update, destroy, list | `lib/update.sh`, `lib/destroy.sh`, `lib/list.sh` |
| 6 | CLI entry point | `cli.sh` |
| 7 | Gitignore, README, example | `.gitignore`, `README.md`, `tenants/example/tenant.yaml` |
| 8 | Smoke test | Dry-run on VPS |
