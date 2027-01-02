# White-Label Scaffold Design Spec

**Date:** 2026-04-08
**Status:** Approved
**Scope:** Tooling to deploy branded clones of the Infinity Boost platform (webapp + bot) for new clients

---

## 1. Overview

The white-label scaffold is a CLI tool that lives in `whitelabel/` at the repo root. It generates per-tenant Docker deployments from a single `tenant.yaml` config file, without modifying the existing application codebase. Each tenant gets their own brand, domain, Discord bot, and isolated database — all running on the same VPS.

### What's Included Per Tenant
- Frontend (Vite SPA) — tenant-branded build
- Backend (FastAPI) — shared code, isolated DB
- Bot (discord.py) — shared code, tenant-branded strings
- Isolated PostgreSQL database (shared Postgres instance)
- Shared Redis instance

### What's NOT Included
- WoW addon (stays Infinity Boost only)
- Companion app (stays Infinity Boost only)

### Operational Model
- Operator: you (infrastructure, code updates, deploys)
- Client: admin role on their webapp (orders, boosters, services)
- All tenants run the same code version — `update-all` rebuilds everyone

---

## 2. Directory Structure

```
whitelabel/
├── cli.sh                          # Main CLI entry point
├── lib/
│   ├── create.sh                   # create-tenant
│   ├── update.sh                   # update-tenant / update-all
│   ├── destroy.sh                  # destroy-tenant
│   ├── list.sh                     # list-tenants
│   └── common.sh                   # shared helpers (logging, validation, yaml parsing)
├── templates/
│   ├── docker-compose.tenant.yml   # per-tenant compose template
│   ├── Dockerfile.frontend         # frontend build with brand injection
│   ├── Dockerfile.backend          # backend build (same code, different env)
│   ├── Dockerfile.bot              # bot build with brand string replacement
│   ├── .env.tenant                 # env var template
│   ├── brand_config.py.j2          # bot brand config template
│   ├── index.html.j2               # frontend HTML with SEO/meta tags
│   └── manifest.json.j2            # PWA manifest template
├── tenants/
│   └── {tenant_id}/
│       ├── tenant.yaml             # single source of truth
│       ├── assets/                 # logo.png, favicon.ico, og-image.png, pwa-192.png, pwa-512.png
│       └── .generated/             # auto-generated (gitignored)
│           ├── .env
│           ├── docker-compose.yml
│           ├── Dockerfile.frontend
│           ├── Dockerfile.backend
│           ├── Dockerfile.bot
│           ├── brand_config.py
│           ├── index.html
│           └── manifest.json
└── README.md
```

---

## 3. Tenant Configuration

### 3.1 tenant.yaml Schema

```yaml
tenant_id: larkspire                  # alphanumeric + hyphens, used for container/DB names

brand:
  name: "Larkspire Marketplace"       # full brand name
  short_name: "Larkspire"             # abbreviated name
  tagline: "Premium WoW Boosting"     # meta description / tagline
  support_email: "support@larkspire.example"
  discord_invite: "https://discord.gg/your-invite"

domain:
  frontend: "larkspire.example"       # customer-facing domain
  api: "api.larkspire.example"        # API domain

theme:
  primary_color: "#ff4444"            # replaces Infinity Boost cyan (#00d4ff)
  accent_color: "#cc0000"             # secondary accent
  bg_color: "#080812"                 # page background
  card_color: "#0f0e1c"              # card background
  gold_color: "#FFD100"              # gold/currency color
  theme_color: "#d4a017"            # PWA/browser chrome color

discord:
  bot_token: "${LARKSPIRE_BOT_TOKEN}"
  client_id: "123456789"
  client_secret: "${LARKSPIRE_CLIENT_SECRET}"
  guild_id: "987654321"
  admin_role_id: "111111111"
  booster_role_id: "222222222"
  advertiser_role_id: "333333333"
  channels:
    orders: "444444444"
    tickets_category: "555555555"
    applications: "666666666"
    payout: "777777777"
    order_status: "888888888"

secrets:
  db_password: "${LARKSPIRE_DB_PASSWORD}"
  secret_key: "${LARKSPIRE_SECRET_KEY}"
  bot_api_key: "${LARKSPIRE_BOT_API_KEY}"
  vapid_private_key: "${LARKSPIRE_VAPID_PRIVATE}"
  vapid_public_key: "${LARKSPIRE_VAPID_PUBLIC}"

ports:
  backend: 8010                       # host port for backend (mapped to container 8000)
  frontend: 3010                      # host port for frontend (mapped to container 3000)
```

