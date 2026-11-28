from dataclasses import dataclass, field
from events import Event


@dataclass
class Transcript:
    player_names: list[str]
    events: list[Event] = field(default_factory=list)
    current_day: int = 1

    def add(self, event: Event) -> None:
        self.events.append(event)
