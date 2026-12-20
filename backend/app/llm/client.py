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


def get_llm_client() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "ollama":
        return OllamaClient()
    raise NotImplementedError(
        "watsonx.ai client is added in the cloud deployment phase; use LLM_PROVIDER=ollama"
    )
