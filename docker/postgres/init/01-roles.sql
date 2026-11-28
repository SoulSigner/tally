-- Tally local MVP roles.
--
-- These passwords are DEVELOPMENT ONLY and match .env.example. A production
-- deployment must create roles through a secret manager and must never ship
-- these credentials. Roles are created here (not in Alembic) so migrations can
-- run as the table owner without requiring superuser DDL for role changes.
--
-- Role boundaries:
--   tally_admin  : schema/table owner, migrations and seeding only
--   tally_app    : platform schema read/write, analytics metadata read
--   tally_reader : analytics read only, RLS enforced, no PII columns

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tally_app') THEN
        CREATE ROLE tally_app LOGIN PASSWORD 'dev_app_password';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tally_reader') THEN
        CREATE ROLE tally_reader LOGIN PASSWORD 'dev_reader_password';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tally_worker') THEN
        CREATE ROLE tally_worker LOGIN PASSWORD 'dev_worker_password';
    END IF;
END
$$;

ALTER ROLE tally_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
ALTER ROLE tally_reader NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
ALTER ROLE tally_worker NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;

-- Neither runtime role may create objects anywhere.
REVOKE CREATE ON SCHEMA public FROM tally_app;
REVOKE CREATE ON SCHEMA public FROM tally_reader;
REVOKE CREATE ON SCHEMA public FROM tally_worker;
