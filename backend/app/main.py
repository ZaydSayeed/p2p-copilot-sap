"""FastAPI entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import routes_copilot, routes_dashboard, routes_governance, routes_invoices
from app.config import get_settings

if get_settings().app_env == "production" and get_settings().auth_mode != "cognito":
    raise RuntimeError("AUTH_MODE=demo trusts client headers and is not allowed in production")

app = FastAPI(
    title="P2P Copilot for SAP S/4HANA",
    version=__version__,
    description=(
        "Three-way match, invoice exception management, and procurement policy Q&A "
        "for SAP S/4HANA procure-to-pay."
    ),
)


@app.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    """Liveness check used by Docker, ECS, and CI."""
    settings = get_settings()
    return {
        "status": "ok",
        "version": __version__,
        "llm_provider": settings.llm_provider,
        "auth_mode": settings.auth_mode,
    }


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(routes_invoices.router)
app.include_router(routes_invoices.exceptions_router)
app.include_router(routes_copilot.router)
app.include_router(routes_dashboard.router)
app.include_router(routes_governance.router)
