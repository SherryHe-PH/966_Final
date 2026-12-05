import json
import math
import pprint
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


CHARACTERS = [
    "Washerwoman",
    "Librarian",
    "Investigator",
    "Chef",
    "Empath",
    "Fortune Teller",
    "Undertaker",
    "Monk",
    "Ravenkeeper",
    "Virgin",
    "Slayer",
    "Soldier",
    "Mayor",
    "Butler",
    "Drunk",
    "Recluse",
    "Saint",
    "Poisoner",
    "Spy",
    "Baron",
    "Scarlet Woman",
    "Imp",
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
    "ability_trigger",
    "public_statement",
    "day_summary",
    "game_end",
    "other",
]


def empty_player(seat):
    return {
        "seat": seat,
        "name": f"Player {seat}",
        "actual_role": "",
        "believed_character": "",
        "private_information": [],
        "hidden_notes": "",
    }


class PlayerEditor(tk.Toplevel):
    """Edit one player's hidden answer-key information."""

    def __init__(self, parent, player, on_save):
        super().__init__(parent)
        self.title(f"Edit Player {player['seat']}")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        self.player = player
        self.on_save = on_save

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(4, weight=1)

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

        ttk.Label(frame, text="Believed character (e.g. Drunk)").grid(
            row=2, column=0, sticky="w", pady=4
        )
        self.believed_var = tk.StringVar(value=player["believed_character"])
        ttk.Combobox(
            frame,
            textvariable=self.believed_var,
            values=[""] + CHARACTERS,
            state="readonly",
        ).grid(row=2, column=1, sticky="ew", pady=4)

        ttk.Label(
            frame,
            text=(
                "Private information received (JSON list). "
                "Example shown below."
            ),
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 4))

        self.info_text = tk.Text(frame, width=70, height=12)
        self.info_text.grid(row=4, column=0, columnspan=2, sticky="nsew")
        self.info_text.insert(
            "1.0",
            json.dumps(
                player["private_information"],
                indent=2,
                ensure_ascii=False,
            ),
        )

        ttk.Label(frame, text="Hidden notes").grid(
            row=5, column=0, sticky="nw", pady=(10, 4)
        )
        self.notes_text = tk.Text(frame, width=70, height=4)
        self.notes_text.grid(row=5, column=1, sticky="ew", pady=(10, 4))
        self.notes_text.insert("1.0", player["hidden_notes"])

        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(buttons, text="Save player", command=self.save).pack(
            side="right"
        )

    def save(self):
        try:
            private_information = json.loads(self.info_text.get("1.0", "end"))
            if not isinstance(private_information, list):
                raise ValueError("Private information must be a JSON list.")
        except (json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror("Invalid private information", str(exc), parent=self)
            return

        self.player["name"] = self.name_var.get().strip() or f"Player {self.player['seat']}"
        self.player["actual_role"] = self.role_var.get()
        self.player["believed_character"] = self.believed_var.get()
        self.player["private_information"] = private_information
        self.player["hidden_notes"] = self.notes_text.get("1.0", "end").strip()

        self.on_save()
        self.destroy()


class BotcRecorder(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Blood on the Clocktower — Game Recorder")
        self.geometry("1200x800")
        self.minsize(950, 650)

        self.game_id_var = tk.StringVar(value="game_01")
        self.player_count_var = tk.IntVar(value=12)
        self.round_var = tk.IntVar(value=1)
        self.phase_var = tk.StringVar(value="day")
        self.winner_var = tk.StringVar(value="good")

        self.players = [empty_player(i) for i in range(1, 13)]
        self.events = []

        self._build_ui()
        self.refresh_all()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        toolbar = ttk.Frame(self, padding=(8, 8))
        toolbar.pack(fill="x")

        ttk.Label(toolbar, text="Game ID:").pack(side="left")
        ttk.Entry(
            toolbar, textvariable=self.game_id_var, width=14
        ).pack(side="left", padx=(4, 12))

        ttk.Label(toolbar, text="Players:").pack(side="left")
        ttk.Spinbox(
            toolbar,
            from_=5,
            to=20,
            width=5,
            textvariable=self.player_count_var,
        ).pack(side="left", padx=4)

        ttk.Button(
            toolbar, text="Apply player count", command=self.apply_player_count
        ).pack(side="left", padx=(2, 12))

        ttk.Button(toolbar, text="Save draft", command=self.save_draft).pack(
            side="left", padx=3
        )
        ttk.Button(toolbar, text="Load draft", command=self.load_draft).pack(
            side="left", padx=3
        )
        ttk.Button(toolbar, text="Export Python files", command=self.export_files).pack(
            side="left", padx=3
        )

        main = ttk.Panedwindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Left: seating circle.
        left = ttk.Frame(main, padding=4)
        main.add(left, weight=3)

        ttk.Label(
            left,
            text="Click a seat to edit its hidden role and private information",
        ).pack(anchor="w", pady=(0, 5))

        self.canvas = tk.Canvas(
            left,
            width=650,
            height=650,
            background="#173c2b",
            highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw_circle())

        # Right: phase controls, event composer, and event list.
        right = ttk.Frame(main, padding=6)
        main.add(right, weight=2)

        phase_box = ttk.LabelFrame(right, text="Game time", padding=8)
        phase_box.pack(fill="x")

        self.time_label = ttk.Label(phase_box, text="")
        self.time_label.pack(anchor="w", pady=(0, 5))

        phase_buttons = ttk.Frame(phase_box)
        phase_buttons.pack(fill="x")

        ttk.Button(
            phase_buttons, text="Day", command=lambda: self.set_phase("day")
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            phase_buttons, text="Night", command=lambda: self.set_phase("night")
        ).pack(side="left", padx=4)
        ttk.Button(
            phase_buttons, text="Next day", command=self.next_day
        ).pack(side="left", padx=4)

        end_box = ttk.Frame(phase_box)
        end_box.pack(fill="x", pady=(8, 0))
        ttk.Label(end_box, text="Winner:").pack(side="left")
        ttk.Combobox(
            end_box,
            textvariable=self.winner_var,
            values=["good", "evil"],
            state="readonly",
            width=8,
        ).pack(side="left", padx=4)
        ttk.Button(
            end_box, text="End game", command=self.end_game
        ).pack(side="left", padx=4)

        event_box = ttk.LabelFrame(right, text="Add public event", padding=8)
        event_box.pack(fill="x", pady=(10, 0))
        event_box.columnconfigure(1, weight=1)

        ttk.Label(event_box, text="Type").grid(row=0, column=0, sticky="w", pady=3)
        self.kind_var = tk.StringVar(value="claim")
        ttk.Combobox(
            event_box,
            textvariable=self.kind_var,
            values=EVENT_TYPES,
            state="readonly",
        ).grid(row=0, column=1, sticky="ew", pady=3)

        ttk.Label(event_box, text="Actor").grid(row=1, column=0, sticky="w", pady=3)
        self.actor_var = tk.StringVar(value="")
        self.actor_combo = ttk.Combobox(
            event_box, textvariable=self.actor_var, state="readonly"
        )
        self.actor_combo.grid(row=1, column=1, sticky="ew", pady=3)

        ttk.Label(event_box, text="Target").grid(row=2, column=0, sticky="w", pady=3)
        self.target_var = tk.StringVar(value="")
        self.target_combo = ttk.Combobox(
            event_box, textvariable=self.target_var, state="readonly"
        )
        self.target_combo.grid(row=2, column=1, sticky="ew", pady=3)

        ttk.Label(event_box, text="Data (JSON object)").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 3)
        )
        self.data_text = tk.Text(event_box, height=7, width=40)
        self.data_text.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.data_text.insert("1.0", '{\n  "character": "Chef"\n}')

        ttk.Button(
            event_box, text="Add event", command=self.add_public_event
        ).grid(row=5, column=0, columnspan=2, sticky="e", pady=(8, 0))

        list_box = ttk.LabelFrame(right, text="Recorded public events", padding=6)
        list_box.pack(fill="both", expand=True, pady=(10, 0))

        self.event_list = tk.Listbox(list_box, height=12)
        self.event_list.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            list_box, orient="vertical", command=self.event_list.yview
        )
        scrollbar.pack(side="right", fill="y")
        self.event_list.configure(yscrollcommand=scrollbar.set)

        ttk.Button(
            right, text="Remove selected event", command=self.remove_selected_event
        ).pack(anchor="e", pady=(5, 0))

    # ------------------------------------------------------------------
    # Players / circle
    # ------------------------------------------------------------------

    def apply_player_count(self):
        try:
            count = int(self.player_count_var.get())
            if not 5 <= count <= 20:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid count", "Choose between 5 and 20 players.")
            return

        current = len(self.players)
        if count > current:
            self.players.extend(empty_player(i) for i in range(current + 1, count + 1))
        else:
            self.players = self.players[:count]

        for index, player in enumerate(self.players, start=1):
            player["seat"] = index

        self.refresh_all()

    def draw_circle(self):
        self.canvas.delete("all")
        width = max(self.canvas.winfo_width(), 400)
        height = max(self.canvas.winfo_height(), 400)
        cx, cy = width / 2, height / 2
        radius = min(width, height) * 0.36
        node_radius = max(28, min(42, 190 / max(5, len(self.players))))

        for index, player in enumerate(self.players):
            angle = -math.pi / 2 + (2 * math.pi * index / len(self.players))
            x = cx + radius * math.cos(angle)
            y = cy + radius * math.sin(angle)

            role = player["actual_role"] or "Role not set"
            label = f"{player['seat']}\n{player['name']}\n{role}"
            if player["believed_character"]:
                label += f"\n(thinks: {player['believed_character']})"

            self.canvas.create_oval(
                x - node_radius, y - node_radius,
                x + node_radius, y + node_radius,
                fill="#efe8cc",
                outline="#181818",
                width=2,
                tags=(f"seat_{player['seat']}",),
            )
            self.canvas.create_text(
                x, y,
                text=label,
                width=node_radius * 1.9,
                font=("TkDefaultFont", 8),
                tags=(f"seat_{player['seat']}",),
            )
            self.canvas.tag_bind(
                f"seat_{player['seat']}",
                "<Button-1>",
                lambda event, p=player: self.edit_player(p),
            )

    def edit_player(self, player):
        PlayerEditor(self, player, self.refresh_all)

    # ------------------------------------------------------------------
    # Day/night controls and public events
    # ------------------------------------------------------------------

    def set_phase(self, phase):
        self.phase_var.set(phase)
        self.refresh_time_label()

    def next_day(self):
        self.round_var.set(self.round_var.get() + 1)
        self.phase_var.set("day")
        self.refresh_time_label()

    def refresh_time_label(self):
        self.time_label.configure(
            text=f"Current time: {self.phase_var.get().title()} "
                 f"{self.round_var.get()}"
        )

    def _seat_from_selection(self, value):
        if not value or value == "—":
            return None
        return int(value.split(" — ", 1)[0])

    def add_public_event(self):
        try:
            data = json.loads(self.data_text.get("1.0", "end").strip() or "{}")
            if not isinstance(data, dict):
                raise ValueError("Event data must be a JSON object.")
        except (json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror("Invalid event data", str(exc))
            return

        actor = self._seat_from_selection(self.actor_var.get())
        target = self._seat_from_selection(self.target_var.get())

        event = {
            "event_id": len(self.events),
            "round_number": self.round_var.get(),
            "phase": self.phase_var.get(),
            "kind": self.kind_var.get(),
            "actor": actor,
            "target": target,
            "data": data,
        }
        self.events.append(event)

        # Reset the data editor to a blank JSON object for the next event.
        self.data_text.delete("1.0", "end")
        self.data_text.insert("1.0", "{}")
        self.refresh_event_list()

    def end_game(self):
        event = {
            "event_id": len(self.events),
            "round_number": self.round_var.get(),
            "phase": self.phase_var.get(),
            "kind": "game_end",
            "actor": None,
            "target": None,
            "data": {"winner": self.winner_var.get()},
        }
        self.events.append(event)
        self.refresh_event_list()
        messagebox.showinfo(
            "Game ended",
            f"Added game_end event. Winner: {self.winner_var.get()}",
        )

    def remove_selected_event(self):
        selected = self.event_list.curselection()
        if not selected:
            return

        del self.events[selected[0]]

        # Reassign contiguous IDs after deletion.
        for event_id, event in enumerate(self.events):
            event["event_id"] = event_id

        self.refresh_event_list()

    # ------------------------------------------------------------------
    # Save/load draft
    # ------------------------------------------------------------------

    def current_project(self):
        return {
            "schema_version": 1,
            "game_id": self.game_id_var.get().strip() or "game",
            "current_round": self.round_var.get(),
            "current_phase": self.phase_var.get(),
            "players": self.players,
            "events": self.events,
            "winner": self.winner_var.get(),
        }

    def save_draft(self):
        path = filedialog.asksaveasfilename(
            title="Save recorder draft",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return

        with open(path, "w", encoding="utf-8") as file:
            json.dump(self.current_project(), file, indent=2, ensure_ascii=False)

        messagebox.showinfo("Saved", f"Draft saved to:\n{path}")

    def load_draft(self):
        path = filedialog.askopenfilename(
            title="Load recorder draft",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as file:
                project = json.load(file)

            self.game_id_var.set(project.get("game_id", "game"))
            self.players = project["players"]
            self.events = project.get("events", [])
            self.round_var.set(project.get("current_round", 1))
            self.phase_var.set(project.get("current_phase", "day"))
            self.winner_var.set(project.get("winner", "good"))
            self.player_count_var.set(len(self.players))
            self.refresh_all()
        except (OSError, KeyError, json.JSONDecodeError) as exc:
            messagebox.showerror("Could not load draft", str(exc))

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_files(self):
        game_id = self.game_id_var.get().strip() or "game"
        safe_id = re.sub(r"[^A-Za-z0-9_]+", "_", game_id)
        folder = filedialog.askdirectory(title="Choose export folder")
        if not folder:
            return

        public_record = {
            "schema_version": 1,
            "game_id": game_id,
            "player_seats": [p["seat"] for p in self.players],
            "events": self.events,
        }

        answer_key = {
            "schema_version": 1,
            "game_id": game_id,
            "player_count": len(self.players),
            "players": self.players,
            "winner": self.winner_var.get(),
        }

        public_path = f"{folder}/{safe_id}_public.py"
        answer_path = f"{folder}/{safe_id}_answer_key.py"

        with open(public_path, "w", encoding="utf-8") as file:
            file.write("# Public transcript. Safe to provide to inference.\n")
            file.write("game_public = ")
            file.write(pprint.pformat(public_record, sort_dicts=False, width=100))
            file.write("\n")

        with open(answer_path, "w", encoding="utf-8") as file:
            file.write("# Hidden answer key. Use only for training/scoring.\n")
            file.write("game_answer_key = ")
            file.write(pprint.pformat(answer_key, sort_dicts=False, width=100))
            file.write("\n")

        messagebox.showinfo(
            "Export complete",
            f"Created:\n{public_path}\n{answer_path}\n\n"
            "Keep the answer-key file separate from inference input.",
        )

    # ------------------------------------------------------------------
    # Refresh helpers
    # ------------------------------------------------------------------

    def refresh_event_list(self):
        self.event_list.delete(0, "end")
        for event in self.events:
            actor = event["actor"] if event["actor"] is not None else "—"
            target = event["target"] if event["target"] is not None else "—"
            self.event_list.insert(
                "end",
                f"#{event['event_id']} "
                f"{event['phase']} {event['round_number']} | "
                f"{event['kind']} | actor={actor}, target={target} | "
                f"{event['data']}",
            )

    def refresh_all(self):
        seat_values = [""] + [
            f"{p['seat']} — {p['name']}" for p in self.players
        ]
        self.actor_combo.configure(values=seat_values)
        self.target_combo.configure(values=seat_values)
        self.draw_circle()
        self.refresh_time_label()
        self.refresh_event_list()


if __name__ == "__main__":
    BotcRecorder().mainloop()


