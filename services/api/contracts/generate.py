"""Generate deterministic OpenAPI 3.1 and browser route/enums contract.

Run from anywhere with CPython 3.12 and the service test dependencies:
python3.12 services/api/contracts/generate.py
"""
import json
from pathlib import Path
import sys

CONTRACTS = Path(__file__).resolve().parent
API_DIR = CONTRACTS.parent
REPO = API_DIR.parents[1]
OPENAPI = CONTRACTS / "openapi.json"
WEB_CONTRACT = REPO / "apps" / "web" / "contracts.generated.mjs"
# Fixed synthetic RSA test public key (public half only, no private material).
# Kept inline instead of a committed .pem fixture: *.pem is gitignored and the
# contract output never contains key material. create_app() only requires a
# valid >=2048-bit RS256 public key to build the routing table.
PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAmU/1t9hdTfjwzlZeGJ4k
roITVvvv8mkfptF/ggVSF44htbEcO/aayDbibWwNrmku4y+d2sUsITh4MTup2bCu
HuQV+IDrZFvaO0dWDdH6+z7eJnPF7As82RqPd0eqnmlwjQJnmUri8nU20FYnup/y
y5jPuvLMhFD6PJm8FfVeQulLIE/wGLsyj536NVNAXhBAS73H5IAC+YAeS4oSD00D
oC+1Idd/Tt9X1CrLO3Upp6IE1GnrBgrX996cPRVd8+QEi/DgfK6MPxsRTZGNyt2r
O9XULcJMQdpOnSidj91ze5nWKLL1vp0LPWw1b+4agFvMG2JvieKs51N0GLIrBfv7
uQIDAQAB
-----END PUBLIC KEY-----
"""

sys.path.insert(0, str(API_DIR))
import app as service_app  # noqa: E402
import domain  # noqa: E402

TENANT = "00000000-0000-4000-8000-000000000001"
ISSUER = "https://issuer.example"
AUDIENCE = "ccm"
SECRET = b"0123456789abcdef0123456789abcdef"
UUID = {"type": "string", "format": "uuid"}
DATE = {"type": "string", "format": "date"}
DATETIME = {"type": "string", "format": "date-time"}
DIGEST = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
NONEMPTY = {"type": "string", "minLength": 1, "maxLength": 8000}
LABEL = {"type": "string", "minLength": 1, "maxLength": 200}
LANGUAGE_CODE = {"type": "string", "pattern": "^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$"}
ERROR_STATUSES = ("400", "401", "403", "404", "409", "412", "413", "415", "422",
                  "428", "503")


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def arr(items, minimum=None, maximum=None, unique=False):
    node = {"type": "array", "items": items}
    if minimum is not None:
        node["minItems"] = minimum
    if maximum is not None:
        node["maxItems"] = maximum
    if unique:
        node["uniqueItems"] = True
    return node


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def obj(properties, required=None):
    return {"type": "object", "properties": properties,
            "required": sorted(required if required is not None else properties),
            "additionalProperties": False}


def enum(values):
    return {"type": "string", "enum": sorted(values)}


def base_schemas():
    roles = ["custodian", "editor", "reader", "reviewer"]
    schemas = {
        "Action": enum(service_app.CREATE | service_app.UPDATE | service_app.READ),
        "Applicability": enum(["current", "review_required", "superseded",
                               "unpublished", "withdrawn"]),
        "CitationSupports": enum(["assumption", "outcome", "rationale"]),
        "ClaimKind": enum(["fact", "question", "rationale", "outcome"]),
        "DecisionState": enum(["draft", "pending", "approved", "rejected",
                               "superseded", "withdrawn"]),
        "DependencyKind": enum(["authority", "contract", "decision", "fact", "policy"]),
        "Disposition": enum(["accept", "dismiss", "edit"]),
        "EventAction": enum(["draft", "pending", "approved", "rejected",
                             "superseded", "withdrawn"]),
        "GovernanceAction": enum(["dispose", "export", "hold", "release_hold"]),
        "GovernanceState": enum(["active", "approved", "pending", "released"]),
        "Jurisdiction": enum(domain.JURISDICTIONS),
        "Language": enum(domain.LANGUAGES),
        "QuoteStrategy": enum(["literal", "minutes"]),
        "RetrievalStrategy": enum(["literal", "hybrid"]),
        "Role": enum(roles),
        "SearchMode": enum(["current", "history", "review_required"]),
        "SourceState": enum(["available", "quarantined", "retired"]),
        "SourceVisibility": enum(["matter", "allowlist"]),
        "SuggestionStatus": enum(["queued", "completed"]),
        "ErrorResponse": obj({
            "code": {"type": "string", "minLength": 1},
            "request_id": UUID,
            "fields": arr({"type": "string"}, maximum=100),
        }),
        "HealthResponse": obj({"status": enum(["live", "ready"])}),
        "MatterSummary": obj({
            "id": UUID,
            "title": {"type": "string", "minLength": 1},
            "zone": {"type": "string", "minLength": 1},
            "restricted": {"type": "boolean"},
            "roles": arr(ref("Role"), minimum=1, maximum=4, unique=True),
        }),
        "MeResponse": obj({
            "tenant_id": UUID,
            "member_id": UUID,
            "access_epoch": {"type": "integer", "minimum": 1},
            "matters": arr(ref("MatterSummary"), maximum=100),
        }),
        "Citation": obj({
            "evidence_id": UUID,
            "supports": ref("CitationSupports"),
            "explanation": NONEMPTY,
        }),
        "DependencyBinding": obj({
            "dependency_id": UUID,
            "observed_revision": {"type": "integer", "minimum": 1},
        }),
        "StoredDependencyBinding": obj({
            "dependency_id": UUID,
            "observed_revision": {"type": "integer", "minimum": 1},
        }, required=["dependency_id", "observed_revision"]),
        "Event": obj({
            "action": ref("EventAction"),
            "reason": NONEMPTY,
            "actor_id": UUID,
            "ordinal": {"type": "integer", "minimum": 1},
            "recorded_at": DATETIME,
        }),
        "Translation": obj({
            "language": ref("Language"),
            "text": NONEMPTY,
            "reviewer_id": UUID,
        }),
        "VersionDescription": obj({
            "question": NONEMPTY,
            "entity": nullable(NONEMPTY),
            "translation": nullable(ref("Translation")),
            "outcome": NONEMPTY,
            "rationale": NONEMPTY,
            "assumptions": arr(NONEMPTY, minimum=1, maximum=100),
            "alternatives": arr(NONEMPTY, maximum=100),
            "jurisdictions": arr(ref("Jurisdiction"), minimum=1, maximum=100),
            "language": ref("Language"),
            "owner_id": UUID,
            "effective_on": DATE,
            "review_on": DATE,
            "expires_on": nullable(DATE),
            "citations": arr(ref("Citation"), minimum=2, maximum=100),
            "dependencies": arr(ref("StoredDependencyBinding"), maximum=100),
            "decision_id": UUID,
            "version_id": UUID,
            "author_id": UUID,
            "recorded_at": DATETIME,
            "number": {"type": "integer", "minimum": 1},
            "base_id": nullable(UUID),
            "events": arr(ref("Event"), minimum=1, maximum=100),
            "state": ref("DecisionState"),
            "applicability": ref("Applicability"),
        }),
        "DecisionResult": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "version_id": UUID,
            "state": ref("DecisionState"),
            "applicability": ref("Applicability"),
        }),
        "DetailResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "published": nullable(ref("VersionDescription")),
            "working": nullable(ref("VersionDescription")),
        }),
        "SearchItem": obj({
            "decision_id": UUID,
            "version_id": UUID,
            "question": NONEMPTY,
            "review_on": DATE,
            "jurisdictions": arr(ref("Jurisdiction"), minimum=1, maximum=100),
            "language": ref("Language"),
            "state": ref("DecisionState"),
            "applicability": ref("Applicability"),
        }),
        "PageCursor": nullable({"type": "string"}),
        "EvidenceFields": None,  # filled below to keep definitions ordered
        "EvidenceResponse": obj({
            "id": UUID,
            "source_id": UUID,
            "source_version": NONEMPTY,
            "digest": DIGEST,
            "locator": NONEMPTY,
            "quote": {"type": "string", "minLength": 1, "maxLength": 2000},
            "captured_by": UUID,
            "captured_at": DATETIME,
            "provenance": enum(["caller_asserted"]),
            "revision": {"type": "integer", "minimum": 1},
            "label": NONEMPTY,
        }),
        "EvidenceDetailResponse": obj({
            "id": UUID,
            "source_id": UUID,
            "source_version": NONEMPTY,
            "digest": DIGEST,
            "locator": NONEMPTY,
            "quote": {"type": "string", "minLength": 1, "maxLength": 2000},
            "captured_by": UUID,
            "captured_at": DATETIME,
            "provenance": enum(["caller_asserted"]),
            "revision": {"type": "integer", "minimum": 1},
            "label": NONEMPTY,
            "state": ref("SourceState"),
        }),
        "SourceResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
        }),
        "ChangeRecord": obj({
            "id": UUID,
            "actor_id": UUID,
            "recorded_at": DATETIME,
            "summary": NONEMPTY,
            "evidence_id": UUID,
            "effective_on": DATE,
            "revision": {"type": "integer", "minimum": 1},
        }),
        "DependencyResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "kind": ref("DependencyKind"),
            "label": NONEMPTY,
            "target_id": UUID,
            "changes": arr(ref("ChangeRecord"), maximum=100),
        }, required=["id", "revision", "kind", "label", "changes"]),
        "ChangeResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "change_id": UUID,
        }),
        "HoldStateResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "active": {"type": "boolean"},
            "request_id": nullable(UUID),
        }),
        "HoldEvent": obj({
            "action": enum(["hold", "request_release", "release"]),
            "reason": NONEMPTY,
            "actor": UUID,
            "at": DATETIME,
            "request_id": nullable(UUID),
        }),
        "HoldRequestRecord": obj({
            "id": UUID,
            "actor": UUID,
            "epoch": {"type": "integer", "minimum": 0},
        }),
        "HoldRecord": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "active": {"type": "boolean"},
            "events": arr(ref("HoldEvent"), maximum=100),
            "request": nullable(ref("HoldRequestRecord")),
        }),
        "ClaimCitation": obj({
            "segment_id": {"type": "string", "minLength": 1, "maxLength": 200},
            "start": {"type": "integer", "minimum": 0},
            "end": {"type": "integer", "minimum": 1},
            "quote": {"type": "string", "minLength": 1, "maxLength": 2000},
        }),
        "Claim": obj({
            "kind": ref("ClaimKind"),
            "text": {"type": "string", "minLength": 1, "maxLength": 2000},
            "language": LANGUAGE_CODE,
            "uncertain": {"type": "boolean"},
            "citations": arr(ref("ClaimCitation"), minimum=1, maximum=4, unique=True),
        }),
        "Review": obj({
            "index": {"type": "integer", "minimum": 0},
            "actor": {"type": "string", "minLength": 1, "maxLength": 200},
            "disposition": ref("Disposition"),
            "text": nullable({"type": "string", "minLength": 1, "maxLength": 2000}),
        }),
        "QuoteStateResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
        }),
        "QuotesResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
            "expires": {"type": "integer", "minimum": 0},
            "claims": arr(ref("Claim"), maximum=12),
            "reviews": arr(ref("Review"), maximum=100),
        }),
        "ImpactItem": obj({
            "decision_id": UUID,
            "version_id": UUID,
            "depth": {"type": "integer", "minimum": 1},
        }),
        "ImpactResponse": obj({
            "items": arr(ref("ImpactItem"), maximum=1000),
            "next_cursor": ref("PageCursor"),
        }),
        "SearchResponse": obj({
            "items": arr(ref("SearchItem"), maximum=100),
            "next_cursor": ref("PageCursor"),
        }),
        "QueueResponse": obj({
            "items": arr(ref("SearchItem"), maximum=100),
            "next_cursor": ref("PageCursor"),
        }),
        "HistoryResponse": obj({
            "items": arr(ref("VersionDescription"), maximum=100),
            "next_cursor": ref("PageCursor"),
        }),
        "HoldsResponse": obj({
            "items": arr(ref("HoldRecord"), maximum=100),
            "next_cursor": ref("PageCursor"),
        }),
        "GovernanceProposalRequest": obj({
            "matter_id": UUID,
            "action": ref("GovernanceAction"),
            "reason": {"type": "string", "minLength": 1, "maxLength": 1000},
            "object_ids": arr(LABEL, minimum=1, maximum=100, unique=True),
            "prior_hold_id": LABEL,
        }, required=["matter_id", "action", "reason", "object_ids"]),
        "GovernanceProposal": obj({
            "id": LABEL,
            "revision": {"type": "integer", "minimum": 1},
            "action": ref("GovernanceAction"),
            "state": ref("GovernanceState"),
            "digest": DIGEST,
        }),
        "GovernanceApproveRequest": obj({
            "revision": {"type": "integer", "minimum": 1},
            "digest": DIGEST,
        }),
        "GovernanceAuditSearchRequest": obj({
            "matter_id": UUID,
            "start": DATETIME,
            "end": DATETIME,
            "cursor": {"type": "string"},
        }, required=[]),
        "GovernanceAuditEvent": obj({
            "proposal_id": LABEL,
            "actor": LABEL,
            "action": ref("GovernanceAction"),
            "state": ref("GovernanceState"),
            "revision": {"type": "integer", "minimum": 1},
        }),
        "GovernanceAuditSearchResponse": obj({
            "items": arr(ref("GovernanceAuditEvent"), maximum=100),
            "next_cursor": ref("PageCursor"),
        }),
        "SuggestionCreateRequest": obj({
            "matter_id": UUID,
            "evidence_ids": arr(UUID, minimum=1, maximum=8, unique=True),
            "language": LANGUAGE_CODE,
        }),
        "SuggestionAcceptedResponse": obj({
            "id": UUID,
            "status": ref("SuggestionStatus"),
        }),
        "SuggestionJobResponse": obj({
            "id": UUID,
            "status": ref("SuggestionStatus"),
            "revision": {"type": "integer", "minimum": 1},
            "expires": {"type": "integer", "minimum": 0},
            "claims": arr(ref("Claim"), maximum=12),
            "reviews": arr(ref("Review"), maximum=100),
        }),
        "SuggestionReviewRequest": obj({
            "revision": {"type": "integer", "minimum": 1},
            "index": {"type": "integer", "minimum": 0},
            "disposition": ref("Disposition"),
            "text": {"type": "string", "minLength": 1, "maxLength": 2000},
        }, required=["revision", "index", "disposition"]),
        "SuggestionReviewResponse": obj({
            "id": UUID,
            "revision": {"type": "integer", "minimum": 1},
        }),
        "UIResponse": {"type": "string"},
    }
    schemas.pop("EvidenceFields")
    return schemas


def request_schemas():
    draft_props = {
        "question": NONEMPTY,
        "entity": nullable(NONEMPTY),
        "translation": nullable(ref("Translation")),
        "outcome": NONEMPTY,
        "rationale": NONEMPTY,
        "assumptions": arr(NONEMPTY, minimum=1, maximum=100),
        "alternatives": arr(NONEMPTY, maximum=100),
        "jurisdictions": arr(ref("Jurisdiction"), minimum=1, maximum=100),
        "language": ref("Language"),
        "owner_id": UUID,
        "effective_on": DATE,
        "review_on": DATE,
        "expires_on": nullable(DATE),
        "citations": arr(ref("Citation"), minimum=2, maximum=100),
        "dependencies": arr(ref("DependencyBinding"), maximum=100),
    }
    draft_required = [key for key in draft_props
                      if key not in ("expires_on", "entity", "translation")]
    page = {
        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        "cursor": {"type": "string", "minLength": 1},
    }
    return {
        "DraftRequest": obj(draft_props, required=draft_required),
        "ReviseRequest": obj(draft_props | {
            "id": UUID, "base_id": UUID, "reason": NONEMPTY,
        }, required=draft_required + ["id", "base_id", "reason"]),
        "EvidenceRequest": obj({
            "label": NONEMPTY,
            "source_version": NONEMPTY,
            "digest": DIGEST,
            "locator": NONEMPTY,
            "quote": {"type": "string", "minLength": 1, "maxLength": 2000},
        }),
        "AddEvidenceRequest": obj({
            "id": UUID,
            "source_version": NONEMPTY,
            "digest": DIGEST,
            "locator": NONEMPTY,
            "quote": {"type": "string", "minLength": 1, "maxLength": 2000},
        }),
        "SourceRequest": obj({
            "id": UUID,
            "state": ref("SourceState"),
            "visibility": ref("SourceVisibility"),
            "readers": arr(UUID, minimum=0, maximum=100, unique=True),
        }),
        "TransitionRequest": obj({
            "id": UUID, "version_id": UUID, "reason": NONEMPTY,
        }),
        "DependencyRequest": obj({
            "kind": ref("DependencyKind"), "label": NONEMPTY, "target_id": UUID,
        }, required=["kind", "label"]),
        "ChangeRequest": obj({
            "id": UUID, "effective_on": DATE, "summary": NONEMPTY, "evidence_id": UUID,
        }),
        "HoldRequest": obj({"reason": NONEMPTY}),
        "RequestReleaseRequest": obj({"id": UUID, "reason": NONEMPTY}),
        "ReleaseRequest": obj({
            "id": UUID, "reason": NONEMPTY, "request_id": UUID,
        }),
        "QuoteJobRequest": obj({
            "evidence_ids": arr(UUID, minimum=1, maximum=8, unique=True),
            "language": ref("Language"),
            "strategy": ref("QuoteStrategy"),
        }, required=["evidence_ids", "language"]),
        "GetEvidenceRequest": obj({"id": UUID}),
        "DetailRequest": obj({"id": UUID}),
        "QuotesRequest": obj({"id": UUID}),
        "ReviewQuoteRequest": obj({
            "id": UUID, "index": {"type": "integer", "minimum": 0},
            "disposition": ref("Disposition"), "text": NONEMPTY,
        }, required=["id", "index", "disposition"]),
        "HistoryRequest": obj({"id": UUID} | page, required=["id"]),
        "HoldsRequest": obj(page, required=[]),
        "QueueRequest": obj(page, required=[]),
        "ImpactRequest": obj({"dependency_id": UUID} | page, required=["dependency_id"]),
        "SearchRequest": obj({
            "query": {"type": "string", "minLength": 1, "maxLength": 256},
            "mode": ref("SearchMode"),
            "jurisdiction": ref("Jurisdiction"),
            "language": ref("Language"),
            "known_at": DATETIME,
            "retrieval": ref("RetrievalStrategy"),
        } | page, required=["query"]),
    }


ACTION_CONTRACT = {
    "draft": ("DraftRequest", "DecisionResult"),
    "dependency": ("DependencyRequest", "DependencyResponse"),
    "evidence": ("EvidenceRequest", "EvidenceResponse"),
    "hold": ("HoldRequest", "HoldStateResponse"),
    "quote_job": ("QuoteJobRequest", "QuoteStateResponse"),
    "add_evidence": ("AddEvidenceRequest", "EvidenceResponse"),
    "approve": ("TransitionRequest", "DecisionResult"),
    "change": ("ChangeRequest", "ChangeResponse"),
    "reject": ("TransitionRequest", "DecisionResult"),
    "release": ("ReleaseRequest", "HoldStateResponse"),
    "request_release": ("RequestReleaseRequest", "HoldStateResponse"),
    "review_quote": ("ReviewQuoteRequest", "QuoteStateResponse"),
    "revise": ("ReviseRequest", "DecisionResult"),
    "source": ("SourceRequest", "SourceResponse"),
    "submit": ("TransitionRequest", "DecisionResult"),
    "withdraw": ("TransitionRequest", "DecisionResult"),
    "detail": ("DetailRequest", "DetailResponse"),
    "get_evidence": ("GetEvidenceRequest", "EvidenceDetailResponse"),
    "history": ("HistoryRequest", "HistoryResponse"),
    "holds": ("HoldsRequest", "HoldsResponse"),
    "impact": ("ImpactRequest", "ImpactResponse"),
    "queue": ("QueueRequest", "QueueResponse"),
    "quotes": ("QuotesRequest", "QuotesResponse"),
    "search": ("SearchRequest", "SearchResponse"),
}


def action_metadata():
    metadata = {}
    for action in sorted(ACTION_CONTRACT):
        request_schema, response_schema = ACTION_CONTRACT[action]
        if action in service_app.CREATE:
            kind, status, headers = "create", 201, ["Idempotency-Key"]
        elif action in service_app.UPDATE:
            kind, status, headers = "update", 200, ["Idempotency-Key", "If-Match"]
        else:
            kind, status, headers = "read", 200, []
        metadata[action] = {
            "method": "POST",
            "kind": kind,
            "status": status,
            "headers": headers,
            "request_schema": request_schema,
            "response_schema": response_schema,
            "list": action in service_app.LISTS,
        }
    assert set(ACTION_CONTRACT) == service_app.CREATE | service_app.UPDATE | service_app.READ
    return metadata


def operation_responses(metadata_list):
    responses = {
        "200": {"description": "Successful response"},
        "201": {"description": "Created"},
    }
    for status in ERROR_STATUSES:
        responses[status] = {
            "description": "Error response",
            "content": {"application/json": {"schema": ref("ErrorResponse")}},
        }
    for status, schemas in metadata_list.items():
        responses[str(status)]["content"] = {"application/json": {
            "schema": {"oneOf": [ref(name) for name in sorted(schemas)]}}}
    return responses


def build_spec():
    tenant = service_app.Tenant(TENANT, ISSUER, AUDIENCE, PUBLIC_KEY_PEM)
    app = service_app.create_app("postgresql://synthetic/db", {"testserver": tenant}, SECRET)
    spec = app.openapi()
    spec["info"] = {
        "title": "CodeCounsel Memory service contract",
        "version": "0.1.0",
        "description": ("Synthetic integration build. Generated from the FastAPI app; "
                        "run services/api/contracts/generate.py to refresh."),
    }
    metadata = action_metadata()
    schemas = base_schemas()
    schemas.update(request_schemas())

    spec["paths"]["/health/live"]["get"]["responses"] = {
        "200": {"description": "Process is live", "content": {
            "application/json": {"schema": ref("HealthResponse")}}},
    }
    spec["paths"]["/health/ready"]["get"]["responses"] = {
        "200": {"description": "Process and storage are ready", "content": {
            "application/json": {"schema": ref("HealthResponse")}}},
        "503": {"description": "Security dependency unavailable", "content": {
            "application/json": {"schema": ref("ErrorResponse")}}},
    }
    spec["paths"]["/v1/me"]["get"]["responses"] = {
        "200": {"description": "Active member and visible matters", "content": {
            "application/json": {"schema": ref("MeResponse")}}},
        **{status: {"description": "Error response", "content": {
            "application/json": {"schema": ref("ErrorResponse")}}}
           for status in ("400", "401", "403", "503")},
    }

    dispatch = spec["paths"]["/v1/matters/{matter}/{action}"]["post"]
    dispatch["description"] = ("Pilot command transport. POST /v1/matters/{matter}/{action} "
                               "selects the request and response schema by action; reads omit "
                               "write headers, creates require Idempotency-Key and updates "
                               "also require If-Match.")
    for param in dispatch["parameters"]:
        if param["name"] == "matter":
            param["schema"] = {
                "type": "string", "format": "uuid",
                "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            }
        elif param["name"] == "action":
            param["schema"] = ref("Action")
    dispatch["parameters"] += [
        {"in": "header", "name": "Idempotency-Key", "required": False,
         "schema": UUID},
        {"in": "header", "name": "If-Match", "required": False,
         "schema": {"type": "string", "pattern": '^"[1-9][0-9]{0,17}"$'}},
    ]
    request_names = sorted({item["request_schema"] for item in metadata.values()})
    dispatch["requestBody"] = {
        "required": True,
        "content": {"application/json": {"schema": {
            "oneOf": [ref(name) for name in request_names]}}},
    }
    success = {201: set(), 200: set()}
    for item in metadata.values():
        success[item["status"]].add(item["response_schema"])
    dispatch["responses"] = operation_responses(
        {status: names for status, names in success.items()})
    dispatch["responses"]["200"]["description"] = "Successful read or update response"
    dispatch["responses"]["201"]["description"] = "Created resource"
    dispatch["x-actions"] = metadata

    ui = spec["paths"]["/ui/{file}"]["get"]
    ui["parameters"][0]["schema"] = enum([
        "client.mjs", "contracts.generated.mjs", "demo.mjs", "index.html",
        "workspace.css", "workspace.html", "workspace.mjs",
    ])
    ui["responses"] = {
        "200": {"description": "Static workspace asset", "content": {
            media: {"schema": ref("UIResponse")}
            for media in ("text/css", "text/html", "text/javascript")}},
        "404": {"description": "Unknown asset", "content": {
            "application/json": {"schema": ref("ErrorResponse")}}},
    }
    spec["components"] = {"schemas": schemas}
    return spec


def route_names(spec):
    names = {
        "/health/live": "HEALTH_LIVE",
        "/health/ready": "HEALTH_READY",
        "/ui/{file}": "UI_FILE",
        "/v1/me": "ME",
        "/v1/matters/{matter}/{action}": "MATTER",
    }
    result = {}
    for path, operations in spec["paths"].items():
        name = names.get(path, "ROUTE_" + path.strip("/").upper().replace("/", "_")
                         .replace("{", "").replace("}", "").replace("-", "_"))
        method = sorted(operations)[0].upper()
        result[name] = {"method": method, "path": path}
    return dict(sorted(result.items()))


def web_module(spec):
    routes = route_names(spec)
    paths = {name: item["path"] for name, item in routes.items()}
    methods = {name: item["method"] for name, item in routes.items()}
    actions = {name: sorted(getattr(service_app, name))
               for name in ("CREATE", "UPDATE", "READ", "LISTS")}
    enums = {name: sorted(node["enum"])
             for name, node in sorted(spec["components"]["schemas"].items())
             if "enum" in node}
    schema_names = sorted(spec["components"]["schemas"])

    def value(node):
        return json.dumps(node, ensure_ascii=False, sort_keys=True, indent=2)

    return (
        "// Generated by services/api/contracts/generate.py. Do not edit.\n"
        "// Deterministic OpenAPI 3.1 route, enum and schema projection.\n"
        "export const PATHS = Object.freeze(%s);\n"
        "export const METHODS = Object.freeze(%s);\n"
        "export const ROUTES = Object.freeze(%s);\n"
        "export const ACTIONS = Object.freeze(%s);\n"
        "export const READ_ACTIONS = ACTIONS.READ;\n"
        "export const ENUMS = Object.freeze(%s);\n"
        "export const SCHEMAS = Object.freeze(%s);\n"
    ) % (value(paths), value(methods), value(routes), value(actions),
         value(enums), value(schema_names))


def outputs():
    spec = build_spec()
    openapi_text = json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return openapi_text, web_module(spec)


def main():
    openapi_text, web_text = outputs()
    check = "--check" in sys.argv[1:]
    if check:
        stale = []
        for path, text in ((OPENAPI, openapi_text), (WEB_CONTRACT, web_text)):
            if not path.is_file() or path.read_text() != text:
                stale.append(str(path))
        if stale:
            print("Contract drift: " + ", ".join(stale))
            raise SystemExit(1)
        print("Contract files are current")
        return
    OPENAPI.write_text(openapi_text)
    WEB_CONTRACT.write_text(web_text)
    print("Wrote %s and %s" % (OPENAPI, WEB_CONTRACT))


if __name__ == "__main__":
    main()
