
"""Load public transcripts and hidden answer keys exported by botc_recorder.

The default data layout is:

    data/
        public/
            game_01_public.py
        answer_key/
            game_01_answer_key.py

Only load answer keys in training and scoring code. Inference code should
call the public-only functions.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any


_GAME_ID_RE = re.compile(r"^[A-Za-z0-9_]+$")


class RecordLoadError(ValueError):
    """Raised when an exported record cannot be loaded or validated."""


def _default_data_dir() -> Path:
    """Return the data directory next to this module."""
    return Path(__file__).resolve().parent / "data"


def _validate_game_id(game_id: str) -> None:
    if not isinstance(game_id, str) or not _GAME_ID_RE.fullmatch(game_id):
        raise ValueError(
            f"Invalid game_id {game_id!r}; use only letters, numbers, "
            "and underscores."
        )


def _read_exported_dict(path: Path, variable_suffix: str) -> dict[str, Any]:
    """Read a recorder-generated top-level variable without importing it."""
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RecordLoadError(f"Could not read {path}: {exc}") from exc

    try:
        module = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        raise RecordLoadError(f"Invalid Python syntax in {path}: {exc}") from exc

    matching_values: list[Any] = []

    for statement in module.body:
        # The recorder exports ordinary assignments, e.g.
        # game_01_public = {...}
        if isinstance(statement, ast.Assign):
            names = [
                target.id
                for target in statement.targets
                if isinstance(target, ast.Name)
            ]
            if any(name.endswith(variable_suffix) for name in names):
                try:
                    matching_values.append(ast.literal_eval(statement.value))
                except (ValueError, TypeError, SyntaxError) as exc:
                    raise RecordLoadError(
                        f"The exported value in {path} is not a literal "
                        f"Python value: {exc}"
                    ) from exc

        # Also accept annotated assignments such as:
        # game_01_public: dict = {...}
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
            if (
                isinstance(target, ast.Name)
                and target.id.endswith(variable_suffix)
                and statement.value is not None
            ):
                try:
                    matching_values.append(ast.literal_eval(statement.value))
                except (ValueError, TypeError, SyntaxError) as exc:
                    raise RecordLoadError(
                        f"The exported value in {path} is not a literal "
                        f"Python value: {exc}"
                    ) from exc

    if len(matching_values) != 1:
        raise RecordLoadError(
            f"Expected one top-level variable ending in "
            f"{variable_suffix!r} in {path}, found {len(matching_values)}."
        )

    value = matching_values[0]
    if not isinstance(value, dict):
        raise RecordLoadError(
            f"Expected the exported value in {path} to be a dictionary."
        )

    return value


def _validate_public_record(record: dict[str, Any], path: Path) -> None:
    if record.get("schema_version") != 1:
        raise RecordLoadError(
            f"{path}: expected schema_version 1, "
            f"got {record.get('schema_version')!r}."
        )

    game_id = record.get("game_id")
    _validate_game_id(game_id)

    seats = record.get("player_seats")
    if not isinstance(seats, list) or not all(
        isinstance(seat, int) for seat in seats
    ):
        raise RecordLoadError(
            f"{path}: player_seats must be a list of integer seat IDs."
        )

    events = record.get("events")
    if not isinstance(events, list) or not all(
        isinstance(event, dict) for event in events
    ):
        raise RecordLoadError(f"{path}: events must be a list of dictionaries.")


def _validate_answer_key(answer_key: dict[str, Any], path: Path) -> None:
    if answer_key.get("schema_version") != 1:
        raise RecordLoadError(
            f"{path}: expected schema_version 1, "
            f"got {answer_key.get('schema_version')!r}."
        )

    game_id = answer_key.get("game_id")
    _validate_game_id(game_id)

    if not isinstance(answer_key.get("player_count"), int):
        raise RecordLoadError(f"{path}: player_count must be an integer.")

    if not isinstance(answer_key.get("initial_roles"), dict):
        raise RecordLoadError(f"{path}: initial_roles must be a dictionary.")


def _record_path(
    data_dir: Path,
    folder: str,
    game_id: str,
    suffix: str,
) -> Path:
    _validate_game_id(game_id)
    return data_dir / folder / f"{game_id}_{suffix}.py"


def load_public_record(
    game_id: str,
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load one public transcript. Safe to call from inference code."""
    root = Path(data_dir) if data_dir is not None else _default_data_dir()
    path = _record_path(root, "public", game_id, "public")

    record = _read_exported_dict(path, "_public")
    _validate_public_record(record, path)

    if record["game_id"] != game_id:
        raise RecordLoadError(
            f"{path}: filename game ID {game_id!r} does not match "
            f"record game ID {record['game_id']!r}."
        )

    return record


