"""Step 7 of the pipeline: relevance from the rubric.

Relevance = sum(weight x score) - penalty, floored at 0 because it's a tile's area, with
one decimal. pipeline.validate checks every published edition against the same formula.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pipeline.validate import expected_relevance


def weights(rubric: dict[str, Any]) -> dict[str, float]:
    return {key: float(criterion["weight"]) for key, criterion in rubric["criteria"].items()}


def relevance(scores: dict[str, float], rubric_weights: dict[str, float], penalty: float) -> float:
    """One decimal, halves rounded up (30.25 -> 30.3), as a person would round."""
    value = Decimal(repr(expected_relevance(scores, rubric_weights, penalty)))
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
