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

`discord.owner_id` is the Discord ID of the client. Their account is an admin from the first time that they sign in, and the only
one that gives permissions to the other admins, in **Admin → Users**. Without it nobody can.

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
| `./cli.sh update <id> [--migrate]` | Rebuild and redeploy a tenant. `--migrate` brings its database up to date too |
| `./cli.sh update-all [--migrate]` | Rebuild and redeploy all tenants |
| `./cli.sh destroy <id> [--drop-db]` | Tear down a tenant |
| `./cli.sh list` | List all tenants |

## Updating All Tenants

A copy from before `discord.owner_id` needs it in its `tenant.yaml` before the update. Do not write it in the `.env` of the copy:
every update makes that file again.

After pulling new code:

```bash
cd /root/InfinityBoostAPP
git pull origin main
# Update Infinity Boost (existing)
docker compose up -d --build backend bot frontend
# Update all white-label tenants, and bring the database of each one up to date with the backend that was just built, before it starts
./whitelabel/cli.sh update-all --migrate
```

It needs `DB_PASSWORD` and the other secrets of step 2 in the environment. Without `--migrate` the databases stay as they are, and the
new code can ask for what they do not have: leave it out only if the update has no new file in `backend/alembic/versions`. An admin
of a copy who had every permission as `"*"`, for example, has none until its database is up to date.

## Tenant Config

See `tenants/example/tenant.yaml` for a complete example with all fields documented.
See `docs/superpowers/specs/2026-04-08-whitelabel-scaffold-design.md` for the full design spec.
