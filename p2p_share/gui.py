"""
The main window.

Layout:
    +-------------+------------------------------------------+
    | Sidebar     |  Page title                              |
    |  - this PC  |  [ Send | Receive | Chat | Add device ]  |
    |  - menu     |  [ Progress card ]          (Send/Receive)|
    |             |  [ Receivers | Received files | Activity ]|
    |  - connect. |                                          |
    +-------------+------------------------------------------+

The GUI only does three things:
  1. collect the user's choices (file, device, code, message...),
  2. start a FileSender / FileReceiver (or the ChatService) in the background,
  3. read their events from a queue every 100 ms and show them.
"""

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import radio, storage, transport, winbt
from .chat import ChatService
from .chat_page import ChatPage
from .device_page import DevicePage
from .dialogs import RenameDialog
from .panels import ReceivedFilesPanel, ReceiversPanel
from .receiver import FileReceiver
from .sender import FileSender
from .theme import Colors as C, Fonts as F, Icons, apply_theme, enable_high_dpi, px
from .utils import BackgroundTask, format_size
from .widgets import (Button, Card, Checkbox, CodeDisplay, FilePicker, LogView, SegmentedControl,
                      StatusBadge, caption, label)

POLL_INTERVAL_MS = 100
STATUS_CHECK_MS = 3000   # how often the Bluetooth / network status is re-checked

SEND, RECEIVE, CHAT, DEVICES = "send", "receive", "chat", "devices"
PAGE_TITLES = {
    SEND: ("Send a file", "Choose a file and share the code with the receiver."),
    RECEIVE: ("Receive a file", "Pick the sender, enter their code and download."),
    CHAT: ("Chat", "Send messages to a nearby PC over Bluetooth (or TCP). No internet needed."),
    DEVICES: ("Add a device", "Find nearby PCs and pair them right here. No need to open Windows Settings."),
}
FULL_PAGES = (CHAT, DEVICES)   # pages that use the whole area (no progress / tabs cards)
RECEIVERS_TAB, FILES_TAB, ACTIVITY_TAB = "receivers", "files", "activity"


