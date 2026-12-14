from dataclasses import dataclass, field
from typing import Any, Literal



Phase = Literal["night", "day"]

@dataclass(frozen=True)
class Event:
    event_id: int
    round_number: int
    phase: Phase
    kind: str
    actor: int | None = None
    target: int | None = None
    data: dict[str, Any] = field(default_factory=dict)
