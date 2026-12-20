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
    watsonx_model: str = "ibm/granite-3-3-8b-instruct"
    watsonx_embedding_model: str = "ibm/granite-embedding-278m-multilingual"

    cors_origins: list[str] = ["http://localhost:5173"]

    app_env: Literal["development", "production"] = "development"
    metrics_emf: bool = False
    # Policy embeddings: the app database (pgvector) or SAP HANA Cloud's vector engine
    vector_backend: Literal["pgvector", "hana"] = "pgvector"
    hana_host: str = ""  # e.g. <instance-id>.hana.prod-us10.hanacloud.ondemand.com
    hana_port: int = 443
    hana_user: str = ""
    hana_password: str = ""
    hana_schema: str = ""  # print CloudWatch Embedded Metric Format lines
    auth_mode: Literal["demo", "cognito"] = "demo"
    cognito_region: str = "us-east-1"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_domain: str = ""  # Hosted UI, e.g. p2p-copilot.auth.us-east-1.amazoncognito.com

    sap_api_key: str = ""
    sap_sandbox_base_url: str = "https://sandbox.api.sap.com/s4hanacloud"


@lru_cache
def get_settings() -> Settings:
    return Settings()
