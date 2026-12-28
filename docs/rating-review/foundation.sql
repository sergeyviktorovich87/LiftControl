-- REVIEW ONLY. Not wired to Django migrations or automatic deploy.
-- Owner runs only after policy approval and disposable PostgreSQL verification.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = pg_catalog, pg_temp;
DO $guard$
DECLARE r record;
BEGIN
    -- Deliberate owner-mediated operation, not a liftmigrator migration.
    IF current_user <> 'postgres' OR session_user <> 'postgres' OR
       NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='postgres' AND rolsuper) OR
       (SELECT datdba FROM pg_database WHERE datname=current_database()) <> 'postgres'::regrole THEN
        RAISE EXCEPTION 'exact trusted postgres database owner required';
    END IF;
    IF current_setting('server_version_num')::integer / 10000 <> 18 THEN
        RAISE EXCEPTION 'reviewed PostgreSQL major 18 required';
    END IF;
    IF to_regrole('liftapp') IS NULL OR to_regnamespace('app') IS NULL OR
       NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='app' AND nspowner IN (to_regrole('postgres'),to_regrole('liftmigrator'))) THEN
        RAISE EXCEPTION 'expected app schema owner and liftapp role required';
    END IF;
    FOR r IN SELECT * FROM pg_roles WHERE rolname IN ('liftapp','liftmigrator') LOOP
        -- Stronger than checking inherited memberships: any outgoing role
        -- membership is rejected, including NOINHERIT SET ROLE chains.
        IF NOT r.rolcanlogin OR r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication OR r.rolbypassrls OR
           has_database_privilege(r.oid,current_database(),'CREATE') OR
           EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid) THEN
            RAISE EXCEPTION 'unexpected elevated or member role: %',r.rolname;
        END IF;
    END LOOP;
    -- Global default grants cannot be undone by per-schema default revokes.
    IF EXISTS (SELECT 1 FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a
               WHERE d.defaclrole='postgres'::regrole AND d.defaclnamespace=0
               AND d.defaclobjtype IN ('r','S','n') AND a.grantee<>'postgres'::regrole) THEN
        RAISE EXCEPTION 'unexpected global default ACL';
    END IF;
END $guard$;
-- Dedicated schema: old updater grants all relations in app, not this schema.
-- Intentionally fail rather than reusing any unexpected objects.
CREATE SCHEMA lc_rating_history AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA lc_rating_history FROM PUBLIC, liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA lc_rating_history REVOKE ALL ON TABLES FROM PUBLIC, liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA lc_rating_history REVOKE ALL ON SEQUENCES FROM PUBLIC, liftapp;
DO $migrator$
BEGIN
    IF to_regrole('liftmigrator') IS NOT NULL THEN
        EXECUTE 'REVOKE ALL ON SCHEMA lc_rating_history FROM liftmigrator';
        EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA lc_rating_history REVOKE ALL ON TABLES FROM liftmigrator';
        EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA lc_rating_history REVOKE ALL ON SEQUENCES FROM liftmigrator';
    END IF;
END $migrator$;
CREATE TABLE lc_rating_history.generation (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id bigint NOT NULL CHECK (organization_id > 0),
    timezone_name text NOT NULL CHECK (length(timezone_name) BETWEEN 1 AND 64),
    started_at timestamptz NOT NULL,
    paused_at timestamptz,
    pause_reason text,
    UNIQUE (organization_id, id),
    CHECK (paused_at IS NULL OR paused_at >= started_at),
    CHECK ((paused_at IS NULL AND pause_reason IS NULL) OR
           (paused_at IS NOT NULL AND pause_reason IS NOT NULL AND nullif(btrim(pause_reason), '') IS NOT NULL))
);
CREATE UNIQUE INDEX one_open_generation
    ON lc_rating_history.generation(organization_id) WHERE paused_at IS NULL;
CREATE TABLE lc_rating_history.exposure (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    generation_id bigint NOT NULL,
    organization_id bigint NOT NULL CHECK (organization_id > 0),
    elevator_id bigint NOT NULL CHECK (elevator_id > 0),
    technician_id bigint NOT NULL CHECK (technician_id > 0),
    started_at timestamptz NOT NULL,
    ended_at timestamptz,
    FOREIGN KEY (organization_id, generation_id)
        REFERENCES lc_rating_history.generation(organization_id, id) ON DELETE RESTRICT,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE UNIQUE INDEX one_open_exposure
    ON lc_rating_history.exposure(elevator_id) WHERE ended_at IS NULL;
CREATE INDEX exposure_for_period
    ON lc_rating_history.exposure(organization_id, technician_id, started_at, ended_at);
REVOKE ALL ON ALL TABLES IN SCHEMA lc_rating_history FROM PUBLIC, liftapp;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA lc_rating_history FROM PUBLIC, liftapp;
DO $revokes$
BEGIN
    IF to_regrole('liftmigrator') IS NOT NULL THEN
        EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA lc_rating_history FROM liftmigrator';
        EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA lc_rating_history FROM liftmigrator';
    END IF;
END $revokes$;
DO $post$
DECLARE r record;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace n WHERE nspname='lc_rating_history' AND nspowner='postgres'::regrole) OR
       EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='lc_rating_history' AND c.relowner<>'postgres'::regrole) OR
       EXISTS (SELECT 1 FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a WHERE n.nspname='lc_rating_history' AND a.grantee<>'postgres'::regrole) OR
       EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault(CASE WHEN c.relkind='S' THEN 's'::"char" ELSE 'r'::"char" END,c.relowner))) a WHERE n.nspname='lc_rating_history' AND c.relkind IN ('r','S') AND a.grantee<>'postgres'::regrole) OR
       EXISTS (SELECT 1 FROM pg_default_acl d JOIN pg_namespace n ON n.oid=d.defaclnamespace CROSS JOIN LATERAL aclexplode(d.defaclacl) a WHERE n.nspname='lc_rating_history' AND a.grantee<>'postgres'::regrole) THEN
        RAISE EXCEPTION 'history ownership or ACL unexpectedly broad';
    END IF;
    FOR r IN SELECT oid,rolname FROM pg_roles WHERE rolname IN ('liftapp','liftmigrator') LOOP
        IF has_schema_privilege(r.oid,'lc_rating_history','USAGE,CREATE') OR
           has_table_privilege(r.oid,'lc_rating_history.generation','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') OR
           has_table_privilege(r.oid,'lc_rating_history.exposure','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') OR
           has_sequence_privilege(r.oid,'lc_rating_history.generation_id_seq','USAGE,SELECT,UPDATE') OR
           has_sequence_privilege(r.oid,'lc_rating_history.exposure_id_seq','USAGE,SELECT,UPDATE') THEN
            RAISE EXCEPTION 'runtime or migrator access unexpectedly present: %',r.rolname;
        END IF;
    END LOOP;
END $post$;
COMMIT;
