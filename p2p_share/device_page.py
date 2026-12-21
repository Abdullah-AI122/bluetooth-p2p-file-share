"""
The "Add a device" page: scan for nearby Bluetooth devices and pair them
inside the app, without opening Windows Settings.

Pairing two PCs: Windows shows a small "Does this PIN match?" window on
both PCs; both users click Yes / Allow. That is the only extra step.
"""

import tkinter as tk
from tkinter import messagebox

from . import winbt
from .theme import Colors as C, Fonts as F, Icons, px
from .widgets import Button, Card, ScrollFrame, label, run_in_background

KIND_ICONS = {"Computer": Icons.LAPTOP, "Phone": Icons.PHONE, "Audio": Icons.HEADPHONE}


class DevicePage(tk.Frame):
    SCAN_SECONDS = 10

    def __init__(self, parent, on_change, log):
        super().__init__(parent, bg=C.BG)
        self.on_change = on_change   # called after pairing / removing, to refresh the sender list
        self.log = log
        self.scanning = False

        self._build_how_it_works()
        self._build_device_list()

    # -------------------------------------------------------------- layout

    def _build_how_it_works(self) -> None:
        card = Card(self, "How it works")
        card.pack(fill="x")
        steps = [
            "Open P2P Share on the other PC with Bluetooth on. It becomes visible automatically.",
            "Click Pair next to that PC in the list below.",
            "Both PCs show a PIN. If it matches, click Yes / Allow on both. Done!",
        ]
        for number, text in enumerate(steps, start=1):
            row = tk.Frame(card.body, bg=C.CARD)
            row.pack(fill="x", pady=px(3))
            tk.Label(row, text=str(number), width=2, font=F.CAPTION, bg=C.ACCENT, fg=C.WHITE).pack(
                side="left", ipady=px(1))
            label(row, text, font=F.BODY).pack(side="left", padx=(px(10), 0))

    def _build_device_list(self) -> None:
        card = Card(self)
        card.pack(fill="both", expand=True, pady=(px(14), 0))

        header = tk.Frame(card.body, bg=C.CARD)
        header.pack(fill="x", pady=(0, px(10)))
        label(header, "Nearby and paired devices", font=F.HEADING).pack(side="left")
        self.scan_button = Button(header, "Scan again", Icons.REFRESH, self.scan, pad=(12, 6))
        self.scan_button.pack(side="right")
        self.scan_status = label(header, "", font=F.SMALL, fg=C.MUTED)
        self.scan_status.pack(side="right", padx=px(10))

        self.device_list = ScrollFrame(card.body, height=px(200))
        self.device_list.pack(fill="both", expand=True)

    # -------------------------------------------------------------- scanning

    def on_show(self) -> None:
        """Called each time the page is opened: show paired devices, then scan."""
        if not self.scanning:
            self._show_devices(winbt.find_devices(scan=False))  # appears instantly
            self.scan()

    def scan(self) -> None:
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.set_enabled(False)
        self.scan_status.config(text=f"Searching nearby devices (about {self.SCAN_SECONDS} s)...")
        run_in_background(self, lambda: winbt.find_devices(scan=True, scan_seconds=self.SCAN_SECONDS),
                          self._on_scan_done)

    def _on_scan_done(self, devices: list) -> None:
        self.scanning = False
        self.scan_button.set_enabled(True)
        new = sum(not d.paired for d in devices)
        self.scan_status.config(text=f"{len(devices)} device(s), {new} not paired")
        self._show_devices(devices)

    def _show_devices(self, devices: list) -> None:
        if not devices:
            self.device_list.show_message(Icons.BLUETOOTH, "No devices found yet. Make sure the other PC "
                                                           "has Bluetooth on and P2P Share open.")
            return
        self.device_list.clear()
        for device in devices:
            self._device_row(device)

    def _device_row(self, device) -> None:
        row = tk.Frame(self.device_list.inner, bg=C.INPUT, padx=px(12), pady=px(9))
        row.pack(fill="x")
        tk.Frame(self.device_list.inner, bg=C.BORDER, height=1).pack(fill="x")

        is_computer = device.kind == "Computer"
        label(row, KIND_ICONS.get(device.kind, Icons.DEVICE), font=("Segoe MDL2 Assets", 16),
              fg=C.ACCENT if is_computer else C.MUTED, width=2).pack(side="left")
        texts = tk.Frame(row, bg=C.INPUT)
        texts.pack(side="left", padx=(px(10), 0))
        label(texts, device.name, font=F.BUTTON, fg=C.TEXT if is_computer else C.MUTED).pack(anchor="w")
        label(texts, f"{device.kind}  -  {device.address}", font=F.SMALL, fg=C.MUTED).pack(anchor="w")

        if device.paired:
            Button(row, "", Icons.CANCEL, lambda d=device: self._unpair(d), pad=(8, 5)).pack(side="right")
            label(row, Icons.CHECK, font=F.ICON, fg=C.SUCCESS).pack(side="right", padx=(0, px(4)))
            label(row, "Paired", font=F.SMALL, fg=C.SUCCESS).pack(side="right", padx=(0, px(10)))
        else:
            button = Button(row, "Pair", Icons.ADD, kind="primary", pad=(14, 5))
            button.command = lambda d=device, b=button: self._pair(d, b)
            button.pack(side="right")

    # -------------------------------------------------------------- pairing

    def _pair(self, device, button: Button) -> None:
        button.set(text="Pairing...")
        button.set_enabled(False)
        self.log(f"Pairing with {device.name}... confirm the PIN on both PCs.")
        window = self.winfo_toplevel().winfo_id()
        run_in_background(self, lambda: winbt.pair(device.address, window),
                          lambda code: self._on_pair_done(device, code))

    def _on_pair_done(self, device, code: int) -> None:
        if code == winbt.ERROR_SUCCESS:
            self.log(f"Paired with {device.name}.", "success")
        elif code == winbt.ERROR_CANCELLED:
            self.log(f"Pairing with {device.name} was cancelled.", "error")
        else:
            self.log(f"Could not pair with {device.name} (Windows error {code}). Make sure the other PC "
                     "has Bluetooth on and P2P Share open, then try again.", "error")
        self._show_devices(winbt.find_devices(scan=False))
        self.on_change()

    def _unpair(self, device) -> None:
        if not messagebox.askyesno("Remove device", f"Remove {device.name} from paired devices?"):
            return
        if winbt.unpair(device.address):
            self.log(f"Removed {device.name}.")
        self._show_devices(winbt.find_devices(scan=False))
        self.on_change()
