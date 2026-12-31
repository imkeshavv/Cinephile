"""Complete REST API routers for every Cinephile OS module."""
from __future__ import annotations

import logging

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile

logger = logging.getLogger("orbit.api")
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.services.auth_service import RateLimitError
from app.models.schemas import (
    AgentChatRequest,
    AgentConfirmationRequest,
    BulkImportCommitRequest,
    CustomListCreateRequest,
    CustomListItemRequest,
    EpisodeToggleRequest,
    ExplicitRefreshRequest,
    NaturalWatchCommandRequest,
    OneCommandImportRequest,
    PDFExportRequest,
    RatingReviewRequest,
    RecommendationFeedbackRequest,
    RelationshipCreateRequest,
    TitleCreateRequest,
    TitleUpdateRequest,
    WatchSessionCreateRequest,
    WatchSessionUpdateRequest,
)


def _c(request: Request):
    return request.app.state.container


def _uid(request: Request) -> int | None:
    """Return authenticated user_id for admin/user, or None (owner public archive) for guest."""
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    role = str(auth.get("role", ""))
    if role in ("admin", "user") and sub.isdigit():
        return int(sub)
    return None


def _is_guest(request: Request) -> bool:
    auth = getattr(request.state, "auth", None) or {}
    return auth.get("role") == "guest"


auth_router = APIRouter(prefix="/api/auth", tags=["Authentication & Security"])


class AdminSetupRequest(BaseModel):
    username: str = Field("admin", min_length=2, max_length=60)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field("Boss", min_length=1, max_length=60)


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=60)
    password: str = Field(..., min_length=1, max_length=128)


class GuestLoginRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


@auth_router.get("/status")
def auth_status(request: Request):
    c = _c(request)
    return {
        "admin_configured": c.auth.is_admin_configured(),
        "auth_required": c.settings.auth_required and c.settings.environment != "test",
    }


@auth_router.post("/setup-admin")
def setup_admin(request: Request, body: AdminSetupRequest):
    try:
        return _c(request).auth.setup_admin(body.username, body.password, body.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@auth_router.post("/login")
def login_admin(request: Request, body: AdminLoginRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.login_admin(body.username, body.password, ip_address=ip)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@auth_router.post("/guest")
def login_guest(request: Request, body: GuestLoginRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.login_guest(body.name, ip_address=ip)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class SendOtpRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=60)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)
    display_name: str | None = Field(None, max_length=60)


class VerifyOtpRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    otp: str = Field(..., min_length=6, max_length=10)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=8, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class AdminUserUpdateRequest(BaseModel):
    role: str | None = Field(None, pattern="^(admin|user)$")
    is_active: bool | None = None


class LoginOtpRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)


class LoginVerifyOtpRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    otp: str = Field(..., min_length=6, max_length=10)


class CheckoutSessionRequest(BaseModel):
    success_url: str = Field(..., min_length=5, max_length=500)
    cancel_url: str = Field(..., min_length=5, max_length=500)


class VerifyCheckoutRequest(BaseModel):
    session_id: str = Field(..., min_length=5, max_length=255)


