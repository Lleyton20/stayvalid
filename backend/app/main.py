from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import init_db
from .routers import account, agent, auth, documents, export, feedback, reminders


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="StayValid",
    description=(
        "Document-expiry tracker for international students. "
        "Dates, not documents: no document numbers are ever stored."
    ),
    version="1.0.0",
    lifespan=lifespan,
    # Interactive docs are a development aid; don't advertise the API
    # surface in production.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

# Explicit origins only (never "*": the refresh cookie rides along),
# and only the methods/headers the frontend actually uses.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-StayValid-Client"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    # The API serves JSON/calendar only — nothing here should ever be
    # framed, scripted, or sniffed as HTML.
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
    )
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=63072000; includeSubDomains",
        )
    return response


app.include_router(account.router)
app.include_router(agent.router)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(reminders.router)
app.include_router(export.router)
app.include_router(feedback.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "stayvalid"}
