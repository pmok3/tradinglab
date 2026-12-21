"""Persistent, version-aware Tutorial Mode progress."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core.io_helpers import atomic_write_json, read_json
from .catalog import LESSONS, TRACK_BEGINNER, TRACKS, lesson_by_id

SCHEMA_VERSION = 1
OFFER_VERSION = 1
PROGRESS_FILENAME = "tutorial_progress.json"


@dataclass
class LessonProgress:
    version: int
    status: str = "not_started"
    next_step: int = 0
    skipped_steps: list[str] = field(default_factory=list)


@dataclass
class TutorialProgress:
    schema_version: int = SCHEMA_VERSION
    offer_version_handled: int = 0
    offer_choice: str = ""
    track: str = TRACK_BEGINNER
    current_lesson: str = ""
    lessons: dict[str, LessonProgress] = field(default_factory=dict)


def progress_path() -> Path:
    override = os.environ.get("TRADINGLAB_TUTORIAL_PROGRESS_PATH", "").strip()
    if override:
        return Path(override)
    from ..paths import app_data_dir
    return app_data_dir() / PROGRESS_FILENAME


class ProgressStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else progress_path()

    def load(self) -> TutorialProgress:
        raw = read_json(self.path, default={})
        progress = self._from_dict(raw if isinstance(raw, dict) else {})
        self._reconcile(progress)
        return progress

    def save(self, progress: TutorialProgress) -> None:
        payload = asdict(progress)
        atomic_write_json(self.path, payload, indent=2, sort_keys=True)

    def set_track(self, progress: TutorialProgress, track: str) -> None:
        if track not in TRACKS:
            raise ValueError(f"unknown tutorial track: {track!r}")
        progress.track = track
        self.save(progress)

    def mark_offer(self, progress: TutorialProgress, choice: str) -> None:
        if choice not in ("start", "dont_show"):
            raise ValueError(f"unsupported tutorial offer choice: {choice!r}")
        progress.offer_version_handled = OFFER_VERSION
        progress.offer_choice = choice
        self.save(progress)

    def set_position(
        self,
        progress: TutorialProgress,
        lesson_id: str,
        next_step: int,
    ) -> None:
        lesson = lesson_by_id(lesson_id)
        if lesson is None:
            raise KeyError(lesson_id)
        item = progress.lessons.setdefault(
            lesson_id,
            LessonProgress(version=lesson.version),
        )
        item.status = "in_progress"
        item.next_step = max(0, min(int(next_step), len(lesson.steps)))
        progress.current_lesson = lesson_id
        self.save(progress)

    def skip_step(
        self,
        progress: TutorialProgress,
        lesson_id: str,
        step_id: str,
        next_step: int,
    ) -> None:
        lesson = lesson_by_id(lesson_id)
        if lesson is None:
            raise KeyError(lesson_id)
        item = progress.lessons.setdefault(
            lesson_id,
            LessonProgress(version=lesson.version),
        )
        if step_id not in item.skipped_steps:
            item.skipped_steps.append(step_id)
        item.status = "in_progress"
        item.next_step = max(0, min(int(next_step), len(lesson.steps)))
        progress.current_lesson = lesson_id
        self.save(progress)

    def finish_lesson(
        self,
        progress: TutorialProgress,
        lesson_id: str,
        *,
        skipped: bool = False,
    ) -> None:
        lesson = lesson_by_id(lesson_id)
        if lesson is None:
            raise KeyError(lesson_id)
        item = progress.lessons.setdefault(
            lesson_id,
            LessonProgress(version=lesson.version),
        )
        item.status = "skipped" if skipped or item.skipped_steps else "completed"
        item.next_step = len(lesson.steps)
        progress.current_lesson = ""
        self.save(progress)

    def reset_lesson(self, progress: TutorialProgress, lesson_id: str) -> None:
        progress.lessons.pop(lesson_id, None)
        if progress.current_lesson == lesson_id:
            progress.current_lesson = ""
        self.save(progress)

    def reset_all(self, progress: TutorialProgress) -> None:
        progress.current_lesson = ""
        progress.lessons.clear()
        self.save(progress)

    @staticmethod
    def _from_dict(raw: dict[str, Any]) -> TutorialProgress:
        lessons_raw = raw.get("lessons", {})
        lessons: dict[str, LessonProgress] = {}
        if isinstance(lessons_raw, dict):
            for lesson_id, item in lessons_raw.items():
                if not isinstance(item, dict):
                    continue
                try:
                    lessons[str(lesson_id)] = LessonProgress(
                        version=int(item.get("version", 0)),
                        status=str(item.get("status", "not_started")),
                        next_step=max(0, int(item.get("next_step", 0))),
                        skipped_steps=[
                            str(value) for value in item.get("skipped_steps", ())
                            if isinstance(value, str)
                        ],
                    )
                except (TypeError, ValueError):
                    continue
        track = str(raw.get("track", TRACK_BEGINNER))
        if track not in TRACKS:
            track = TRACK_BEGINNER
        return TutorialProgress(
            schema_version=SCHEMA_VERSION,
            offer_version_handled=max(0, int(raw.get("offer_version_handled", 0) or 0)),
            offer_choice=str(raw.get("offer_choice", "")),
            track=track,
            current_lesson=str(raw.get("current_lesson", "")),
            lessons=lessons,
        )

    @staticmethod
    def _reconcile(progress: TutorialProgress) -> None:
        valid = {lesson.id: lesson for lesson in LESSONS}
        for lesson_id in list(progress.lessons):
            lesson = valid.get(lesson_id)
            if lesson is None:
                del progress.lessons[lesson_id]
                continue
            item = progress.lessons[lesson_id]
            if item.version != lesson.version:
                progress.lessons[lesson_id] = LessonProgress(version=lesson.version)
                if progress.current_lesson == lesson_id:
                    progress.current_lesson = ""
                continue
            item.next_step = min(item.next_step, len(lesson.steps))
            if item.status not in ("not_started", "in_progress", "completed", "skipped"):
                item.status = "not_started"
        if progress.current_lesson not in valid:
            progress.current_lesson = ""


__all__ = [
    "OFFER_VERSION",
    "PROGRESS_FILENAME",
    "LessonProgress",
    "ProgressStore",
    "TutorialProgress",
    "progress_path",
]
