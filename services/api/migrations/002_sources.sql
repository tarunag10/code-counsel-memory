-- Offline, one-way bootstrap upgrade. Apply as the cluster administrator.
BEGIN;
SET LOCAL search_path = pg_catalog, ccm;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '90s';
LOCK TABLE ccm.snapshots, ccm.receipts IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
    IF obj_description('ccm'::regnamespace, 'pg_namespace') IS DISTINCT FROM 'ccm-001' THEN
        RAISE EXCEPTION 'Expected ccm-001';
    END IF;
END $$;

CREATE TABLE ccm.source_payloads (
    tenant_id uuid, matter_id uuid, evidence_id uuid, source_id uuid NOT NULL,
    label text NOT NULL CHECK (length(label) BETWEEN 1 AND 8000),
    locator text NOT NULL CHECK (length(locator) BETWEEN 1 AND 8000),
    excerpt text NOT NULL CHECK (length(excerpt) BETWEEN 1 AND 2000),
    PRIMARY KEY (tenant_id,matter_id,evidence_id),
    FOREIGN KEY (tenant_id,matter_id) REFERENCES ccm.matters
);
-- Every old projection must agree. Distinct conflicting payloads violate the PK.
INSERT INTO ccm.source_payloads(tenant_id,matter_id,evidence_id,source_id,label,locator,excerpt)
SELECT DISTINCT s.tenant_id,s.matter_id,e.key::uuid,(e.value->>'source_id')::uuid,
       s.data->'sources'->(e.value->>'source_id')->>'label',e.value->>'locator',e.value->>'quote'
FROM ccm.snapshots s CROSS JOIN LATERAL jsonb_each(s.data->'evidence') e;
UPDATE ccm.snapshots s SET data = s.data || jsonb_build_object(
    'sources', COALESCE((SELECT jsonb_object_agg(k,v-'label') FROM jsonb_each(s.data->'sources') p(k,v)), '{}'),
    'evidence', COALESCE((SELECT jsonb_object_agg(k,v-'locator'-'quote') FROM jsonb_each(s.data->'evidence') p(k,v)), '{}')
) WHERE s.data ? 'sources' OR s.data ? 'evidence';
UPDATE ccm.receipts SET result=result-'locator'-'label'-'quote' WHERE result ? 'source_id' AND result ? 'quote';
ALTER TABLE ccm.snapshots ADD CONSTRAINT detached_text CHECK (
    NOT jsonb_path_exists(data,'$.sources.*.label') AND
    NOT jsonb_path_exists(data,'$.evidence.*.locator') AND
    NOT jsonb_path_exists(data,'$.evidence.*.quote'));
ALTER TABLE ccm.receipts ADD CONSTRAINT detached_receipt CHECK (
    NOT (result ? 'source_id' AND result ?| ARRAY['label','quote','locator']));

-- Changing a manual ACL requires the actual custodian grant. An old projection
-- cannot be appended to resurrect previously withdrawn visibility by a reviewer.
CREATE FUNCTION ccm.guard_sources() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE previous jsonb; item record; next_src jsonb; editor boolean; custodian boolean;
BEGIN
    SELECT bool_or(g.role='editor'),bool_or(g.role='custodian') INTO editor,custodian
    FROM ccm.grants g JOIN ccm.matters m ON m.tenant_id=g.tenant_id AND m.id=g.matter_id
    WHERE g.tenant_id=NEW.tenant_id AND g.matter_id=NEW.matter_id
      AND (NOT m.restricted OR g.restricted_ok);
    SELECT data->'sources' INTO previous FROM ccm.snapshots
    WHERE tenant_id=NEW.tenant_id AND matter_id=NEW.matter_id ORDER BY revision DESC LIMIT 1;
    FOR item IN SELECT * FROM jsonb_each(previous) LOOP
        next_src := NEW.data->'sources'->(item.key);
        IF next_src IS NULL OR item.value->'provider' IS DISTINCT FROM next_src->'provider' THEN
            RAISE EXCEPTION 'Source removal denied' USING ERRCODE='42501';
        END IF;
        IF item.value IS DISTINCT FROM next_src THEN
            IF item.value->>'provider'='true' THEN
                IF editor IS NOT TRUE THEN
                    RAISE EXCEPTION 'Provider change denied' USING ERRCODE='42501';
                END IF;
            ELSIF item.value - 'latest' - 'revision' IS DISTINCT FROM next_src - 'latest' - 'revision'
                  AND custodian IS NOT TRUE THEN
                RAISE EXCEPTION 'Source policy change denied' USING ERRCODE='42501';
            END IF;
        END IF;
    END LOOP;
    IF editor IS NOT TRUE AND EXISTS (
        SELECT FROM jsonb_object_keys(NEW.data->'sources') AS k(id)
        WHERE NOT (COALESCE(previous,'{}'::jsonb) ? k.id)
    ) THEN
        RAISE EXCEPTION 'Source creation denied' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION ccm.guard_sources() FROM PUBLIC;
CREATE TRIGGER enforce_sources BEFORE INSERT ON ccm.snapshots
FOR EACH ROW EXECUTE FUNCTION ccm.guard_sources();

-- The latest version controls access to *every* historic excerpt. Check membership
-- and matter access through the caller's existing RLS policies, never an older ACL.
CREATE FUNCTION ccm.payload_visible(t uuid,m uuid,s uuid,e uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM (
            SELECT data->'sources'->(s::text) AS src, data->'evidence'->(e::text) AS item
            FROM ccm.snapshots WHERE tenant_id=t AND matter_id=m ORDER BY revision DESC LIMIT 1
        ) snapshot JOIN ccm.members actor ON actor.tenant_id=t
        WHERE item->>'source_id'=s::text AND src->>'id'=s::text
          AND (NOT (src ? 'provider') OR
            (src->'provider'='true'::jsonb AND jsonb_typeof(src->'fresh_until')='number'
             AND src->>'fresh_until' ~ '^[0-9]{1,18}$'
             AND (src->>'fresh_until')::numeric > extract(epoch FROM statement_timestamp())))
          AND src->>'state' IN ('available','retired') AND
            (src->>'visibility'='matter' OR
             (src->>'visibility'='allowlist' AND (src->'readers') ? (actor.id::text)))
    )
$$;
REVOKE ALL ON FUNCTION ccm.payload_visible(uuid,uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ccm.payload_visible(uuid,uuid,uuid,uuid) TO ccm_runtime;
ALTER TABLE ccm.source_payloads ENABLE ROW LEVEL SECURITY;
ALTER TABLE ccm.source_payloads FORCE ROW LEVEL SECURITY;
CREATE POLICY read_payload ON ccm.source_payloads FOR SELECT TO ccm_runtime
USING (ccm.payload_visible(tenant_id,matter_id,source_id,evidence_id));
CREATE POLICY capture_payload ON ccm.source_payloads FOR INSERT TO ccm_runtime
WITH CHECK (
    ccm.payload_visible(tenant_id,matter_id,source_id,evidence_id)
    AND (tenant_id,matter_id) IN (
        SELECT m.tenant_id,m.id FROM ccm.matters m JOIN ccm.grants g
        ON g.tenant_id=m.tenant_id AND g.matter_id=m.id
        WHERE g.role='editor' AND (NOT m.restricted OR g.restricted_ok)
    )
);
GRANT SELECT,INSERT ON ccm.source_payloads TO ccm_runtime;
COMMENT ON SCHEMA ccm IS 'ccm-002';
COMMIT;
