-- Bootstrap only on an empty, dedicated PostgreSQL 16 cluster as administrator.
-- Assign the runtime password separately. Never supply ADMIN_URL to the service.
BEGIN;
CREATE ROLE ccm_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA ccm;
REVOKE ALL ON SCHEMA ccm FROM PUBLIC;
GRANT USAGE ON SCHEMA ccm TO ccm_runtime;
SET LOCAL search_path = pg_catalog, ccm;

CREATE TABLE ccm.tenants (
    id uuid PRIMARY KEY,
    active boolean NOT NULL DEFAULT true,
    access_epoch bigint NOT NULL DEFAULT 1 CHECK (access_epoch > 0)
);
CREATE TABLE ccm.members (
    tenant_id uuid REFERENCES ccm.tenants, id uuid,
    issuer text NOT NULL, subject text NOT NULL, active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,issuer,subject)
);
CREATE TABLE ccm.matters (
    tenant_id uuid REFERENCES ccm.tenants, id uuid, title text NOT NULL,
    zone text NOT NULL DEFAULT 'UTC', restricted boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tenant_id,id)
);
CREATE TABLE ccm.grants (
    tenant_id uuid, matter_id uuid, member_id uuid,
    role text CHECK (role IN ('reader','editor','reviewer','custodian')),
    restricted_ok boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tenant_id,matter_id,member_id,role),
    FOREIGN KEY (tenant_id,matter_id) REFERENCES ccm.matters,
    FOREIGN KEY (tenant_id,member_id) REFERENCES ccm.members
);
CREATE TABLE ccm.snapshots (
    tenant_id uuid, matter_id uuid, revision bigint CHECK (revision > 0),
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id,matter_id,revision),
    FOREIGN KEY (tenant_id,matter_id) REFERENCES ccm.matters
);
CREATE TABLE ccm.receipts (
    tenant_id uuid, member_id uuid, request_key uuid, matter_id uuid NOT NULL,
    revision bigint NOT NULL, access_epoch bigint NOT NULL, local_day date NOT NULL,
    command_hash text NOT NULL CHECK (command_hash ~ '^[0-9a-f]{64}$'),
    result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
    PRIMARY KEY (tenant_id,member_id,request_key),
    FOREIGN KEY (tenant_id,member_id) REFERENCES ccm.members,
    FOREIGN KEY (tenant_id,matter_id,revision) REFERENCES ccm.snapshots
);
CREATE TABLE ccm.audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    member_id uuid NOT NULL, matter_id uuid, revision bigint,
    status integer NOT NULL DEFAULT 200 CHECK (status BETWEEN 200 AND 599),
    request_id uuid NOT NULL DEFAULT gen_random_uuid(),
    operation text NOT NULL DEFAULT 'internal' CHECK (operation ~ '^[a-z_]{1,32}$'),
    action text NOT NULL CHECK (action IN ('me','read','write','replay','denied')),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (tenant_id,member_id) REFERENCES ccm.members,
    FOREIGN KEY (tenant_id,matter_id) REFERENCES ccm.matters
);

-- Administrative mutations and app reads/writes use the same transaction lock.
-- An epoch change invalidates old receipts even if access is later restored.
CREATE FUNCTION ccm.bump_epoch() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE t uuid;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.tenant_id <> NEW.tenant_id THEN
        RAISE EXCEPTION 'Tenant cannot change';
    END IF;
    t := CASE WHEN TG_OP = 'DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END;
    PERFORM pg_advisory_xact_lock(hashtextextended(t::text, 0));
    UPDATE ccm.tenants SET access_epoch = access_epoch + 1 WHERE id = t;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER account_epoch BEFORE INSERT OR UPDATE OR DELETE ON ccm.members
FOR EACH ROW EXECUTE FUNCTION ccm.bump_epoch();
CREATE TRIGGER grant_epoch BEFORE INSERT OR UPDATE OR DELETE ON ccm.grants
FOR EACH ROW EXECUTE FUNCTION ccm.bump_epoch();
CREATE TRIGGER matter_epoch BEFORE INSERT OR UPDATE OR DELETE ON ccm.matters
FOR EACH ROW EXECUTE FUNCTION ccm.bump_epoch();
CREATE FUNCTION ccm.tenant_activation() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(OLD.id::text, 0));
    NEW.access_epoch := OLD.access_epoch + 1;
    RETURN NEW;
