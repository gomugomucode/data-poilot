import json
from pathlib import Path
from typing import Literal, Optional

from app.config import settings


class FeedbackStore:
    """Lightweight JSON-backed store for Useful / Not useful finding feedback."""

    def __init__(self, storage_path: Optional[Path | str] = None):
        if storage_path is not None:
            self._path = Path(storage_path)
        else:
            self._path = Path(settings.DATASET_STORAGE_DIR).parent / "feedback.json"
        self._data: dict[str, dict[str, int]] = {}
        self._load()

    @staticmethod
    def make_signature(finding_type: str, columns: list[str]) -> str:
        cols = "|".join(sorted(str(c) for c in (columns or [])))
        return f"{finding_type}::{cols}"

    def _load(self) -> None:
        if self._path.exists():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except Exception:
                self._data = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def record_vote(
        self,
        finding_type: str,
        columns: list[str],
        vote: Literal["up", "down", "clear"],
        previous_vote: Optional[Literal["up", "down"]] = None,
    ) -> dict[str, int]:
        sig = self.make_signature(finding_type, columns)
        entry = self._data.setdefault(sig, {"up": 0, "down": 0})
        if previous_vote == "up" and entry["up"] > 0:
            entry["up"] -= 1
        elif previous_vote == "down" and entry["down"] > 0:
            entry["down"] -= 1

        if vote == "up":
            entry["up"] += 1
        elif vote == "down":
            entry["down"] += 1

        if entry["up"] == 0 and entry["down"] == 0:
            self._data.pop(sig, None)

        self._save()
        return self.get_counts(finding_type, columns)

    def get_counts(self, finding_type: str, columns: list[str]) -> dict[str, int]:
        sig = self.make_signature(finding_type, columns)
        entry = self._data.get(sig)
        if not entry:
            return {"up": 0, "down": 0}
        return {"up": int(entry.get("up", 0)), "down": int(entry.get("down", 0))}

    def get_bias(self, finding_type: str, columns: list[str]) -> float:
        """Returns a gentle, bounded ranking adjustment in [-5.0, +5.0]."""
        counts = self.get_counts(finding_type, columns)
        net = counts["up"] - counts["down"]
        if net == 0:
            return 0.0
        return max(-5.0, min(5.0, net * 2.5))

    def list_all(self) -> dict[str, dict[str, int]]:
        return dict(self._data)

    def clear(self) -> None:
        self._data.clear()
        if self._path.exists():
            self._path.unlink(missing_ok=True)


feedback_store = FeedbackStore()
