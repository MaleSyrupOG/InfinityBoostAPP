#!/bin/bash
# Executed by PostgreSQL docker-entrypoint on first database init.
# Sets the app.db_password GUC so the SQL script can read it safely,
# then runs the SQL that creates the app_user role.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "SET app.db_password = '${APP_DB_PASSWORD}';" \
  -f /usr/local/share/init-user.sql
