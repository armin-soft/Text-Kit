"""مدل نتیجه پردازش و آمار اجرا."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class Outcome(StrEnum):
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class FileResult:
    path: Path
    outcome: Outcome
    changes: int = 0
    message: str = ""
    detail: str = ""
    preview_before: str = ""
    preview_after: str = ""
    duration_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.outcome is not Outcome.FAILED

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "outcome": self.outcome.value,
            "changes": self.changes,
            "message": self.message,
            "detail": self.detail,
            "duration_ms": round(self.duration_ms, 2),
        }


@dataclass(slots=True)
class Stats:
    results: list[FileResult] = field(default_factory=list)
    duration_ms: float = 0.0

    def add(self, result: FileResult) -> None:
        self.results.append(result)

    def count(self, outcome: Outcome) -> int:
        return sum(1 for r in self.results if r.outcome is outcome)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def changed(self) -> int:
        return self.count(Outcome.CHANGED)

    @property
    def unchanged(self) -> int:
        return self.count(Outcome.UNCHANGED)

    @property
    def skipped(self) -> int:
        return self.count(Outcome.SKIPPED)

    @property
    def failed(self) -> int:
        return self.count(Outcome.FAILED)

    @property
    def total_changes(self) -> int:
        return sum(r.changes for r in self.results)

    @property
    def failures(self) -> list[FileResult]:
        return [r for r in self.results if r.outcome is Outcome.FAILED]

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": {
                "total": self.total,
                "changed": self.changed,
                "unchanged": self.unchanged,
                "skipped": self.skipped,
                "failed": self.failed,
                "total_changes": self.total_changes,
                "duration_ms": round(self.duration_ms, 2),
            },
            "results": [r.to_dict() for r in self.results],
        }


__all__ = ["FileResult", "Outcome", "Stats"]
