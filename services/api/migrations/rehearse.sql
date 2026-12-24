-- Disposable cluster only. Prevent accidental use on a populated database.
\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    IF current_database() NOT LIKE 'test_%' OR EXISTS (SELECT FROM ccm.tenants)
       OR obj_description('ccm'::regnamespace,'pg_namespace') IS DISTINCT FROM 'ccm-001' THEN
        RAISE EXCEPTION 'Disposable empty schema required';
    END IF;
END $$;
INSERT INTO ccm.tenants(id) VALUES ('00000000-0000-0000-0000-000000000001');
INSERT INTO ccm.matters(tenant_id,id,title) VALUES
('00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002','Migration test');
INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
SELECT '00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002',n,
'{"sources":{"00000000-0000-0000-0000-000000000003":{"id":"00000000-0000-0000-0000-000000000003","state":"available","visibility":"matter","readers":[],"label":"Migration test"}},
"evidence":{"00000000-0000-0000-0000-000000000004":{"id":"00000000-0000-0000-0000-000000000004","source_id":"00000000-0000-0000-0000-000000000003","locator":"1","quote":"  test Ω  "}}}'::jsonb
FROM generate_series(1,2) AS n;
COMMIT;
\ir 002_sources.sql
DO $$
BEGIN
    IF (SELECT count(*) FROM ccm.source_payloads WHERE excerpt='  test Ω  ' AND label='Migration test') <> 1
       OR (SELECT count(*) FROM ccm.snapshots WHERE data::text NOT LIKE '%test Ω%') <> 2 THEN
        RAISE EXCEPTION 'Backfill mismatch';
    END IF;
END $$;
