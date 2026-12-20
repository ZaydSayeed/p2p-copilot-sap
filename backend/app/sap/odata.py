"""Helpers for SAP OData V2 payloads.

Real S/4HANA payloads differ from the documented shape in small ways that matter:
  - dates arrive as ``/Date(1470268800000)/`` (milliseconds since the epoch, UTC)
  - item numbers arrive unpadded (``"30"``) although SAP shows them as ``00030``
  - "no value" is usually an empty string, not null
  - collections are wrapped as ``{"d": {"results": [...]}}`` and expanded navigation
    properties as ``{"results": [...]}``
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

_DATE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


def parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    match = _DATE.fullmatch(str(value))
    if match:
        return datetime.fromtimestamp(int(match.group(1)) / 1000, tz=UTC).date()
    return date.fromisoformat(str(value)[:10])


def blank_to_none(value: Any) -> Any:
    return None if value in ("", None) else value


def pad(item_number: Any, width: int) -> str:
    """'30' -> '00030'. SAP's internal item numbers are zero-padded NUMC fields."""
    return str(item_number).strip().zfill(width)


def decimal(value: Any, default: str = "0") -> Decimal:
    return Decimal(str(value)) if value not in (None, "") else Decimal(default)


def results(payload: dict) -> list[dict]:
    """Unwrap a collection response (``d.results``) or a single-entity response (``d``)."""
    body = payload.get("d", payload)
    if isinstance(body, dict) and "results" in body:
        return body["results"]
    return [body]


def nav(entity: dict, name: str) -> list[dict]:
    """Rows of an expanded navigation property (empty if it was not expanded)."""
    value = entity.get(name)
    if isinstance(value, dict):
        return value.get("results", [])
    return value or []
