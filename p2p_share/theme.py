"""
The look of the app: colors, fonts, icons and ttk widget styles.

Change a value here and the whole app follows.
"""

import ctypes
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk


class Colors:
    BG = "#0f1218"            # window background
    SIDEBAR = "#161a22"
    CARD = "#1b2029"
    SURFACE = "#252b37"       # buttons, selected items
    SURFACE_HOVER = "#2e3542"
    INPUT = "#11151c"         # text fields
    BORDER = "#2a313e"

    TEXT = "#e8ebf1"
    MUTED = "#8a93a6"
    DISABLED = "#555d6e"

    ACCENT = "#4c8dff"        # main blue
    ACCENT_HOVER = "#6aa0ff"
    SUCCESS = "#3ccf8e"
    DANGER = "#f06060"
    DANGER_HOVER = "#f47c7c"
    WHITE = "#ffffff"


class Fonts:
    TITLE = ("Segoe UI Semibold", 18)
    HEADING = ("Segoe UI Semibold", 12)
    BODY = ("Segoe UI", 10)
    BUTTON = ("Segoe UI Semibold", 10)
    SMALL = ("Segoe UI", 9)
    CAPTION = ("Segoe UI Semibold", 8)
    CODE = ("Consolas", 20, "bold")
    CODE_INPUT = ("Consolas", 16)
    LOG = ("Consolas", 9)
    ICON = ("Segoe MDL2 Assets", 11)
    ICON_LARGE = ("Segoe MDL2 Assets", 26)


class Icons:
    """Glyphs from the 'Segoe MDL2 Assets' font that ships with Windows 10/11."""
    SEND = ""
    DOWNLOAD = ""
    BLUETOOTH = ""
    WIFI = ""
    COPY = ""
    REFRESH = ""
    FOLDER = ""
    FILE = ""
    STOP = ""
    CHECK = ""
    ADD = ""
    EDIT = ""
    OPEN = ""
    SHARE = ""
    INFO = ""
    LAPTOP = ""
    PHONE = ""
    HEADPHONE = ""
    DEVICE = ""
    PEOPLE = ""
    HISTORY = ""
    LIST = ""
    CHAT = ""
    SHIELD =""
    NEXT = ""
    BACK = ""
    CANCEL = ""


# ------------------------------------------------------------------ DPI scaling

_scale = 1.0


def enable_high_dpi() -> None:
    """Tell Windows we handle DPI ourselves, so text is sharp instead of blurry."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def px(value: float) -> int:
    """Convert a size designed at 100% Windows scaling to real pixels."""
    return int(round(value * _scale))


# ------------------------------------------------------------------ window icon

def icon_path() -> Path:
    """assets/icon.ico, both when running from source and inside a built .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "icon.ico"


def load_logo(size: int) -> tk.PhotoImage | None:
    """The icon as an image of about `size` pixels, for use inside the window."""
    png = icon_path().with_suffix(".png")  # 256 x 256
    if not png.exists():
        return None
    return tk.PhotoImage(file=str(png)).subsample(max(1, round(256 / size)))


def _set_window_icon(root: tk.Tk) -> None:
    """Show our icon in the title bar and taskbar (also used by dialogs)."""
    if icon_path().exists():
        root.iconbitmap(default=str(icon_path()))


def dark_title_bar(window: tk.Misc) -> None:
    """Ask Windows 10/11 to draw this window's title bar in dark mode."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        dark = ctypes.c_int(1)
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
                                                   ctypes.byref(dark), ctypes.sizeof(dark))
    except (AttributeError, OSError):
        pass  # older Windows: keep the normal title bar


# ------------------------------------------------------------------ ttk styles

def apply_theme(root: tk.Tk) -> None:
    """Set up DPI scaling and dark styles for the ttk widgets we use."""
    global _scale
    _scale = root.winfo_fpixels("1i") / 96

    c = Colors
    root.configure(bg=c.BG)
    _set_window_icon(root)
    dark_title_bar(root)

    style = ttk.Style(root)
    style.theme_use("clam")  # the most customizable built-in theme

    style.configure(
        "TEntry",
        fieldbackground=c.INPUT, foreground=c.TEXT, insertcolor=c.TEXT,
        bordercolor=c.BORDER, lightcolor=c.BORDER, darkcolor=c.BORDER,
        selectbackground=c.ACCENT, selectforeground=c.WHITE, padding=px(7),
    )
    style.map("TEntry", bordercolor=[("focus", c.ACCENT)], lightcolor=[("focus", c.ACCENT)])

    style.configure(
        "TCombobox",
        fieldbackground=c.INPUT, background=c.SURFACE, foreground=c.TEXT,
        arrowcolor=c.MUTED, bordercolor=c.BORDER, lightcolor=c.BORDER, darkcolor=c.BORDER,
        selectbackground=c.INPUT, selectforeground=c.TEXT, insertcolor=c.TEXT,
        padding=px(6), arrowsize=px(14),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", c.INPUT)],
        background=[("active", c.SURFACE_HOVER)],
        bordercolor=[("focus", c.ACCENT)],
        lightcolor=[("focus", c.ACCENT)],
    )
    # The drop-down list of a combobox is a classic Tk Listbox.
    root.option_add("*TCombobox*Listbox.background", c.CARD)
    root.option_add("*TCombobox*Listbox.foreground", c.TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", c.ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", c.WHITE)
    root.option_add("*TCombobox*Listbox.font", Fonts.BODY)

    style.configure(
        "Accent.Horizontal.TProgressbar",
        troughcolor=c.INPUT, background=c.ACCENT,
        bordercolor=c.INPUT, lightcolor=c.ACCENT, darkcolor=c.ACCENT,
        thickness=px(8),
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        background=c.SURFACE, troughcolor=c.INPUT, arrowcolor=c.MUTED,
        bordercolor=c.INPUT, lightcolor=c.SURFACE, darkcolor=c.SURFACE,
        gripcount=0, arrowsize=px(12),
    )
    style.map("Dark.Vertical.TScrollbar", background=[("active", c.SURFACE_HOVER)])
