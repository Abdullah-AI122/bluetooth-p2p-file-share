"""
Popup window (modal):

    RenameDialog      change the name other users see (and optionally the PC name)

While a modal is open, the main window cannot be clicked (grab_set).
"""

import tkinter as tk
from tkinter import messagebox, ttk

from . import radio, storage
from .theme import Colors as C, Fonts as F, Icons, dark_title_bar, px
from .widgets import Button, Checkbox, caption, label, run_in_background

class Modal(tk.Toplevel):
    """Base class: a dark window centered on its parent, with a title and a button bar."""

    def __init__(self, parent: tk.Misc, title: str, subtitle: str, width: int, height: int):
        super().__init__(parent)
        self.withdraw()  # stay hidden until fully built and centered
        self.title(title)
        self.configure(bg=C.BG)
        self.resizable(False, False)
        self.transient(parent)

        footer = tk.Frame(self, bg=C.CARD, padx=px(20), pady=px(12))
        footer.pack(side="bottom", fill="x")
        tk.Frame(self, bg=C.BORDER, height=1).pack(side="bottom", fill="x")
        self.footer = footer

        content = tk.Frame(self, bg=C.BG, padx=px(24), pady=px(20))
        content.pack(fill="both", expand=True)
        label(content, title, font=F.TITLE).pack(anchor="w")
        label(content, subtitle, font=F.BODY, fg=C.MUTED, wraplength=width - px(60),
              justify="left").pack(anchor="w", pady=(px(4), px(16)))
        self.body = tk.Frame(content, bg=C.BG)
        self.body.pack(fill="both", expand=True)

        # Center on the parent window
        parent.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())

    def show(self) -> None:
        self.deiconify()
        dark_title_bar(self)
        self.grab_set()   # block the main window while open
        self.focus_set()

    def add_button(self, text: str, icon: str, command, kind: str = "secondary") -> Button:
        button = Button(self.footer, text, icon, command, kind=kind, pad=(18, 8))
        button.pack(side="right", padx=(px(8), 0))
        return button

    def close(self) -> None:
        self.grab_release()
        self.destroy()


# ======================================================================= Rename

class RenameDialog(Modal):
    """Change the device name used in P2P Share, and optionally the Windows PC name."""

    MAX_LENGTH = 30

    def __init__(self, parent, on_saved, log):
        super().__init__(parent, "Rename this PC",
                         "Other people see this name when you share or receive files.",
                         px(520), px(420))
        self.on_saved = on_saved
        self.log = log

        caption(self.body, "Device name").pack(anchor="w", pady=(0, px(6)))
        self.name = tk.StringVar(value=storage.device_name())
        entry = ttk.Entry(self.body, textvariable=self.name, font=("Segoe UI", 12))
        entry.pack(fill="x")
        self.error = label(self.body, "", font=F.SMALL, fg=C.DANGER)
        self.error.pack(anchor="w", pady=(px(4), 0))

        self.rename_windows = tk.BooleanVar(value=False)
        Checkbox(self.body, "Also rename this PC in Windows", self.rename_windows).pack(anchor="w", pady=(px(8), 0))
        label(self.body, "This also changes the Bluetooth name nearby devices see. Windows asks for "
                         "administrator permission, and the new name is used after a restart. "
                         "Use only letters, numbers and hyphens (max 15).",
              font=F.SMALL, fg=C.MUTED, wraplength=px(440), justify="left").pack(anchor="w", padx=(px(30), 0))

        self.add_button("Cancel", "", self.close)
        self.save_button = self.add_button("Save", Icons.CHECK, self._save, kind="primary")
        self.bind("<Return>", lambda _e: self._save())
        self.show()
        entry.focus_set()
        entry.select_range(0, "end")

    def _save(self) -> None:
        name = self.name.get().strip()
        if not name or len(name) > self.MAX_LENGTH:
            self.error.config(text=f"Enter a name of 1 to {self.MAX_LENGTH} characters.")
            return
        if self.rename_windows.get() and not storage.is_valid_windows_name(name):
            self.error.config(text="For the Windows name use only letters, numbers and hyphens, max 15.")
            return

        storage.save_setting("device_name", name)
        self.log(f"Device name changed to '{name}'.", "success")
        self.on_saved(name)

        if not self.rename_windows.get():
            self.close()
            return

        self.save_button.set(text="Waiting for permission...")
        self.save_button.set_enabled(False)
        run_in_background(self, lambda: radio.rename_windows_pc(name), self._on_windows_rename_done)

    def _on_windows_rename_done(self, result: str) -> None:
        if result == "ok":
            self.log("Windows PC renamed. Restart the PC to finish.", "success")
            messagebox.showinfo("Restart needed", "The PC was renamed.\n\nRestart your PC to finish. "
                                "After the restart, nearby devices see the new Bluetooth name.", parent=self)
        elif result == "cancelled":
            self.log("Windows rename cancelled: administrator permission was not given.", "error")
        else:
            self.log("Windows could not rename the PC. The name in P2P Share was still changed.", "error")
        self.close()
