"""Small helpers shared by the sender, the receiver and the GUI."""

import hashlib
import queue
import secrets
import threading
from pathlib import Path

# Letters and digits that are easy to read aloud (no 0/O, 1/I/L).
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# ---------------------------------------------------------------- sharing code

def generate_sharing_code() -> str:
    """Create a random code such as 'K7P-2QX' for one sharing session."""
    chars = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
    return f"{chars[:3]}-{chars[3:]}"


def normalize_code(code: str) -> str:
    """Make user input comparable: 'k7p 2qx' -> 'K7P2QX'."""
    return "".join(ch for ch in code.upper() if ch.isalnum())


# ---------------------------------------------------------------- files

def sha256_of_file(path: Path) -> str:
    """Return the SHA-256 hash of a file as a hex string."""
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unique_path(folder: Path, file_name: str) -> Path:
    """Return folder/file_name, or 'name (1).ext', 'name (2).ext'... if taken."""
    candidate = folder / file_name
    stem, suffix = candidate.stem, candidate.suffix
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stem} ({counter}){suffix}"
        counter += 1
    return candidate


def format_size(num_bytes: float) -> str:
    """Human readable size: 1536 -> '1.5 KB'."""
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"


# ---------------------------------------------------------------- background work

class BackgroundTask:
    """
    Base class for work that runs in its own thread (sending / receiving).

    Tkinter must only be touched from the main thread, so a task never
    updates the GUI directly. Instead it puts events into a queue, and the
    GUI reads that queue regularly. Events are tuples:

        ("log", "some text")
        ("progress", (bytes_done, bytes_total))
        ("finished", (success: bool, "message"))
    """

    def __init__(self, events: queue.Queue):
        self.events = events
        self._stop_requested = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_requested.set()

    @property
    def stopped(self) -> bool:
        return self._stop_requested.is_set()

    def _run(self) -> None:
        raise NotImplementedError

    # Helpers for subclasses
    def log(self, message: str) -> None:
        self.events.put(("log", message))

    def progress(self, done: int, total: int) -> None:
        self.events.put(("progress", (done, total)))

    def finish(self, success: bool, message: str) -> None:
        self.events.put(("finished", (success, message)))
