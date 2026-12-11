import json
import math
import pprint
import re
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk


CHARACTERS = [
    "Washerwoman", "Librarian", "Investigator", "Chef", "Empath",
    "Fortune Teller", "Undertaker", "Monk", "Ravenkeeper", "Virgin",
    "Slayer", "Soldier", "Mayor", "Butler", "Drunk", "Recluse",
    "Saint", "Poisoner", "Spy", "Baron", "Scarlet Woman", "Imp","Townsfolk","Outsider","Minion"
]

EVENT_TYPES = [
    "claim",
    "information_claim",
    "reported_claim",
    "reported_information",
    "nomination",
    "vote",
    "execution",
    "death",
    "public_statement",
    "day_summary",
    "other",
]

# Field format:
#     ("field_name", "Label shown in the GUI", "input_type", "destination")
#
# input_type:
#     text, int, player, players, bool, character
#
# destination:
#     result = store under data["reported_result"]
#     data   = store directly under event data
#
# A field name may contain dots, e.g. "information_given.evil_neighbors".
# Dots create nested dictionaries in the exported answer key.


# Information reported publicly by a player.
PUBLIC_REPORT_FIELDS = {
    "Washerwoman": [
        ("players", "Players shown (seat numbers)", "players", "result"),
        ("character", "Character shown", "character", "result"),
    ],
    "Librarian": [
        ("players", "Players shown (seat numbers)", "players", "result"),
        ("outsider_character", "Outsider character shown",
         "character", "result"),
    ],
    "Investigator": [
        ("players", "Players shown (seat numbers)", "players", "result"),
        ("minion_character", "Minion character shown",
         "character", "result"),
    ],
    "Chef": [
        ("evil_neighbor_pairs", "Evil neighboring pairs", "int", "result"),
    ],
    "Empath": [
        ("checked_players", "Neighbors checked (seat numbers)",
         "players", "data"),
        ("evil_neighbors", "Evil neighbors reported", "int", "result"),
    ],
    "Fortune Teller": [
        ("players", "Players chosen (seat numbers)", "players", "result"),
        ("demon_detected", "Did the result indicate a Demon?",
         "bool", "result"),
    ],
    "Undertaker": [
        ("executed_player", "Player executed", "player", "result"),
        ("character", "Character shown", "character", "result"),
    ],
    "Monk": [
        ("protected_player", "Player protected", "player", "result"),
    ],
    "Ravenkeeper": [
        ("chosen_player", "Player chosen", "player", "result"),
        ("character", "Character shown", "character", "result"),
    ],
    "Virgin": [
        ("nominator", "Nominator", "player", "result"),
        ("ability_triggered", "Did the ability trigger?", "bool", "result"),
    ],
    "Slayer": [
        ("chosen_player", "Player chosen", "player", "result"),
        ("effect", "Reported effect", "text", "result"),
    ],
    "Soldier": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Mayor": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Butler": [
        ("master", "Master chosen (seat number)", "player", "result"),
    ],
    "Drunk": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Recluse": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Saint": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Poisoner": [
        ("target", "Player reportedly poisoned", "player", "result"),
    ],
    "Spy": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Baron": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Scarlet Woman": [
        ("statement", "Reported information", "text", "result"),
    ],
    "Imp": [
        ("statement", "Reported information", "text", "result"),
    ],
}


# First-night information actually given by the Storyteller.
# Kept separate from actual night actions in the answer key.
FIRST_NIGHT_FIELDS = {
    "Washerwoman": [
        ("players_shown", "Players shown (seat numbers)", "players", "data"),
        ("information_given.character", "Character shown",
         "character", "data"),
    ],
    "Librarian": [
        ("information_given.players", "Players shown (seat numbers)",
         "players", "data"),
        ("information_given.outsider_character", "Outsider character shown",
         "character", "data"),
    ],
    "Investigator": [
        ("information_given.players", "Players shown (seat numbers)",
         "players", "data"),
        ("information_given.minion_character", "Minion character shown",
         "character", "data"),
    ],
    "Chef": [
        ("information_given.evil_neighbor_pairs",
         "Evil neighboring pairs", "int", "data"),
    ],
    "Empath": [
        ("players_checked", "Living neighbors checked (seat numbers)",
         "players", "data"),
        ("information_given.evil_neighbors",
         "Evil neighbors shown", "int", "data"),
    ],
    "Fortune Teller": [
        ("players_checked", "Players chosen (seat numbers)",
         "players", "data"),
        ("information_given.demon_detected",
         "Did the result indicate a Demon?", "bool", "data"),
    ],
    "Poisoner": [
        ("target", "Player reportedly poisoned", "player", "data"),
    ],
    "Butler": [
            ("master", "Master chosen (seat number)", "player", "result"),
        ]
}


