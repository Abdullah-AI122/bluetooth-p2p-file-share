"""
P2PShare Setup: a step-by-step installer wizard.

    1. Welcome   2. License   3. Options   4. Installing   5. Finish

setup.py packs this script into P2PShare-Setup.exe together with the app
(P2PShare.exe), README.md and license.txt. The install step:

  * copies the app into its own folder (default %LOCALAPPDATA%\\Programs\\P2PShare),
  * creates Desktop / Start Menu shortcuts,
  * registers the app in Windows "Installed apps" with an uninstaller.

No admin rights are needed because everything goes into the user's profile.

Command line (useful for testing):
    P2PShare-Setup.exe                 the wizard
    P2PShare-Setup.exe --silent        install with default options, no window
    Uninstall.exe --uninstall          remove the app (asks first)
    Uninstall.exe --uninstall --silent remove without asking
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# Allow "python installer/installer.py" to find the shared theme and widgets.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from p2p_share.theme import (Colors as C, Fonts as F, Icons, apply_theme,  # noqa: E402
                             enable_high_dpi, load_logo, px)
from p2p_share.widgets import Button, Checkbox, caption, label  # noqa: E402

APP_NAME = "P2PShare"
APP_TITLE = "Bluetooth P2P File Sharing"
APP_VERSION = "1.0.0"
APP_EXE = "P2PShare.exe"
UNINSTALLER_EXE = "Uninstall.exe"
INFO_FILE = "install_info.json"   # remembers which shortcuts we created

DEFAULT_INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP_NAME
START_MENU_DIR = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"

NO_WINDOW = subprocess.CREATE_NO_WINDOW


# ==================================================================== helpers

def resource(name: str) -> Path:
    """A file bundled inside the setup .exe (or found in the project when not built)."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "payload" / name
    here = Path(__file__).resolve().parent
    for folder in (here, here.parent, here.parent / "dist"):
        if (folder / name).exists():
            return folder / name
    return here / name


def desktop_dir() -> Path:
    """The real Desktop folder (it may be moved to OneDrive)."""
    output = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
        capture_output=True, text=True, creationflags=NO_WINDOW,
    ).stdout.strip()
    return Path(output) if output else Path.home() / "Desktop"


def create_shortcut(shortcut_path: Path, target: Path) -> None:
    """Create a Windows .lnk shortcut using the built-in WScript.Shell object."""
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK_PATH);"
        "$s.TargetPath = $env:LNK_TARGET;"
        "$s.WorkingDirectory = $env:LNK_DIR;"
        "$s.Description = $env:LNK_DESC;"
        "$s.Save()"
    )
    # Paths are passed as environment variables so spaces/quotes are safe.
    env = dict(os.environ, LNK_PATH=str(shortcut_path), LNK_TARGET=str(target),
               LNK_DIR=str(target.parent), LNK_DESC=APP_TITLE)
    subprocess.run(["powershell", "-NoProfile", "-Command", script],
                   env=env, check=True, creationflags=NO_WINDOW)


def format_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.1f} MB"


# ==================================================================== install

def install(install_dir: Path, desktop_shortcut: bool, start_menu_shortcut: bool,
            report=lambda text, percent: None) -> Path:
    """
    Install the app and return the path of the installed P2PShare.exe.
    `report(text, percent)` is called after each step to show progress.
    """
    report("Creating install folder...", 5)
    install_dir.mkdir(parents=True, exist_ok=True)
    app_path = install_dir / APP_EXE

    report("Copying application files...", 15)
    try:
        shutil.copy2(resource(APP_EXE), app_path)
    except PermissionError:
        raise RuntimeError(f"{APP_NAME} is running. Please close it and try again.")
    shutil.copy2(resource("README.md"), install_dir / "README.md")
    shutil.copy2(resource("license.txt"), install_dir / "license.txt")

    report("Creating uninstaller...", 55)
    uninstaller = install_dir / UNINSTALLER_EXE
    if getattr(sys, "frozen", False):
        shutil.copy2(sys.executable, uninstaller)

    report("Creating shortcuts...", 75)
    shortcuts = []
    if desktop_shortcut:
        shortcuts.append(desktop_dir() / f"{APP_TITLE}.lnk")
    if start_menu_shortcut:
        shortcuts.append(START_MENU_DIR / f"{APP_TITLE}.lnk")
    for shortcut in shortcuts:
        create_shortcut(shortcut, app_path)
    (install_dir / INFO_FILE).write_text(
        json.dumps({"shortcuts": [str(s) for s in shortcuts]}, indent=2), encoding="utf-8"
    )

    report("Registering with Windows...", 92)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        values = {
            "DisplayName": APP_TITLE,
            "DisplayVersion": APP_VERSION,
            "Publisher": "Computer Networks Lab Project",
            "DisplayIcon": str(app_path),
            "InstallLocation": str(install_dir),
            "UninstallString": f'"{uninstaller}" --uninstall',
            "QuietUninstallString": f'"{uninstaller}" --uninstall --silent',
        }
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

    report("Installation complete.", 100)
    return app_path


