\set ON_ERROR_STOP on
DO $fixture$
BEGIN
    IF current_database() !~ '^lc_rating_fixture_[a-z0-9_]+$' THEN
        RAISE EXCEPTION 'fixture database name required';
    END IF;
    IF pg_catalog.to_regrole('liftapp') IS NOT NULL OR pg_catalog.to_regnamespace('app') IS NOT NULL OR pg_catalog.to_regnamespace('lc_rating_history') IS NOT NULL THEN
        RAISE EXCEPTION 'fixture must be a fresh isolated cluster';
    END IF;
END $fixture$;
CREATE ROLE liftapp LOGIN;
\if :fresh
CREATE ROLE liftmigrator LOGIN;
CREATE SCHEMA app AUTHORIZATION liftmigrator;
ALTER DEFAULT PRIVILEGES FOR ROLE liftmigrator IN SCHEMA app GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE liftmigrator IN SCHEMA app GRANT USAGE, SELECT ON SEQUENCES TO liftapp;
SET ROLE liftmigrator;
\else
CREATE SCHEMA app AUTHORIZATION postgres;
\endif
CREATE TABLE app.core_elevator(id bigint PRIMARY KEY, label text);
INSERT INTO app.core_elevator VALUES (1,'synthetic');
RESET ROLE;
GRANT USAGE ON SCHEMA app TO liftapp;
