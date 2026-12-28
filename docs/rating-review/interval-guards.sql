-- REVIEW ONLY: applies only to the dedicated storage schema, never to runtime app tables.
BEGIN;
SET LOCAL search_path=pg_catalog,pg_temp;
SET LOCAL lock_timeout='5s';
DO $guard$
BEGIN
 IF current_user<>'postgres' OR session_user<>'postgres' OR NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='postgres' AND rolsuper) OR (SELECT datdba FROM pg_database WHERE datname=current_database())<>'postgres'::regrole THEN RAISE EXCEPTION 'exact owner required'; END IF;
 IF current_setting('server_version_num')::integer/10000<>18 OR to_regnamespace('lc_rating_history') IS NULL OR NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='lc_rating_history' AND nspowner='postgres'::regrole) THEN RAISE EXCEPTION 'reviewed foundation required'; END IF;
 IF EXISTS(SELECT 1 FROM lc_rating_history.generation) OR EXISTS(SELECT 1 FROM lc_rating_history.exposure) THEN RAISE EXCEPTION 'empty foundation required: no retrofit on live data'; END IF;
END $guard$;
-- Built-in range GiST, no btree_gist extension. Numeric point range avoids bigint max+1.
ALTER TABLE lc_rating_history.generation ADD CONSTRAINT generation_no_overlap EXCLUDE USING gist (
 numrange(organization_id::numeric,organization_id::numeric,'[]') WITH &&,
 tstzrange(started_at,paused_at,'[)') WITH &&
);
ALTER TABLE lc_rating_history.exposure ADD CONSTRAINT exposure_no_overlap EXCLUDE USING gist (
 numrange(elevator_id::numeric,elevator_id::numeric,'[]') WITH &&,
 tstzrange(started_at,ended_at,'[)') WITH &&
);
CREATE FUNCTION lc_rating_history.exposure_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $f$
DECLARE g lc_rating_history.generation%ROWTYPE;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'history deletion denied' USING ERRCODE='23514'; END IF;
 IF TG_OP='UPDATE' AND (OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL OR ROW(NEW.id,NEW.organization_id,NEW.generation_id,NEW.elevator_id,NEW.technician_id,NEW.started_at) IS DISTINCT FROM ROW(OLD.id,OLD.organization_id,OLD.generation_id,OLD.elevator_id,OLD.technician_id,OLD.started_at)) THEN
  RAISE EXCEPTION 'only open interval closing is permitted' USING ERRCODE='23514';
 END IF;
 -- Serialize owner materialization and pause on generation row only. Runtime never enters here.
 SELECT * INTO g FROM lc_rating_history.generation WHERE id=NEW.generation_id AND organization_id=NEW.organization_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'generation scope missing' USING ERRCODE='23503'; END IF;
 IF NEW.started_at<g.started_at OR g.paused_at IS NOT NULL THEN
  RAISE EXCEPTION 'interval outside generation' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $f$;
CREATE FUNCTION lc_rating_history.generation_guard() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $f$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'history deletion denied' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' AND NEW.paused_at IS NOT NULL THEN RAISE EXCEPTION 'new generation must be open' USING ERRCODE='23514'; END IF;
 IF TG_OP='UPDATE' THEN
  IF OLD.paused_at IS NOT NULL OR NEW.paused_at IS NULL OR ROW(NEW.id,NEW.organization_id,NEW.timezone_name,NEW.started_at) IS DISTINCT FROM ROW(OLD.id,OLD.organization_id,OLD.timezone_name,OLD.started_at) THEN
   RAISE EXCEPTION 'only active generation pause is permitted' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM lc_rating_history.exposure WHERE generation_id=OLD.id AND (ended_at IS NULL OR ended_at>NEW.paused_at)) THEN RAISE EXCEPTION 'close all generation intervals before pause' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $f$;
REVOKE ALL ON FUNCTION lc_rating_history.exposure_guard() FROM PUBLIC, liftapp;
REVOKE ALL ON FUNCTION lc_rating_history.generation_guard() FROM PUBLIC, liftapp;
DO $revoke$
BEGIN
 IF to_regrole('liftmigrator') IS NOT NULL THEN
  EXECUTE 'REVOKE ALL ON FUNCTION lc_rating_history.exposure_guard() FROM liftmigrator';
  EXECUTE 'REVOKE ALL ON FUNCTION lc_rating_history.generation_guard() FROM liftmigrator';
 END IF;
 IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE n.nspname='lc_rating_history' AND (p.proowner<>'postgres'::regrole OR a.grantee<>'postgres'::regrole)) THEN RAISE EXCEPTION 'unexpected dedicated function grant'; END IF;
END $revoke$;
CREATE TRIGGER exposure_guard BEFORE INSERT OR UPDATE OR DELETE ON lc_rating_history.exposure FOR EACH ROW EXECUTE FUNCTION lc_rating_history.exposure_guard();
CREATE TRIGGER generation_guard BEFORE INSERT OR UPDATE OR DELETE ON lc_rating_history.generation FOR EACH ROW EXECUTE FUNCTION lc_rating_history.generation_guard();
COMMIT;
