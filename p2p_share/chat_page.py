"""
The "Chat" page: pick a paired PC, connect, and send messages.

The networking is in chat.py (ChatService). This page only shows the
conversation and calls connect() / send() / disconnect().
"""

import tkinter as tk
from tkinter import ttk

from .chat import MAX_MESSAGE_LENGTH, ChatService
from .theme import Colors as C, Fonts as F, Icons, px
from .widgets import Button, Card, ScrollFrame, caption, label

BUBBLE_WIDTH = 430   # max width of a message bubble (before DPI scaling)


class ChatPage(tk.Frame):
    def __init__(self, parent, chat: ChatService, get_mode, get_address, peer_values):
        """
        get_mode()     -> "bluetooth" / "tcp"
        get_address()  -> address picked in the device box
        peer_values    -> the combobox's textvariable is shared with the caller
        """
        super().__init__(parent, bg=C.BG)
        self.chat = chat
        self.get_mode = get_mode
        self.get_address = get_address
        self.message_count = 0

        self._build_connect_card(peer_values)
        self._build_conversation()
        self.show_disconnected("Pick a PC and click Connect. Others can also message you while the app is open.")

    # -------------------------------------------------------------- layout

    def _build_connect_card(self, peer_var: tk.StringVar) -> None:
        card = Card(self, "Chat with a nearby PC")
        card.pack(fill="x")

        caption(card.body, "Device").pack(anchor="w", pady=(0, px(6)))
        row = tk.Frame(card.body, bg=C.CARD)
        row.pack(fill="x")
        self.peer_box = ttk.Combobox(row, textvariable=peer_var, font=F.BODY)
        self.peer_box.pack(side="left", fill="both", expand=True)
        self.connect_button = Button(row, "Connect", Icons.CHAT, self._toggle_connection,
                                     kind="primary", pad=(16, 7))
        self.connect_button.pack(side="right", padx=(px(8), 0))

        status_row = tk.Frame(card.body, bg=C.CARD)
        status_row.pack(fill="x", pady=(px(10), 0))
        self.status_dot = label(status_row, "●", font=F.SMALL, fg=C.MUTED)
        self.status_dot.pack(side="left")
        self.status_text = label(status_row, "", font=F.SMALL, fg=C.MUTED)
        self.status_text.pack(side="left", padx=(px(6), 0))

    def _build_conversation(self) -> None:
        card = Card(self)
        card.pack(fill="both", expand=True, pady=(px(14), 0))

        self.messages = ScrollFrame(card.body, height=px(200))
        self.messages.pack(fill="both", expand=True)
        self.messages.show_message(Icons.CHAT, "No messages yet.")

        input_row = tk.Frame(card.body, bg=C.CARD)
        input_row.pack(fill="x", pady=(px(10), 0))
        self.text = tk.StringVar()
        self.entry = ttk.Entry(input_row, textvariable=self.text, font=F.BODY)
        self.entry.pack(side="left", fill="both", expand=True, ipady=px(4))
        self.entry.bind("<Return>", lambda _e: self._send())
        self.send_button = Button(input_row, "Send", Icons.SEND, self._send, kind="primary", pad=(16, 7))
        self.send_button.pack(side="right", padx=(px(8), 0))

    # -------------------------------------------------------------- actions

    def _toggle_connection(self) -> None:
        if self.chat.connected:
            self.chat.disconnect()
            return
        address = self.get_address()
        if not address:
            self.show_disconnected("Choose a device first (pair one on the Add a device page).", C.DANGER)
            return
        device_name = self.peer_box.get().split("  [")[0].strip()   # 'NAME  [AA:BB..]' -> 'NAME'
        self.chat.connect(self.get_mode(), address, device_name)
        self.connect_button.set(text="Connecting...")
        self.connect_button.set_enabled(False)
        self._set_status(f"Connecting to {self.peer_box.get()}...", C.ACCENT)

    def _send(self) -> None:
        text = self.text.get()
        if not text.strip() or not self.chat.connected:
            return
        if len(text) > MAX_MESSAGE_LENGTH:
            text = text[:MAX_MESSAGE_LENGTH]
        message = self.chat.send(text)
        if message:
            self.text.set("")
            self.add_message(message, mine=True)

    # -------------------------------------------------------------- called by the app on chat events

    def show_connected(self, peer: dict) -> None:
        how = "connected to you" if peer["incoming"] else "connected"
        self._set_status(f"Chatting with {peer['name']}  ({how})", C.SUCCESS)
        self.connect_button.set(text="Disconnect", icon=Icons.CANCEL, kind="danger")
        self.connect_button.set_enabled(True)
        self.peer_box.state(["disabled"])
        self._set_input_enabled(True)
        self.add_notice(f"Connected to {peer['name']}")
        self.entry.focus_set()

    def show_disconnected(self, reason: str, color: str = C.MUTED) -> None:
        self._set_status(reason, color)
        self.connect_button.set(text="Connect", icon=Icons.CHAT, kind="primary")
        self.connect_button.set_enabled(True)
        self.peer_box.state(["!disabled"])
        self._set_input_enabled(False)

    def add_message(self, message: dict, mine: bool) -> None:
        """One chat bubble: mine on the right (blue), theirs on the left."""
        self._start_conversation()
        row = tk.Frame(self.messages.inner, bg=C.INPUT, padx=px(12), pady=px(4))
        row.pack(fill="x")
        side, bubble_bg, text_fg = ("right", C.ACCENT, C.WHITE) if mine else ("left", C.SURFACE, C.TEXT)

        box = tk.Frame(row, bg=C.INPUT)
        box.pack(side=side)
        who = "You" if mine else message["name"]
        label(box, f"{who}  ·  {message['time']}", font=F.SMALL, fg=C.MUTED).pack(
            anchor="e" if mine else "w")
        tk.Label(box, text=message["text"], font=F.BODY, bg=bubble_bg, fg=text_fg, justify="left",
                 wraplength=px(BUBBLE_WIDTH), padx=px(12), pady=px(7)).pack(anchor="e" if mine else "w")
        self._scroll_to_end()

    def add_notice(self, text: str) -> None:
        """A small centered line such as 'Connected to SAAD-LAPTOP'."""
        self._start_conversation()
        label(self.messages.inner, text, font=F.SMALL, fg=C.MUTED).pack(pady=px(6))
        self._scroll_to_end()

    def set_devices(self, values: list[str]) -> None:
        self.peer_box["values"] = values

    # -------------------------------------------------------------- helpers

    def _start_conversation(self) -> None:
        if self.message_count == 0:
            self.messages.clear()   # remove the "No messages yet" placeholder
        self.message_count += 1

    def _scroll_to_end(self) -> None:
        self.messages.update_idletasks()
        self.messages.canvas.config(scrollregion=self.messages.canvas.bbox("all"))
        self.messages.canvas.yview_moveto(1.0)

    def _set_status(self, text: str, color: str) -> None:
        self.status_dot.config(fg=color)
        self.status_text.config(text=text, fg=C.TEXT if color == C.SUCCESS else color)

    def _set_input_enabled(self, enabled: bool) -> None:
        self.entry.state(["!disabled"] if enabled else ["disabled"])
        self.send_button.set_enabled(enabled)
