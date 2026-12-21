from __future__ import annotations

import json

from tradinglab.tutorial.catalog import LESSONS, TRACK_EXPERIENCED
from tradinglab.tutorial.progress import OFFER_VERSION, ProgressStore


def test_offer_later_writes_nothing_and_explicit_choices_handle_version(tmp_path) -> None:
    path = tmp_path / "tutorial_progress.json"
    store = ProgressStore(path)
    progress = store.load()

    assert progress.offer_version_handled == 0
    assert not path.exists()

    store.mark_offer(progress, "start")
    assert store.load().offer_version_handled == OFFER_VERSION
    assert store.load().offer_choice == "start"


def test_track_changes_share_lesson_progress(tmp_path) -> None:
    store = ProgressStore(tmp_path / "progress.json")
    progress = store.load()
    lesson = LESSONS[0]
    store.set_position(progress, lesson.id, 1)
    store.set_track(progress, TRACK_EXPERIENCED)

    loaded = store.load()
    assert loaded.track == TRACK_EXPERIENCED
    assert loaded.lessons[lesson.id].next_step == 1
    assert loaded.lessons[lesson.id].status == "in_progress"


def test_skip_reset_and_corrupt_unknown_fields_are_safe(tmp_path) -> None:
    path = tmp_path / "progress.json"
    store = ProgressStore(path)
    progress = store.load()
    lesson = LESSONS[0]
    step = lesson.steps[0]

    store.skip_step(progress, lesson.id, step.id, 1)
    loaded = store.load()
    assert loaded.lessons[lesson.id].skipped_steps == [step.id]

    store.finish_lesson(loaded, lesson.id)
    assert store.load().lessons[lesson.id].status == "skipped"

    store.reset_lesson(store.load(), lesson.id)
    assert lesson.id not in store.load().lessons

    path.write_text(
        json.dumps({
            "track": "unknown",
            "lessons": {
                "removed-lesson": {"version": 1, "status": "completed"},
                lesson.id: {"version": "bad"},
            },
        }),
        encoding="utf-8",
    )
    repaired = store.load()
    assert repaired.track == "beginner"
    assert repaired.lessons == {}