# ==================================================================== uninstall

def uninstall() -> None:
    install_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else DEFAULT_INSTALL_DIR

    # 1. Remove the app first: this fails if it is still running.
    try:
        (install_dir / APP_EXE).unlink(missing_ok=True)
    except PermissionError:
        raise RuntimeError(f"{APP_NAME} is running. Please close it and try again.")

    # 2. Remove the shortcuts we created
    info_path = install_dir / INFO_FILE
    if info_path.exists():
        for shortcut in json.loads(info_path.read_text(encoding="utf-8"))["shortcuts"]:
            Path(shortcut).unlink(missing_ok=True)

    # 3. Remove the "Installed apps" entry
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass

    # 4. Delete only the files we installed (never the whole folder with /s,
    #    in case the user put other files there).
    for name in ("README.md", "license.txt", INFO_FILE):
        (install_dir / name).unlink(missing_ok=True)

    # Uninstall.exe cannot delete itself while running, so cmd deletes it a
    # few seconds after we exit, then removes the folder only if it is empty.
    subprocess.Popen(
        f'cmd /c ping 127.0.0.1 -n 4 > nul & del /f /q "{install_dir / UNINSTALLER_EXE}" '
        f'& rmdir "{install_dir}"',
        creationflags=NO_WINDOW, cwd=os.environ["TEMP"],
    )


# ==================================================================== wizard

WELCOME, LICENSE, OPTIONS, INSTALLING, FINISH = range(5)
STEP_NAMES = ["Welcome", "License agreement", "Install options", "Installing", "Finish"]