def load_answer_key(
    game_id: str,
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load one hidden answer key. Use only in training/scoring code."""
    root = Path(data_dir) if data_dir is not None else _default_data_dir()
    path = _record_path(root, "answer_key", game_id, "answer_key")

    answer_key = _read_exported_dict(path, "_answer_key")
    _validate_answer_key(answer_key, path)

    if answer_key["game_id"] != game_id:
        raise RecordLoadError(
            f"{path}: filename game ID {game_id!r} does not match "
            f"answer-key game ID {answer_key['game_id']!r}."
        )

    return answer_key


def list_public_game_ids(
    data_dir: str | Path | None = None,
) -> list[str]:
    """List game IDs found in data/public, sorted by filename."""
    root = Path(data_dir) if data_dir is not None else _default_data_dir()
    public_dir = root / "public"

    if not public_dir.is_dir():
        raise RecordLoadError(f"Public-record folder not found: {public_dir}")

    game_ids = []
    for path in public_dir.glob("*_public.py"):
        game_id = path.name.removesuffix("_public.py")
        _validate_game_id(game_id)
        game_ids.append(game_id)

    return sorted(game_ids)


def list_answer_key_game_ids(
    data_dir: str | Path | None = None,
) -> list[str]:
    """List game IDs found in data/answer_key."""
    root = Path(data_dir) if data_dir is not None else _default_data_dir()
    answer_dir = root / "answer_key"

    if not answer_dir.is_dir():
        raise RecordLoadError(
            f"Answer-key folder not found: {answer_dir}"
        )

    game_ids = []
    for path in answer_dir.glob("*_answer_key.py"):
        game_id = path.name.removesuffix("_answer_key.py")
        _validate_game_id(game_id)
        game_ids.append(game_id)

    return sorted(game_ids)


def load_all_public_records(
    data_dir: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load all public transcripts, without opening answer-key files."""
    return {
        game_id: load_public_record(game_id, data_dir)
        for game_id in list_public_game_ids(data_dir)
    }


def load_game_pair(
    game_id: str,
    data_dir: str | Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load a public transcript and its answer key for training/scoring.

    Returns:
        (public_record, answer_key)
    """
    public_record = load_public_record(game_id, data_dir)
    answer_key = load_answer_key(game_id, data_dir)

    if public_record["game_id"] != answer_key["game_id"]:
        raise RecordLoadError(
            f"Public record and answer key do not match for {game_id!r}."
        )

    if len(public_record["player_seats"]) != answer_key["player_count"]:
        raise RecordLoadError(
            f"{game_id}: public record has "
            f"{len(public_record['player_seats'])} seats, but answer key "
            f"says player_count={answer_key['player_count']}."
        )

    return public_record, answer_key


def load_all_game_pairs(
    data_dir: str | Path | None = None,
) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Load all matching public/answer-key pairs for training or evaluation.

    Raises an error if a game has only a public file or only an answer key.
    """
    public_ids = set(list_public_game_ids(data_dir))
    answer_ids = set(list_answer_key_game_ids(data_dir))

    missing_keys = sorted(public_ids - answer_ids)
    missing_public = sorted(answer_ids - public_ids)

    if missing_keys or missing_public:
        problems = []
        if missing_keys:
            problems.append(f"missing answer keys for {missing_keys}")
        if missing_public:
            problems.append(f"missing public transcripts for {missing_public}")
        raise RecordLoadError("; ".join(problems))

    return {
        game_id: load_game_pair(game_id, data_dir)
        for game_id in sorted(public_ids)
    }