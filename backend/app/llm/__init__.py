"""Language-model clients behind one interface (IBM Granite via Ollama locally, watsonx.ai
in the cloud)."""

from app.llm.client import LLMClient, LLMResponse, OllamaClient, WatsonxClient, get_llm_client

__all__ = ["LLMClient", "LLMResponse", "OllamaClient", "WatsonxClient", "get_llm_client"]
