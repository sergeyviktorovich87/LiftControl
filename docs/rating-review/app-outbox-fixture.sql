-- REVIEW ONLY. Synthetic illustration of atomic app outbox, NOT a migration or secure audit storage.
\set ON_ERROR_STOP on
DO $guard$ BEGIN
 IF current_database() !~ '^lc_app_scope_fixture_[a-z0-9_]+$' OR current_user<>'postgres' OR session_user<>'postgres' OR to_regrole('liftmigrator') IS NULL OR to_regnamespace('lc_rating_history') IS NULL THEN RAISE EXCEPTION 'disposable fixture with tested foundation required'; END IF;
END $guard$;
SET ROLE liftmigrator;
ALTER TABLE app.core_elevator ADD COLUMN stopped_at timestamptz, ADD COLUMN stop_reason text NOT NULL DEFAULT '', ADD COLUMN next_inspection_on date;
-- Existing default grants in app intentionally remain broad. This outbox cannot
-- be trusted as immutable evidence and gate cannot be trusted as owner control.
CREATE TABLE app.lc_fixture_outbox (
 txid xid8 NOT NULL,
 elevator_id bigint NOT NULL,
 organization_id bigint NOT NULL,
 before_id bigint,
 after_id bigint,
 observed_at timestamptz NOT NULL,
 PRIMARY KEY(txid,elevator_id),
 CHECK (before_id IS DISTINCT FROM after_id)
);
CREATE TABLE app.lc_fixture_gate (singleton boolean PRIMARY KEY CHECK(singleton),capturing boolean NOT NULL);
INSERT INTO app.lc_fixture_gate VALUES(true,false);
RESET ROLE;
-- Fixture-only observer initializes *empty* owner generations. Activation timing
-- is sampled after all locks. No actual user service startup or backfill.
BEGIN;
SET LOCAL lock_timeout='5s';
SELECT pg_advisory_xact_lock(1280528961,1);
LOCK TABLE app.auth_user,app.core_building,app.core_elevator,app.core_membership,app.core_organization,app.core_technician IN SHARE ROW EXCLUSIVE MODE;
INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at)
SELECT id,timezone,clock_timestamp() FROM app.core_organization;
UPDATE app.lc_fixture_gate SET capturing=true WHERE singleton;
COMMIT;
