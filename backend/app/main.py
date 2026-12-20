"""FastAPI entry point."""

from fastapi import FastAPI

from app import __version__
from app.config import get_settings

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
    return {"status": "ok", "version": __version__, "llm_provider": settings.llm_provider}
