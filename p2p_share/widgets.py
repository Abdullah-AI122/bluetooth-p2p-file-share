"""
Reusable building blocks for the modern-looking window.

Plain Tk buttons cannot be styled much on Windows, so Button below is a
small frame with an icon and a text label that reacts to hover and click.
"""

import queue
import threading
import tkinter as tk
from tkinter import ttk

from .theme import Colors as C, Fonts as F, Icons, px


def run_in_background(widget: tk.Misc, work, on_done) -> None:
    """
    Run work() in a background thread, then call on_done(result) on the
    main thread (Tkinter may only be used from the main thread).
    """
    results: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: results.put(work()), daemon=True).start()

    def check():
        try:
            result = results.get_nowait()
        except queue.Empty:
            widget.after(100, check)
            return
        if widget.winfo_exists():
            on_done(result)

    widget.after(100, check)


def label(parent, text="", font=F.BODY, fg=C.TEXT, **options) -> tk.Label:
    """A label that takes its background color from its parent."""
    return tk.Label(parent, text=text, font=font, fg=fg, bg=parent["bg"], **options)


def caption(parent, text: str) -> tk.Label:
    """Small upper-case section label, e.g. 'CONNECTION'."""
    return label(parent, text.upper(), font=F.CAPTION, fg=C.MUTED)


# ======================================================================= Card

class Card(tk.Frame):
    """A rounded-looking panel with an optional title. Put children in .body."""

    def __init__(self, parent, title: str = "", subtitle: str = "", **options):
        super().__init__(parent, bg=C.CARD, highlightthickness=1,
                         highlightbackground=C.BORDER, padx=px(20), pady=px(18), **options)
        if title:
            label(self, title, font=F.HEADING).pack(anchor="w")
        if subtitle:
            label(self, subtitle, font=F.SMALL, fg=C.MUTED).pack(anchor="w", pady=(px(2), 0))

        self.body = tk.Frame(self, bg=C.CARD)
        self.body.pack(fill="both", expand=True, pady=(px(14) if title else 0, 0))


# ======================================================================= Button

class Button(tk.Frame):
    """
    A flat button with an optional icon.

    kind: "primary" (blue), "danger" (red), "secondary" (grey),
          "nav" (sidebar menu item), "segment" (part of a SegmentedControl)
    """

    # kind -> (normal background, hover background, text color)
    STYLES = {
        "primary": (C.ACCENT, C.ACCENT_HOVER, C.WHITE),
        "danger": (C.DANGER, C.DANGER_HOVER, C.WHITE),
        "secondary": (C.SURFACE, C.SURFACE_HOVER, C.TEXT),
        "nav": (C.SIDEBAR, C.SURFACE, C.MUTED),
        "segment": (C.INPUT, C.SURFACE, C.MUTED),
    }
    # kind -> (background, text color) when selected
    SELECTED = {
        "nav": (C.SURFACE, C.TEXT),
        "segment": (C.ACCENT, C.WHITE),
    }

    def __init__(self, parent, text: str = "", icon: str = "", command=None,
                 kind: str = "secondary", pad=(16, 9), anchor: str = "center"):
        super().__init__(parent, cursor="hand2", padx=px(pad[0]), pady=px(pad[1]))
        self.command = command
        self.kind = kind
        self.enabled = True
        self.selected = False
        self._hover = False

        inner = tk.Frame(self)  # keeps icon + text together (centered or left)
        inner.pack(anchor=anchor, expand=True)
        self._icon = tk.Label(inner, font=F.ICON)
        self._text = tk.Label(inner, font=F.BUTTON)
        self._parts = (self, inner, self._icon, self._text)

        for widget in self._parts:
            widget.bind("<Enter>", lambda _e: self._set_hover(True))
            widget.bind("<Leave>", lambda _e: self._set_hover(False))
            widget.bind("<ButtonRelease-1>", self._on_click)

        self.set(text=text, icon=icon)

    # -- public API ---------------------------------------------------
    def set(self, text: str | None = None, icon: str | None = None, kind: str | None = None) -> None:
        """Change the text, icon and/or style of the button."""
        if text is not None:
            self._text.config(text=text)
        if icon is not None:
            self._icon.config(text=icon)
        if kind is not None:
            self.kind = kind

        # Show only the parts that have content: icon, then text.
        has_icon, has_text = bool(self._icon["text"]), bool(self._text["text"])
        self._icon.pack_forget()
        self._text.pack_forget()
        if has_icon:
            self._icon.pack(side="left", padx=(0, px(8)) if has_text else 0)
        if has_text:
            self._text.pack(side="left")
        self._paint()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.config(cursor="hand2" if enabled else "arrow")
        self._paint()

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self._paint()

    # -- internals ----------------------------------------------------
    def _set_hover(self, hover: bool) -> None:
        self._hover = hover
        self._paint()

    def _on_click(self, _event) -> None:
        if self.enabled and self.command:
            self.command()

    def _paint(self) -> None:
        background, hover_background, foreground = self.STYLES[self.kind]
        icon_color = foreground

        if self.selected and self.kind in self.SELECTED:
            background, foreground = self.SELECTED[self.kind]
            icon_color = C.ACCENT if self.kind == "nav" else foreground
        elif not self.enabled:
            foreground = icon_color = C.DISABLED
            if self.kind in ("primary", "danger"):
                background = C.SURFACE  # a grey button clearly looks unclickable
        elif self._hover:
            background = hover_background

        for widget in self._parts:
            widget.config(bg=background)
        self._text.config(fg=foreground)
        self._icon.config(fg=icon_color)


