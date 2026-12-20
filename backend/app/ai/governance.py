"""Governance logging for every model call (see LLMCallRow).

When METRICS_EMF is on (the deployed configuration), each call also prints one line in
CloudWatch Embedded Metric Format. ECS ships stdout to CloudWatch Logs, which turns
these lines into metrics (latency, tokens, valid outputs per purpose) with no SDK calls.
"""

from __future__ import annotations

import json
import sys
import time

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.tables import LLMCallRow
from app.llm import LLMResponse


def log_llm_call(
    session: Session | None,
    purpose: str,
    response: LLMResponse,
    prompt_version: str,
    valid: bool,
    output: dict,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> None:
    if get_settings().metrics_emf:
        emit_emf(purpose, response, valid)
    if session is None:
        return
    session.add(
        LLMCallRow(
            purpose=purpose,
            model=response.model,
            prompt_version=prompt_version,
            entity_type=entity_type,
            entity_id=entity_id,
            latency_ms=response.latency_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            valid=valid,
            output=output,
        )
    )


METRIC_NAMESPACE = "P2PCopilot"


def emf_record(purpose: str, response: LLMResponse, valid: bool) -> dict:
    return {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": METRIC_NAMESPACE,
                    "Dimensions": [["Purpose"]],
                    "Metrics": [
                        {"Name": "LLMLatency", "Unit": "Milliseconds"},
                        {"Name": "LLMPromptTokens", "Unit": "Count"},
                        {"Name": "LLMCompletionTokens", "Unit": "Count"},
                        {"Name": "LLMValidOutput", "Unit": "Count"},
                        {"Name": "LLMCalls", "Unit": "Count"},
                    ],
                }
            ],
        },
        "Purpose": purpose,
        "Model": response.model,
        "LLMLatency": response.latency_ms,
        "LLMPromptTokens": response.prompt_tokens,
        "LLMCompletionTokens": response.completion_tokens,
        "LLMValidOutput": 1 if valid else 0,
        "LLMCalls": 1,
    }


def emit_emf(purpose: str, response: LLMResponse, valid: bool) -> None:
    print(json.dumps(emf_record(purpose, response, valid)), file=sys.stdout, flush=True)