# Later-night actions and information.
NIGHT_ACTION_FIELDS = {
    "Washerwoman": [
        ("information_given.players", "Players shown (seat numbers)",
         "players", "data"),
        ("information_given.character", "Character shown",
         "character", "data"),
    ],
    "Librarian": [
        ("information_given.players", "Players shown (seat numbers)",
         "players", "data"),
        ("information_given.outsider_character", "Outsider character shown",
         "character", "data"),
    ],
    "Investigator": [
        ("information_given.players", "Players shown (seat numbers)",
         "players", "data"),
        ("information_given.minion_character", "Minion character shown",
         "character", "data"),
    ],
    "Chef": [
        ("information_given.evil_neighbor_pairs",
         "Evil neighboring pairs", "int", "data"),
    ],
    "Empath": [
        ("players_checked", "Living neighbors checked (seat numbers)",
         "players", "data"),
        ("information_given.evil_neighbors",
         "Evil neighbors shown", "int", "data"),
    ],
    "Fortune Teller": [
        ("players_chosen", "Players chosen (seat numbers)",
         "players", "data"),
        ("information_given.demon_detected",
         "Did the result indicate a Demon?", "bool", "data"),
    ],
    "Undertaker": [
        ("information_given.executed_player", "Player executed",
         "player", "data"),
        ("information_given.character", "Character shown",
         "character", "data"),
    ],
    "Monk": [
        ("protected_player", "Player protected", "player", "data"),
    ],
    "Ravenkeeper": [
        ("chosen_player", "Player chosen", "player", "data"),
        ("information_given.character", "Character shown",
         "character", "data"),
    ],
    "Virgin": [
        ("nominator", "Nominator", "player", "data"),
        ("ability_triggered", "Did the ability trigger?", "bool", "data"),
    ],
    "Slayer": [
        ("chosen_player", "Player chosen", "player", "data"),
        ("effect", "Effect", "text", "data"),
    ],
    "Soldier": [
        ("notes", "Notes", "text", "data"),
    ],
    "Mayor": [
        ("notes", "Notes", "text", "data"),
    ],
    "Butler": [
        ("master", "Master chosen", "player", "data"),
    ],
    "Drunk": [
        ("notes", "Notes", "text", "data"),
    ],
    "Recluse": [
        ("notes", "Notes", "text", "data"),
    ],
    "Saint": [
        ("notes", "Notes", "text", "data"),
    ],
    "Poisoner": [
        ("target", "Player poisoned", "player", "data"),
    ],
    "Spy": [
        ("grimoire_notes", "Notes about the Grimoire", "text", "data"),
    ],
    "Baron": [
        ("notes", "Notes", "text", "data"),
    ],
    "Scarlet Woman": [
        ("notes", "Notes", "text", "data"),
    ],
    "Imp": [
        ("killed_player", "Player attacked", "player", "data"),
    ],
}


def blank_player(seat):
    return {
        "seat": seat,
        "name": f"Player {seat}",
        "actual_role": "",
        "believed_character": "",
    }


def role_key(character):
    return character.casefold().replace(" ", "_")


def record_key(actual_role, ability_character):
    if actual_role == "Drunk":
        return f"drunk_{role_key(ability_character)}"
    return role_key(ability_character)


def set_nested(data, dotted_key, value):
    parts = dotted_key.split(".")
    current = data
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value


