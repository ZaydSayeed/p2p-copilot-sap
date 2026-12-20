"""LLM client interface.

Every call returns the text plus what governance needs to log: model, prompt version,
latency, and token counts (used for cost tracking). Calls run at temperature 0 so the
same document gives the same extraction.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import get_settings


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int

    def json(self) -> dict:
        return json.loads(self.content)


class LLMClient(Protocol):
    model: str

    def chat(self, system: str, user: str, json_schema: dict | None = None) -> LLMResponse: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaClient:
    """IBM Granite served locally by Ollama. ``json_schema`` turns on constrained
    decoding, so the reply is guaranteed to parse against the schema."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        embedding_model: str | None = None,
        timeout: float = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self.model = model or settings.llm_model
        self.embedding_model = embedding_model or settings.embedding_model
        self._http = httpx.Client(
            base_url=base_url or settings.ollama_base_url, timeout=timeout, transport=transport
        )

    def chat(self, system: str, user: str, json_schema: dict | None = None) -> LLMResponse:
        body: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": 0, "num_ctx": 8192},
        }
        if json_schema is not None:
            body["format"] = json_schema
        started = time.perf_counter()
        response = self._http.post("/api/chat", json=body)
        response.raise_for_status()
        data = response.json()
        return LLMResponse(
            content=data["message"]["content"],
            model=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self._http.post(
            "/api/embed", json={"model": self.embedding_model, "input": texts}
        )
        response.raise_for_status()
        return response.json()["embeddings"]


class WatsonxClient:
    """IBM Granite on IBM watsonx.ai (the deployed configuration).

    Authenticates with an IBM Cloud API key exchanged for a short-lived IAM token, which
    is cached until a minute before it expires. ``json_schema`` asks for a JSON object
    and states the schema in the system prompt; callers validate the reply either way.
    """

    IAM_URL = "https://iam.cloud.ibm.com/identity/token"
    API_VERSION = "2024-10-08"

    def __init__(
        self,
        api_key: str | None = None,
        project_id: str | None = None,
        url: str | None = None,
        model: str | None = None,
        embedding_model: str | None = None,
        timeout: float = 120,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        s = get_settings()
        self.api_key = api_key or s.watsonx_api_key
        self.project_id = project_id or s.watsonx_project_id
        if not self.api_key or not self.project_id:
            raise ValueError("WATSONX_API_KEY and WATSONX_PROJECT_ID are required")
        self.model = model or s.watsonx_model
        self.embedding_model = embedding_model or s.watsonx_embedding_model
        self._http = httpx.Client(
            base_url=url or s.watsonx_url, timeout=timeout, transport=transport
        )
        self._iam = httpx.Client(timeout=30, transport=transport)
        self._token: str | None = None
        self._token_expires = 0.0

    def _auth(self) -> dict[str, str]:
        if self._token is None or time.time() > self._token_expires - 60:
            r = self._iam.post(
                self.IAM_URL,
                data={
                    "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                    "apikey": self.api_key,
                },
                headers={"Accept": "application/json"},
            )
            r.raise_for_status()
            body = r.json()
            self._token = body["access_token"]
            self._token_expires = time.time() + int(body.get("expires_in", 3600))
        return {"Authorization": f"Bearer {self._token}"}

    def chat(self, system: str, user: str, json_schema: dict | None = None) -> LLMResponse:
        if json_schema is not None:
            system += (
                "\n\nReply with one JSON object that matches this JSON schema, and nothing else:\n"
                + json.dumps(json_schema)
            )
        body: dict = {
            "model_id": self.model,
            "project_id": self.project_id,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": 2000,
        }
        if json_schema is not None:
            body["response_format"] = {"type": "json_object"}
        started = time.perf_counter()
        r = self._http.post(
            "/ml/v1/text/chat",
            params={"version": self.API_VERSION},
            json=body,
            headers=self._auth(),
        )
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        return LLMResponse(
            content=data["choices"][0]["message"]["content"],
            model=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        r = self._http.post(
            "/ml/v1/text/embeddings",
            params={"version": self.API_VERSION},
            json={"inputs": texts, "model_id": self.embedding_model, "project_id": self.project_id},
            headers=self._auth(),
        )
        r.raise_for_status()
        return [row["embedding"] for row in r.json()["results"]]


def get_llm_client() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "watsonx":
        return WatsonxClient()
    return OllamaClient()
