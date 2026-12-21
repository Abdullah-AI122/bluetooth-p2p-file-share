"""
The lists shown in the bottom card of the main window:

    ReceiversPanel      (sender) who connected, their progress, and the seeders
    ReceivedFilesPanel  (receiver) every file received, with its seeders
"""

import os
import subprocess
import tkinter as tk
from pathlib import Path

from .theme import Colors as C, Fonts as F, Icons, px
from .utils import format_size
from .widgets import Button, ScrollFrame, label

# status -> (text, color)
PEER_STATUS = {
    "connecting": ("Connecting...", C.MUTED),
    "rejected": ("Wrong code", C.DANGER),
    "downloading": ("Downloading", C.ACCENT),
    "seeding": ("Seeder", C.SUCCESS),
    "failed": ("Failed", C.DANGER),
}


def _row(parent) -> tk.Frame:
    """A list row with a thin line under it."""
    row = tk.Frame(parent, bg=C.INPUT, padx=px(12), pady=px(8))
    row.pack(fill="x")
    tk.Frame(parent, bg=C.BORDER, height=1).pack(fill="x")
    return row


def _avatar(parent, name: str) -> tk.Label:
    """A round-ish badge with the first letter of a name."""
    return tk.Label(parent, text=(name[:1] or "?").upper(), font=F.HEADING, width=2,
                    bg=C.SURFACE, fg=C.ACCENT)


# ======================================================================= sender side

class ReceiversPanel(tk.Frame):
    """Live list of receivers for the file being shared, plus who are seeders."""

    def __init__(self, parent):
        super().__init__(parent, bg=C.CARD)
        self.seeders_label = label(self, "", font=F.SMALL, fg=C.MUTED, wraplength=px(620), justify="left")
        self.seeders_label.pack(anchor="w", pady=(0, px(6)))
        self.list = ScrollFrame(self, height=px(110))
        self.list.pack(fill="both", expand=True)

        self.my_name = ""
        self.peers: dict[int, dict] = {}       # peer id -> latest state
        self.rows: dict[int, dict] = {}        # peer id -> widgets of its row
        self.reset(None, "")

    @property
    def count(self) -> int:
        return len(self.peers)

    def reset(self, file_name: str | None, my_name: str) -> None:
        """Start a new sharing session (or show the idle message)."""
        self.my_name = my_name
        self.peers.clear()
        self.rows.clear()
        if file_name:
            self.list.show_message(Icons.PEOPLE, "No one has connected yet. Give the sharing code to the receiver.")
        else:
            self.list.show_message(Icons.PEOPLE, "Start sharing a file to see who downloads it here.")
        self._update_seeders()

    def update_peer(self, peer: dict) -> None:
        first = not self.peers
        self.peers[peer["id"]] = peer
        if first:
            self.list.clear()  # remove the "no one yet" message
        if peer["id"] not in self.rows:
            self.rows[peer["id"]] = self._create_row(peer)
        self._fill_row(self.rows[peer["id"]], peer)
        self._update_seeders()

    def _create_row(self, peer: dict) -> dict:
        row = _row(self.list.inner)
        avatar = _avatar(row, peer["name"])
        avatar.pack(side="left")
        texts = tk.Frame(row, bg=C.INPUT)
        texts.pack(side="left", padx=(px(10), 0))
        name = label(texts, "", font=F.BUTTON)
        name.pack(anchor="w")
        label(texts, peer["address"], font=F.SMALL, fg=C.MUTED).pack(anchor="w")
        status = label(row, "", font=F.BUTTON)
        status.pack(side="right")
        return {"avatar": avatar, "name": name, "status": status}

    def _fill_row(self, widgets: dict, peer: dict) -> None:
        text, color = PEER_STATUS.get(peer["status"], (peer["status"], C.MUTED))
        if peer["status"] == "downloading":
            text = f"Downloading  {peer['percent']}%"
        elif peer["status"] == "seeding":
            text = "✓  Seeder (has the file)"
        widgets["name"].config(text=peer["name"])
        widgets["avatar"].config(text=(peer["name"][:1] or "?").upper())
        widgets["status"].config(text=text, fg=color)

    def _update_seeders(self) -> None:
        seeders = [f"{self.my_name} (you)"] if self.my_name else []
        seeders += [p["name"] for p in self.peers.values() if p["status"] == "seeding"]
        if seeders:
            self.seeders_label.config(text=f"Seeders (have the full file): {', '.join(seeders)}")
        else:
            self.seeders_label.config(text="Seeders appear here: everyone who has the full file.")


# ======================================================================= receiver side

class ReceivedFilesPanel(tk.Frame):
    """History of received files with Open / Show in folder / Share again."""

    def __init__(self, parent, on_share, on_remove):
        super().__init__(parent, bg=C.CARD)
        self.on_share = on_share      # on_share(path): share this file to others
        self.on_remove = on_remove    # on_remove(path): forget it in the list
        self.list = ScrollFrame(self, height=px(130))
        self.list.pack(fill="both", expand=True)
        self.count = 0

    def show(self, history: list[dict]) -> None:
        self.count = len(history)
        if not history:
            self.list.show_message(Icons.DOWNLOAD, "Files you receive appear here, with who else has them.")
            return
        self.list.clear()
        for record in history:
            self._file_row(record)

    def _file_row(self, record: dict) -> None:
        path = Path(record["path"])
        exists = path.exists()
        row = _row(self.list.inner)

        label(row, Icons.FILE, font=("Segoe MDL2 Assets", 16), fg=C.ACCENT if exists else C.DISABLED,
              width=2).pack(side="left", anchor="n")
        texts = tk.Frame(row, bg=C.INPUT)
        texts.pack(side="left", padx=(px(10), 0), fill="x", expand=True)
        label(texts, record["name"] + ("" if exists else "   (moved or deleted)"), font=F.BUTTON,
              fg=C.TEXT if exists else C.MUTED).pack(anchor="w")
        label(texts, f"{format_size(record['size'])}  -  from {record['sender']}  -  {record['received_at']}",
              font=F.SMALL, fg=C.MUTED).pack(anchor="w")
        label(texts, "Seeders: " + ", ".join(record.get("seeders", [])), font=F.SMALL, fg=C.SUCCESS,
              wraplength=px(330), justify="left").pack(anchor="w")

        buttons = tk.Frame(row, bg=C.INPUT)
        buttons.pack(side="right")
        Button(buttons, "", Icons.CANCEL, lambda: self.on_remove(str(path)), pad=(8, 5)).pack(side="right")
        if exists:
            Button(buttons, "Share", Icons.SHARE, lambda: self.on_share(path), pad=(10, 5)).pack(
                side="right", padx=(0, px(4)))
            Button(buttons, "", Icons.FOLDER, lambda: _show_in_folder(path), pad=(8, 5)).pack(
                side="right", padx=(0, px(4)))
            Button(buttons, "Open", Icons.OPEN, lambda: os.startfile(path), pad=(10, 5)).pack(
                side="right", padx=(0, px(4)))


def _show_in_folder(path: Path) -> None:
    """Open Explorer with the file selected."""
    subprocess.Popen(["explorer", "/select,", str(path)])
