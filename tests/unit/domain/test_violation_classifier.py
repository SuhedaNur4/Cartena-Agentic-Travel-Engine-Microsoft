"""
Unit tests for structured violation taxonomy and classifier.
"""

from backend.domain.models.violation_type import (
    ViolationCategory,
    classify_violation,
)


def test_classify_city_mismatch():
    text = "[CITY_MISMATCH Day 2] Activity located in 'Kyoto', expected 'Tokyo'."
    cat, day, city = classify_violation(text)
    assert cat == ViolationCategory.CITY_MISMATCH
    assert day == 2
    assert city == "Tokyo"


def test_classify_duration_mismatch():
    text = "[DURATION_MISMATCH] generated 3 days, but you MUST generate exactly 5 days."
    cat, day, city = classify_violation(text)
    assert cat == ViolationCategory.DURATION_MISMATCH
    assert day is None


def test_classify_route_inefficiency():
    text = "[GEOGRAPHIC_INEFFICIENCY Day 1] Excessive backtracking detected (18.5 km jump)."
    cat, day, city = classify_violation(text)
    assert cat == ViolationCategory.ROUTE_INEFFICIENCY
    assert day == 1


def test_classify_unsupported_poi():
    text = "[UNVERIFIED_VENUE Day 3] Activity 'Fantasy Castle' is not in the verified registry."
    cat, day, city = classify_violation(text)
    assert cat == ViolationCategory.UNSUPPORTED_POI
    assert day == 3


def test_classify_budget_and_dining():
    text_budget = "Day 1: Suggests luxury fine dining despite budget level LOW constraint."
    cat_b, day_b, _ = classify_violation(text_budget)
    assert cat_b == ViolationCategory.BUDGET_VIOLATION
    assert day_b == 1

    text_meal = "Day 2: Missing lunch dining recommendation."
    cat_m, day_m, _ = classify_violation(text_meal)
    assert cat_m == ViolationCategory.MEAL_INCONSISTENCY
    assert day_m == 2


def test_classify_duplicate_activity():
    text = "Day 3: Duplicate activity 'Senso-ji' already scheduled on Day 1."
    cat, day, _ = classify_violation(text)
    assert cat == ViolationCategory.DUPLICATE_ACTIVITY
    assert day == 3
