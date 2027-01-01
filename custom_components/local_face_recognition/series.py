"""Bounded serial capture policy and per-person voting."""
from math import isfinite

# default, minimum, maximum, selector step
FIELDS = {"delay_seconds": (1, 0, 60, 0.1), "frame_count": (10, 1, 30, 1),
          "interval_ms": (600, 100, 5000, 100), "confirmations": (2, 1, 10, 1)}


def settings(data):
    values = {}
    for key, (default, low, high, step) in FIELDS.items():
        v = data.get(key, default)
        if type(v) not in (int, float) or not low <= v <= high or not isfinite(v):
            raise ValueError(key)
        if step >= 1 and int(v) != v:
            raise ValueError(key)
        values[key] = int(v) if step >= 1 else v
    if values["frame_count"] == 1:
        values["confirmations"] = 1
    if values["confirmations"] > values["frame_count"]:
        raise ValueError("confirmations")
    values["early_stop"] = data.get("early_stop", True) is True
    return values


class Votes:
    def __init__(self, required):
        self.required = required
        self.seen = {}
        self.best = {}
        self.fallback = None

    def add(self, row, fingerprint):
        for match in row["matches"]:
            pid = match["person_id"]
            self.seen.setdefault(pid, set()).add(fingerprint)
            if pid not in self.best or self.best[pid][0]["score"] < match["score"]:
                self.best[pid] = match, row
        rank = {"recognized": 3, "unknown": 3, "nofaces": 2, "diagnostic_only": 1}
        if not self.fallback or rank.get(row["status"], 0) >= rank.get(self.fallback["status"], 0):
            self.fallback = row
        return any(len(s) >= self.required for s in self.seen.values())

    def finish(self):
        confirmed = [(match, row) for pid, (match, row) in self.best.items()
                     if len(self.seen[pid]) >= self.required]
        if not confirmed:
            row = self.fallback.copy()
            if row["status"] == "recognized":
                row.update(status="unknown", matches=[], person_name=None, category_id=None,
                           category_name=None, score=None, unknown_count=row["faces_count"],
                           reason="insufficient_confirmations")
            return row
        confirmed.sort(key=lambda pair: pair[0]["score"], reverse=True)
        first, frame = confirmed[0]
        result = frame.copy()
        result.update({key: first[key] for key in ("person_name", "category_id", "category_name", "score")})
        result["matches"] = [dict(m, confirmed_frames=len(self.seen[m["person_id"]]),
                                  **{k: r[k] for k in ("request_id","frame_id","correlation_id","observed_at")})
                             for m, r in confirmed]
        return result
