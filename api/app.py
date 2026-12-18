"""Application factory."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from agent.travel.service import PlannerService
from api.routes import auth, brand, chat, profile
from config.settings import Settings, get_settings
from memory.store import UserStore
from security.auth import RateLimiter

STATIC = Path(__file__).parent / "static"

# Strict CSP: the UI uses only same-origin files, no inline script/style. (/docs is exempt: Swagger loads a CDN.)
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: https://upload.wikimedia.org https://thumb.wikimedia.org https://images.pexels.com; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def create_app(service: PlannerService | None = None, store: UserStore | None = None,
               settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=f"{settings.brand_name} · {settings.brand_company}", version="1.0.0")
    app.state.settings = settings
    app.state.store = store or (service.deps.store if service else UserStore(settings))
    app.state.service = service
    app.state.limiter = RateLimiter(settings.rate_limit_per_min)
    app.state.guest_limiter = RateLimiter(settings.guest_rate_limit_per_min)                  # per guest id and per IP
    app.state.guest_mint_limiter = RateLimiter(settings.guest_sessions_per_hour_per_ip, 3600)  # new guest sessions per IP
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            resp.headers.setdefault("Content-Security-Policy", CSP)
        return resp

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    for r in (auth.router, brand.router, chat.router, profile.router):
        app.include_router(r)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/health", include_in_schema=False)
    def health():
        return {"ok": True}

    return app
