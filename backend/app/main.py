from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.api.v1.chat import router as chat_router
from app.api.v1.feedback import router as feedback_router
from app.api.v1.preferences import router as preferences_router
from app.api.v1.presets import router as presets_router
from app.api.v1.threads import router as threads_router
from app.core.config import Settings, get_settings
from app.core.rate_limit import limiter
from app.core.request_size import RequestSizeLimitMiddleware
from app.core.security_headers import SecurityHeadersMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    application = FastAPI(title=settings.app_name)
    application.state.limiter = limiter
    application.add_exception_handler(
        RateLimitExceeded,
        rate_limit_exceeded_handler,
    )
    application.add_middleware(
        RequestSizeLimitMiddleware,
        max_request_body_bytes=settings.max_request_body_bytes,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.add_middleware(SecurityHeadersMiddleware)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(chat_router)
    api_v1.include_router(feedback_router)
    api_v1.include_router(preferences_router)
    api_v1.include_router(presets_router)
    api_v1.include_router(threads_router)
    application.include_router(api_v1)

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


async def rate_limit_exceeded_handler(
    _request: Request,
    _error: RateLimitExceeded,
) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": "Rate limit exceeded"},
    )


app = create_app()