END $$;
CREATE TRIGGER activation_epoch BEFORE UPDATE OF active ON ccm.tenants
FOR EACH ROW EXECUTE FUNCTION ccm.tenant_activation();

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['tenants','members','matters','grants','snapshots','receipts','audit']
    LOOP
        EXECUTE format('ALTER TABLE ccm.%I ENABLE ROW LEVEL SECURITY',name);
        EXECUTE format('ALTER TABLE ccm.%I FORCE ROW LEVEL SECURITY',name);
    END LOOP;
END $$;
CREATE POLICY tenant_scope ON ccm.tenants FOR SELECT TO ccm_runtime
USING (active AND id::text = current_setting('ccm.tenant',true));
CREATE POLICY self_only ON ccm.members FOR SELECT TO ccm_runtime
USING (active AND tenant_id IN (SELECT id FROM ccm.tenants)
       AND issuer = current_setting('ccm.issuer',true)
       AND subject = current_setting('ccm.subject',true));
CREATE POLICY own_grants ON ccm.grants FOR SELECT TO ccm_runtime
USING ((tenant_id,member_id) IN (SELECT tenant_id,id FROM ccm.members));
CREATE POLICY visible_matters ON ccm.matters FOR SELECT TO ccm_runtime
USING (EXISTS (SELECT 1 FROM ccm.grants g WHERE g.tenant_id=matters.tenant_id
               AND g.matter_id=matters.id AND (NOT matters.restricted OR g.restricted_ok)));
CREATE POLICY visible_snapshots ON ccm.snapshots FOR SELECT TO ccm_runtime
USING ((tenant_id,matter_id) IN (SELECT tenant_id,id FROM ccm.matters));
CREATE POLICY append_snapshot ON ccm.snapshots FOR INSERT TO ccm_runtime
WITH CHECK ((tenant_id,matter_id) IN (
    SELECT m.tenant_id,m.id FROM ccm.matters m JOIN ccm.grants g
      ON g.tenant_id=m.tenant_id AND g.matter_id=m.id
    WHERE (NOT m.restricted OR g.restricted_ok) AND g.role IN ('editor','reviewer','custodian')));
CREATE POLICY own_receipts ON ccm.receipts TO ccm_runtime
USING ((tenant_id,member_id) IN (SELECT tenant_id,id FROM ccm.members)
       AND (tenant_id,matter_id) IN (SELECT tenant_id,id FROM ccm.matters));
CREATE POLICY append_audit ON ccm.audit FOR INSERT TO ccm_runtime
WITH CHECK ((tenant_id,member_id) IN (SELECT tenant_id,id FROM ccm.members)
            AND (matter_id IS NULL OR (tenant_id,matter_id) IN (SELECT tenant_id,id FROM ccm.matters)));

-- Return only IDs of eligible owners in a matter the caller can see.
-- Administrative ownership bypasses forced RLS, so repeat all access predicates.
CREATE FUNCTION ccm.owners(target uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT DISTINCT owner.id FROM ccm.tenants t
    JOIN ccm.members caller ON caller.tenant_id=t.id AND caller.active
    JOIN ccm.matters m ON m.tenant_id=t.id AND m.id=target
    JOIN ccm.grants g ON g.tenant_id=t.id AND g.member_id=caller.id AND g.matter_id=m.id
    JOIN ccm.grants other ON other.tenant_id=t.id AND other.matter_id=m.id
    JOIN ccm.members owner ON owner.tenant_id=t.id AND owner.id=other.member_id AND owner.active
    WHERE t.active AND t.id::text=current_setting('ccm.tenant',true)
      AND caller.issuer=current_setting('ccm.issuer',true)
      AND caller.subject=current_setting('ccm.subject',true)
      AND (NOT m.restricted OR (g.restricted_ok AND other.restricted_ok))
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA ccm FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ccm.owners(uuid) TO ccm_runtime;
GRANT SELECT ON ccm.tenants,ccm.members,ccm.matters,ccm.grants,ccm.snapshots,ccm.receipts TO ccm_runtime;
GRANT INSERT ON ccm.snapshots,ccm.receipts,ccm.audit TO ccm_runtime;
COMMENT ON SCHEMA ccm IS 'ccm-001';
COMMIT;
