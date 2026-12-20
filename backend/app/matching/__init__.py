"""Deterministic three-way matching with SAP-style tolerances."""

from app.matching.engine import MatchingContext, MatchingEngine, core_reference
from app.matching.results import MatchException, MatchResult, Severity
from app.matching.tolerances import DEFAULT_TOLERANCES, Tolerances

__all__ = [
    "DEFAULT_TOLERANCES",
    "MatchException",
    "MatchResult",
    "MatchingContext",
    "MatchingEngine",
    "Severity",
    "Tolerances",
    "core_reference",
]
