"""Unit tests for :func:`tradinglab.constants.compute_main_paned_sashes`.

The helper resolves the cumulative sash x-position of ``app._main_paned``
for the 2-pane ``[chart | notebook]`` layout, with defensive
``chart_min_px`` / ``notebook_min_px`` floors and optional saved
``notebook_width_px`` overrides.
"""
from __future__ import annotations

import pytest

from tradinglab.constants import (
    CHART_PANE_STARTUP_RATIO,
    compute_main_paned_sashes,
)


class TestTwoPaneLayout:
    def test_returns_single_sash(self) -> None:
        sashes = compute_main_paned_sashes(1280)
        assert len(sashes) == 1

    def test_chart_claims_startup_ratio_on_wide_window(self) -> None:
        """On a 2000-px window, chart gets the golden-major (~61.8 %)
        and notebook the golden-minor (~38.2 %).

        We pick a wide window so the ``notebook_min_px`` clamp doesn't
        kick in — the math is the pure ratio. Notebook width is
        computed as ``main_w - int(main_w * CHART_PANE_STARTUP_RATIO)``
        rather than ``int(main_w * (1 - ratio))`` to dodge float
        precision artefacts.
        """
        main_w = 2000
        sashes = compute_main_paned_sashes(main_w)
        chart_w = sashes[0]
        notebook_w = main_w - chart_w
        expected_chart = int(main_w * CHART_PANE_STARTUP_RATIO)
        expected_notebook = main_w - expected_chart
        assert chart_w == expected_chart
        assert notebook_w == expected_notebook

    def test_notebook_min_clamp_on_narrow_window(self) -> None:
        """At 700 px, the golden-minor (~38.2 %) = ~268 px — below
        ``notebook_min_px`` default of 280. The clamp pins notebook at
        280."""
        sashes = compute_main_paned_sashes(700)
        chart_w = sashes[0]
        assert 700 - chart_w == 280


class TestDefensiveClamps:
    def test_narrow_window_floors_chart(self) -> None:
        """At 400 px (nb_min=280, chart_min=200), chart floors at 200."""
        sashes = compute_main_paned_sashes(400)
        assert sashes == [200]

    def test_extreme_narrow_window_does_not_raise(self) -> None:
        """100-px window is absurd but the helper must not blow up."""
        sashes = compute_main_paned_sashes(100)
        assert len(sashes) == 1

    def test_custom_min_widths_honored(self) -> None:
        """``notebook_min_px`` and ``chart_min_px`` are overridable."""
        sashes = compute_main_paned_sashes(1000, notebook_min_px=400)
        chart_w = sashes[0]
        assert 1000 - chart_w == 400


class TestConcreteExamples:
    """Pin the math at a handful of common window sizes so a future
    accidental change to the ratio trips these assertions instead of
    only surfacing on launch."""

    @pytest.mark.parametrize(
        "main_w,expected_2pane",
        [
            # 1080p typical: 1920 wide. chart=int(1920*0.618034)=1186.
            (1920, [1186]),
            # 1440p wide: 2560. chart=int(2560*0.618034)=1582.
            (2560, [1582]),
            # 4K: 3840. chart=int(3840*0.618034)=2373.
            (3840, [2373]),
        ],
    )
    def test_pinned_sash_positions(self, main_w, expected_2pane):
        assert compute_main_paned_sashes(main_w) == expected_2pane


class TestNotebookWidthOverride:
    """``notebook_width_px`` overrides the golden-ratio notebook width.

    Audit ``watchlist-width-setting``: the user can drag the
    chart|watchlist divider to a preferred width and persist it via
    File → Save Configuration. On load / startup the saved absolute
    pixel width is honoured instead of the ratio default.
    """

    def test_override_sets_notebook_width_2pane(self) -> None:
        # 1920 window, request notebook=500px → chart=1420px → [1420].
        out = compute_main_paned_sashes(1920, notebook_width_px=500)
        assert out == [1420]
        assert 1920 - out[0] == 500  # notebook is exactly the requested width

    def test_override_none_falls_back_to_ratio(self) -> None:
        """``notebook_width_px=None`` (absent setting) → golden ratio."""
        out = compute_main_paned_sashes(1920, notebook_width_px=None)
        assert out == compute_main_paned_sashes(1920)

    def test_override_zero_falls_back_to_ratio(self) -> None:
        """A zero / non-positive override is ignored (treated as unset)."""
        out = compute_main_paned_sashes(1920, notebook_width_px=0)
        assert out == compute_main_paned_sashes(1920)

    def test_override_clamped_to_notebook_min(self) -> None:
        """An override below ``notebook_min_px`` is floored."""
        out = compute_main_paned_sashes(
            1920, notebook_width_px=50, notebook_min_px=280)
        assert 1920 - out[0] == 280

    def test_override_too_wide_yields_chart_min_floor(self) -> None:
        """An override wider than the window keeps the chart usable —
        the chart floors at ``chart_min_px`` and the notebook gives up
        the excess (mirrors the ratio-path defensive clamp)."""
        out = compute_main_paned_sashes(
            1000, notebook_width_px=5000, chart_min_px=200)
        chart_w = out[0]
        assert chart_w == 200