# ======================================================================= SegmentedControl

class SegmentedControl(tk.Frame):
    """A row of buttons where exactly one is selected (like radio buttons)."""

    def __init__(self, parent, variable: tk.StringVar, options: list[tuple[str, str, str]], command=None):
        """options: list of (value, text, icon)."""
        super().__init__(parent, bg=C.INPUT, padx=px(3), pady=px(3))
        self.variable = variable
        self.command = command
        self.buttons: dict[str, Button] = {}

        for column, (value, text, icon) in enumerate(options):
            button = Button(self, text, icon, kind="segment", pad=(4, 6),
                            command=lambda v=value: self._choose(v))
            button.grid(row=0, column=column, sticky="ew")
            self.columnconfigure(column, weight=1, uniform="segment")
            self.buttons[value] = button
        self._refresh()

    def set_enabled(self, enabled: bool) -> None:
        for button in self.buttons.values():
            button.set_enabled(enabled)

    def select(self, value: str) -> None:
        """Select an option from code (does not call the command)."""
        self.variable.set(value)
        self._refresh()

    def _choose(self, value: str) -> None:
        if self.variable.get() != value:
            self.variable.set(value)
            self._refresh()
            if self.command:
                self.command()

    def _refresh(self) -> None:
        for value, button in self.buttons.items():
            button.set_selected(value == self.variable.get())


# ======================================================================= Checkbox

class Checkbox(tk.Frame):
    """A dark-theme checkbox with a real check mark, bound to a BooleanVar."""

    UNCHECKED = ""   # Segoe MDL2 "Checkbox"
    CHECKED = ""     # Segoe MDL2 "CheckboxCompositeReversed" (filled + check)

    def __init__(self, parent, text: str, variable: tk.BooleanVar, command=None):
        super().__init__(parent, bg=parent["bg"], cursor="hand2", pady=px(3))
        self.variable = variable
        self.command = command

        self._box = tk.Label(self, font=("Segoe MDL2 Assets", 13), bg=self["bg"])
        self._box.pack(side="left")
        self._text = tk.Label(self, text=text, font=F.BODY, fg=C.TEXT, bg=self["bg"])
        self._text.pack(side="left", padx=(px(8), 0))

        for widget in (self, self._box, self._text):
            widget.bind("<ButtonRelease-1>", self._toggle)
        variable.trace_add("write", lambda *_: self._paint())
        self._paint()

    def _toggle(self, _event) -> None:
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()

    def _paint(self) -> None:
        checked = self.variable.get()
        self._box.config(text=self.CHECKED if checked else self.UNCHECKED,
                         fg=C.ACCENT if checked else C.MUTED)


# ======================================================================= StatusBadge

class StatusBadge(tk.Frame):
    """
    A colored dot with a title and a hint, e.g.

        (o) Bluetooth is off
            Click to turn it on

    It is clickable only when show() gets clickable=True.
    """

    def __init__(self, parent, command=None):
        super().__init__(parent, bg=C.INPUT, highlightthickness=1, highlightbackground=C.BORDER,
                         padx=px(12), pady=px(9))
        self.command = command
        self.clickable = False

        self._dot = tk.Label(self, text="●", font=("Segoe UI", 12), bg=C.INPUT)
        self._dot.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, px(10)))
        self._title = tk.Label(self, font=F.BUTTON, bg=C.INPUT, fg=C.TEXT, anchor="w")
        self._title.grid(row=0, column=1, sticky="w")
        self._hint = tk.Label(self, font=F.SMALL, bg=C.INPUT, fg=C.MUTED, anchor="w",
                              justify="left", wraplength=px(170))
        self._hint.grid(row=1, column=1, sticky="w")

        for widget in (self, self._dot, self._title, self._hint):
            widget.bind("<Enter>", lambda _e: self._highlight(True))
            widget.bind("<Leave>", lambda _e: self._highlight(False))
            widget.bind("<ButtonRelease-1>", self._on_click)

    def show(self, title: str, hint: str, color: str, clickable: bool = False) -> None:
        self._dot.config(fg=color)
        self._title.config(text=title)
        self._hint.config(text=hint, fg=C.ACCENT if clickable else C.MUTED)
        self.clickable = clickable
        self.config(cursor="hand2" if clickable else "arrow")

    def _highlight(self, on: bool) -> None:
        self.config(highlightbackground=C.ACCENT if on and self.clickable else C.BORDER)

    def _on_click(self, _event) -> None:
        if self.clickable and self.command:
            self.command()


