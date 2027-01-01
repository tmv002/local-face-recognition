"""Frame correlation and replaceable CPU adapter. No network or persistence."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import isfinite
from typing import Protocol
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Request:
    series_id: UUID
    source: str
    number: int
    frame_id: UUID = field(default_factory=uuid4)
    request_id: UUID = field(default_factory=uuid4)
    observed_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def metadata(self):
        return dict(series_id=str(self.series_id), frame_id=str(self.frame_id),
                    request_id=str(self.request_id), source=self.source,
                    frame_number=self.number, observed_at=self.observed_at)


@dataclass(frozen=True)
class Face:
    observation_id: UUID
    person_id: UUID | None
    score: float
    bbox: tuple[int, int, int, int]
    ranking: tuple[float | None, float | None] = (None, None)
    reason: str | None = None


@dataclass(frozen=True)
class Reply:
    request: Request
    width: int
    height: int
    faces: tuple[Face, ...] = ()
    diagnostic: bool = False
    reason: str | None = None


class Engine(Protocol):
    def process(self, request: Request, jpeg: bytes) -> Reply: ...


class Diagnostic:
    def process(self, request, jpeg):
        from .frames import dimensions
        return Reply(request, *dimensions(jpeg), diagnostic=True)


def validate(request, reply):
    if request != reply.request or (reply.diagnostic and reply.faces):
        raise ValueError("unexpected reply")
    w, h = reply.width, reply.height
    if any(type(v) is not int or v <= 0 for v in (w,h)):
        raise ValueError("dimensions")
    if reply.reason is not None and (not isinstance(reply.reason, str)
                                     or not reply.reason or len(reply.reason) > 64):
        raise ValueError("reason")
    seen = set()
    for face in reply.faces:
        x, y, right, bottom = face.bbox
        if (not isinstance(face.observation_id, UUID) or face.observation_id in seen
            or (face.person_id is not None and not isinstance(face.person_id, UUID))
            or type(face.score) not in (int,float) or not isfinite(face.score)
            or any(type(v) is not int for v in face.bbox)
            or not (0 <= x < right <= w and 0 <= y < bottom <= h)):
            raise ValueError("invalid observation")
        seen.add(face.observation_id)
    return reply
