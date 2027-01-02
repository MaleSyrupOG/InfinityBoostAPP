# White-Label Scaffold

Deploy branded clones of the Infinity Boost platform for new clients.

## Prerequisites

- `yq` installed:

  ```bash
  wget -qO yq https://github.com/mikefarah/yq/releases/download/v4.55.1/yq_linux_amd64
  echo "6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9  yq" | sha256sum -c && sudo install yq /usr/local/bin/yq
  ```

- Docker and Docker Compose
- Access to the shared Postgres container (`wow_pos_db`)

## Quick Start

### 1. Create tenant config

```bash
mkdir -p tenants/larkspire/assets
# Copy brand assets (logo.png, favicon.ico, og-image.png, pwa-192.png, pwa-512.png)
cp ~/client-assets/* tenants/larkspire/assets/
# Edit tenant config
cp tenants/example/tenant.yaml tenants/larkspire/tenant.yaml
vim tenants/larkspire/tenant.yaml
```

`discord.owner_id` is the Discord ID of the client. Their account is an admin from the first time that they sign in, and the only
one that gives permissions to the other admins, in **Admin → Users**, and that changes Rates & Rewards. Without it nobody can.

### 2. Set secrets

```bash
export LARKSPIRE_BOT_TOKEN="..."
export LARKSPIRE_CLIENT_SECRET="..."
export LARKSPIRE_DB_PASSWORD="$(openssl rand -hex 32)"
export LARKSPIRE_SECRET_KEY="$(openssl rand -hex 32)"
export LARKSPIRE_BOT_API_KEY="$(openssl rand -hex 32)"
export LARKSPIRE_VAPID_PRIVATE="..."
export LARKSPIRE_VAPID_PUBLIC="..."
export REDIS_PASSWORD="..."  # same as existing deployment
export DB_PASSWORD="..."      # postgres superuser password
```

### 3. Deploy

```bash
./cli.sh create larkspire
```

### 4. Configure DNS

Point `larkspire.example` and `api.larkspire.example` to the VPS, with the same rules as the main website: the step 4 of the
[README](../README.md) says what gets in and what does not.

## Commands

| Command | Description |
|---------|-------------|
| `./cli.sh create <id>` | Create and deploy a new tenant |
| `./cli.sh update <id> [--migrate]` | Rebuild and redeploy a tenant. `--migrate` brings its database up to date too |
| `./cli.sh update-all [--migrate]` | Rebuild and redeploy all tenants |
| `./cli.sh destroy <id> [--drop-db]` | Tear down a tenant: its containers, its images, its uploads and what it has in Redis. `--drop-db` takes its database too |
| `./cli.sh list` | List all tenants |

Each tenant is a Compose project of its own, `whitelabel-<id>`. To look at one by hand, say which one it is:

```bash
docker compose -p whitelabel-larkspire -f tenants/larkspire/.generated/docker-compose.yml ps
```

They share one Redis, and each one has a database of its own there, from 1 to 15. The first update or `create` gives it one that no
other tenant has, and the next ones keep it. To choose it, write `redis_db` under `ports` in its `tenant.yaml`. `destroy` empties the
one of the tenant, unless another tenant has the same number: then it says so and leaves it.

The backend of each tenant goes in its database with a user of its own, `<id>_user`, which reads and writes rows and nothing more. It
goes in no other database of that PostgreSQL, and takes up to 80 connections of its 200. Creating or updating a tenant says it of every
database that there is: if you have another one there, give `CONNECT` to its user. The
tables are made and changed as `postgres`, with the `DB_PASSWORD` of step 2. In a tenant that exists already, every update leaves that user
so: `./cli.sh update <id>`, or `./cli.sh update-all` for all of them. If the database has something that the app does not make and that can
run by itself, such as a function, a trigger, a view or another schema, the update stops, says what it is, and the version of before goes on
running. Read it in `psql` with `\sf`, `\d+`, `\do+` or `\dn+`, without using it, drop it, and run the update again.

The id of a tenant has lowercase letters, digits and hyphens: `my-copy` is the database `my-copy_db`.

## Tenants from before each one was a project

All of them were the same Compose project, `generated`: creating or updating one removed the containers of the others. If you have
several, only the last one that you created or updated is running. Update them all once.

First look for `discord.owner_id` in the `tenant.yaml` of each one, and write it where it is missing. Without it the update only
warns, and nobody can give permissions to the admins of that tenant, nor change its Rates & Rewards. Then, with the secrets of step 2 in the environment:

```bash
./whitelabel/cli.sh update-all --migrate
```

The containers and the uploads need nothing by hand. The update of each tenant removes the containers that it has from then, only
its own, and starts it as its own project. It has the same database and the same uploads: they are in the volume of always,
`generated_<id>_uploads`, also in a new tenant. Destroying a tenant from then works too, without updating it first. The images
`generated-backend`, `generated-bot` and `generated-frontend` are left: remove them with `docker rmi` when every tenant is updated.

Some of them could have the same Redis database. The update leaves it to the last one and gives another to each of the rest, whose
people sign in again.

## Updating All Tenants

A copy from before `discord.owner_id` needs it in its `tenant.yaml` before the update. Do not write it in the `.env` of the copy:
every update makes that file again.

After pulling new code:

```bash
cd /opt/InfinityBoostAPP
sudo sh scripts/backup.sh  # the databases and the uploads of the tenants are in it too
git pull origin main
# Update Infinity Boost (existing)
docker compose up -d --build --wait
docker compose up -d --wait --no-deps --force-recreate prometheus grafana
# Update all white-label tenants, and bring the database of each one up to date with the backend that was just built, before it starts
./whitelabel/cli.sh update-all --migrate
```

It needs `DB_PASSWORD` and the other secrets of step 2 in the environment. Without `--migrate` the databases stay as they are, and the
new code can ask for what they do not have: leave it out only if the update has no new file in `backend/alembic/versions`. An admin
of a copy who had every permission as `"*"`, for example, has none until its database is up to date.

## Tenant Config

See `tenants/example/tenant.yaml` for a complete example with all fields documented.
See `docs/superpowers/specs/2026-04-08-whitelabel-scaffold-design.md` for the full design spec.
