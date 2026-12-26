-- Bounded derived-row append for revision writes (performance change, ccm-003 -> ccm-004).
-- Runtime callers still insert through the same RLS-checked table, but the
-- policy and grant predicates are evaluated once per revision instead of once
-- per row. Direct INSERTs remain protected by the existing append_derived policy.
BEGIN;
SET LOCAL search_path = pg_catalog, ccm;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '90s';
DO $$
BEGIN
    IF obj_description('ccm'::regnamespace, 'pg_namespace') IS DISTINCT FROM 'ccm-003' THEN
        RAISE EXCEPTION 'Expected ccm-003';
    END IF;
END $$;

CREATE FUNCTION ccm.derived_writer_access(t uuid, m uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM ccm.tenants tn
        JOIN ccm.members caller ON caller.tenant_id=tn.id AND caller.active
        JOIN ccm.matters matter ON matter.tenant_id=tn.id AND matter.id=m
        JOIN ccm.grants g ON g.tenant_id=tn.id AND g.member_id=caller.id AND g.matter_id=matter.id
        WHERE tn.active AND tn.id=t
          AND caller.issuer=current_setting('ccm.issuer',true)
          AND caller.subject=current_setting('ccm.subject',true)
          AND g.role IN ('editor','reviewer','custodian')
          AND (NOT matter.restricted OR g.restricted_ok)
    )
$$;

CREATE FUNCTION ccm.append_derived_revision(t uuid, m uuid, rev bigint, rows jsonb)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, ccm AS $$
DECLARE inserted integer;
BEGIN
    IF rows IS NULL OR jsonb_typeof(rows) <> 'array' THEN
        RAISE EXCEPTION 'Rows must be a JSON array' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM ccm.snapshots WHERE tenant_id=t AND matter_id=m AND revision=rev) THEN
        RAISE EXCEPTION 'Snapshot revision missing' USING ERRCODE = '23503';
    END IF;
    IF NOT ccm.derived_writer_access(t, m) THEN
        RAISE EXCEPTION 'Derived append not permitted' USING ERRCODE = '42501';
    END IF;
    INSERT INTO ccm.derived_records
        (tenant_id, matter_id, revision, kind, object_id, payload, evidence_ids)
    SELECT t, m, rev, r.kind, r.object_id, r.payload,
           ARRAY(SELECT value::uuid FROM jsonb_array_elements_text(COALESCE(r.evidence_ids, '[]')))
    FROM jsonb_to_recordset(rows) AS r(kind text, object_id text, payload jsonb, evidence_ids jsonb);
    GET DIAGNOSTICS inserted = ROW_COUNT;
    IF inserted <> jsonb_array_length(rows) THEN
        RAISE EXCEPTION 'Derived row count mismatch' USING ERRCODE = '21000';
    END IF;
    RETURN inserted;
END $$;

REVOKE ALL ON FUNCTION ccm.derived_writer_access(uuid,uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccm.append_derived_revision(uuid,uuid,bigint,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ccm.derived_writer_access(uuid,uuid) TO ccm_runtime;
GRANT EXECUTE ON FUNCTION ccm.append_derived_revision(uuid,uuid,bigint,jsonb) TO ccm_runtime;
COMMENT ON SCHEMA ccm IS 'ccm-004';
COMMIT;
