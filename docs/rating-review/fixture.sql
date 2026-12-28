-- psql -X -v ON_ERROR_STOP=1 -f fixture.sql, solely in a disposable cluster.
\set ON_ERROR_STOP on
DO $fixture$
BEGIN
    IF current_database() !~ '^lc_rating_fixture_[a-z0-9_]+$' OR
       current_user <> 'postgres' OR session_user <> 'postgres' OR
       to_regnamespace('lc_rating_history') IS NULL OR to_regrole('liftapp') IS NULL THEN
        RAISE EXCEPTION 'fixture database and empty owner foundation required';
    END IF;
END $fixture$;
-- Actual legacy deployment grants. These must not open dedicated history.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app TO liftapp;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA app GRANT USAGE, SELECT ON SEQUENCES TO liftapp;
DO $check$
BEGIN
    IF NOT pg_catalog.has_table_privilege('liftapp','app.core_elevator','SELECT') OR
       pg_catalog.has_schema_privilege('liftapp','lc_rating_history','USAGE') OR
       pg_catalog.has_table_privilege('liftapp','lc_rating_history.generation','SELECT,INSERT,UPDATE,DELETE') OR
       pg_catalog.has_table_privilege('liftapp','lc_rating_history.exposure','SELECT,INSERT,UPDATE,DELETE') OR
       pg_catalog.has_sequence_privilege('liftapp','lc_rating_history.generation_id_seq','USAGE,SELECT,UPDATE') OR
       pg_catalog.has_sequence_privilege('liftapp','lc_rating_history.exposure_id_seq','USAGE,SELECT,UPDATE') THEN
        RAISE EXCEPTION 'legacy grant isolation failed';
    END IF;
    IF to_regrole('liftmigrator') IS NOT NULL THEN
        IF has_schema_privilege('liftmigrator','lc_rating_history','USAGE,CREATE') OR
           has_table_privilege('liftmigrator','lc_rating_history.generation','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') OR
           has_table_privilege('liftmigrator','lc_rating_history.exposure','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') OR
           has_sequence_privilege('liftmigrator','lc_rating_history.generation_id_seq','USAGE,SELECT,UPDATE') OR
           has_sequence_privilege('liftmigrator','lc_rating_history.exposure_id_seq','USAGE,SELECT,UPDATE') THEN
            RAISE EXCEPTION 'migrator access unexpectedly allowed';
        END IF;
    END IF;
    IF (SELECT count(*) FROM lc_rating_history.generation) <> 0 OR (SELECT count(*) FROM lc_rating_history.exposure) <> 0 THEN
        RAISE EXCEPTION 'foundation unexpectedly active';
    END IF;
END $check$;
BEGIN;
SET LOCAL ROLE liftapp;
UPDATE app.core_elevator SET label='old image behavior' WHERE id=1;
DO $check$
BEGIN
    BEGIN
        PERFORM * FROM lc_rating_history.generation;
        RAISE EXCEPTION 'runtime read unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (10,'Asia/Yakutsk',clock_timestamp());
        RAISE EXCEPTION 'runtime insert unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM nextval('lc_rating_history.generation_id_seq');
        RAISE EXCEPTION 'runtime sequence use unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $check$;
ROLLBACK;
\if :fresh
BEGIN;
SET LOCAL ROLE liftmigrator;
DO $check$
BEGIN
    BEGIN
        PERFORM * FROM lc_rating_history.generation;
        RAISE EXCEPTION 'migrator read unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (10,'Asia/Yakutsk',clock_timestamp());
        RAISE EXCEPTION 'migrator insert unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM nextval('lc_rating_history.exposure_id_seq');
        RAISE EXCEPTION 'migrator sequence use unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $check$;
ROLLBACK;
\endif
BEGIN;
DO $check$
DECLARE gen bigint;
BEGIN
    INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (10,'Asia/Yakutsk','2027-01-01 00:00+09') RETURNING id INTO gen;
    BEGIN
        INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (10,'Asia/Yakutsk','2027-01-01 00:01+09');
        RAISE EXCEPTION 'duplicate open generation accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        UPDATE lc_rating_history.generation SET paused_at='2027-01-01 00:01+09' WHERE id=gen;
        RAISE EXCEPTION 'pause with no reason accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES (gen,10,1,1,'2027-01-01 00:00+09');
    BEGIN
        INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES (gen,10,1,2,'2027-01-01 00:01+09');
        RAISE EXCEPTION 'duplicate open exposure accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES (gen,11,2,2,'2027-01-01 00:00+09');
        RAISE EXCEPTION 'cross-tenant generation accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE lc_rating_history.exposure SET ended_at='2026-12-31 23:59+09' WHERE generation_id=gen;
        RAISE EXCEPTION 'negative exposure accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    DELETE FROM app.core_elevator WHERE id=1;
    IF (SELECT count(*) FROM lc_rating_history.exposure WHERE generation_id=gen) <> 1 THEN
        RAISE EXCEPTION 'history was not preserved after live deletion';
    END IF;
END $check$;
ROLLBACK;
-- A separate synthetic sample remains for dump/restore verification.
INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at,paused_at,pause_reason) VALUES (20,'Asia/Yakutsk','2027-01-01 00:00+09','2027-01-03 00:00+09','fixture');
INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at)
SELECT id,20,20,20,'2027-01-01 00:00+09','2027-01-03 00:00+09' FROM lc_rating_history.generation WHERE organization_id=20;
SELECT 'REVIEW_FOUNDATION_FIXTURE_OK' AS result;
