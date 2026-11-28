from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Event:
    event_id: int
    day: int
    kind: str
    actor: int | None
    target: int | None = None
    data: dict[str, Any] | None = None
