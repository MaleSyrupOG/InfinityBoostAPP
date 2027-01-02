-- Create a dedicated application user with least-privilege access.
-- This script runs once on first database initialisation (via /docker-entrypoint-initdb.d/).
-- The password is injected from the APP_DB_PASSWORD environment variable.
--
-- IMPORTANT: Migrations (Alembic) should still run as the postgres superuser
-- because they need CREATE TABLE / ALTER TYPE privileges.  Only the runtime
-- application (backend) should connect as app_user.

-- psql variable interpolation: the value comes from PGPASSWORD-style env or
-- the -v flag.  docker-entrypoint runs .sql files with psql, so we use \set
-- with the environment variable via the shell wrapper (see init-app-user.sh).

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'app_user') THEN
        EXECUTE format('CREATE USER app_user WITH PASSWORD %L', current_setting('app.db_password'));
    END IF;
END
$$;

-- Grant connect on the database, and to nobody else: PostgreSQL lets everybody in every database until somebody says another thing. The copies
-- for clients have a user each in this same server (whitelabel/lib/common.sh says it again for the databases that are made later)
DO $$
DECLARE
    name text;
BEGIN
    FOR name IN SELECT datname FROM pg_catalog.pg_database LOOP
        EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', name);
    END LOOP;
END
$$;
GRANT CONNECT ON DATABASE wow_pos TO app_user;

-- Grant schema usage
GRANT USAGE ON SCHEMA public TO app_user;

-- Grant DML on all existing tables
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;

-- Grant sequence usage (for serial/identity columns)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;

-- Ensure future tables/sequences created by postgres also grant to app_user
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user;