class SetupWizard:
    """
    Window layout:
        +-------------+------------------------------+
        | Brand       |  current page                |
        | 1 Welcome   |                              |
        | 2 License   |                              |
        | 3 Options   |                              |
        | 4 Install   +------------------------------+
        | 5 Finish    |       [Back] [Next] [Cancel] |
        +-------------+------------------------------+
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        apply_theme(root)
        root.title(f"{APP_TITLE} Setup")
        root.geometry(f"{px(800)}x{px(540)}")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._cancel)

        self.step = WELCOME
        self.installed_app: Path | None = None
        self.progress_events: queue.Queue = queue.Queue()

        # User choices
        self.accepted = tk.BooleanVar(value=False)
        self.install_dir = tk.StringVar(value=str(DEFAULT_INSTALL_DIR))
        self.desktop_shortcut = tk.BooleanVar(value=True)
        self.start_menu_shortcut = tk.BooleanVar(value=True)
        self.launch_app = tk.BooleanVar(value=True)

        self._build_sidebar()
        self._build_content_area()
        self.pages = [
            self._build_welcome_page(),
            self._build_license_page(),
            self._build_options_page(),
            self._build_installing_page(),
            self._build_finish_page(),
        ]
        self._show_step(WELCOME)

    # ------------------------------------------------------------------ frame

    def _build_sidebar(self) -> None:
        bar = tk.Frame(self.root, bg=C.SIDEBAR, width=px(230), padx=px(22), pady=px(26))
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)

        self.logo = load_logo(px(48))  # keep a reference, or Tk drops the image
        if self.logo:
            tk.Label(bar, image=self.logo, bg=C.SIDEBAR).pack(anchor="w")
        else:
            label(bar, Icons.BLUETOOTH, font=F.ICON_LARGE, fg=C.ACCENT).pack(anchor="w")
        label(bar, "P2P Share", font=F.TITLE).pack(anchor="w", pady=(px(8), 0))
        label(bar, "Setup wizard", font=F.SMALL, fg=C.MUTED).pack(anchor="w", pady=(0, px(30)))

        # One row per step: a round number marker and the step name.
        self.step_markers = []
        for number, name in enumerate(STEP_NAMES, start=1):
            row = tk.Frame(bar, bg=C.SIDEBAR)
            row.pack(fill="x", pady=px(7))
            marker = tk.Label(row, text=str(number), width=2, font=F.CAPTION, bg=C.SURFACE, fg=C.MUTED)
            marker.pack(side="left", ipady=px(2))
            name_label = label(row, name, font=F.BODY, fg=C.MUTED)
            name_label.pack(side="left", padx=(px(12), 0))
            self.step_markers.append((marker, name_label))

        label(bar, f"Version {APP_VERSION}", font=F.SMALL, fg=C.DISABLED).pack(side="bottom", anchor="w")

    def _build_content_area(self) -> None:
        right = tk.Frame(self.root, bg=C.BG)
        right.pack(side="left", fill="both", expand=True)

        # Bottom bar with the navigation buttons
        buttons = tk.Frame(right, bg=C.CARD, padx=px(24), pady=px(14))
        buttons.pack(side="bottom", fill="x")
        tk.Frame(right, bg=C.BORDER, height=1).pack(side="bottom", fill="x")

        self.cancel_button = Button(buttons, "Cancel", command=self._cancel, pad=(18, 8))
        self.cancel_button.pack(side="right")
        self.next_button = Button(buttons, "Next", Icons.NEXT, self._next, kind="primary", pad=(18, 8))
        self.next_button.pack(side="right", padx=(0, px(8)))
        self.back_button = Button(buttons, "Back", Icons.BACK, self._back, pad=(18, 8))
        self.back_button.pack(side="right", padx=(0, px(8)))

        self.content = tk.Frame(right, bg=C.BG, padx=px(34), pady=px(30))
        self.content.pack(fill="both", expand=True)
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

    def _page(self, title: str, subtitle: str) -> tk.Frame:
        """Create an empty page with a title; returns the frame to fill."""
        page = tk.Frame(self.content, bg=C.BG)
        label(page, title, font=F.TITLE).pack(anchor="w")
        label(page, subtitle, font=F.BODY, fg=C.MUTED, wraplength=px(500), justify="left").pack(
            anchor="w", pady=(px(4), px(20)))
        return page

    # ------------------------------------------------------------------ pages

    def _build_welcome_page(self) -> tk.Frame:
        page = self._page(f"Welcome to {APP_NAME} Setup",
                          f"This wizard will install {APP_TITLE} {APP_VERSION} on your computer.")

        features = [
            (Icons.BLUETOOTH, "Share files over Bluetooth", "Send files directly to a nearby PC."),
            (Icons.WIFI, "No internet needed", "Works fully offline, no server or cloud."),
            (Icons.SHIELD, "Verified transfers", "Every file is checked with SHA-256."),
        ]
        for icon, title, text in features:
            row = tk.Frame(page, bg=C.BG)
            row.pack(fill="x", pady=px(8))
            label(row, icon, font=("Segoe MDL2 Assets", 18), fg=C.ACCENT, width=2).pack(side="left", anchor="n")
            texts = tk.Frame(row, bg=C.BG)
            texts.pack(side="left", padx=(px(12), 0))
            label(texts, title, font=F.HEADING).pack(anchor="w")
            label(texts, text, font=F.SMALL, fg=C.MUTED).pack(anchor="w")

        label(page, "Click Next to continue, or Cancel to exit Setup.", font=F.BODY, fg=C.MUTED).pack(
            anchor="w", side="bottom")
        return page

    def _build_license_page(self) -> tk.Frame:
        page = self._page("License agreement", "Please read the following terms before you continue.")

        box = tk.Frame(page, bg=C.INPUT, highlightthickness=1, highlightbackground=C.BORDER)
        box.pack(fill="both", expand=True)
        text = tk.Text(box, wrap="word", font=F.SMALL, bg=C.INPUT, fg=C.TEXT, relief="flat",
                       borderwidth=0, padx=px(12), pady=px(10), highlightthickness=0, height=10)
        scrollbar = ttk.Scrollbar(box, orient="vertical", command=text.yview, style="Dark.Vertical.TScrollbar")
        text.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.insert("1.0", resource("license.txt").read_text(encoding="utf-8"))
        text.config(state="disabled")

        Checkbox(page, "I accept the agreement", self.accepted,
                 command=self._update_buttons).pack(anchor="w", pady=(px(12), 0))
        return page

    def _build_options_page(self) -> tk.Frame:
        page = self._page("Install options", "Choose where to install the app and which shortcuts to create.")

        caption(page, "Install folder").pack(anchor="w", pady=(0, px(6)))
        folder_row = tk.Frame(page, bg=C.BG)
        folder_row.pack(fill="x")
        ttk.Entry(folder_row, textvariable=self.install_dir, font=F.BODY).pack(side="left", fill="x", expand=True)
        Button(folder_row, "Browse", Icons.FOLDER, self._browse, pad=(14, 7)).pack(side="left", padx=(px(8), 0))

        self.space_label = label(page, "", font=F.SMALL, fg=C.MUTED)
        self.space_label.pack(anchor="w", pady=(px(8), 0))
        self.install_dir.trace_add("write", lambda *_: self._update_space_info())
        self._update_space_info()

        caption(page, "Shortcuts").pack(anchor="w", pady=(px(24), px(6)))
        Checkbox(page, "Create a Desktop shortcut", self.desktop_shortcut).pack(anchor="w")
        Checkbox(page, "Create a Start Menu shortcut", self.start_menu_shortcut).pack(anchor="w")
        return page

    def _build_installing_page(self) -> tk.Frame:
        page = self._page("Installing", f"Please wait while {APP_TITLE} is installed.")

        self.install_status = label(page, "Preparing...", font=F.HEADING)
        self.install_status.pack(anchor="w")
        self.install_bar = ttk.Progressbar(page, maximum=100, style="Accent.Horizontal.TProgressbar")
        self.install_bar.pack(fill="x", pady=(px(12), px(16)))

        self.install_steps = tk.Frame(page, bg=C.BG)  # a line per finished step
        self.install_steps.pack(fill="x")
        return page

    def _build_finish_page(self) -> tk.Frame:
        page = tk.Frame(self.content, bg=C.BG)

        label(page, Icons.CHECK, font=("Segoe MDL2 Assets", 40), fg=C.SUCCESS).pack(anchor="w", pady=(px(10), 0))
        label(page, "Setup complete", font=F.TITLE).pack(anchor="w", pady=(px(16), 0))
        label(page, f"{APP_TITLE} has been installed on your computer.", font=F.BODY,
              fg=C.MUTED).pack(anchor="w", pady=(px(4), px(6)))
        self.finish_path = label(page, "", font=F.SMALL, fg=C.MUTED, wraplength=px(500), justify="left")
        self.finish_path.pack(anchor="w", pady=(0, px(24)))

        Checkbox(page, f"Launch {APP_NAME} now", self.launch_app).pack(anchor="w")
        return page

    # ------------------------------------------------------------------ navigation

    def _show_step(self, step: int) -> None:
        self.step = step
        for index, page in enumerate(self.pages):
            if index == step:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_remove()

        # Sidebar: finished steps get a check mark, the current one is highlighted.
        for index, (marker, name_label) in enumerate(self.step_markers):
            if index < step:
                marker.config(text=Icons.CHECK, font=("Segoe MDL2 Assets", 8), bg=C.SUCCESS, fg=C.SIDEBAR)
                name_label.config(fg=C.TEXT, font=F.BODY)
            elif index == step:
                marker.config(text=str(index + 1), font=F.CAPTION, bg=C.ACCENT, fg=C.WHITE)
                name_label.config(fg=C.TEXT, font=F.BUTTON)
            else:
                marker.config(text=str(index + 1), font=F.CAPTION, bg=C.SURFACE, fg=C.MUTED)
                name_label.config(fg=C.MUTED, font=F.BODY)

        self._update_buttons()
        if step == INSTALLING:
            self._start_install()

    def _update_buttons(self) -> None:
        step = self.step
        self.back_button.set_enabled(step in (LICENSE, OPTIONS))
        self.cancel_button.set_enabled(step != INSTALLING)

        if step == OPTIONS:
            self.next_button.set(text="Install", icon=Icons.DOWNLOAD)
        elif step == FINISH:
            self.next_button.set(text="Finish", icon=Icons.CHECK)
        else:
            self.next_button.set(text="Next", icon=Icons.NEXT)

        if step == LICENSE:
            self.next_button.set_enabled(self.accepted.get())
        else:
            self.next_button.set_enabled(step != INSTALLING)

        # The last page has nothing to go back to or cancel.
        if step == FINISH:
            self.back_button.pack_forget()
            self.cancel_button.pack_forget()

    def _next(self) -> None:
        if self.step == FINISH:
            self._finish()
        elif self.step == OPTIONS and not self._options_valid():
            return
        else:
            self._show_step(self.step + 1)

    def _back(self) -> None:
        if self.step in (LICENSE, OPTIONS):
            self._show_step(self.step - 1)

    def _cancel(self) -> None:
        if self.step == INSTALLING:
            return  # do not stop half-way
        if self.step == FINISH or messagebox.askyesno("Exit Setup", "Setup is not complete.\n\nExit Setup?"):
            self.root.destroy()

    # ------------------------------------------------------------------ options page helpers

    def _browse(self) -> None:
        folder = filedialog.askdirectory(title="Choose an install folder")
        if folder:
            # Always install into our own sub-folder, never loose into e.g. Desktop.
            self.install_dir.set(str(Path(folder) / APP_NAME))

    def _update_space_info(self) -> None:
        needed = resource(APP_EXE).stat().st_size if resource(APP_EXE).exists() else 0
        text = f"Space required: {format_mb(needed)}"
        drive = Path(self.install_dir.get()).anchor
        if drive and Path(drive).exists():
            text += f"     Space available: {format_mb(shutil.disk_usage(drive).free)}"
        self.space_label.config(text=text)

    def _options_valid(self) -> bool:
        folder = self.install_dir.get().strip()
        if not folder or not Path(folder).is_absolute():
            messagebox.showwarning("Install folder", "Please choose a full folder path, e.g. C:\\Apps\\P2PShare.")
            return False
        return True

    # ------------------------------------------------------------------ installing

    def _start_install(self) -> None:
        """Run install() in a background thread so the window stays responsive."""
        def report(text, percent):
            self.progress_events.put(("progress", (text, percent)))

        def work():
            try:
                app = install(Path(self.install_dir.get()), self.desktop_shortcut.get(),
                              self.start_menu_shortcut.get(), report)
                self.progress_events.put(("done", app))
            except Exception as error:
                self.progress_events.put(("error", str(error)))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(50, self._poll_install)

    def _poll_install(self) -> None:
        try:
            while True:
                kind, value = self.progress_events.get_nowait()
                if kind == "progress":
                    text, percent = value
                    self.install_status.config(text=text)
                    self.install_bar["value"] = percent
                    line = tk.Frame(self.install_steps, bg=C.BG)  # "✓ step text"
                    line.pack(anchor="w", pady=px(1))
                    label(line, Icons.CHECK, font=("Segoe MDL2 Assets", 8), fg=C.SUCCESS).pack(side="left")
                    label(line, text, font=F.SMALL, fg=C.MUTED).pack(side="left", padx=(px(8), 0))
                elif kind == "done":
                    self.installed_app = value
                    self.finish_path.config(text=f"Installed to: {value.parent}")
                    self.root.after(600, lambda: self._show_step(FINISH))
                    return
                elif kind == "error":
                    messagebox.showerror("Setup failed", value)
                    for child in self.install_steps.winfo_children():
                        child.destroy()
                    self._show_step(OPTIONS)
                    return
        except queue.Empty:
            pass
        self.root.after(50, self._poll_install)

    def _finish(self) -> None:
        if self.launch_app.get() and self.installed_app:
            subprocess.Popen([str(self.installed_app)], cwd=self.installed_app.parent)
        self.root.destroy()


# ==================================================================== entry point

def main() -> None:
    args = sys.argv[1:]
    silent = "--silent" in args

    if "--uninstall" in args:
        if not silent:
            hidden = tk.Tk()
            hidden.withdraw()
            if not messagebox.askyesno(f"Uninstall {APP_NAME}", f"Remove {APP_TITLE} from this PC?"):
                return
        try:
            uninstall()
        except RuntimeError as error:
            if not silent:
                messagebox.showerror("Uninstall failed", str(error))
            sys.exit(1)
        if not silent:
            messagebox.showinfo("Uninstall complete", f"{APP_TITLE} was removed.")
        return

    if silent:
        try:
            install(DEFAULT_INSTALL_DIR, desktop_shortcut=True, start_menu_shortcut=True)
        except Exception as error:  # e.g. the app is open: no window in silent mode, just an exit code
            print(f"Setup failed: {error}", file=sys.stderr)
            sys.exit(1)
        return

    enable_high_dpi()
    root = tk.Tk()
    SetupWizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