class P2PShareApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        apply_theme(root)
        root.title("P2P Share - Bluetooth File Sharing")
        height = min(px(860), root.winfo_screenheight() - px(80))  # fit small screens
        root.geometry(f"{px(1040)}x{height}")
        root.minsize(px(940), min(px(720), height))

        self.events: queue.Queue = queue.Queue()
        self.task: BackgroundTask | None = None
        self.transfer_started_at: float | None = None
        self.transfer_title = "Transferring"
        self.current_page = SEND

        # Values bound to widgets
        self.mode = tk.StringVar(value=transport.BLUETOOTH)
        self.port = tk.StringVar()
        self.bluetooth_state: str | None = None
        self.turning_bluetooth_on = False
        self.file_to_send: Path | None = None
        self.sharing_code = ""
        self.peer_address = tk.StringVar()
        self.code_entered = tk.StringVar()
        self.save_folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.bottom_tab = tk.StringVar(value=RECEIVERS_TAB)

        # Chat runs all the time while the app is open (it has its own channel / port).
        self.chat = ChatService(self.events, storage.device_name())
        self.unread_messages = 0
        self.last_chat_ready = ""

        self._build_sidebar()
        self._build_main_area()

        self._on_mode_changed()
        self._show_files(storage.load_history())
        self._show_page(SEND)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(POLL_INTERVAL_MS, self._process_events)
        root.after(STATUS_CHECK_MS, self._check_status_regularly)

    # ==================================================================== sidebar

    def _build_sidebar(self) -> None:
        bar = tk.Frame(self.root, bg=C.SIDEBAR, width=px(250), padx=px(16), pady=px(22))
        bar.grid(row=0, column=0, sticky="ns")
        bar.pack_propagate(False)  # keep the fixed width
        self.root.rowconfigure(0, weight=1)

        # Top: this PC's name (with rename button) and its Bluetooth / network details.
        # (The app logo is already in the window's title bar.)
        caption(bar, "This PC").pack(anchor="w", padx=px(4), pady=(0, px(8)))
        pc_card = tk.Frame(bar, bg=C.INPUT, highlightthickness=1, highlightbackground=C.BORDER,
                           padx=px(12), pady=px(10))
        pc_card.pack(fill="x", pady=(0, px(26)))
        name_row = tk.Frame(pc_card, bg=C.INPUT)
        name_row.pack(fill="x")
        Button(name_row, "", Icons.EDIT, self._open_rename, pad=(6, 4)).pack(side="right")
        label(name_row, Icons.LAPTOP, font=("Segoe MDL2 Assets", 14), fg=C.ACCENT).pack(side="left")
        self.device_name_label = label(name_row, "", font=F.BUTTON, anchor="w")
        self.device_name_label.pack(side="left", fill="x", expand=True, padx=(px(8), px(4)))
        self.device_info_label = label(pc_card, "", font=F.SMALL, fg=C.MUTED, wraplength=px(185),
                                       justify="left", anchor="w")
        self.device_info_label.pack(fill="x", pady=(px(6), 0))

        # Menu
        caption(bar, "Menu").pack(anchor="w", padx=px(4), pady=(0, px(8)))
        self.nav_buttons = {
            SEND: Button(bar, "Send a file", Icons.SEND, lambda: self._show_page(SEND),
                         kind="nav", anchor="w", pad=(12, 10)),
            RECEIVE: Button(bar, "Receive a file", Icons.DOWNLOAD, lambda: self._show_page(RECEIVE),
                            kind="nav", anchor="w", pad=(12, 10)),
            CHAT: Button(bar, "Chat", Icons.CHAT, lambda: self._show_page(CHAT),
                         kind="nav", anchor="w", pad=(12, 10)),
            DEVICES: Button(bar, "Add a device", Icons.ADD, self._open_add_device,
                            kind="nav", anchor="w", pad=(12, 10)),
        }
        for button in self.nav_buttons.values():
            button.pack(fill="x", pady=(0, px(4)))

        # Bottom of the sidebar: connection settings
        bottom = tk.Frame(bar, bg=C.SIDEBAR)
        bottom.pack(side="bottom", fill="x")

        caption(bottom, "Connection").pack(anchor="w", pady=(0, px(8)))
        self.mode_switch = SegmentedControl(
            bottom, self.mode,
            [(transport.BLUETOOTH, "Bluetooth", Icons.BLUETOOTH), (transport.TCP, "TCP", Icons.WIFI)],
            command=self._on_mode_changed,
        )
        self.mode_switch.pack(fill="x")

        self.status_badge = StatusBadge(bottom, command=self._on_status_clicked)
        self.status_badge.pack(fill="x", pady=(px(10), 0))

        self.visible = tk.BooleanVar(value=storage.load_settings().get("visible", True))
        self.visible_checkbox = Checkbox(bottom, "Visible to nearby devices", self.visible,
                                         command=self._on_visible_changed)
        self.visible_checkbox.pack(anchor="w", pady=(px(8), 0))

        port_row = tk.Frame(bottom, bg=C.SIDEBAR)
        port_row.pack(fill="x", pady=(px(10), 0))
        self.port_caption = caption(port_row, "Channel")
        self.port_caption.pack(side="left")
        self.port_entry = ttk.Entry(port_row, textvariable=self.port, font=F.BODY, width=7)
        self.port_entry.pack(side="right")

    # ==================================================================== main area

    def _build_main_area(self) -> None:
        main = tk.Frame(self.root, bg=C.BG, padx=px(28), pady=px(22))
        main.grid(row=0, column=1, sticky="nsew")
        self.main = main
        self.root.columnconfigure(1, weight=1)
        main.columnconfigure(0, weight=1)

        # Page header
        self.page_title = label(main, font=F.TITLE)
        self.page_title.grid(row=0, column=0, sticky="w")
        self.page_subtitle = label(main, font=F.BODY, fg=C.MUTED)
        self.page_subtitle.grid(row=1, column=0, sticky="w", pady=(px(2), px(14)))

        # Both pages share one cell; only the current one is shown.
        pages = tk.Frame(main, bg=C.BG)
        pages.grid(row=2, column=0, sticky="nsew")
        pages.columnconfigure(0, weight=1)
        pages.rowconfigure(0, weight=1)
        self.device_page = DevicePage(pages, on_change=lambda: self._refresh_devices(quiet=True),
                                      log=lambda *args: self._log(*args))
        self.chat_page = ChatPage(pages, self.chat, get_mode=self.mode.get,
                                  get_address=self._selected_peer_address,
                                  peer_values=self.peer_address)   # same device as on Receive
        self.pages = {SEND: self._build_send_page(pages), RECEIVE: self._build_receive_page(pages),
                      CHAT: self.chat_page, DEVICES: self.device_page}

        self._build_progress_card(main)
        self._build_bottom_tabs(main)

    def _build_send_page(self, parent) -> tk.Frame:
        page = tk.Frame(parent, bg=C.BG)
        page.columnconfigure((0, 1), weight=1, uniform="half")

        file_card = Card(page, "1. Choose a file", "It stays on your PC until someone downloads it.")
        file_card.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        self.file_picker = FilePicker(file_card.body, self._choose_file)
        self.file_picker.pack(fill="both", expand=True)

        code_card = Card(page, "2. Share the code", "The receiver needs this code to download.")
        code_card.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        self.code_display = CodeDisplay(code_card.body)
        self.code_display.pack(pady=(px(8), px(12)))
        self.copy_button = Button(code_card.body, "Copy code", Icons.COPY, self._copy_code)
        self.copy_button.pack()
        self.copy_button.set_enabled(False)

        self.send_button = Button(page, "Start sharing", Icons.SEND, self._toggle_sharing,
                                  kind="primary", pad=(16, 11))
        self.send_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(12), 0))
        return page

    def _build_receive_page(self, parent) -> tk.Frame:
        page = tk.Frame(parent, bg=C.BG)
        page.columnconfigure(0, weight=1)

        card = Card(page, "Connect to a sender", "Pick a paired PC. Not in the list? Click Add device.")
        card.grid(row=0, column=0, sticky="nsew")
        form = card.body
        form.columnconfigure(0, weight=1)
        form.columnconfigure(1, weight=2)

        # Row 1: sender device + refresh + add device
        self.peer_caption = caption(form, "Sender device")
        self.peer_caption.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, px(6)))
        device_row = tk.Frame(form, bg=C.CARD)
        device_row.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.peer_box = ttk.Combobox(device_row, textvariable=self.peer_address, font=F.BODY)
        self.peer_box.pack(side="left", fill="both", expand=True)
        self.add_device_button = Button(device_row, "Add device", Icons.ADD, self._open_add_device, pad=(12, 7))
        self.add_device_button.pack(side="right", padx=(px(8), 0))
        self.refresh_button = Button(device_row, "", Icons.REFRESH, self._refresh_devices, pad=(10, 7))
        self.refresh_button.pack(side="right", padx=(px(8), 0))

        # Row 2: sharing code | save to
        caption(form, "Sharing code").grid(row=2, column=0, sticky="w", pady=(px(12), px(6)))
        caption(form, "Save to").grid(row=2, column=1, sticky="w", padx=(px(12), 0), pady=(px(12), px(6)))
        ttk.Entry(form, textvariable=self.code_entered, font=F.CODE_INPUT, width=10).grid(
            row=3, column=0, sticky="ew")
        folder_row = tk.Frame(form, bg=C.CARD)
        folder_row.grid(row=3, column=1, sticky="nsew", padx=(px(12), 0))
        ttk.Entry(folder_row, textvariable=self.save_folder, font=F.BODY).pack(side="left", fill="both", expand=True)
        Button(folder_row, "", Icons.FOLDER, self._choose_folder, pad=(10, 7)).pack(side="right", padx=(px(8), 0))

        self.receive_button = Button(page, "Download", Icons.DOWNLOAD, self._toggle_download,
                                     kind="primary", pad=(16, 11))
        self.receive_button.grid(row=1, column=0, sticky="ew", pady=(px(12), 0))
        return page

    def _build_progress_card(self, parent) -> None:
        progress = Card(parent)
        progress.grid(row=3, column=0, sticky="new", pady=(px(14), 0))
        self.progress_card = progress
        top = tk.Frame(progress.body, bg=C.CARD)
        top.pack(fill="x")
        self.status_label = label(top, "Ready", font=F.HEADING)
        self.status_label.pack(side="left")
        self.percent_label = label(top, "", font=F.HEADING, fg=C.ACCENT)
        self.percent_label.pack(side="right")

        self.progress_bar = ttk.Progressbar(progress.body, maximum=100,
                                            style="Accent.Horizontal.TProgressbar")
        self.progress_bar.pack(fill="x", pady=(px(8), px(5)))
        self.detail_label = label(progress.body, "No transfer in progress.", font=F.SMALL, fg=C.MUTED)
        self.detail_label.pack(anchor="w")

    def _build_bottom_tabs(self, parent) -> None:
        card = Card(parent)
        card.grid(row=4, column=0, sticky="nsew", pady=(px(14), 0))
        self.bottom_card = card

        tabs_row = tk.Frame(card.body, bg=C.CARD)
        tabs_row.pack(fill="x", pady=(0, px(10)))
        self.tabs = SegmentedControl(tabs_row, self.bottom_tab, [
            (RECEIVERS_TAB, "Receivers", Icons.PEOPLE),
            (FILES_TAB, "Received files", Icons.HISTORY),
            (ACTIVITY_TAB, "Activity", Icons.LIST),
        ], command=self._show_bottom_tab)
        self.tabs.pack(side="left")

        content = tk.Frame(card.body, bg=C.CARD)
        content.pack(fill="both", expand=True)
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=1)
        self.receivers_panel = ReceiversPanel(content)
        self.files_panel = ReceivedFilesPanel(content, on_share=self._share_again,
                                              on_remove=self._remove_from_history)
        self.log_view = LogView(content, height=6)
        self.tab_panels = {RECEIVERS_TAB: self.receivers_panel, FILES_TAB: self.files_panel,
                           ACTIVITY_TAB: self.log_view}
        self._show_bottom_tab()

    # ==================================================================== navigation

    def _show_page(self, name: str) -> None:
        self.current_page = name
        for page_name, page in self.pages.items():
            if page_name == name:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_remove()
        title, subtitle = PAGE_TITLES[name]
        self.page_title.config(text=title)
        self.page_subtitle.config(text=subtitle)
        for page_name, button in self.nav_buttons.items():
            button.set_selected(page_name == name)

        if name in FULL_PAGES:
            # Chat / Add a device use the whole area: hide the transfer cards.
            self.progress_card.grid_remove()
            self.bottom_card.grid_remove()
            self.main.rowconfigure(2, weight=1)
            self.main.rowconfigure(4, weight=0)
            if name == DEVICES:
                self.device_page.on_show()
            else:
                self._set_unread(0)
        else:
            self.progress_card.grid()
            self.bottom_card.grid()
            self.main.rowconfigure(2, weight=0)
            self.main.rowconfigure(4, weight=1)  # the bottom card takes the remaining height
            # Show the list that belongs to this page.
            self._show_bottom_tab(RECEIVERS_TAB if name == SEND else FILES_TAB)

    def _show_bottom_tab(self, tab: str | None = None) -> None:
        if tab:
            self.tabs.select(tab)
        for name, panel in self.tab_panels.items():
            if name == self.bottom_tab.get():
                panel.grid(row=0, column=0, sticky="nsew")
            else:
                panel.grid_remove()

    def _update_tab_counts(self) -> None:
        self.tabs.buttons[RECEIVERS_TAB].set(text=f"Receivers ({self.receivers_panel.count})")
        self.tabs.buttons[FILES_TAB].set(text=f"Received files ({self.files_panel.count})")

    # ==================================================================== add device / rename

    def _open_add_device(self) -> None:
        """Show the Add a device page (pairing needs Bluetooth mode and Bluetooth on)."""
        if self.mode.get() != transport.BLUETOOTH:
            if self.task is not None:
                messagebox.showwarning("Busy", "Finish or stop the current transfer first.")
                return
            self.mode_switch.select(transport.BLUETOOTH)
            self._on_mode_changed()
        if self._bluetooth_ready():
            self._show_page(DEVICES)

    def _open_rename(self) -> None:
        RenameDialog(self.root, on_saved=self._on_renamed, log=self._log)

    def _on_renamed(self, _name: str) -> None:
        self.chat.name = storage.device_name()   # new chats use the new name
        self._update_status()

    # ==================================================================== connection settings

    def _on_mode_changed(self) -> None:
        """Switch labels and defaults between Bluetooth and TCP."""
        if self.mode.get() == transport.BLUETOOTH:
            self.port.set(str(transport.DEFAULT_BLUETOOTH_CHANNEL))
            self.port_caption.config(text="RFCOMM CHANNEL")
            self.peer_caption.config(text="SENDER DEVICE")
            self.refresh_button.set_enabled(True)
            self.add_device_button.set_enabled(True)
            self._refresh_devices()
        else:
            self.port.set(str(transport.DEFAULT_TCP_PORT))
            self.port_caption.config(text="TCP PORT")
            self.peer_caption.config(text="SENDER IP ADDRESS")
            self.refresh_button.set_enabled(False)
            self.add_device_button.set_enabled(False)
            self.peer_box["values"] = ["127.0.0.1"]
            self.peer_address.set("127.0.0.1")
            self.chat_page.set_devices(["127.0.0.1"])

        self._update_status()

    # ==================================================================== Bluetooth / network status

    def _check_status_regularly(self) -> None:
        """Re-check every few seconds, so the badge follows changes made outside the app."""
        self._update_status()
        self.root.after(STATUS_CHECK_MS, self._check_status_regularly)

    def _update_status(self) -> None:
        badge = self.status_badge
        self.device_name_label.config(text=storage.device_name())

        if self.mode.get() == transport.TCP:
            self.chat.start_listening(transport.TCP)
            address = radio.network_address()
            if address:
                badge.show("Connected to network", "Other PCs connect to the IP below", C.SUCCESS)
                self.device_info_label.config(text=f"IP address: {address}")
            else:
                badge.show("No network", "Click to open network settings", C.DANGER, clickable=True)
                self.device_info_label.config(text="Not connected to a network")
            return

        if self.turning_bluetooth_on:
            badge.show("Turning Bluetooth on...", "Please wait a moment", C.ACCENT)
            return

        state = radio.bluetooth_state()
        if state == radio.ON:
            self._keep_visible()
            self.chat.start_listening(transport.BLUETOOTH)
            badge.show("Bluetooth is on", "Ready to send and receive", C.SUCCESS)
            info = winbt.radio_info()
            if info:
                bluetooth_name, address = info
                self.device_info_label.config(text=f"Bluetooth: {bluetooth_name}\n{address}")
            if self.bluetooth_state == radio.OFF:  # it was just switched on
                self._log("Bluetooth is on.", "success")
                self._refresh_devices()
        elif state == radio.OFF:
            badge.show("Bluetooth is off", "Click here to turn it on", C.DANGER, clickable=True)
            self.device_info_label.config(text="Turn Bluetooth on to see its name")
        else:
            badge.show("No Bluetooth adapter", "Use TCP mode instead", C.MUTED)
            self.device_info_label.config(text="")
        if state != radio.ON:
            self.chat.stop_listening()
        self.bluetooth_state = state

    def _on_visible_changed(self) -> None:
        """The sidebar checkbox: let nearby devices find this PC, or hide it."""
        storage.save_setting("visible", self.visible.get())
        if self.mode.get() == transport.BLUETOOTH and self.bluetooth_state == radio.ON:
            winbt.set_discoverable(self.visible.get())

    def _keep_visible(self) -> bool:
        """While the app is open, let nearby PCs find this one (unless the user turned it off)."""
        visible = storage.load_settings().get("visible", True)
        if visible and not winbt.is_discoverable():
            winbt.set_discoverable(True)
        return visible

    def _on_status_clicked(self) -> None:
        if self.mode.get() == transport.TCP:
            radio.open_network_settings()
        else:
            self._turn_bluetooth_on()

    def _turn_bluetooth_on(self) -> None:
        """Switch Bluetooth on in the background (it takes about a second)."""
        if self.turning_bluetooth_on:
            return
        self.turning_bluetooth_on = True
        self._update_status()
        self._log("Turning Bluetooth on...")

        def work():
            self.events.put(("bluetooth_turned_on", radio.turn_on_bluetooth()))

        threading.Thread(target=work, daemon=True).start()

    def _on_bluetooth_turned_on(self, allowed: bool) -> None:
        self.turning_bluetooth_on = False
        if not allowed:
            self._log("Windows did not allow turning Bluetooth on. Opening Bluetooth settings...", "error")
            radio.open_bluetooth_settings()
        # The adapter needs a moment to start; check again shortly.
        self.root.after(1500, self._update_status)

    def _bluetooth_ready(self) -> bool:
        """Before sending/receiving over Bluetooth: make sure it is on."""
        if self.mode.get() != transport.BLUETOOTH:
            return True
        state = radio.bluetooth_state()
        if state == radio.NO_ADAPTER:
            messagebox.showerror("No Bluetooth", "This PC has no Bluetooth adapter. Use TCP mode instead.")
            return False
        if state == radio.OFF:
            if messagebox.askyesno("Bluetooth is off", "Bluetooth is turned off.\n\nTurn it on now?"):
                self._turn_bluetooth_on()
            return False
        return True

    def _refresh_devices(self, quiet: bool = False) -> None:
        """Fill the sender list with paired computers (phones / headphones cannot run the app)."""
        current = self.peer_address.get()
        computers = [d for d in winbt.find_devices(scan=False) if d.paired and d.kind in ("Computer", "Device")]
        values = [f"{d.name}  [{d.address}]" for d in computers]
        self.peer_box["values"] = values
        self.chat_page.set_devices(values)

        if current in values:
            self.peer_address.set(current)
        elif values:
            self.peer_box.current(0)
        else:
            self.peer_address.set("")
        if quiet:
            return
        if values:
            self._log(f"Found {len(values)} paired PC(s).")
        else:
            self._log("No paired PCs yet. Click 'Add a device' to find and pair one.", "error")

    def _selected_peer_address(self) -> str:
        return address_from(self.peer_address.get())

    def _read_port(self) -> int | None:
        try:
            return int(self.port.get())
        except ValueError:
            messagebox.showerror("Invalid port", "The channel/port must be a number.")
            return None

    # ==================================================================== sending

    def _choose_file(self) -> None:
        path = filedialog.askopenfilename(title="Choose a file to share")
        if path:
            self._select_file(Path(path))

    def _select_file(self, path: Path) -> None:
        self.file_to_send = path
        size = format_size(path.stat().st_size)
        self.file_picker.show_file(path.name, f"{size}  -  click to change")

    def _copy_code(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.sharing_code)
        self.copy_button.set(text="Copied!")
        self.root.after(1500, lambda: self.copy_button.set(text="Copy code"))

    def _toggle_sharing(self) -> None:
        if isinstance(self.task, FileSender):
            self.task.stop()
            self.send_button.set_enabled(False)
            self._set_status("Stopping...")
            return

        if self.file_to_send is None:
            messagebox.showwarning("No file", "Please choose a file to share first.")
            return
        if not self._bluetooth_ready():
            return
        port = self._read_port()
        if port is None:
            return

        name = storage.device_name()
        sender = FileSender(self.file_to_send, self.mode.get(), port, self.events, name=name)
        self.sharing_code = sender.sharing_code
        self.code_display.set_code(sender.sharing_code)
        self.copy_button.set_enabled(True)
        self.receivers_panel.reset(self.file_to_send.name, name)
        self._update_tab_counts()
        self._show_bottom_tab(RECEIVERS_TAB)
        self._start_task(sender)
        self.send_button.set(text="Stop sharing", icon=Icons.STOP, kind="danger")
        self._set_status("Sharing", "Waiting for a receiver to connect...")

    def _share_again(self, path: Path) -> None:
        """'Share' on a received file: become a seeder for it."""
        if self.task is not None:
            messagebox.showwarning("Busy", "Finish or stop the current transfer first.")
            return
        self._select_file(path)
        self._show_page(SEND)
        self._log(f"Ready to share '{path.name}'. Click Start sharing to become a seeder.")

    # ==================================================================== receiving

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(title="Where should received files be saved?")
        if folder:
            self.save_folder.set(folder)

    def _toggle_download(self) -> None:
        if isinstance(self.task, FileReceiver):
            self.task.stop()
            return

        address = self._selected_peer_address()
        code = self.code_entered.get().strip()
        folder = Path(self.save_folder.get())
        port = self._read_port()

        if not address:
            messagebox.showwarning("No sender", "Choose the sender device, or click Add device to pair one.")
            return
        if not code:
            messagebox.showwarning("No code", "Enter the sharing code you got from the sender.")
            return
        if not folder.is_dir():
            messagebox.showwarning("Bad folder", "The 'Save to' folder does not exist.")
            return
        if port is None or not self._bluetooth_ready():
            return

        self._start_task(FileReceiver(self.mode.get(), address, port, code, folder, self.events,
                                      name=storage.device_name()))
        self.receive_button.set(text="Cancel", icon=Icons.CANCEL, kind="danger")
        self._set_status("Connecting", f"Connecting to {self.peer_address.get()}...")

    def _show_files(self, history: list[dict]) -> None:
        self.files_panel.show(history)
        self._update_tab_counts()

    def _remove_from_history(self, path: str) -> None:
        if messagebox.askyesno("Remove from list", "Remove this file from the list?\n\n"
                               "The file itself stays on your PC."):
            self._show_files(storage.remove_from_history(path))

    # ==================================================================== background task handling

    def _start_task(self, task: BackgroundTask) -> None:
        self.task = task
        self.progress_bar["value"] = 0
        self.percent_label.config(text="")
        self.transfer_started_at = None
        self.transfer_title = "Transferring"
        self._set_busy(True)
        task.start()

    def _set_busy(self, busy: bool) -> None:
        """While a task runs, lock settings and the other page."""
        other_page = RECEIVE if isinstance(self.task, FileSender) else SEND
        self.nav_buttons[other_page].set_enabled(not busy)
        self.mode_switch.set_enabled(not busy)
        self.port_entry.state(["disabled"] if busy else ["!disabled"])
        self.file_picker.set_enabled(not busy)

    def _process_events(self) -> None:
        """Called every 100 ms on the main thread: apply events from the worker."""
        handlers = {
            "log": self._log,
            "progress": lambda value: self._show_progress(*value),
            "finished": lambda value: self._on_task_finished(*value),
            "bluetooth_turned_on": self._on_bluetooth_turned_on,
            "peer": self._on_peer_update,
            "download_info": self._on_download_info,
            "received": self._on_file_received,
            "chat_ready": lambda value: self._on_chat_ready(*value),
            "chat_connected": self._on_chat_connected,
            "chat_message": self._on_chat_message,
            "chat_closed": self._on_chat_closed,
            "chat_failed": self._on_chat_failed,
        }
        try:
            while True:
                kind, value = self.events.get_nowait()
                handlers[kind](value)
        except queue.Empty:
            pass
        self.root.after(POLL_INTERVAL_MS, self._process_events)

    def _on_peer_update(self, peer: dict) -> None:
        self.receivers_panel.update_peer(peer)
        self._update_tab_counts()
        if peer["status"] == "downloading":
            self.transfer_title = f"Sending to {peer['name']}"

    def _on_download_info(self, info: dict) -> None:
        self.transfer_title = f"Downloading from {info['sender']}"
        self._set_status(self.transfer_title, f"Seeders: {', '.join(info['seeders'])}")

    def _on_file_received(self, record: dict) -> None:
        self._show_files(storage.add_to_history(record))
        self._show_bottom_tab(FILES_TAB)

    def _show_progress(self, done: int, total: int) -> None:
        now = time.monotonic()
        if self.transfer_started_at is None or done <= 0:
            self.transfer_started_at = now

        percent = 100 if total == 0 else done * 100 / total
        self.progress_bar["value"] = percent
        self.percent_label.config(text=f"{percent:.0f}%")

        elapsed = now - self.transfer_started_at
        speed = f"  -  {format_size(done / elapsed)}/s" if elapsed > 0.5 else ""
        self._set_status(self.transfer_title, f"{format_size(done)} of {format_size(total)}{speed}")

        if done >= total:
            self.transfer_started_at = None  # reset for the next receiver

    def _on_task_finished(self, success: bool, message: str) -> None:
        self._log(message.replace("\n", " "), "success" if success else "error")
        self._set_busy(False)

        if isinstance(self.task, FileSender):
            self.send_button.set(text="Start sharing", icon=Icons.SEND, kind="primary")
            self.send_button.set_enabled(True)
            self.code_display.set_code(None)
            self.copy_button.set_enabled(False)
            self._set_status("Ready", "Sharing stopped." if success else message)
        else:
            self.receive_button.set(text="Download", icon=Icons.DOWNLOAD, kind="primary")
            self._set_status("Done" if success else "Ready", message.splitlines()[0])
            if success:
                messagebox.showinfo("Download complete", message)
            elif message != "Download cancelled.":
                messagebox.showerror("Download failed", message)
        self.task = None

    # ==================================================================== chat events

    def _on_chat_ready(self, listening: bool, message: str) -> None:
        if message != self.last_chat_ready:   # the listener retries every few seconds: log once
            self.last_chat_ready = message
            self._log(message, "" if listening else "error")

    def _on_chat_connected(self, peer: dict) -> None:
        self.chat_page.show_connected(peer)
        if peer["incoming"]:
            self._log(f"{peer['name']} started a chat with you.", "success")
            if self.current_page != CHAT:
                self._set_unread(self.unread_messages + 1)
                self.root.bell()
        else:
            self._log(f"Chat connected to {peer['name']}.", "success")

    def _on_chat_message(self, message: dict) -> None:
        self.chat_page.add_message(message, mine=False)
        if self.current_page != CHAT:
            self._set_unread(self.unread_messages + 1)
            self.root.bell()

    def _on_chat_closed(self, reason: str) -> None:
        self.chat_page.add_notice(reason)
        self.chat_page.show_disconnected(reason)
        self._log(reason)

    def _on_chat_failed(self, reason: str) -> None:
        self.chat_page.show_disconnected(reason, C.DANGER)
        self._log(reason, "error")

    def _set_unread(self, count: int) -> None:
        """Show new messages on the Chat menu button: 'Chat (2)'."""
        self.unread_messages = count
        self.nav_buttons[CHAT].set(text=f"Chat ({count})" if count else "Chat")

    # ==================================================================== helpers

    def _set_status(self, title: str, detail: str | None = None) -> None:
        self.status_label.config(text=title)
        if detail is not None:
            self.detail_label.config(text=detail)

    def _log(self, message: str, level: str = "") -> None:
        self.log_view.add(time.strftime("%H:%M:%S"), message, level)

    def _on_close(self) -> None:
        if self.task is not None:
            self.task.stop()
        self.chat.close()
        self.root.destroy()


def address_from(text: str) -> str:
    """Device box text is 'Name  [AA:BB:...]' or a typed address; return the address."""
    text = text.strip()
    if text.endswith("]") and "[" in text:
        return text[text.rindex("[") + 1:-1]
    return text


def run() -> None:
    enable_high_dpi()  # must happen before the window is created
    root = tk.Tk()
    P2PShareApp(root)
    root.mainloop()
