from __future__ import annotations

import tradinglab.tutorial.catalog as catalog_module
from tradinglab.tutorial.catalog import (
    LESSONS,
    TRACK_BEGINNER,
    TRACK_EXPERIENCED,
    reference_matches,
    text,
    validate_catalog,
)


def test_catalog_is_structurally_valid_and_micro_lesson_based() -> None:
    assert validate_catalog() == ()
    assert len(LESSONS) >= 12
    assert all(1 <= len(lesson.steps) <= 8 for lesson in LESSONS)


def test_guided_feature_families_match_the_requested_scope() -> None:
    guided = {
        family
        for lesson in LESSONS
        for family in lesson.feature_families
    }
    assert guided == {
        "navigation-chart-basics",
        "data-credentials",
        "indicators",
        "drawings",
        "entries-exits",
        "paper-positions",
        "sandbox-replay",
        "watchlists",
        "scanner",
        "strategy-tester",
        "journal-review",
        "configuration",
    }


def test_experienced_track_keeps_actions_but_condenses_copy() -> None:
    step = LESSONS[0].steps[0]
    assert text(step.body_key, TRACK_BEGINNER) != text(
        step.body_key,
        TRACK_EXPERIENCED,
    )
    assert step.target == LESSONS[0].steps[0].target
    assert step.validator == LESSONS[0].steps[0].validator
    missing = [
        item.id
        for lesson in LESSONS
        for item in lesson.steps
        if f"{item.body_key}.experienced" not in catalog_module._ENGLISH
    ]
    assert missing == []


def test_reference_search_covers_reference_only_families() -> None:
    assert {item.id for item in reference_matches("heatmap")} == {"heatmaps-quant"}
    assert {item.id for item in reference_matches("earnings")} == {"events"}
    assert {item.id for item in reference_matches("scaled")} == {"compare-ratios"}


def test_chart_copy_discloses_live_data_source_and_fallback() -> None:
    body = text(LESSONS[0].steps[0].body_key, TRACK_BEGINNER)
    assert "AMD/NVDA" in body
    assert "yfinance" in body
    assert "not bundled" in body
    assert "fallback" in body
