\set ON_ERROR_STOP on
-- Exact field names of LiftControl 0.13.148 where the capture needs them;
-- synthetic rows only, not a clone of user database, no application startup.
DO $guard$ BEGIN
 IF current_database() !~ '^lc_app_scope_fixture_[a-z0-9_]+$' OR current_user<>'postgres' OR to_regnamespace('app') IS NOT NULL OR to_regrole('liftapp') IS NOT NULL THEN RAISE EXCEPTION 'disposable fresh database required'; END IF;
END $guard$;
CREATE ROLE liftapp LOGIN;
CREATE ROLE liftmigrator LOGIN;
CREATE SCHEMA app AUTHORIZATION liftmigrator;
GRANT USAGE ON SCHEMA app TO liftapp;
ALTER DEFAULT PRIVILEGES FOR ROLE liftmigrator IN SCHEMA app GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO liftapp;
SET ROLE liftmigrator;
CREATE TABLE app.auth_user(id bigint PRIMARY KEY,is_active boolean NOT NULL,password text NOT NULL,email text NOT NULL);
CREATE TABLE app.core_organization(id bigint PRIMARY KEY,timezone varchar(64) NOT NULL);
CREATE TABLE app.core_building(id bigint PRIMARY KEY,organization_id bigint NOT NULL,deleted_at timestamptz,private_contact text);
CREATE TABLE app.core_technician(id bigint PRIMARY KEY,organization_id bigint NOT NULL,role varchar(20) NOT NULL,active boolean NOT NULL,full_name text);
CREATE TABLE app.core_membership(id bigint PRIMARY KEY,organization_id bigint NOT NULL,user_id bigint NOT NULL,technician_id bigint,role varchar(20) NOT NULL,active boolean NOT NULL);
CREATE TABLE app.core_elevator(id bigint PRIMARY KEY,organization_id bigint NOT NULL,building_id bigint NOT NULL,assigned_technician_id bigint,active boolean NOT NULL,deleted_at timestamptz,factory_number text);
INSERT INTO app.auth_user SELECT x,true,'PASSWORD_NOT_IN_PUBLICATION','EMAIL_NOT_IN_PUBLICATION' FROM unnest(ARRAY[11,12,13,21,22]) x;
INSERT INTO app.core_organization VALUES (1,'Asia/Yakutsk'),(2,'Asia/Yakutsk');
INSERT INTO app.core_building VALUES (1,1,NULL,'CONTACT_NOT_IN_PUBLICATION'),(2,2,NULL,'CONTACT_NOT_IN_PUBLICATION');
INSERT INTO app.core_technician SELECT x,x/10,'MECHANIC',true,'NAME_NOT_IN_PUBLICATION' FROM unnest(ARRAY[11,12,13,21,22]) x;
INSERT INTO app.core_membership SELECT x,x/10,x,x,'MECHANIC',true FROM unnest(ARRAY[11,12,13,21,22]) x;
INSERT INTO app.core_elevator VALUES (1,1,1,11,true,NULL,'NUMBER_NOT_IN_PUBLICATION'),(2,2,2,21,true,NULL,'NUMBER_NOT_IN_PUBLICATION');
RESET ROLE;
-- Exactly the old broad grant; no effect outside app.
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA app TO liftapp;