# ======================================================================= CodeDisplay

class CodeDisplay(tk.Frame):
    """Shows a sharing code like 'K7P-2QX' as big separate character boxes."""

    def __init__(self, parent, length: int = 6):
        super().__init__(parent, bg=parent["bg"])
        self.boxes = []
        for i in range(length):
            if i == length // 2:
                label(self, "-", font=F.CODE, fg=C.MUTED).pack(side="left", padx=px(2))
            box = tk.Label(self, font=F.CODE, width=2, bg=C.INPUT, fg=C.SUCCESS,
                           highlightthickness=1, highlightbackground=C.BORDER, pady=px(4))
            box.pack(side="left", padx=px(2))
            self.boxes.append(box)
        self.set_code(None)

    def set_code(self, code: str | None) -> None:
        chars = code.replace("-", "") if code else ""
        for i, box in enumerate(self.boxes):
            if i < len(chars):
                box.config(text=chars[i], fg=C.SUCCESS)
            else:
                box.config(text="•", fg=C.DISABLED)  # bullet as placeholder


# ======================================================================= FileDropArea

class FilePicker(tk.Frame):
    """A big clickable area showing the chosen file (or a hint to pick one)."""

    def __init__(self, parent, command):
        super().__init__(parent, bg=C.INPUT, highlightthickness=1, highlightbackground=C.BORDER,
                         cursor="hand2", pady=px(18), padx=px(16))
        self.command = command
        self.enabled = True

        self._icon = label(self, Icons.FILE, font=F.ICON_LARGE, fg=C.ACCENT)
        self._icon.pack()
        self._name = label(self, "Click to choose a file", font=F.HEADING, wraplength=px(260))
        self._name.pack(pady=(px(10), 0))
        self._details = label(self, "Any file type, any size", font=F.SMALL, fg=C.MUTED)
        self._details.pack(pady=(px(2), 0))

        for widget in (self, self._icon, self._name, self._details):
            widget.bind("<Enter>", lambda _e: self._highlight(True))
            widget.bind("<Leave>", lambda _e: self._highlight(False))
            widget.bind("<ButtonRelease-1>", lambda _e: self.enabled and self.command())

    def show_file(self, name: str, details: str) -> None:
        self._name.config(text=name)
        self._details.config(text=details)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.config(cursor="hand2" if enabled else "arrow")
        self._icon.config(fg=C.ACCENT if enabled else C.DISABLED)

    def _highlight(self, on: bool) -> None:
        self.config(highlightbackground=C.ACCENT if on and self.enabled else C.BORDER)


# ======================================================================= ScrollFrame

class ScrollFrame(tk.Frame):
    """A vertically scrollable area. Put rows in .inner; clear() removes them."""

    def __init__(self, parent, bg: str = C.INPUT, height: int = 120):
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=C.BORDER)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, borderwidth=0, height=height)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                  style="Dark.Vertical.TScrollbar")
        self.canvas.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self.canvas, bg=bg)
        window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        # Keep the scroll area as big as the content, and the content as wide as the view.
        self.inner.bind("<Configure>", lambda _e: self.canvas.config(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))

        # Mouse wheel scrolls this list while the pointer is over it.
        self.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_wheel(self, event) -> None:
        if self.inner.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def clear(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self.canvas.yview_moveto(0)

    def show_message(self, icon: str, text: str) -> None:
        """Empty-list placeholder, e.g. 'No files yet'."""
        self.clear()
        box = tk.Frame(self.inner, bg=self.inner["bg"], pady=px(22))
        box.pack(fill="x")
        label(box, icon, font=("Segoe MDL2 Assets", 20), fg=C.DISABLED).pack()
        label(box, text, font=F.SMALL, fg=C.MUTED, wraplength=px(420)).pack(pady=(px(6), 0))


# ======================================================================= LogView

class LogView(tk.Frame):
    """Read-only, scrollable, color-coded activity log."""

    def __init__(self, parent, height: int = 8):
        super().__init__(parent, bg=C.INPUT, highlightthickness=1, highlightbackground=C.BORDER)
        self.text = tk.Text(self, height=height, wrap="word", state="disabled", font=F.LOG,
                            bg=C.INPUT, fg=C.TEXT, relief="flat", borderwidth=0,
                            padx=px(10), pady=px(8), highlightthickness=0, cursor="arrow")
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview,
                                  style="Dark.Vertical.TScrollbar")
        self.text.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.text.tag_config("time", foreground=C.DISABLED)
        self.text.tag_config("success", foreground=C.SUCCESS)
        self.text.tag_config("error", foreground=C.DANGER)

    def add(self, time_stamp: str, message: str, level: str = "") -> None:
        self.text.config(state="normal")
        self.text.insert("end", f"{time_stamp}  ", "time")
        self.text.insert("end", f"{message}\n", level)
        self.text.see("end")
        self.text.config(state="disabled")