@auth_router.post("/register/send-otp")
def register_send_otp(request: Request, body: SendOtpRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.send_registration_otp(
            username=body.username,
            email=body.email,
            password=body.password,
            confirm_password=body.confirm_password,
            display_name=body.display_name,
            ip_address=ip,
        )
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@auth_router.post("/login/send-otp")
def login_send_otp(request: Request, body: LoginOtpRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.send_login_otp(email=body.email, ip_address=ip)
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@auth_router.post("/login/verify-otp")
def login_verify_otp(request: Request, body: LoginVerifyOtpRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.verify_login_otp(email=body.email, otp=body.otp, ip_address=ip)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@auth_router.post("/register/verify-otp")
def register_verify_otp(request: Request, body: VerifyOtpRequest):
    ip = request.client.host if request.client else None
    try:
        return _c(request).auth.verify_registration_otp(
            email=body.email,
            otp=body.otp,
            ip_address=ip,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@auth_router.post("/forgot-password")
def forgot_password(request: Request, body: ForgotPasswordRequest):
    try:
        return _c(request).auth.request_password_reset(body.email)
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc))


@auth_router.post("/reset-password")
def reset_password(request: Request, body: ResetPasswordRequest):
    try:
        return _c(request).auth.reset_password_with_token(body.token, body.new_password, body.confirm_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@auth_router.post("/logout")
def logout_session(request: Request):
    auth_header = request.headers.get("authorization", "")
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    _c(request).auth.revoke_token(token)
    return {"logged_out": True}


@auth_router.get("/me")
def auth_me(request: Request):
    auth = getattr(request.state, "auth", None)
    if not auth:
        return {
            "authenticated": False,
            "role": None,
            "display_name": None,
            "ai_access": False,
            "subscription_status": "inactive",
        }
    uid = int(auth["sub"]) if str(auth.get("sub", "")).isdigit() else None
    role = auth.get("role")
    ai_ok = _c(request).auth.has_ai_access(uid, role)
    sub_status = "active" if role == "admin" else "inactive"
    if role == "user" and uid:
        try:
            sub_info = _c(request).auth.get_subscription_info(uid, role)
            sub_status = sub_info.get("status") or "inactive"
        except Exception:
            sub_status = "inactive"
    return {
        "authenticated": True,
        "role": role,
        "display_name": auth.get("display_name"),
        "sub": auth.get("sub"),
        "ai_access": ai_ok,
        "subscription_status": sub_status,
    }


@auth_router.get("/audit-logs")
def get_audit_logs(request: Request, limit: int = Query(50, ge=1, le=200)):
    _require_admin(request)
    return {"logs": _c(request).auth.list_audit_logs(limit=limit)}


subscription_router = APIRouter(prefix="/api/subscription", tags=["Subscription & AI Entitlement"])


def _require_user_auth(request: Request) -> tuple[int, str]:
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    role = str(auth.get("role", ""))
    if not sub.isdigit() or role not in ("admin", "user"):
        raise HTTPException(status_code=403, detail="Registered user account required.")
    return int(sub), role


@subscription_router.get("/me")
def my_subscription(request: Request):
    uid, role = _require_user_auth(request)
    return _c(request).auth.get_subscription_info(uid, role)


@subscription_router.post("/subscribe")
def subscribe_monthly(request: Request):
    uid, role = _require_user_auth(request)
    try:
        return _c(request).auth.subscribe_monthly(uid, role)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@subscription_router.post("/checkout")
def create_subscription_checkout(request: Request, body: CheckoutSessionRequest):
    uid, role = _require_user_auth(request)
    try:
        return _c(request).auth.create_stripe_checkout(uid, role, body.success_url, body.cancel_url)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@subscription_router.post("/verify-checkout")
def verify_subscription_checkout(request: Request, body: VerifyCheckoutRequest):
    uid, role = _require_user_auth(request)
    try:
        return _c(request).auth.verify_stripe_checkout(uid, role, body.session_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@subscription_router.post("/webhook")
async def subscription_stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        return _c(request).auth.handle_stripe_webhook(payload, sig)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.warning("[ORBIT:PAY] Webhook processing error: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")


@subscription_router.post("/cancel")
def cancel_subscription(request: Request):
    uid, role = _require_user_auth(request)
    return _c(request).auth.cancel_subscription(uid, role)


@subscription_router.post("/restore")
def restore_subscription(request: Request):
    uid, role = _require_user_auth(request)
    return _c(request).auth.get_subscription_info(uid, role)


admin_router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])


def _require_admin(request: Request) -> int:
    auth = getattr(request.state, "auth", None) or {}
    if auth.get("role") != "admin" or not str(auth.get("sub", "")).isdigit():
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return int(auth["sub"])


@admin_router.get("/users")
def admin_list_users(request: Request, search: str | None = None, role: str | None = None):
    _require_admin(request)
    return {"users": _c(request).auth.list_users_admin(search=search, role_filter=role)}


@admin_router.patch("/users/{user_id}")
def admin_update_user(request: Request, user_id: int, body: AdminUserUpdateRequest):
    admin_id = _require_admin(request)
    try:
        return {"user": _c(request).auth.update_user_admin(admin_id, user_id, role=body.role, is_active=body.is_active)}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@admin_router.delete("/users/{user_id}")
def admin_delete_user(request: Request, user_id: int):
    admin_id = _require_admin(request)
    try:
        return _c(request).auth.delete_user_admin(admin_id, user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@admin_router.get("/users/{user_id}/library")
def admin_inspect_user_library(request: Request, user_id: int, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    _require_admin(request)
    return _c(request).library.list_library(page=page, page_size=page_size, user_id=user_id)


voice_router = APIRouter(prefix="/api/voice", tags=["Local Voice Assistant"])


class VoiceTextRequest(BaseModel):
    text: str | None = Field(None, max_length=2000)
    command: str | None = Field(None, max_length=2000)
    message: str | None = Field(None, max_length=2000)
    transcript: str | None = Field(None, max_length=2000)
    language: str | None = None
    confidence: float | None = Field(None, ge=0.0, le=1.0)
    conversation_id: int | None = None
    voice_input: bool = True

    def resolved_text(self) -> str:
        for candidate in (self.text, self.command, self.message, self.transcript):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        raise ValueError("Voice command requires a non-empty 'text' (or 'command'/'transcript') string.")


class VoiceConfigRequest(BaseModel):
    wake_phrase: str | None = None
    speech_processing: str | None = None
    command_timeout_seconds: int | None = Field(None, ge=2, le=30)
    language: str | None = None
    voice: str | None = None
    speaking_speed: float | None = Field(None, ge=0.5, le=2.0)
    microphone_device: int | None = None
    sensitivity: float | None = Field(None, ge=0.05, le=0.99)


@voice_router.get("/status")
def voice_status(request: Request):
    c = _c(request)
    return c.voice_session.get_full_status(c.voice.active_conversation_id)


@voice_router.post("/start")
def voice_start(request: Request):
    c = _c(request)
    c.voice.start()
    return c.voice_session.get_full_status(c.voice.active_conversation_id)


@voice_router.post("/activate")
def voice_activate(request: Request):
    c = _c(request)
    c.voice.activate()
    return c.voice_session.get_full_status(c.voice.active_conversation_id)


@voice_router.post("/sleep")
def voice_sleep(request: Request):
    c = _c(request)
    from app.services.conversation_state_service import ConversationState
    c.conv_state.clear_all(target_state=ConversationState.SLEEPING)
    c.voice.sleep()
    return c.voice_session.get_full_status(c.voice.active_conversation_id)


@voice_router.post("/wake")
def voice_wake(request: Request):
    c = _c(request)
    from app.services.conversation_state_service import ConversationState
    c.conv_state.set_state(ConversationState.IDLE)
    c.voice.wake()
    return c.voice_session.get_full_status(c.voice.active_conversation_id)


@voice_router.post("/shutdown")
def voice_shutdown(request: Request):
    _c(request).voice.shutdown()
    return _c(request).voice.status()


@voice_router.post("/exit")
async def voice_exit(request: Request):
    c = _c(request)
    c.conv_state.clear_all()
    c.conv_context.clear_context(None)
    c.conv_context.active_conversation_id = None
    c.agent._clear_conversation_transient_state(None)
    st = c.voice.exit_assistant()
    await c.ws.close_all()
    return st


@voice_router.post("/transcribe")
async def voice_transcribe(request: Request, file: UploadFile = File(...)):
    raw = await file.read()
    try:
        res = _c(request).voice.transcribe_audio_bytes(raw)
        if res.get("transcript"):
            cmd_res = _c(request).voice.process_text(res["transcript"])
            res["response"] = cmd_res
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@voice_router.post("/tts")
def voice_tts(request: Request, body: VoiceTextRequest):
    try:
        wav_bytes = _c(request).voice.synthesize_tts_bytes(body.resolved_text())
        return Response(content=wav_bytes, media_type="audio/wav")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@voice_router.post("/pause")
def voice_pause(request: Request):
    return _c(request).voice.pause()


@voice_router.post("/resume")
def voice_resume(request: Request):
    return _c(request).voice.resume()


@voice_router.patch("/config")
def voice_config(request: Request, body: VoiceConfigRequest):
    try:
        return _c(request).voice.configure(body.dict(exclude_unset=True, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@voice_router.post("/command")
def voice_command(request: Request, body: VoiceTextRequest):
    try:
        c = _c(request)
        cmd_text = body.resolved_text()
        if body.conversation_id is not None:
            c.voice.active_conversation_id = body.conversation_id
        result = c.voice.process_text(cmd_text, user_id=_uid(request))
        snap = c.conv_state.status_snapshot(c.voice.active_conversation_id)
        return {**result, **snap}
    except ValueError as exc:
        logger.warning("[ORBIT:VOICE] 422 validation error on /api/voice/command: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )


@voice_router.get("/events")
def voice_events(request: Request, after: str | None = None):
    return {"events": _c(request).voice.poll(after)}


# --- 1. Dashboard ---
dashboard_router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@dashboard_router.get("")
def get_dashboard(request: Request):
    c = _c(request)
    uid = _uid(request)
    analytics = c.analytics.get_overview(user_id=uid)
    watching = c.library.list_library(status="watching", page_size=12, user_id=uid)["items"]
    recently_added = c.library.list_library(sort_by="added_at", sort_dir="desc", page_size=12, user_id=uid)["items"]
    fav_movies = c.library.list_library(media_type="movie", favorite_only=True, page_size=10, user_id=uid)["items"]
    fav_series = c.library.list_library(media_type="series", favorite_only=True, page_size=10, user_id=uid)["items"]
    watchlist = c.library.list_library(watchlist_only=True, page_size=12, user_id=uid)["items"]
    recent_history = c.history.list_history(limit=12, user_id=uid)
    dna = c.taste.compute_cinema_dna(user_id=uid, persist=False)
    recs = c.recommender.generate_recommendations(limit=8, allow_internet=False, user_id=uid, precomputed_dna=dna)["recommendations"]
    agent_status = c.agent.get_status(user_id=uid)
    recent_agent = c.permissions.list_actions(limit=8, user_id=uid)

    return {
        "agent_status": agent_status,
        "kpis": analytics["kpis"],
        "watching_time": c.watching_time.get_summary(user_id=uid),
        "currently_watching": watching,
        "continue_watching": watching,
        "recently_watched": recent_history,
        "recently_added": recently_added,
        "favorite_movies": fav_movies,
        "favorite_series": fav_series,
        "watchlist": watchlist,
        "monthly_activity": analytics["monthly_activity"],
        "yearly_activity": analytics["yearly_activity"],
        "genre_distribution": analytics["most_watched_genres"],
        "top_directors": analytics["top_directors"],
        "recommendations": recs,
        "cinema_dna_summary": {
            "based_on_watched_count": dna["based_on_watched_count"],
            "strong_preferences": dna["preference_tiers"]["strong_preferences"],
            "favorite_directors": dna["favorite_directors"][:4],
            "why_this_profile": dna["why_this_profile"],
        },
        "recent_agent_activity": recent_agent,
    }


# --- 2. Library (Movies, Series, Anime, Watchlist, Custom Lists) ---
library_router = APIRouter(prefix="/api/library", tags=["Library"])


@library_router.get("/titles")
def list_titles(
    request: Request,
    media_type: str | None = None,
    status: str | None = None,
    genre: str | None = None,
    favorite_only: bool = False,
    watchlist_only: bool = False,
    pending_only: bool = False,
    year: int | None = None,
    search: str | None = None,
    sort_by: str = "updated_at",
    sort_dir: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    return _c(request).library.list_library(
        media_type=media_type,
        status=status,
        genre=genre,
        favorite_only=favorite_only,
        watchlist_only=watchlist_only,
        pending_only=pending_only,
        year=year,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
        user_id=_uid(request),
    )


@library_router.post("/titles")
def create_title(request: Request, body: TitleCreateRequest):
    return _c(request).library.create_title(body.dict(), user_id=_uid(request))


@library_router.get("/titles/{title_id}")
def get_title_detail(request: Request, title_id: int):
    c = _c(request)
    uid = _uid(request)
    try:
        detail = c.library.get_title_detail(title_id, user_id=uid, require_ownership=not _is_guest(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    detail["runtime_analysis"] = c.runtime_calc.calculate_title_runtime(title_id, user_id=uid)
    detail["relationships"] = c.relationships.get_title_relationships(title_id, user_id=uid)
    detail["rewatch_summary"] = c.rewatch.get_rewatch_summary(title_id, user_id=uid)
    return detail


@library_router.patch("/titles/{title_id}")
def update_title(request: Request, title_id: int, body: TitleUpdateRequest):
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    uid = int(sub) if sub.isdigit() else None
    try:
        return _c(request).library.update_title(title_id, body.dict(exclude_unset=True), user_id=uid)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@library_router.delete("/titles/{title_id}")
def delete_title(request: Request, title_id: int):
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    uid = int(sub) if sub.isdigit() else None
    try:
        return _c(request).library.delete_title(title_id, user_id=uid)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@library_router.post("/titles/{title_id}/refresh-metadata")
def refresh_title_metadata(request: Request, title_id: int):
    c = _c(request)
    uid = _uid(request)
    if title_id <= 0:
        raise HTTPException(status_code=404, detail="Title not found.")
    try:
        detail = c.library.get_title_detail(title_id, user_id=uid, require_ownership=not _is_guest(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    try:
        search = c.metadata_provider.search_all_providers(detail["title"], media_type=detail["media_type"])
    except Exception as exc:
        logger.warning("[ORBIT:METADATA] Provider search failed for title_id=%s: %s", title_id, exc)
        raise HTTPException(status_code=502, detail="Metadata provider search failed. Please try again later.")

    results = search.get("results") or []
    if not results:
        if not search.get("available"):
            logger.warning("[ORBIT:METADATA] No metadata providers available for title_id=%s", title_id)
            return {
                "refreshed": False,
                "reason": "Metadata providers are currently unavailable or missing API credentials.",
                "title": detail,
            }
        return {"refreshed": False, "reason": "No matching metadata found from providers.", "title": detail}

    chosen = dict(results[0])
    for r in results:
        if detail.get("release_year") and r.get("release_year") == detail["release_year"]:
            chosen = dict(r)
            break
    chosen.setdefault("media_type", detail["media_type"])

    try:
        fetched = c.metadata_provider.fetch_details(chosen, media_type=detail["media_type"])
    except Exception as exc:
        logger.warning(
            "[ORBIT:METADATA] fetch_details failed for title_id=%s provider=%s: %s",
            title_id,
            chosen.get("provider"),
            exc,
        )
        raise HTTPException(status_code=502, detail="Failed to fetch detailed metadata from provider.")

    data = fetched.get("data") or {}
    if not data:
        reason = fetched.get("error") or "Provider returned no detailed metadata."
        logger.info("[ORBIT:METADATA] No detailed metadata for title_id=%s: %s", title_id, reason)
        return {"refreshed": False, "reason": reason, "title": detail}

    try:
        repaired = c.library.repair_title_metadata(title_id, data)
    except Exception as exc:
        logger.exception("[ORBIT:METADATA] Failed saving repaired metadata for title_id=%s: %s", title_id, exc)
        raise HTTPException(status_code=500, detail="Could not save refreshed metadata.")

    logger.info(
        "[ORBIT:METADATA] Refreshed title_id=%s via provider=%s",
        title_id,
        fetched.get("provider"),
    )
    return {"refreshed": True, "provider": fetched.get("provider"), "title": repaired}


@library_router.put("/titles/{title_id}/rating")
def set_rating(request: Request, title_id: int, body: RatingReviewRequest):
    try:
        return _c(request).library.set_rating_review(
            title_id=title_id,
            rating=body.rating,
            review_text=body.review_text,
            private_notes=body.private_notes,
            is_spoiler=body.is_spoiler,
            user_id=_uid(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@library_router.get("/lists")
def list_custom_lists(request: Request):
    return {"lists": _c(request).library.list_custom_lists(user_id=_uid(request))}


@library_router.post("/lists")
def create_custom_list(request: Request, body: CustomListCreateRequest):
    return _c(request).library.create_custom_list(body.name, body.description, user_id=_uid(request))


@library_router.post("/lists/{list_id}/items")
def add_item_to_list(request: Request, list_id: int, body: CustomListItemRequest):
    try:
        return _c(request).library.add_title_to_list(list_id, body.title_id, user_id=_uid(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- 3. Series & Episode Progress ---
series_router = APIRouter(prefix="/api/series", tags=["TV Series"])


@series_router.post("/episodes/{episode_id}/toggle")
def toggle_episode(request: Request, episode_id: int, body: EpisodeToggleRequest):
    try:
        return _c(request).history.toggle_episode(
            episode_id=episode_id,
            watched=body.watched,
            actual_minutes=body.actual_minutes_watched,
            rewatch=body.rewatch,
            notes=body.notes,
            user_id=_uid(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@series_router.post("/{title_id}/seasons/{season_number}/mark-watched")
def mark_season_watched(request: Request, title_id: int, season_number: int):
    try:
        return _c(request).history.mark_season_watched(title_id, season_number, user_id=_uid(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- 4. Viewing History & Rewatches ---
history_router = APIRouter(prefix="/api/history", tags=["Viewing History"])


@history_router.get("")
def list_history(
    request: Request,
    title_id: int | None = None,
    year: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    return {
        "sessions": _c(request).history.list_history(
            title_id=title_id, year=year, date_from=date_from, date_to=date_to, limit=limit, user_id=_uid(request)
        )
    }


@history_router.post("/sessions")
def record_watch_session(request: Request, body: WatchSessionCreateRequest):
    try:
        return _c(request).history.record_session(**body.dict(), user_id=_uid(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@history_router.patch("/sessions/{session_id}")
def update_watch_session(request: Request, session_id: int, body: WatchSessionUpdateRequest):
    try:
        return _c(request).history.update_session(session_id, body.dict(exclude_unset=True), user_id=_uid(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@history_router.post("/natural")
def log_natural_command(request: Request, body: NaturalWatchCommandRequest):
    return _c(request).history.parse_and_execute_natural_command(
        body.command, confirm_rewatch=body.confirm_rewatch, user_id=_uid(request)
    )


@history_router.get("/rewatches")
def most_rewatched(request: Request, limit: int = 10):
    return {"most_rewatched": _c(request).rewatch.most_rewatched(limit=limit, user_id=_uid(request))}


# --- 5. Imports (One-Command & Bulk CSV/XLSX/JSON) ---
imports_router = APIRouter(prefix="/api/imports", tags=["Imports"])


@imports_router.post("/one-command")
def one_command_import(request: Request, body: OneCommandImportRequest):
    return _c(request).importer.one_command_import(**body.dict(), user_id=_uid(request))


@imports_router.post("/bulk/preview")
async def preview_bulk_import(request: Request, file: UploadFile = File(...)):
    raw = await file.read()
    try:
        return _c(request).importer.preview_bulk_history(file.filename or "upload.csv", raw, user_id=_uid(request))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@imports_router.post("/bulk/commit")
def commit_bulk_import(request: Request, body: BulkImportCommitRequest):
    try:
        return _c(request).importer.commit_bulk_history(
            job_id=body.job_id, resolutions=body.resolutions, skip_duplicates=body.skip_duplicates, user_id=_uid(request)
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- 6. Intelligence (Cinema DNA, Recommendations, Franchises, Runtime, Analytics) ---
intelligence_router = APIRouter(prefix="/api/intelligence", tags=["Cinema Intelligence"])


@intelligence_router.get("/dna")
def get_cinema_dna(request: Request):
    return _c(request).taste.compute_cinema_dna(user_id=_uid(request), persist=True)


@intelligence_router.get("/dna/director")
def explain_director(request: Request, name: str):
    return _c(request).taste.explain_director_affinity(name, user_id=_uid(request))


@intelligence_router.get("/recommendations")
def get_recommendations(
    request: Request,
    category: str | None = None,
    genre: str | None = None,
    include_watched: bool = False,
    limit: int = Query(20, ge=1, le=100),
):
    return _c(request).recommender.generate_recommendations(
        category=category, genre_filter=genre, include_watched=include_watched, limit=limit, user_id=_uid(request)
    )


@intelligence_router.get("/franchises")
def list_franchises(request: Request, order_by: str = "release"):
    return {"franchises": _c(request).relationships.list_franchises(order_by=order_by, user_id=_uid(request))}


@intelligence_router.post("/relationships")
def create_relationship(request: Request, body: RelationshipCreateRequest):
    try:
        return _c(request).relationships.add_relationship(**body.dict())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@intelligence_router.get("/runtime/{title_id}")
def get_runtime_analysis(request: Request, title_id: int):
    try:
        return _c(request).runtime_calc.calculate_title_runtime(title_id, user_id=_uid(request))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@intelligence_router.get("/analytics")
def get_analytics(request: Request, year: int | None = None):
    c = _c(request)
    uid = _uid(request)
    overview = c.analytics.get_overview(user_id=uid, year=year)
    overview["watching_time"] = c.watching_time.get_summary(user_id=uid, year=year)
    return overview


@intelligence_router.get("/watching-time")
def get_watching_time(request: Request, year: int | None = None):
    return _c(request).watching_time.get_summary(user_id=_uid(request), year=year)


@intelligence_router.post("/recommendations/feedback")
def submit_recommendation_feedback(request: Request, body: RecommendationFeedbackRequest):
    c = _c(request)
    req_uid = _uid(request)
    with c.db.transaction() as conn:
        uid = req_uid or c.db.get_default_user_id(conn)
        c.db.execute(
            conn,
            """
            INSERT INTO recommendation_feedback (user_id, title_id, external_tmdb_id, title_name, feedback_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            (uid, body.title_id, body.external_tmdb_id, body.title_name, body.feedback_type),
        )
        if body.feedback_type == "already_watched" and body.title_id:
            c.db.execute(
                conn,
                "UPDATE library_items SET status = 'watched', updated_at = datetime('now') WHERE user_id = ? AND title_id = ?",
                (uid, body.title_id),
            )
    return {"status": "recorded", "feedback_type": body.feedback_type, "title_name": body.title_name}


# --- 7. PDF Cinema Reports ---
reports_router = APIRouter(prefix="/api/reports", tags=["PDF Reports"])


@reports_router.post("/generate")
def generate_pdf(request: Request, body: PDFExportRequest):
    return _c(request).pdf_gen.generate_report(**body.dict(), user_id=_uid(request))


@reports_router.get("")
def list_pdf_exports(request: Request):
    return {"exports": _c(request).pdf_gen.list_exports(user_id=_uid(request))}


@reports_router.get("/{export_id}/download")
def download_pdf(request: Request, export_id: int):
    try:
        path = _c(request).pdf_gen.get_export_path(export_id, user_id=_uid(request))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return FileResponse(path=str(path), media_type="application/pdf", filename=path.name)


@reports_router.post("/excel")
def generate_excel_report(request: Request):
    return _c(request).excel_gen.generate_excel(user_id=_uid(request))


@reports_router.get("/excel/download/{filename}")
def download_excel_report(request: Request, filename: str):
    safe_name = Path(filename).name
    path = _c(request).settings.exports_dir / safe_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Excel export not found")
    return FileResponse(
        path=str(path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=safe_name,
    )


# --- 8. Cinephile AI Agent ---
agent_router = APIRouter(prefix="/api/agent", tags=["Cinephile AI Agent"])


@agent_router.get("/status")
def agent_status(request: Request):
    return _c(request).agent.get_status(user_id=_uid(request))


@agent_router.post("/chat")
def agent_chat(request: Request, body: AgentChatRequest):
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    uid = int(sub) if sub.isdigit() else None
    return _c(request).agent.handle_message(
        message=body.message, conversation_id=body.conversation_id, voice_input=body.voice_input, user_id=uid
    )


@agent_router.post("/new-conversation")
def agent_new_conversation(request: Request):
    c = _c(request)
    auth = getattr(request.state, "auth", None) or {}
    sub = str(auth.get("sub", ""))
    uid = int(sub) if sub.isdigit() else None
    c.agent._clear_conversation_transient_state(None)
    res = c.conv_commands.execute_command("start_fresh", user_id=uid)
    c.voice.active_conversation_id = res.get("conversation_id")
    return res


@agent_router.post("/confirm")
def agent_confirm(request: Request, body: AgentConfirmationRequest):
    try:
        return _c(request).agent.confirm_action(body.confirmation_token, body.approved)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@agent_router.get("/actions")
def agent_actions(request: Request, limit: int = 50):
    return {"actions": _c(request).permissions.list_actions(limit=limit, user_id=_uid(request))}


@agent_router.get("/memory")
def agent_memory(request: Request):
    return {"memory": _c(request).agent.list_memory(user_id=_uid(request))}


@agent_router.post("/memory")
def save_agent_memory(request: Request, key: str, value: str, category: str = "preference"):
    return _c(request).agent.save_memory(key, value, category, user_id=_uid(request))


# --- 9. Settings, Providers, Backup & Explicit Refresh ---
settings_router = APIRouter(prefix="/api/settings", tags=["Settings & Maintenance"])


@settings_router.get("/providers")
def provider_status(request: Request):
    _require_admin(request)
    return {"providers": _c(request).settings.provider_status()}


@settings_router.post("/backup")
def create_backup(request: Request):
    _require_admin(request)
    return _c(request).backup.create_backup()


@settings_router.get("/backups")
def list_backups(request: Request):
    _require_admin(request)
    return {"backups": _c(request).backup.list_backups()}


@settings_router.post("/explicit-refresh")
def explicit_refresh(request: Request, body: ExplicitRefreshRequest):
    _require_admin(request)
    return _c(request).backup.explicit_refresh(
        check_type=body.check_type, title_id=body.title_id, region=body.region
    )