### 3.2 Secret Resolution

Values using `${VAR}` syntax are resolved from host environment variables at generation time. The scaffold fails with an explicit error if any referenced variable is unset. Resolved secrets are written only to `.generated/.env` (gitignored), never to `tenant.yaml`.

### 3.3 Required Assets

The `assets/` directory must contain:
- `logo.png` — main logo (used in frontend header, embeds)
- `favicon.ico` — browser favicon
- `og-image.png` — Open Graph image for social sharing
- `pwa-192.png` — PWA icon 192x192
- `pwa-512.png` — PWA icon 512x512

---

## 4. Build Pipeline

### 4.1 `create-tenant` Flow

```
validate tenant.yaml
    ↓
resolve ${VAR} secrets from host env
    ↓
check port conflicts against existing tenants
    ↓
provision database (CREATE DATABASE + USER + GRANT + run Alembic)
    ↓
generate config files into .generated/
    ↓
build Docker images (frontend, backend, bot)
    ↓
start containers via docker compose
    ↓
wait for health checks
    ↓
print status report
```

### 4.2 Config Generation

The scaffold renders templates using shell-based variable substitution (envsubst or sed). Each template reads values from the parsed `tenant.yaml`.

**Generated files:**

| File | Purpose |
|------|---------|
| `.env` | All env vars for docker-compose and containers |
| `docker-compose.yml` | Per-tenant compose with correct container names, ports, network |
| `Dockerfile.frontend` | Vite build with VITE_* env vars, asset copy, rendered index.html |
| `Dockerfile.backend` | Standard backend build, env vars via .env |
| `Dockerfile.bot` | Bot build with brand_config.py injection + string replacement |
| `brand_config.py` | Python module with brand constants (name, URL, discord invite) |
| `index.html` | Rendered HTML with tenant's title, OG tags, favicon paths |
| `manifest.json` | PWA manifest with tenant's name, colors, icons |

### 4.3 Brand Injection Mechanism

**Frontend:**
- Vite reads `VITE_*` env vars at build time via `import.meta.env`
- `index.html` is rendered from template with tenant's SEO/meta tags, replacing the hardcoded original
- `manifest.json` is rendered from template with tenant's PWA config
- Assets (logo, favicon, OG image, PWA icons) are copied into the build context, replacing Infinity Boost originals
- Tailwind theme colors are overridden via CSS custom properties in a generated `tenant-theme.css` injected into the build

**Backend:**
- Pure `.env` injection — `config.py` already reads all values from environment
- `CORS_ORIGINS`, `FRONTEND_URL`, `APP_NAME`, `DATABASE_URL` all set per tenant
- CSP policy uses `FRONTEND_URL` and `API_URL` from env

**Bot:**
- `brand_config.py` is copied into the bot source tree at build time
- All occurrences of the literal string `"Infinity Boost"` in the bot source are replaced with `brand_config.BRAND_NAME` via sed during the Docker build (operates on a copy, never on the repo source)
- The `brand_config` module is imported in the bot's config to provide brand constants
- Embed footers, welcome messages, help text all reference `brand_config` values

---

## 5. Docker Architecture

### 5.1 Shared vs. Per-Tenant

| Component | Shared | Per-Tenant |
|-----------|--------|------------|
| PostgreSQL container | Yes (wow_pos_db) | Separate database per tenant |
| Redis container | Yes (wow_pos_redis) | Separate DB index per tenant (e.g., `SELECT 1` for larkspire, `SELECT 2` for nova) via `REDIS_DB` env var |
| Backend container | No | Yes ({tenant_id}_backend) |
| Bot container | No | Yes ({tenant_id}_bot) |
| Frontend container | No | Yes ({tenant_id}_frontend) |

### 5.2 Networking

All tenant containers join a shared Docker network (`whitelabel_net`) that the existing `wow_pos_db` and `wow_pos_redis` containers also join. This allows tenants to reach the shared DB/Redis by container name.

The existing Infinity Boost containers are unaffected — they keep their current network and configuration.

### 5.3 Port Allocation

Each tenant gets unique host ports to avoid conflicts:

