-- Synthetic constraint cases only; rollback all rows.
\set ON_ERROR_STOP on
BEGIN;
DO $test$
DECLARE gen bigint; nextgen bigint; exp bigint;
BEGIN
 INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES (10,'Asia/Yakutsk','2027-01-01 00:00+09') RETURNING id INTO gen;
 INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES(gen,10,1,1,'2027-01-01 00:01+09') RETURNING id INTO exp;
 BEGIN UPDATE lc_rating_history.generation SET paused_at='2027-01-01 01:00+09',pause_reason='fixture' WHERE id=gen; RAISE EXCEPTION 'open interval pause accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN UPDATE lc_rating_history.exposure SET technician_id=2 WHERE id=exp; RAISE EXCEPTION 'assignment rewrite accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN DELETE FROM lc_rating_history.exposure WHERE id=exp; RAISE EXCEPTION 'history deletion accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE lc_rating_history.exposure SET ended_at='2027-01-01 00:30+09' WHERE id=exp;
 BEGIN UPDATE lc_rating_history.exposure SET ended_at='2027-01-01 00:40+09' WHERE id=exp; RAISE EXCEPTION 'closed interval rewrite accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at) VALUES(gen,10,1,2,'2027-01-01 00:20+09','2027-01-01 00:40+09'); RAISE EXCEPTION 'overlapping closed interval accepted'; EXCEPTION WHEN exclusion_violation THEN NULL; END;
 INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at) VALUES(gen,10,1,2,'2027-01-01 00:30+09','2027-01-01 00:40+09');
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at) VALUES(gen,10,2,2,'2026-12-31 23:59+09','2027-01-01 00:30+09'); RAISE EXCEPTION 'pre-generation interval accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE lc_rating_history.generation SET paused_at='2027-01-01 01:00+09',pause_reason='fixture' WHERE id=gen;
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES(gen,10,2,2,'2027-01-01 00:59+09'); RAISE EXCEPTION 'open interval in paused generation accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at) VALUES(gen,10,2,2,'2027-01-01 00:59+09','2027-01-01 01:01+09'); RAISE EXCEPTION 'post-pause interval accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES(10,'Asia/Yakutsk','2027-01-01 00:50+09'); RAISE EXCEPTION 'overlapping generation accepted'; EXCEPTION WHEN exclusion_violation THEN NULL; END;
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at,ended_at) VALUES(gen,10,3,2,'2027-01-01 00:20+09','2027-01-01 00:21+09'); RAISE EXCEPTION 'backfill in paused generation accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN UPDATE lc_rating_history.generation SET paused_at=NULL,pause_reason=NULL WHERE id=gen; RAISE EXCEPTION 'generation reopening accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN DELETE FROM lc_rating_history.generation WHERE id=gen; RAISE EXCEPTION 'generation deletion accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
 INSERT INTO lc_rating_history.generation(organization_id,timezone_name,started_at) VALUES(10,'Asia/Yakutsk','2027-01-01 02:00+09') RETURNING id INTO nextgen;
 INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES(nextgen,10,1,2,'2027-01-01 02:00+09');
 BEGIN INSERT INTO lc_rating_history.exposure(generation_id,organization_id,elevator_id,technician_id,started_at) VALUES(nextgen,11,3,2,'2027-01-01 02:00+09'); RAISE EXCEPTION 'tenant mismatch accepted'; EXCEPTION WHEN foreign_key_violation THEN NULL; END;
END $test$;
ROLLBACK;
SELECT 'INTERVAL_GUARDS_FIXTURE_OK';
