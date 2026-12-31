"""FastAPI application entrypoint for ORBIT (Cinephile AI OS)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError

logger = logging.getLogger("orbit.security")
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.routers import (
    admin_router,
    agent_router,
    auth_router,
    dashboard_router,
    history_router,
    imports_router,
    intelligence_router,
    library_router,
    reports_router,
    series_router,
    settings_router,
    subscription_router,
    voice_router,
)
from app.config import Settings, get_settings
from app.container import ServiceContainer

_PUBLIC_PATHS = {"/health", "/docs", "/redoc", "/openapi.json"}
_GUEST_BLOCKED_PREFIXES = ("/api/agent", "/api/voice", "/api/settings", "/api/imports", "/api/auth/audit-logs")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    container = ServiceContainer(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        container.voice.shutdown()
        await container.ws.close_all()
        container.researcher.close()
        container.db.close_pool()

    app = FastAPI(
        title="ORBIT — Personal Cinema AI OS",
        version=cfg.app_version,
        description="Futuristic AI-Powered Entertainment Management System (JARVIS-inspired)",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    app.state.container = container

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        safe_errors = [
            {
                "field": ".".join(str(p) for p in err.get("loc", [])),
                "type": err.get("type", "validation_error"),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        logger.warning(
            "[ORBIT:VALIDATION] 422 on %s %s: %s",
            request.method,
            request.url.path,
            [(e["field"], e["type"]) for e in safe_errors],
        )
        return JSONResponse(
            status_code=422,
            content={
                "detail": safe_errors[0]["message"] if safe_errors else "Validation error",
                "validation_errors": safe_errors,
            },
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|10\.0\.2\.2|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    class OrbitSecurityMiddleware:
        def __init__(self, inner_app: ASGIApp):
            self.inner_app = inner_app

        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] != "http":
                await self.inner_app(scope, receive, send)
                return

            method = scope.get("method", "GET")
            path = scope.get("path", "/")
            if method == "OPTIONS":
                await self.inner_app(scope, receive, send)
                return

            client = scope.get("client")
            client_ip = client[0] if client else "local"
            if not (method == "GET" and path in ("/api/auth/status", "/api/auth/me", "/health")):
                is_strict_auth = path.startswith(
                    (
                        "/api/auth/register",
                        "/api/auth/login/send-otp",
                        "/api/auth/login/verify-otp",
                        "/api/auth/forgot-password",
                        "/api/auth/reset-password",
                    )
                )
                bucket = f"auth:{path}" if path.startswith("/api/auth/") else (path.split("/")[2] if path.count("/") >= 2 else "root")
                limit = 20 if is_strict_auth else (60 if path.startswith("/api/auth/") else 300)
                if not container.rate_limiter.check(f"{client_ip}:{bucket}", max_requests=limit):
                    resp = JSONResponse(status_code=429, content={"detail": "Too many requests. Please slow down."})
                    await resp(scope, receive, send)
                    return

            if (
                path in _PUBLIC_PATHS
                or path.startswith("/api/auth/status")
                or path.startswith("/api/auth/login")
                or path.startswith("/api/auth/register")
                or path.startswith("/api/auth/forgot-password")
                or path.startswith("/api/auth/reset-password")
                or path.startswith("/api/auth/guest")
                or path.startswith("/api/auth/setup-admin")
                or path == "/api/subscription/webhook"
            ):
                await self.inner_app(scope, receive, send)
                return

            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
            auth_header = headers.get("authorization", "")
            token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            if not token and path == "/api/voice/shutdown":
                qs = scope.get("query_string", b"").decode("latin1")
                for part in qs.split("&"):
                    if part.startswith("token="):
                        token = part[6:]
                        break
            auth_payload = None
            state = scope.setdefault("state", {})

            if token:
                try:
                    auth_payload = container.auth.verify_token(token)
                    state["auth"] = auth_payload
                except PermissionError as exc:
                    resp = JSONResponse(status_code=401, content={"detail": str(exc)})
                    await resp(scope, receive, send)
                    return
            elif cfg.auth_required and cfg.environment != "test":
                if path == "/api/auth/me":
                    await self.inner_app(scope, receive, send)
                    return
                resp = JSONResponse(status_code=401, content={"detail": "Authentication required."})
                await resp(scope, receive, send)
                return
            else:
                auth_payload = {"sub": "1", "role": "admin", "display_name": "Boss"}
                state["auth"] = auth_payload

            if auth_payload and auth_payload.get("role") == "guest":
                if method not in ("GET", "HEAD"):
                    resp = JSONResponse(status_code=403, content={"detail": "Guest mode is read-only. Administrator access required."})
                    await resp(scope, receive, send)
                    return
                if any(path.startswith(prefix) for prefix in _GUEST_BLOCKED_PREFIXES):
                    resp = JSONResponse(status_code=403, content={"detail": "Administrator access required for ORBIT AI & system controls."})
                    await resp(scope, receive, send)
                    return

            if auth_payload and auth_payload.get("role") == "user":
                if path.startswith("/api/admin"):
                    resp = JSONResponse(status_code=403, content={"detail": "Administrator access required."})
                    await resp(scope, receive, send)
                    return
                is_ai_path = (
                    path.startswith("/api/agent")
                    or path.startswith("/api/voice")
                    or path == "/api/intelligence/recommendations"
                )
                if is_ai_path:
                    uid = int(auth_payload["sub"]) if str(auth_payload.get("sub", "")).isdigit() else None
                    if not container.auth.has_ai_access(uid, "user"):
                        resp = JSONResponse(
                            status_code=402,
                            content={
                                "detail": "Unlock ORBIT AI with a monthly subscription to use AI features.",
                                "code": "AI_SUBSCRIPTION_REQUIRED",
                            },
                        )
                        await resp(scope, receive, send)
                        return

            await self.inner_app(scope, receive, send)

    app.add_middleware(OrbitSecurityMiddleware)

    for router in (
        auth_router,
        subscription_router,
        admin_router,
        dashboard_router,
        library_router,
        series_router,
        history_router,
        imports_router,
        intelligence_router,
        reports_router,
        agent_router,
        settings_router,
        voice_router,
    ):
        app.include_router(router)

    @app.get("/health", tags=["System"])
    def health():
        return {
            "status": "ok",
            "app": "ORBIT",
            "version": cfg.app_version,
            "environment": cfg.environment,
        }

    @app.websocket("/ws/orbit")
    async def orbit_websocket(websocket: WebSocket, token: str | None = None):
        auth_hdr = websocket.headers.get("authorization", "")
        bearer_tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
        ws_token = bearer_tok or (token or "").strip()
        if cfg.auth_required and cfg.environment != "test":
            try:
                payload = container.auth.verify_token(ws_token)
                role = payload.get("role")
                sub = str(payload.get("sub", ""))
                uid = int(sub) if sub.isdigit() else None
                if role != "admin" and not (role == "user" and container.auth.has_ai_access(uid, "user")):
                    logger.warning("[ORBIT:WS] Rejected /ws/orbit: role=%s lacks AI entitlement", role)
                    await websocket.close(code=4003)
                    return
            except PermissionError as exc:
                logger.warning("[ORBIT:WS] Rejected /ws/orbit: %s", exc)
                await websocket.close(code=4001)
                return

        await container.ws.connect(websocket)
        try:
            await websocket.send_json({"type": "orbit_status", "payload": container.voice.status()})
            while True:
                msg = await websocket.receive_json()
                action = msg.get("action")
                if action == "wake":
                    st = container.voice.start()
                    await websocket.send_json({"type": "orbit_status", "payload": st})
                elif action == "sleep":
                    st = container.voice.pause()
                    await websocket.send_json({"type": "orbit_status", "payload": st})
                elif action == "close":
                    container.voice.shutdown()
                    await websocket.send_json({"type": "orbit_status", "payload": container.voice.status()})
                    break
                elif action == "ping":
                    await websocket.send_json({"type": "pong", "payload": {"state": container.voice.state.value}})
        except WebSocketDisconnect:
            pass
        finally:
            await container.ws.disconnect(websocket)

    return app


app = create_app()
