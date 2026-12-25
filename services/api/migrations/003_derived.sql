-- Offline, one-way derived-field isolation. Apply as cluster administrator on ccm-002.
BEGIN;
SET LOCAL search_path = pg_catalog, ccm;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '90s';
LOCK TABLE ccm.snapshots IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
    IF obj_description('ccm'::regnamespace, 'pg_namespace') IS DISTINCT FROM 'ccm-002' THEN
        RAISE EXCEPTION 'Expected ccm-002';
    END IF;
END $$;

CREATE TABLE ccm.derived_records (
    tenant_id uuid NOT NULL, matter_id uuid NOT NULL, revision bigint NOT NULL CHECK (revision > 0),
    kind text NOT NULL CHECK (kind IN ('decision','version','dependency','task')),
    object_id text NOT NULL CHECK (length(object_id) BETWEEN 1 AND 400),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    evidence_ids uuid[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (tenant_id,matter_id,revision,kind,object_id),
    FOREIGN KEY (tenant_id,matter_id) REFERENCES ccm.matters
);
INSERT INTO ccm.derived_records(tenant_id,matter_id,revision,kind,object_id,payload)
SELECT s.tenant_id,s.matter_id,s.revision,'decision',d.key,d.value
FROM ccm.snapshots s CROSS JOIN LATERAL jsonb_each(COALESCE(s.data->'decisions','{}')) d;
INSERT INTO ccm.derived_records(tenant_id,matter_id,revision,kind,object_id,payload,evidence_ids)
SELECT s.tenant_id,s.matter_id,s.revision,'version',v.key,v.value,
       COALESCE(ARRAY(
           SELECT DISTINCT (c->>'evidence_id')::uuid
           FROM jsonb_array_elements(COALESCE(v.value->'citations','[]')) c
           WHERE c->>'evidence_id' ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
           ORDER BY 1), '{}'::uuid[])
FROM ccm.snapshots s CROSS JOIN LATERAL jsonb_each(COALESCE(s.data->'versions','{}')) v;
INSERT INTO ccm.derived_records(tenant_id,matter_id,revision,kind,object_id,payload,evidence_ids)
SELECT s.tenant_id,s.matter_id,s.revision,'dependency',d.key,d.value,
       COALESCE(ARRAY(
           SELECT DISTINCT (c->>'evidence_id')::uuid
           FROM jsonb_array_elements(COALESCE(d.value->'changes','[]')) c
           WHERE c->>'evidence_id' ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
           ORDER BY 1), '{}'::uuid[])
FROM ccm.snapshots s CROSS JOIN LATERAL jsonb_each(COALESCE(s.data->'dependencies','{}')) d;
INSERT INTO ccm.derived_records(tenant_id,matter_id,revision,kind,object_id,payload)
SELECT s.tenant_id,s.matter_id,s.revision,'task',t.key,t.value
FROM ccm.snapshots s CROSS JOIN LATERAL jsonb_each(COALESCE(s.data->'tasks','{}')) t;
UPDATE ccm.snapshots
SET data = data - 'decisions' - 'versions' - 'dependencies' - 'tasks'
WHERE data ?| ARRAY['decisions','versions','dependencies','tasks'];
ALTER TABLE ccm.snapshots ADD CONSTRAINT detached_derived CHECK (
    NOT (data ? 'decisions') AND NOT (data ? 'versions') AND
    NOT (data ? 'dependencies') AND NOT (data ? 'tasks'));

-- Current grants and restricted clearance gate every derived record. Version and
-- dependency content also require every cited evidence payload to remain visible
-- and fresh under the latest source permissions.
CREATE FUNCTION ccm.derived_matter_access(t uuid, m uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM ccm.tenants tn
        JOIN ccm.members caller ON caller.tenant_id=tn.id AND caller.active
        JOIN ccm.matters matter ON matter.tenant_id=tn.id AND matter.id=m
        JOIN ccm.grants g ON g.tenant_id=tn.id AND g.member_id=caller.id AND g.matter_id=matter.id
        WHERE tn.active AND tn.id=t
          AND caller.issuer=current_setting('ccm.issuer',true)
          AND caller.subject=current_setting('ccm.subject',true)
          AND (NOT matter.restricted OR g.restricted_ok)
    )
$$;
CREATE FUNCTION ccm.derived_state_visible(t uuid, m uuid, payload jsonb) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT COALESCE(payload->'events'->-1->>'action','approved')
               NOT IN ('draft','pending','rejected')
        OR EXISTS (
            SELECT 1 FROM ccm.members actor
            WHERE actor.tenant_id=t AND actor.active
              AND actor.id::text=payload->>'author_id')
        OR EXISTS (
            SELECT 1 FROM ccm.grants g JOIN ccm.matters matter
              ON matter.tenant_id=g.tenant_id AND matter.id=g.matter_id
            WHERE g.tenant_id=t AND g.matter_id=m AND g.role='reviewer'
              AND (NOT matter.restricted OR g.restricted_ok))
$$;
CREATE FUNCTION ccm.derived_sources_visible(t uuid, m uuid, ids uuid[]) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT NOT EXISTS (
        SELECT 1 FROM unnest(ids) AS wanted(id)
        WHERE NOT COALESCE((
            SELECT ccm.payload_visible(t,m,
                (s.data->'evidence'->(wanted.id::text)->>'source_id')::uuid,wanted.id)
            FROM ccm.snapshots s
            WHERE s.tenant_id=t AND s.matter_id=m
            ORDER BY s.revision DESC LIMIT 1), false)
    )
$$;

ALTER TABLE ccm.derived_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE ccm.derived_records FORCE ROW LEVEL SECURITY;
CREATE POLICY read_derived ON ccm.derived_records FOR SELECT TO ccm_runtime
USING (
    ccm.derived_matter_access(tenant_id,matter_id)
    AND (kind NOT IN ('version','dependency')
         OR ccm.derived_sources_visible(tenant_id,matter_id,evidence_ids))
    AND (kind <> 'version'
         OR ccm.derived_state_visible(tenant_id,matter_id,payload))
);
CREATE POLICY append_derived ON ccm.derived_records FOR INSERT TO ccm_runtime
WITH CHECK (
    ccm.derived_matter_access(tenant_id,matter_id)
    AND (tenant_id,matter_id) IN (
        SELECT matter.tenant_id,matter.id FROM ccm.matters matter
        JOIN ccm.grants g ON g.tenant_id=matter.tenant_id AND g.matter_id=matter.id
        WHERE g.role IN ('editor','reviewer','custodian')
          AND (NOT matter.restricted OR g.restricted_ok))
);

-- The service hydrates the complete logical snapshot for a verified matter member.
-- Direct table reads above remain subject to the source and state policies.
CREATE FUNCTION ccm.derived_snapshot(t uuid, m uuid, rev bigint)
RETURNS TABLE(kind text, object_id text, payload jsonb)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT d.kind,d.object_id,d.payload
    FROM ccm.derived_records d
    WHERE d.tenant_id=t AND d.matter_id=m AND d.revision=rev
      AND EXISTS (
          SELECT 1 FROM ccm.tenants tn
          JOIN ccm.members caller ON caller.tenant_id=tn.id AND caller.active
          JOIN ccm.matters matter ON matter.tenant_id=tn.id AND matter.id=m
          JOIN ccm.grants g ON g.tenant_id=tn.id AND g.member_id=caller.id AND g.matter_id=matter.id
          WHERE tn.active AND tn.id=t
            AND caller.issuer=current_setting('ccm.issuer',true)
            AND caller.subject=current_setting('ccm.subject',true)
            AND (NOT matter.restricted OR g.restricted_ok)
      )
    ORDER BY d.kind,d.object_id
$$;
REVOKE ALL ON FUNCTION ccm.derived_matter_access(uuid,uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccm.derived_state_visible(uuid,uuid,jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccm.derived_sources_visible(uuid,uuid,uuid[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccm.derived_snapshot(uuid,uuid,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ccm.derived_matter_access(uuid,uuid) TO ccm_runtime;
GRANT EXECUTE ON FUNCTION ccm.derived_state_visible(uuid,uuid,jsonb) TO ccm_runtime;
GRANT EXECUTE ON FUNCTION ccm.derived_sources_visible(uuid,uuid,uuid[]) TO ccm_runtime;
GRANT EXECUTE ON FUNCTION ccm.derived_snapshot(uuid,uuid,bigint) TO ccm_runtime;
GRANT SELECT,INSERT ON ccm.derived_records TO ccm_runtime;
COMMENT ON SCHEMA ccm IS 'ccm-003';
COMMIT;
