from records import load_public_record
from information_consistency import resolve_information_report_nights

public = load_public_record("game_01")

print("Empath events in the active public transcript:")
for event in public["events"]:
    data = event.get("data", {})
    if data.get("ability") == "Empath":
        print(
            f"event={event['event_id']} "
            f"round={event['round_number']} "
            f"phase={event['phase']} "
            f"actor={event['actor']} "
            f"checked_players={data.get('checked_players')} "
            f"reported_result={data.get('reported_result')}"
        )

print("\nEmpath report timing assignments:")
for report in resolve_information_report_nights(public):
    if report.ability == "Empath":
        print(
            f"event={report.event_id} "
            f"report_index={report.report_index} "
            f"actor={report.reporter} "
            f"public_day={report.round_number} "
            f"information_night={report.information_night} "
            f"method={report.attribution_method} "
            f"issue={report.attribution_error}"
        )