def normalize_numeric_dict_keys(value):
    """Restore integer keys after loading a JSON draft."""
    if isinstance(value, list):
        return [normalize_numeric_dict_keys(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if isinstance(key, str) and key.isdigit():
                key = int(key)
            result[key] = normalize_numeric_dict_keys(item)
        return result
    return value


def parse_input(raw, input_type):
    raw = raw.strip()

    if input_type in {"int", "player"}:
        return int(raw)
    if input_type == "players":
        if not raw:
            return []
        return [int(part.strip()) for part in raw.split(",")]
    if input_type == "bool":
        return raw == "True"
    return raw


class RoleEditor(tk.Toplevel):
    def __init__(self, parent, player, on_save):
        super().__init__(parent)
        self.title(f"Player {player['seat']}")
        self.transient(parent)
        self.grab_set()
        self.player = player
        self.on_save = on_save

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Name").grid(row=0, column=0, sticky="w", pady=4)
        self.name_var = tk.StringVar(value=player["name"])
        ttk.Entry(frame, textvariable=self.name_var).grid(
            row=0, column=1, sticky="ew", pady=4
        )

        ttk.Label(frame, text="Actual character").grid(
            row=1, column=0, sticky="w", pady=4
        )
        self.role_var = tk.StringVar(value=player["actual_role"])
        ttk.Combobox(
            frame,
            textvariable=self.role_var,
            values=[""] + CHARACTERS,
            state="readonly",
        ).grid(row=1, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Believed character (for the Drunk)").grid(
            row=2, column=0, sticky="w", pady=4
        )
        self.believed_var = tk.StringVar(value=player["believed_character"])
        ttk.Combobox(
            frame,
            textvariable=self.believed_var,
            values=[""] + CHARACTERS,
            state="readonly",
        ).grid(row=2, column=1, sticky="ew", pady=4)

        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right")

    def save(self):
        self.player["name"] = (
            self.name_var.get().strip() or f"Player {self.player['seat']}"
        )
        self.player["actual_role"] = self.role_var.get()
        self.player["believed_character"] = self.believed_var.get()
        self.on_save()
        self.destroy()


class RecordDialog(tk.Toplevel):
    """Structured form for hidden first-night information or night actions."""

    def __init__(self, parent, app, mode):
        super().__init__(parent)
        self.app = app
        self.mode = mode
        self.field_vars = {}
        self.title(
            "Record first-night information"
            if mode == "first_night"
            else "Record night action / information"
        )
        self.transient(parent)
        self.grab_set()

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        row = 0
        if mode == "night":
            ttk.Label(frame, text="Night number").grid(
                row=row, column=0, sticky="w", pady=4
            )
            self.round_var = tk.StringVar(value=str(app.round_var.get()))
            ttk.Entry(frame, textvariable=self.round_var, width=8).grid(
                row=row, column=1, sticky="w", pady=4
            )
            row += 1

        ttk.Label(frame, text="Player").grid(
            row=row, column=0, sticky="w", pady=4
        )
        self.player_var = tk.StringVar()
        self.player_box = ttk.Combobox(
            frame,
            textvariable=self.player_var,
            values=app.player_options(),
            state="readonly",
        )
        self.player_box.grid(row=row, column=1, sticky="ew", pady=4)
        self.player_box.bind("<<ComboboxSelected>>", self.on_player_selected)
        row += 1

        ttk.Label(frame, text="Ability character").grid(
            row=row, column=0, sticky="w", pady=4
        )
        self.character_var = tk.StringVar()
        self.character_box = ttk.Combobox(
            frame,
            textvariable=self.character_var,
            values=CHARACTERS,
            state="readonly",
        )
        self.character_box.grid(row=row, column=1, sticky="ew", pady=4)
        self.character_box.bind("<<ComboboxSelected>>", self.render_fields)
        row += 1

        self.fields_frame = ttk.Frame(frame)
        self.fields_frame.grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=6
        )
        self.fields_frame.columnconfigure(1, weight=1)
        row += 1

        self.poisoned_var = tk.BooleanVar(value=False)
        if mode == "night":
            ttk.Checkbutton(
                frame,
                text="This player's ability was poisoned this night",
                variable=self.poisoned_var,
            ).grid(row=row, column=0, columnspan=2, sticky="w", pady=4)
            row += 1

        ttk.Label(frame, text="Notes (optional)").grid(
            row=row, column=0, sticky="nw", pady=4
        )
        self.notes_text = tk.Text(frame, width=42, height=3)
        self.notes_text.grid(row=row, column=1, sticky="ew", pady=4)
        row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(buttons, text="Save record", command=self.save).pack(
            side="right"
        )

    def selected_player(self):
        value = self.player_var.get()
        if not value:
            return None
        seat = int(value.split(" — ", 1)[0])
        return next(player for player in self.app.players
                    if player["seat"] == seat)

    def on_player_selected(self, _event=None):
        player = self.selected_player()
        if not player:
            return

        character = player.get("actual_role", "")
        if character == "Drunk":
            character = player.get("believed_character", "")

        if character:
            self.character_var.set(character)
            self.render_fields()

    def render_fields(self, _event=None):
        for child in self.fields_frame.winfo_children():
            child.destroy()
        self.field_vars = {}

        templates = (
            FIRST_NIGHT_FIELDS if self.mode == "first_night"
            else NIGHT_ACTION_FIELDS
        )
        fields = templates.get(self.character_var.get(), [])

        if not fields:
            ttk.Label(
                self.fields_frame,
                text="No template fields for this character; use Notes if needed.",
            ).grid(row=0, column=0, columnspan=2, sticky="w", pady=4)
            return

        for row, (key, label, input_type, _destination) in enumerate(fields):
            ttk.Label(self.fields_frame, text=label).grid(
                row=row, column=0, sticky="w", pady=4
            )

            var = tk.StringVar()
            if input_type == "bool":
                widget = ttk.Combobox(
                    self.fields_frame,
                    textvariable=var,
                    values=["True", "False"],
                    state="readonly",
                )
            elif input_type == "character":
                widget = ttk.Combobox(
                    self.fields_frame,
                    textvariable=var,
                    values=CHARACTERS,
                    state="readonly",
                )
            else:
                widget = ttk.Entry(self.fields_frame, textvariable=var)

            widget.grid(row=row, column=1, sticky="ew", pady=4)
            self.field_vars[key] = (var, input_type)

    def save(self):
        player = self.selected_player()
        character = self.character_var.get()

        if not player:
            messagebox.showerror("Missing player", "Select a player.", parent=self)
            return
        if not character:
            messagebox.showerror(
                "Missing character", "Select an ability character.", parent=self
            )
            return

        try:
            values = {}
            for key, (var, input_type) in self.field_vars.items():
                raw = var.get().strip()
                if raw:
                    values[key] = parse_input(raw, input_type)

            night_number = None
            if self.mode == "night":
                night_number = int(self.round_var.get())
        except ValueError:
            messagebox.showerror(
                "Invalid value",
                "Check the night number and player-seat values.",
                parent=self,
            )
            return

        actual_role = player.get("actual_role", "")
        key = record_key(actual_role, character)
        record = {"player": player["seat"]}

        if actual_role == "Drunk":
            record["believed_character"] = character

        for field_name, value in values.items():
            set_nested(record, field_name, value)

        notes = self.notes_text.get("1.0", "end").strip()
        if notes:
            record["note"] = notes

        if self.mode == "first_night":
            self.app.first_night_information[key] = record
        else:
            if self.poisoned_var.get():
                record["poisoned"] = True

            self.app.night_actions.setdefault(night_number, {})[key] = record

            if character == "Poisoner" and "target" in values:
                self.app.poisoner_player = player["seat"]
                self.app.poisoner_targets[night_number] = values["target"]

        self.app.refresh_answer_summary()
        self.destroy()


class BotcRecorder(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Blood on the Clocktower — Game Recorder")
        self.geometry("1250x820")
        self.minsize(1000, 680)

        self.game_id_var = tk.StringVar(value="game_01")
        self.player_count_var = tk.IntVar(value=12)
        self.round_var = tk.IntVar(value=1)
        self.phase_var = tk.StringVar(value="day")
        self.winner_var = tk.StringVar(value="good")

        self.players = [blank_player(i) for i in range(1, 13)]
        self.events = []
        self.role_changes = []
        self.first_night_information = {}
        self.night_actions = {}
        self.poisoner_player = None
        self.poisoner_targets = {}
        self.executions = {}
        self.execution_causes = {}
        self.night_deaths = {}

        self.build_ui()
        self.refresh_all()

    # ------------------------------ UI -------------------------------

    def build_ui(self):
        toolbar = ttk.Frame(self, padding=8)
        toolbar.pack(fill="x")

        ttk.Label(toolbar, text="Game ID").pack(side="left")
        ttk.Entry(toolbar, textvariable=self.game_id_var, width=14).pack(
            side="left", padx=(4, 12)
        )

        ttk.Label(toolbar, text="Players").pack(side="left")
        ttk.Spinbox(
            toolbar, from_=5, to=20, width=5,
            textvariable=self.player_count_var,
        ).pack(side="left", padx=4)
        ttk.Button(
            toolbar, text="Apply count", command=self.apply_player_count
        ).pack(side="left", padx=(2, 12))

        ttk.Button(toolbar, text="Save draft", command=self.save_draft).pack(
            side="left", padx=3
        )
        ttk.Button(toolbar, text="Load draft", command=self.load_draft).pack(
            side="left", padx=3
        )
        ttk.Button(
            toolbar, text="Export Python files", command=self.export_files
        ).pack(side="left", padx=3)

        main = ttk.Panedwindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        left = ttk.Frame(main, padding=4)
        main.add(left, weight=3)
        ttk.Label(
            left, text="Click a seat to assign its hidden character."
        ).pack(anchor="w", pady=(0, 5))

        self.canvas = tk.Canvas(
            left, background="#17412d", highlightthickness=0,
            width=650, height=650,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw_circle())

        right = ttk.Frame(main, padding=6)
        main.add(right, weight=2)

        time_box = ttk.LabelFrame(right, text="Game time", padding=8)
        time_box.pack(fill="x")
        self.time_label = ttk.Label(time_box)
        self.time_label.pack(anchor="w", pady=(0, 5))

        controls = ttk.Frame(time_box)
        controls.pack(fill="x")
        ttk.Button(
            controls, text="Day", command=lambda: self.set_phase("day")
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            controls, text="Night", command=lambda: self.set_phase("night")
        ).pack(side="left", padx=4)
        ttk.Button(
            controls, text="Next day", command=self.next_day
        ).pack(side="left", padx=4)

        hidden_buttons = ttk.Frame(time_box)
        hidden_buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(
            hidden_buttons,
            text="Add first-night information",
            command=self.add_first_night_information,
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            hidden_buttons,
            text="Add night action / info",
            command=self.add_night_record,
        ).pack(side="left", padx=4)

        ttk.Button(
            time_box, text="Add role change", command=self.add_role_change
        ).pack(anchor="w", pady=(6, 0))

        winner_row = ttk.Frame(time_box)
        winner_row.pack(fill="x", pady=(8, 0))
        ttk.Label(winner_row, text="Winner").pack(side="left")
        ttk.Combobox(
            winner_row, textvariable=self.winner_var,
            values=["good", "evil"], state="readonly", width=8,
        ).pack(side="left", padx=4)
        ttk.Button(
            winner_row, text="End game", command=self.end_game
        ).pack(side="left", padx=4)

        event_box = ttk.LabelFrame(right, text="Add public event", padding=8)
        event_box.pack(fill="x", pady=(10, 0))
        event_box.columnconfigure(1, weight=1)

        ttk.Label(event_box, text="Type").grid(
            row=0, column=0, sticky="w", pady=3
        )
        self.kind_var = tk.StringVar(value="claim")
        self.kind_combo = ttk.Combobox(
            event_box,
            textvariable=self.kind_var,
            values=EVENT_TYPES,
            state="readonly",
        )
        self.kind_combo.grid(row=0, column=1, sticky="ew", pady=3)
        self.kind_combo.bind("<<ComboboxSelected>>", self.render_event_fields)

        ttk.Label(event_box, text="Actor").grid(
            row=1, column=0, sticky="w", pady=3
        )
        self.actor_var = tk.StringVar()
        self.actor_box = ttk.Combobox(
            event_box, textvariable=self.actor_var, state="readonly"
        )
        self.actor_box.grid(row=1, column=1, sticky="ew", pady=3)

        ttk.Label(event_box, text="Target").grid(
            row=2, column=0, sticky="w", pady=3
        )
        self.target_var = tk.StringVar()
        self.target_box = ttk.Combobox(
            event_box, textvariable=self.target_var, state="readonly"
        )
        self.target_box.grid(row=2, column=1, sticky="ew", pady=3)

        ttk.Label(event_box, text="Event details").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 3)
        )
        self.event_fields_frame = ttk.Frame(event_box)
        self.event_fields_frame.grid(
            row=4, column=0, columnspan=2, sticky="ew"
        )
        self.event_fields_frame.columnconfigure(1, weight=1)

        ttk.Button(
            event_box, text="Add event", command=self.add_event
        ).grid(row=5, column=0, columnspan=2, sticky="e", pady=(6, 0))

        list_box = ttk.LabelFrame(right, text="Public event log", padding=6)
        list_box.pack(fill="both", expand=True, pady=(10, 0))
        self.event_list = tk.Listbox(list_box, height=10)
        self.event_list.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            list_box, orient="vertical", command=self.event_list.yview
        )
        scrollbar.pack(side="right", fill="y")
        self.event_list.configure(yscrollcommand=scrollbar.set)

        ttk.Button(
            right,
            text="Remove selected event",
            command=self.remove_selected_event,
        ).pack(anchor="e", pady=(5, 0))

        self.answer_summary = ttk.Label(
            right, text="", wraplength=450, justify="left"
        )
        self.answer_summary.pack(anchor="w", pady=(5, 0))

        self.render_event_fields()

    # ------------------------- event form ----------------------------

    def player_options(self):
        return [""] + [
            f"{player['seat']} — {player['name']}"
            for player in self.players
        ]

    @staticmethod
    def seat_from_dropdown(value):
        if not value:
            return None
        return int(value.split(" — ", 1)[0])

    def add_source_player_field(self, parent, row):
        ttk.Label(parent, text="Source player").grid(
            row=row, column=0, sticky="w", pady=3
        )
        self.source_var = tk.StringVar()
        ttk.Combobox(
            parent,
            textvariable=self.source_var,
            values=self.player_options(),
            state="readonly",
        ).grid(row=row, column=1, sticky="ew", pady=3)

    def render_event_fields(self, _event=None):
        for child in self.event_fields_frame.winfo_children():
            child.destroy()

        self.event_field_vars = {}
        kind = self.kind_var.get()
        row = 0

        if kind in {"claim", "reported_claim"}:
            ttk.Label(
                self.event_fields_frame, text="Character claimed"
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.event_character_var = tk.StringVar()
            ttk.Combobox(
                self.event_fields_frame,
                textvariable=self.event_character_var,
                values=CHARACTERS,
                state="readonly",
            ).grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

            ttk.Label(self.event_fields_frame, text="Claim status").grid(
                row=row, column=0, sticky="w", pady=3
            )
            self.claim_type_var = tk.StringVar(value="claim")
            ttk.Combobox(
                self.event_fields_frame,
                textvariable=self.claim_type_var,
                values=["claim", "denial", "retraction"],
                state="readonly",
            ).grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

            if kind == "reported_claim":
                self.add_source_player_field(self.event_fields_frame, row)
            return

        if kind in {"information_claim", "reported_information"}:
            ttk.Label(
                self.event_fields_frame, text="Ability character"
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.event_character_var = tk.StringVar()
            ability_box = ttk.Combobox(
                self.event_fields_frame,
                textvariable=self.event_character_var,
                values=CHARACTERS,
                state="readonly",
            )
            ability_box.grid(row=row, column=1, sticky="ew", pady=3)
            ability_box.bind(
                "<<ComboboxSelected>>", self.render_public_report_fields
            )
            row += 1

            if kind == "reported_information":
                self.add_source_player_field(self.event_fields_frame, row)
                row += 1

            self.character_fields_frame = ttk.Frame(self.event_fields_frame)
            self.character_fields_frame.grid(
                row=row, column=0, columnspan=2, sticky="ew"
            )
            self.character_fields_frame.columnconfigure(1, weight=1)
            return

        if kind == "vote":
            ttk.Label(
                self.event_fields_frame, text="Voters (seat numbers)"
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.voters_var = tk.StringVar()
            ttk.Entry(
                self.event_fields_frame, textvariable=self.voters_var
            ).grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

            ttk.Label(
                self.event_fields_frame,
                text="Marked for execution after vote?",
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.marker_var = tk.StringVar(value="No")
            ttk.Combobox(
                self.event_fields_frame,
                textvariable=self.marker_var,
                values=["Yes", "No"],
                state="readonly",
            ).grid(row=row, column=1, sticky="ew", pady=3)
            return

        if kind in {"execution", "death"}:
            ttk.Label(self.event_fields_frame, text="Cause (optional)").grid(
                row=row, column=0, sticky="w", pady=3
            )
            self.cause_var = tk.StringVar()
            ttk.Entry(
                self.event_fields_frame, textvariable=self.cause_var
            ).grid(row=row, column=1, sticky="ew", pady=3)
            return

        if kind == "public_statement":
            ttk.Label(self.event_fields_frame, text="Statement").grid(
                row=row, column=0, sticky="w", pady=3
            )
            self.statement_var = tk.StringVar()
            ttk.Entry(
                self.event_fields_frame, textvariable=self.statement_var
            ).grid(row=row, column=1, sticky="ew", pady=3)
            return

        if kind == "day_summary":
            ttk.Label(
                self.event_fields_frame, text="Nominations (count)"
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.nominations_var = tk.StringVar(value="0")
            ttk.Entry(
                self.event_fields_frame, textvariable=self.nominations_var
            ).grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

            ttk.Label(
                self.event_fields_frame, text="Executions (count)"
            ).grid(row=row, column=0, sticky="w", pady=3)
            self.executions_count_var = tk.StringVar(value="0")
            ttk.Entry(
                self.event_fields_frame,
                textvariable=self.executions_count_var,
            ).grid(row=row, column=1, sticky="ew", pady=3)
            return

        if kind == "other":
            ttk.Label(self.event_fields_frame, text="Notes").grid(
                row=row, column=0, sticky="w", pady=3
            )
            self.other_notes_var = tk.StringVar()
            ttk.Entry(
                self.event_fields_frame, textvariable=self.other_notes_var
            ).grid(row=row, column=1, sticky="ew", pady=3)

    def render_public_report_fields(self, _event=None):
        for child in self.character_fields_frame.winfo_children():
            child.destroy()
        self.event_field_vars = {}

        character = self.event_character_var.get()
        fields = PUBLIC_REPORT_FIELDS.get(character, [])

        for row, (key, label, input_type, destination) in enumerate(fields):
            ttk.Label(self.character_fields_frame, text=label).grid(
                row=row, column=0, sticky="w", pady=3
            )

            var = tk.StringVar()
            if input_type == "bool":
                widget = ttk.Combobox(
                    self.character_fields_frame,
                    textvariable=var,
                    values=["True", "False"],
                    state="readonly",
                )
            elif input_type == "character":
                widget = ttk.Combobox(
                    self.character_fields_frame,
                    textvariable=var,
                    values=CHARACTERS,
                    state="readonly",
                )
            else:
                widget = ttk.Entry(
                    self.character_fields_frame, textvariable=var
                )

            widget.grid(row=row, column=1, sticky="ew", pady=3)
            self.event_field_vars[key] = (var, input_type, destination)

        if not fields:
            ttk.Label(
                self.character_fields_frame,
                text="No fields for this character.",
            ).grid(row=0, column=0, columnspan=2, sticky="w", pady=3)

    def build_event_data(self):
        kind = self.kind_var.get()

        if kind in {"claim", "reported_claim"}:
            character = self.event_character_var.get()
            if not character:
                raise ValueError("Select the claimed character.")

            data = {
                "character": character,
                "claim_type": self.claim_type_var.get(),
            }
            if kind == "reported_claim":
                data["source_player"] = self.seat_from_dropdown(
                    self.source_var.get()
                )
            return data

        if kind in {"information_claim", "reported_information"}:
            ability = self.event_character_var.get()
            if not ability:
                raise ValueError("Select the ability character.")

            data = {"ability": ability}
            result = {}

            for key, (var, input_type, destination) in (
                self.event_field_vars.items()
            ):
                raw = var.get().strip()
                if not raw:
                    continue

                value = parse_input(raw, input_type)
                if destination == "result":
                    result[key] = value
                else:
                    data[key] = value

            if result:
                data["reported_result"] = result

            if kind == "reported_information":
                data["source_player"] = self.seat_from_dropdown(
                    self.source_var.get()
                )
            return data

        if kind == "vote":
            nominee = self.seat_from_dropdown(self.target_var.get())
            if nominee is None:
                raise ValueError("Select the nominee in the Target dropdown.")

            voters_text = self.voters_var.get().strip()
            voters = (
                [int(part.strip()) for part in voters_text.split(",")]
                if voters_text else []
            )
            data = {"nominee": nominee, "voters": voters}

            if self.marker_var.get() != "Unknown":
                data["source_reported_execution_marker"] = (
                    self.marker_var.get() == "Yes"
                )
            return data

        if kind in {"execution", "death"}:
            cause = self.cause_var.get().strip()
            return {"cause": cause} if cause else {}

        if kind == "public_statement":
            return {"statement": self.statement_var.get().strip()}

        if kind == "day_summary":
            return {
                "nominations": int(self.nominations_var.get()),
                "executions": int(self.executions_count_var.get()),
            }

        if kind == "other":
            return {"notes": self.other_notes_var.get().strip()}

        return {}

    # ------------------------- public events -------------------------

    def add_event(self):
        try:
            data = self.build_event_data()
        except (ValueError, AttributeError) as exc:
            messagebox.showerror("Cannot add event", str(exc))
            return

        kind = self.kind_var.get()
        actor = self.seat_from_dropdown(self.actor_var.get())
        target = self.seat_from_dropdown(self.target_var.get())

        if kind == "vote":
            target = None

        event = {
            "event_id": len(self.events),
            "round_number": self.round_var.get(),
            "phase": self.phase_var.get(),
            "kind": kind,
            "actor": actor,
            "target": target,
            "data": data,
        }
        self.events.append(event)

        if kind == "execution" and target is not None:
            self.executions[self.round_var.get()] = target
            if data.get("cause"):
                self.execution_causes[self.round_var.get()] = {
                    "player": target,
                    "cause": data["cause"],
                }

        if kind == "death" and self.phase_var.get() == "night":
            if target is not None:
                self.night_deaths[self.round_var.get()] = target

        self.refresh_all()

    def remove_selected_event(self):
        selected = self.event_list.curselection()
        if not selected:
            return
        del self.events[selected[0]]
        for event_id, event in enumerate(self.events):
            event["event_id"] = event_id
        self.refresh_all()

    def end_game(self):
        self.events.append({
            "event_id": len(self.events),
            "round_number": self.round_var.get(),
            "phase": self.phase_var.get(),
            "kind": "game_end",
            "actor": None,
            "target": None,
            "data": {"winner": self.winner_var.get()},
        })
        self.refresh_all()

    # -------------------------- game state ----------------------------

    def apply_player_count(self):
        try:
            count = int(self.player_count_var.get())
            if not 5 <= count <= 20:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid count", "Choose 5 to 20 players.")
            return

        old_count = len(self.players)
        if count > old_count:
            self.players.extend(
                blank_player(seat)
                for seat in range(old_count + 1, count + 1)
            )
        else:
            self.players = self.players[:count]

        for seat, player in enumerate(self.players, start=1):
            player["seat"] = seat
        self.refresh_all()

    def draw_circle(self):
        self.canvas.delete("all")
        width = max(self.canvas.winfo_width(), 400)
        height = max(self.canvas.winfo_height(), 400)
        cx, cy = width / 2, height / 2
        radius = min(width, height) * 0.36
        node_radius = max(27, min(42, 190 / max(5, len(self.players))))

        for index, player in enumerate(self.players):
            angle = -math.pi / 2 + 2 * math.pi * index / len(self.players)
            x = cx + radius * math.cos(angle)
            y = cy + radius * math.sin(angle)
            role = player["actual_role"] or "Role not set"
            label = f"{player['seat']}\n{player['name']}\n{role}"
            if player["believed_character"]:
                label += f"\n(thinks: {player['believed_character']})"

            tag = f"seat_{player['seat']}"
            self.canvas.create_oval(
                x - node_radius, y - node_radius,
                x + node_radius, y + node_radius,
                fill="#efe8cc", outline="#111111", width=2, tags=(tag,),
            )
            self.canvas.create_text(
                x, y, text=label, width=node_radius * 1.9,
                font=("TkDefaultFont", 8), tags=(tag,),
            )
            self.canvas.tag_bind(
                tag, "<Button-1>",
                lambda _event, p=player: self.edit_player(p),
            )

    def edit_player(self, player):
        RoleEditor(self, player, self.refresh_all)

    def add_first_night_information(self):
        RecordDialog(self, self, "first_night")

    def add_night_record(self):
        RecordDialog(self, self, "night")

    def add_role_change(self):
        player = simpledialog.askinteger(
            "Role change", "Player seat:", parent=self,
            minvalue=1, maxvalue=len(self.players),
        )
        if player is None:
            return

        round_number = simpledialog.askinteger(
            "Role change", "Day/night number:", parent=self, minvalue=1
        )
        if round_number is None:
            return

        phase = simpledialog.askstring(
            "Role change", "Phase (day or night):", parent=self
        )
        if phase not in {"day", "night"}:
            messagebox.showerror("Invalid phase", "Enter day or night.")
            return

        old_role = simpledialog.askstring(
            "Role change", "From character:", parent=self
        )
        new_role = simpledialog.askstring(
            "Role change", "To character:", parent=self
        )
        if not old_role or not new_role:
            return

        trigger = simpledialog.askstring(
            "Role change", "Trigger / reason:", parent=self
        ) or ""

        self.role_changes.append({
            "round_number": round_number,
            "phase": phase,
            "player": player,
            "from_role": old_role,
            "to_role": new_role,
            "trigger": trigger,
        })
        self.refresh_answer_summary()

    def set_phase(self, phase):
        self.phase_var.set(phase)
        self.refresh_time_label()

    def next_day(self):
        self.round_var.set(self.round_var.get() + 1)
        self.phase_var.set("day")
        self.refresh_time_label()

    # ------------------------- answer key -----------------------------

    def build_answer_key(self):
        initial_roles = {}
        drunk_player = None

        for player in self.players:
            if not player["actual_role"]:
                continue

            entry = {"actual_role": player["actual_role"]}
            if player["actual_role"] == "Drunk":
                entry["believed_character"] = player["believed_character"]
                drunk_player = player["seat"]
            initial_roles[player["seat"]] = entry

        return {
            "schema_version": 1,
            "game_id": self.game_id_var.get().strip() or "game",
            "player_count": len(self.players),
            "initial_roles": initial_roles,
            "role_changes": self.role_changes,
            "drunk_player": drunk_player,
            "poisoner": {
                "player": self.poisoner_player,
                "targets_by_night": self.poisoner_targets,
            },
            "first_night_information": self.first_night_information,
            "night_actions": self.night_actions,
            "executions": self.executions,
            "execution_causes": self.execution_causes,
            "night_deaths": self.night_deaths,
            "winner": self.winner_var.get(),
        }

    def build_public_record(self):
        return {
            "schema_version": 1,
            "game_id": self.game_id_var.get().strip() or "game",
            "player_seats": [player["seat"] for player in self.players],
            "events": self.events,
        }

    # -------------------------- save/load/export ----------------------

    def save_draft(self):
        path = filedialog.asksaveasfilename(
            title="Save draft",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return

        draft = {
            "game_id": self.game_id_var.get(),
            "current_round": self.round_var.get(),
            "current_phase": self.phase_var.get(),
            "winner": self.winner_var.get(),
            "players": self.players,
            "events": self.events,
            "answer_key": self.build_answer_key(),
        }

        with open(path, "w", encoding="utf-8") as file:
            json.dump(draft, file, ensure_ascii=False, indent=2)

        messagebox.showinfo("Saved", f"Draft saved:\n{path}")

    def load_draft(self):
        path = filedialog.askopenfilename(
            title="Load draft",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as file:
                draft = normalize_numeric_dict_keys(json.load(file))

            self.game_id_var.set(draft.get("game_id", "game"))
            self.round_var.set(draft.get("current_round", 1))
            self.phase_var.set(draft.get("current_phase", "day"))
            self.winner_var.set(draft.get("winner", "good"))
            self.players = draft["players"]
            self.player_count_var.set(len(self.players))
            self.events = draft.get("events", [])

            answer = draft.get("answer_key", {})
            self.role_changes = answer.get("role_changes", [])
            self.first_night_information = answer.get(
                "first_night_information", {}
            )
            self.night_actions = answer.get("night_actions", {})

            poisoner = answer.get("poisoner", {})
            self.poisoner_player = poisoner.get("player")
            self.poisoner_targets = poisoner.get("targets_by_night", {})

            self.executions = answer.get("executions", {})
            self.execution_causes = answer.get("execution_causes", {})
            self.night_deaths = answer.get("night_deaths", {})

            self.refresh_all()
        except (OSError, KeyError, json.JSONDecodeError) as exc:
            messagebox.showerror("Could not load draft", str(exc))

    def export_files(self):
        folder = filedialog.askdirectory(title="Choose export folder")
        if not folder:
            return

        game_id = self.game_id_var.get().strip() or "game"
        safe_id = re.sub(r"[^A-Za-z0-9_]+", "_", game_id)

        public_record = self.build_public_record()
        answer_key = self.build_answer_key()

        public_path = f"{folder}/{safe_id}_public.py"
        answer_path = f"{folder}/{safe_id}_answer_key.py"

        with open(public_path, "w", encoding="utf-8") as file:
            file.write("# Public transcript: safe to give to inference.\n")
            file.write(f"{safe_id}_public = ")
            file.write(pprint.pformat(public_record, sort_dicts=False, width=100))
            file.write("\n")

        with open(answer_path, "w", encoding="utf-8") as file:
            file.write("# Hidden answer key: training/scoring only.\n")
            file.write(f"{safe_id}_answer_key = ")
            file.write(pprint.pformat(answer_key, sort_dicts=False, width=100))
            file.write("\n")

        messagebox.showinfo(
            "Export complete",
            f"Created:\n{public_path}\n{answer_path}\n\n"
            "Give only the public file to the inference model.",
        )

    # ----------------------------- refresh ----------------------------

    def refresh_event_list(self):
        self.event_list.delete(0, "end")
        for event in self.events:
            actor = event["actor"] if event["actor"] is not None else "—"
            target = event["target"] if event["target"] is not None else "—"
            self.event_list.insert(
                "end",
                f"#{event['event_id']} {event['phase']} "
                f"{event['round_number']} | {event['kind']} | "
                f"actor={actor}, target={target} | {event['data']}",
            )

    def refresh_answer_summary(self):
        night_count = sum(len(entries) for entries in self.night_actions.values())
        self.answer_summary.configure(
            text=(
                f"Hidden records: {len(self.first_night_information)} "
                f"first-night entries, {night_count} night entries, "
                f"{len(self.role_changes)} role changes."
            )
        )

    def refresh_time_label(self):
        self.time_label.configure(
            text=f"Current time: {self.phase_var.get().title()} "
                 f"{self.round_var.get()}"
        )

    def refresh_all(self):
        options = self.player_options()
        self.actor_box.configure(values=options)
        self.target_box.configure(values=options)
        self.refresh_time_label()
        self.refresh_event_list()
        self.refresh_answer_summary()
        self.draw_circle()


if __name__ == "__main__":
    BotcRecorder().mainloop()