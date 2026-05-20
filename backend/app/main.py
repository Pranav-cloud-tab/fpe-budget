"""
FastAPI application entry point.

Configures:
- CORS middleware (locked to explicit origins)
- Global exception handler with consistent error format
- Production safety check on startup
- API router mounting
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings, validate_production_settings
from app.api.auth import router as auth_router
from app.api.accounts import router as accounts_router
from app.api.transactions import router as transactions_router
from app.api.categories import router as categories_router
from app.api.budgets import router as budgets_router
from app.api.goals import router as goals_router
from app.api.tags import router as tags_router

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
)

# ── CORS ─────────────────────────────────────
# Origins are restricted to explicit whitelist (settings.cors_origins_list).
# allow_credentials=True: allows cookies/auth headers in cross-origin requests.
# allow_methods/headers=["*"]: broad but acceptable since origins are locked down.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Startup ──────────────────────────────────
@app.on_event("startup")
async def on_startup():
    validate_production_settings()


# ── Global Exception Handler ────────────────
# SECURITY: This catch-all ensures that unhandled exceptions NEVER leak
# stack traces, internal paths, or DB error details to the client.
# All unhandled errors return a generic 500 with a consistent JSON shape
# matching the ErrorResponse schema. Without this, FastAPI's default
# handler would expose implementation details in responses.
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all to ensure consistent error shape. Never leak stack traces."""
    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred.",
            "details": None,
        },
    )


# ── Routers ──────────────────────────────────
app.include_router(auth_router, prefix=f"{settings.API_V1_STR}/auth", tags=["Auth"])
app.include_router(accounts_router, prefix=f"{settings.API_V1_STR}/accounts", tags=["Accounts"])
app.include_router(transactions_router, prefix=f"{settings.API_V1_STR}/transactions", tags=["Transactions"])
app.include_router(categories_router, prefix=f"{settings.API_V1_STR}/categories", tags=["Categories"])
app.include_router(budgets_router, prefix=f"{settings.API_V1_STR}/budgets", tags=["Budgets"])
app.include_router(goals_router, prefix=f"{settings.API_V1_STR}/goals", tags=["Goals"])
app.include_router(tags_router, prefix=f"{settings.API_V1_STR}/tags", tags=["Tags"])


@app.get("/health")
async def health_check():
    return {"status": "ok"}
