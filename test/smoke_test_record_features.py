# test_records_features.py
import argparse
import json
from collections import Counter
from pathlib import Path

from records import load_public_record
from features import build_public_context_rows


def main():
    parser = argparse.ArgumentParser(
        description="Compare game_20 public events with generated features."
    )
    parser.add_argument(
        "--event-id",
        type=int,
        help="Show only this event ID. Omit to show every event.",
    )
    parser.add_argument(
        "--output",
        default="game_20_feature_debug.json",
        help="JSON output path (default: game_20_feature_debug.json)",
    )
    args = parser.parse_args()

    public = load_public_record("game_20")
    context_rows = build_public_context_rows(public)

    events_by_id = {
        event["event_id"]: event
        for event in public["events"]
    }
    rows_by_id = {
        row["event_id"]: row
        for row in context_rows
    }

    assert events_by_id.keys() == rows_by_id.keys()

    # Pair each original public event with the features generated from it.
    comparisons = []
    for event_id in sorted(events_by_id):
        if args.event_id is not None and event_id != args.event_id:
            continue

        comparisons.append({
            "event_id": event_id,
            "public_event": events_by_id[event_id],
            "generated_features": rows_by_id[event_id]["features"],
        })

    if args.event_id is not None and not comparisons:
        raise SystemExit(f"No event with event_id={args.event_id}.")

    # Write a file you can inspect, search, or open in an editor.
    output_path = Path(args.output)
    output_path.write_text(
        json.dumps(comparisons, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Game: {public['game_id']}")
    print(f"Public events: {len(public['events'])}")
    print(
        "Event kinds:",
        dict(Counter(event["kind"] for event in public["events"])),
    )
    print(f"Showing {len(comparisons)} event(s).")
    print(f"Full comparison written to: {output_path.resolve()}")

    # Print a side-by-side source/derived comparison in the terminal.
    for item in comparisons:
        event = item["public_event"]

        print("\n" + "=" * 80)
        print(
            f"EVENT {event['event_id']} | "
            f"round={event['round_number']} | "
            f"phase={event['phase']} | "
            f"kind={event['kind']} | "
            f"actor={event['actor']} | "
            f"target={event['target']}"
        )

        print("\nPUBLIC EVENT DATA:")
        print(json.dumps(event["data"], indent=2, ensure_ascii=False))

        print("\nGENERATED FEATURES:")
        print(json.dumps(
            item["generated_features"],
            indent=2,
            ensure_ascii=False,
        ))

    print("\nDiagnostic complete.")


if __name__ == "__main__":
    main()