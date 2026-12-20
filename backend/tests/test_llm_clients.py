"""LLM clients against mocked HTTP: Ollama and IBM watsonx.ai (IAM token caching, chat
with JSON output, embeddings)."""

import json

import httpx
import pytest

from app.llm import OllamaClient, WatsonxClient


def test_ollama_chat_and_embed():
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        if request.url.path == "/api/chat":
            assert body["options"]["temperature"] == 0 and body["format"] == {"type": "object"}
            return httpx.Response(
                200,
                json={"message": {"content": '{"a": 1}'}, "prompt_eval_count": 12, "eval_count": 5},
            )
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]] * len(body["input"])})

    c = OllamaClient(
        model="granite3.3:8b", base_url="http://ollama", transport=httpx.MockTransport(handler)
    )
    r = c.chat("sys", "user", {"type": "object"})
    assert r.json() == {"a": 1} and (r.prompt_tokens, r.completion_tokens) == (12, 5)
    assert c.embed(["x", "y"]) == [[0.1, 0.2], [0.1, 0.2]]


def test_watsonx_exchanges_api_key_once_and_calls_chat_and_embeddings():
    calls = {"iam": 0}

    def handler(request: httpx.Request):
        if request.url.host == "iam.cloud.ibm.com":
            calls["iam"] += 1
            assert b"apikey=test-key" in request.content
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer tok"
        assert request.url.params["version"] == WatsonxClient.API_VERSION
        body = json.loads(request.content)
        assert body["project_id"] == "proj"
        if request.url.path == "/ml/v1/text/chat":
            assert body["model_id"] == "ibm/granite-4-h-small"
            assert body["response_format"] == {"type": "json_object"}
            assert "JSON schema" in body["messages"][0]["content"]
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": '{"ok": true}'}}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 4},
                },
            )
        assert request.url.path == "/ml/v1/text/embeddings"
        return httpx.Response(
            200, json={"results": [{"embedding": [0.5] * 768} for _ in body["inputs"]]}
        )

    c = WatsonxClient(
        api_key="test-key",
        project_id="proj",
        url="https://us-south.ml.cloud.ibm.com",
        transport=httpx.MockTransport(handler),
    )
    r = c.chat("sys", "user", {"type": "object"})
    assert r.json() == {"ok": True} and r.prompt_tokens == 30
    assert len(c.embed(["a", "b"])[1]) == 768
    assert calls["iam"] == 1  # token cached across calls


def test_watsonx_requires_credentials(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("WATSONX_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        WatsonxClient(project_id="p")
    get_settings.cache_clear()


def test_emf_metrics_line(capsys, monkeypatch):
    from app.ai.governance import log_llm_call
    from app.config import get_settings
    from app.llm import LLMResponse

    monkeypatch.setenv("METRICS_EMF", "true")
    get_settings.cache_clear()
    log_llm_call(None, "policy_qa", LLMResponse("{}", "granite", 1234, 100, 20), "v1", True, {})
    get_settings.cache_clear()
    record = json.loads(capsys.readouterr().out.strip())
    assert record["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "P2PCopilot"
    assert record["Purpose"] == "policy_qa" and record["LLMLatency"] == 1234
    assert record["LLMValidOutput"] == 1


def test_watsonx_retries_rate_limits_then_gives_up(monkeypatch):
    """The Lite plan's per-second limit returns 429; a burst is slowed, not failed."""
    replies = iter([429, 503, 200])
    waits: list[float] = []
    monkeypatch.setattr(WatsonxClient, "_sleep", staticmethod(waits.append))

    def handler(request: httpx.Request):
        if request.url.host == "iam.cloud.ibm.com":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        status = next(replies)
        if status != 200:
            return httpx.Response(status, headers={"Retry-After": "3"} if status == 429 else {})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    c = WatsonxClient(
        api_key="k", project_id="p", url="https://wx", transport=httpx.MockTransport(handler)
    )
    assert c.chat("s", "u").content == "hi"
    assert waits == [3.0, 2.0]  # Retry-After honored, then exponential backoff

    always = WatsonxClient(
        api_key="k",
        project_id="p",
        url="https://wx",
        transport=httpx.MockTransport(
            lambda r: (
                httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
                if r.url.host == "iam.cloud.ibm.com"
                else httpx.Response(429)
            )
        ),
    )
    with pytest.raises(httpx.HTTPStatusError):
        always.chat("s", "u")
    assert len(waits) == 2 + WatsonxClient.MAX_ATTEMPTS - 1
