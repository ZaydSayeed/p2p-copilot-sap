"""Application settings, loaded from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env may sit in backend/ or the repo root.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://p2p:p2p@localhost:5432/p2p"

    llm_provider: Literal["ollama", "watsonx"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    llm_model: str = "granite3.3:8b"
    embedding_model: str = "granite-embedding:278m"

    watsonx_api_key: str = ""
    watsonx_project_id: str = ""
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"

    cors_origins: list[str] = ["http://localhost:5173"]

    sap_api_key: str = ""
    sap_sandbox_base_url: str = "https://sandbox.api.sap.com/s4hanacloud"


@lru_cache
def get_settings() -> Settings:
    return Settings()
