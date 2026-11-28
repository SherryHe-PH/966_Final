@dataclass
class Scenario:
    transcript: Transcript       # Agent-visible evidence
    answer_key: HiddenWorld      # Evaluator/simulator only
