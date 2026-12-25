"""Synthetic integration service. Keep behind a private test boundary."""
import os
from pathlib import Path
import re
from dataclasses import dataclass
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

import controls
import domain
import storage
from protocol import Error, digest, identifier, paginate, parse


@dataclass(frozen=True)
class Tenant:
    tenant: str
    issuer: str
    audience: str
    public_key: bytes


CREATE = controls.CREATES | {"draft", "evidence", "dependency"}
UPDATE = controls.UPDATES | {"add_evidence", "source", "revise", "submit", "approve", "reject", "withdraw", "change"}
READ = controls.READS | {"search", "impact", "history", "queue", "detail", "get_evidence"}
LISTS = {"holds", "search", "impact", "history", "queue"}


def one(request, name):
    values = request.headers.getlist(name)
    if len(values) > 1:
        raise Error(400)
    return values[0] if values else None


def authenticate(request, hosts):
    host = (one(request, "host") or "").lower()
    if host not in hosts:
        raise Error(401)
    cfg, public_key = hosts[host]
    auth = one(request, "authorization") or ""
    if len(auth) > 8192 or not auth.startswith("Bearer "):
        raise Error(401)
    token = auth[7:]
    try:
        header = jwt.get_unverified_header(token)
        if set(header) - {"typ", "alg", "kid"} or header.get("typ") != "at+jwt":
            raise Error(401)
        claims = jwt.decode(token, public_key, algorithms=["RS256"], issuer=cfg.issuer,
                            audience=cfg.audience, options={"strict_aud": True,
                            "require": ["exp", "nbf", "iat", "sub", "iss", "aud"]})
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        raise Error(401) from None
    sub = claims["sub"]
    if (not isinstance(sub, str) or not sub.strip() or len(sub) > 256 or "\0" in sub
            or any(type(claims[k]) is not int for k in ("iat", "nbf", "exp"))):
        raise Error(401)
    return cfg, sub


def create_app(dsn, tenants, secret):
    if not dsn or not tenants or len(secret) < 32:
        raise ValueError("Missing service configuration")
    hosts = {}
    for host, cfg in tenants.items():
        identifier(cfg.tenant)
        key = load_pem_public_key(cfg.public_key)
        if (not isinstance(key, RSAPublicKey) or key.key_size < 2048
                or not re.fullmatch(r"[a-z0-9.-]+(:[0-9]+)?", host)
                or not cfg.issuer.startswith("https://") or not cfg.audience.strip()):
            raise ValueError("Invalid tenant configuration")
        hosts[host] = (cfg, key)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    @app.middleware("http")
    async def boundary(request, call_next):
        rid = str(uuid4())
        request.state.request_id = rid
        try:
            if request.scope["query_string"]:
                raise Error(400)
            response = await call_next(request)
        except (Error, domain.Error, storage.Error) as exc:
            response = JSONResponse({}, status_code=exc.status)
        except Exception:
            response = JSONResponse({}, status_code=503)
        if response.status_code >= 400:
            response = JSONResponse(dict(code=f"request_{response.status_code}", request_id=rid,
                                         fields=[]), status_code=response.status_code)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = rid
        return response

    @app.get("/ui/{file}")
    def workspace(file: str):
        assets = {"index.html":"text/html", "workspace.html":"text/html",
                  "workspace.css":"text/css", "workspace.mjs":"text/javascript",
                  "client.mjs":"text/javascript", "demo.mjs":"text/javascript",
                  "contracts.generated.mjs":"text/javascript"}
        if file not in assets:
            raise Error(404)
        path = Path(__file__).resolve().parents[2] / "apps" / "web" / file
        return Response(path.read_bytes(), media_type=assets[file], headers={
            "X-Frame-Options":"DENY", "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer", "Cross-Origin-Resource-Policy":"same-origin",
            "Content-Security-Policy":"frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})

    @app.get("/health/live")
    def live():
        return {"status":"live"}

    @app.get("/health/ready")
    def ready():
        if not storage.ready(dsn):
            raise Error(503)
        return {"status":"ready"}

    @app.get("/v1/me")
    def me(request: Request):
        cfg, subject = authenticate(request, hosts)
        return storage.run(dsn, cfg.tenant, cfg.issuer, subject, None, None, digest(["me"]), None,
                           request.state.request_id, "me")

    @app.post("/v1/matters/{matter}/{action}")
    async def dispatch(request: Request, matter: str, action: str):
        cfg, subject = await run_in_threadpool(authenticate, request, hosts)
        identifier(matter)
        if action not in CREATE | UPDATE | READ:
            raise Error(404)
        if one(request, "content-encoding") or one(request, "content-type") != "application/json":
            raise Error(415)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 262144:
                raise Error(413)
            raw.extend(chunk)
        body = parse(raw)
        key, match = one(request, "idempotency-key"), one(request, "if-match")
        revision = None
        if action in READ:
            if key is not None or match is not None:
                raise Error(400)
        else:
            if not key or (action in UPDATE and not match):
                raise Error(428)
            identifier(key)
            if action in UPDATE:
                if not re.fullmatch(r'"[1-9][0-9]{0,17}"', match):
                    raise Error(422)
                revision = int(match[1:-1])
            elif match is not None:
                raise Error(400)
        limit, cursor = 25, None
        if action in LISTS:
            limit = body.pop("limit", 25)
            cursor = body.pop("cursor", None)
        command = digest(["POST", matter, action, body, revision])

        def perform(data, actor, roles, owners, today, context):
            args = data, actor, roles, owners, today, action, body, revision
            if action in controls.CREATES | controls.UPDATES | controls.READS:
                result = controls.execute(*args, cfg.tenant, matter, context)
            else:
                result = domain.execute(*args)
            if action in LISTS and "items" in result:
                binding = [cfg.tenant, actor, command, context, today.isoformat()]
                return paginate(result, secret, binding, limit, cursor)
            return result

        result = await run_in_threadpool(storage.run, dsn, cfg.tenant, cfg.issuer, subject,
                                         matter, key, command, perform, request.state.request_id, action)
        response = JSONResponse(result, status_code=201 if action in CREATE else 200)
        if "revision" in result:
            response.headers["ETag"] = '"%s"' % result["revision"]
        return response

    return app


def factory():
    raw = parse(os.environ["CCM_TENANTS"].encode())
    tenants = {host: Tenant(c["tenant"], c["issuer"], c["audience"], c["public_key"].encode())
               for host, c in raw.items()}
    return create_app(os.environ["DATABASE_URL"], tenants,
                      bytes.fromhex(os.environ["CCM_CURSOR_SECRET"]))