| Tenant | Backend Port | Frontend Port |
|--------|-------------|---------------|
| (infinity - existing) | 8000 | 3000 |
| larkspire | 8010 | 3010 |
| nova | 8020 | 3020 |
| ... | +10 | +10 |

Cloudflare Tunnel routes each domain to the correct localhost port.

### 5.4 Resource Limits

Each tenant's containers get the same resource limits as the existing deployment:
- Backend: 512MB RAM, 1 CPU
- Bot: 256MB RAM, 0.5 CPU
- Frontend: 128MB RAM, 0.25 CPU

Estimated per tenant: ~900MB RAM. The VPS (15GB) can host ~12 tenants alongside Infinity Boost.

---

## 6. Database Isolation

### 6.1 Per-Tenant Database

Each tenant gets its own database and user within the shared PostgreSQL instance:
- Database: `{tenant_id}_db` (e.g., `larkspire_db`)
- User: `{tenant_id}_user` (e.g., `larkspire_user`)
- Privileges: full access to own database only

### 6.2 Migrations

Alembic migrations run against each tenant's database individually. The `create-tenant` command runs all migrations on the new database. The `update-tenant` command re-runs migrations if needed.

Migration command per tenant:
```bash
DATABASE_URL=postgresql+asyncpg://{user}:{pass}@wow_pos_db:5432/{db} alembic upgrade head
```

---

## 7. CLI Commands

### 7.1 `create <tenant_id>`

Creates a new tenant from scratch.

**Preconditions:** `tenants/{tenant_id}/tenant.yaml` exists, assets directory populated, host env vars set.

**Steps:** Validate → Provision DB → Generate configs → Build images → Start containers → Health check → Report.

**Output:** Running tenant accessible at the configured domain (after Cloudflare tunnel setup).

### 7.2 `update <tenant_id>`

Rebuilds and redeploys a single tenant. Used after `git pull` with new code.

**Steps:** Regenerate configs → Rebuild images → Restart containers → Health check → Report.

Does NOT re-provision the database or re-run migrations unless `--migrate` flag is passed.

### 7.3 `update-all`

Runs `update` for every tenant in `tenants/`. Processes sequentially to avoid resource contention during builds.

### 7.4 `destroy <tenant_id>`

Stops and removes tenant containers and images.

**Flags:**
- `--drop-db` — also drops the tenant's database and user (destructive, requires confirmation)
- Without flag — containers removed, DB preserved for potential recovery

### 7.5 `list`

Shows all tenants with their status:
```
TENANT       DOMAIN              STATUS    CONTAINERS   DB
larkspire    larkspire.example   running   3/3 healthy  larkspire_db (42MB)
nova         novaboost.io        stopped   0/3          nova_db (12MB)
```

---

## 8. Update Workflow

### 8.1 Code Update (All Tenants)

```bash
ssh you@your-server
cd /opt/InfinityBoostAPP
git pull origin main

# Update Infinity Boost (existing)
docker compose up -d --build backend bot frontend

# Update all white-label tenants
./whitelabel/cli.sh update-all
```

### 8.2 Config Change (Single Tenant)

Edit `tenants/larkspire/tenant.yaml`, then:
```bash
./whitelabel/cli.sh update larkspire
```

### 8.3 New Tenant Onboarding

1. Client provides: Discord bot token, guild ID, role IDs, domain, brand assets (logo, colors)
2. Create `tenants/{id}/tenant.yaml` and populate `assets/`
3. Set secrets in host env (`export LARKSPIRE_BOT_TOKEN=...`)
4. Run `./whitelabel/cli.sh create larkspire`
5. Configure Cloudflare tunnel to route domain to tenant ports
6. Client logs in via Discord OAuth on their domain

Estimated time: 30-60 minutes per new client.

---

## 9. Constraints and Limitations

- **Addon not included** — WoW addon stays Infinity Boost branded, not part of white-label
- **Companion app not included** — stays Infinity Boost only
- **Single VPS** — all tenants share one server; capacity ~12 tenants at current resource limits
- **Sequential updates** — `update-all` processes tenants one at a time to avoid build contention
- **Cloudflare tunnel manual** — domain routing to ports is configured manually per tenant
- **No tenant admin UI** — tenant management is CLI-only (you are the operator)
- **Shared Alembic history** — all tenants run the same migration chain; no per-tenant schema divergence
