"""
Chat: send text messages to a nearby PC over the same kind of socket used
for files (Bluetooth RFCOMM or TCP), with the same message framing
(protocol.py).

How it works
------------
* While the app is open, every PC *listens* for chats on its own channel
  (RFCOMM channel 5, or TCP port 50008), separate from file sharing (4 / 50007),
  so you can chat and share a file at the same time.
* To start a chat, one PC *connects* to the other (it is the client, the other
  is the server). After a short handshake both sides are equal: each can send
  CHAT_MSG at any time.
* One conversation at a time. A third PC that calls gets CHAT_BUSY.

Threads
-------
    listener thread   accept() loop, waits for incoming chats
    connect thread    connects to another PC (so the GUI does not freeze)
    reader thread     reads incoming messages of the open conversation
    GUI thread        calls send() / disconnect()

Like the file tasks, ChatService never touches the GUI. It puts events into
the queue the GUI reads every 100 ms:

    ("chat_ready", (listening: bool, message))
    ("chat_connected", {"name", "address", "incoming"})
    ("chat_message", {"name", "text", "time"})
    ("chat_closed", "reason")
    ("chat_failed", "reason")      # could not connect
"""

import queue
import socket
import threading
import time

from . import transport
from .protocol import MessageType, ProtocolError, expect_message, receive_message, send_message

CHAT_BLUETOOTH_CHANNEL = 5
CHAT_TCP_PORT = 50008
MAX_MESSAGE_LENGTH = 2000      # characters in one message
HANDSHAKE_TIMEOUT = 10         # seconds to wait for CHAT_HELLO / CHAT_ACCEPT
ACCEPT_POLL_SECONDS = 1.0      # how often the listener checks whether to stop

_NETWORK_ERRORS = (OSError, ConnectionError, ProtocolError, ValueError, KeyError)


def chat_port(mode: str) -> int:
    return CHAT_BLUETOOTH_CHANNEL if mode == transport.BLUETOOTH else CHAT_TCP_PORT


# Windows socket errors when connecting
WSAETIMEDOUT = 10060       # no answer at all: PC off, out of range, Bluetooth off
WSAECONNREFUSED = 10061    # PC answered, but nobody listens on that port (TCP)
WSAEHOSTDOWN = 10064       # PC answered, but nobody listens on that channel (Bluetooth)
WSAECONNRESET = 10054
RETRY_ERRORS = (WSAEHOSTDOWN, WSAECONNRESET)


def explain_connect_error(error: Exception, who: str) -> str:
    """Turn a socket error into advice the user can act on."""
    code = getattr(error, "winerror", None)
    if code == WSAETIMEDOUT or isinstance(error, socket.timeout):
        return (f"{who} did not answer. Check that it is turned on, close to this PC "
                "and has Bluetooth on.")
    if code in (WSAECONNREFUSED, WSAEHOSTDOWN, WSAECONNRESET):
        return (f"{who} is reachable but not accepting chats. Open P2P Share on it "
                "(the new version with Chat), then try again.")
    if "already chatting" in str(error):
        return f"{who} is already chatting with someone else. Try again later."
    return f"Could not start the chat with {who}: {error}"


class ChatService:
    def __init__(self, events: queue.Queue, name: str):
        self.events = events
        self.name = name                      # our device name, sent in the handshake

        self._lock = threading.Lock()         # protects the fields below
        self._sock: socket.socket | None = None
        self._peer: dict | None = None
        self._connecting = False

        self._listen_mode: str | None = None
        self._listen_stop: threading.Event | None = None

    # ================================================================ state

    @property
    def connected(self) -> bool:
        return self._sock is not None

    @property
    def busy(self) -> bool:
        """Connected, or in the middle of connecting."""
        return self._sock is not None or self._connecting

    @property
    def peer_name(self) -> str:
        return self._peer["name"] if self._peer else ""

    # ================================================================ listening

    def start_listening(self, mode: str) -> None:
        """Wait for incoming chats in this mode (restarts if the mode changed)."""
        if self._listen_mode == mode:
            return
        self.stop_listening()
        stop = threading.Event()
        self._listen_mode, self._listen_stop = mode, stop
        threading.Thread(target=self._listen, args=(mode, stop), daemon=True).start()

    def stop_listening(self) -> None:
        if self._listen_stop:
            self._listen_stop.set()
        self._listen_mode, self._listen_stop = None, None

    def _listen(self, mode: str, stop: threading.Event) -> None:
        """Listener thread. Keeps listening until stop is set, whatever goes wrong."""
        port = chat_port(mode)
        while not stop.is_set():
            try:
                server = transport.create_server_socket(mode, port)
            except OSError as error:
                self.events.put(("chat_ready", (False, f"Chat is not listening ({mode}, port/channel {port}): {error}")))
                if self._listen_stop is stop:
                    self._listen_mode = None      # the app's status check retries in a few seconds
                return

            server.settimeout(ACCEPT_POLL_SECONDS)
            self.events.put(("chat_ready", (True, f"Chat is ready: others can message you ({mode}, port/channel {port}).")))
            with server:
                self._accept_loop(server, stop)
            if not stop.is_set():
                time.sleep(1)                     # the server socket broke: make a new one

    def _accept_loop(self, server: socket.socket, stop: threading.Event) -> None:
        failures = 0
        while not stop.is_set():
            try:
                connection, address = server.accept()
            except socket.timeout:
                continue
            except OSError:
                # A caller that hangs up before we accept it (common over Bluetooth)
                # makes accept() fail once. That must not stop the chat listener.
                failures += 1
                if failures >= 5:
                    return                        # the socket itself is broken: recreate it
                time.sleep(0.2)
                continue
            failures = 0
            # Handshake in its own thread, so a slow caller cannot block other callers.
            threading.Thread(target=self._answer, args=(connection, address[0]), daemon=True).start()

    def _answer(self, connection: socket.socket, address: str) -> None:
        """Handshake for an incoming chat (we are the server)."""
        try:
            connection.settimeout(HANDSHAKE_TIMEOUT)
            header, _ = expect_message(connection, MessageType.CHAT_HELLO)
            peer = {"name": header.get("name") or address, "address": address, "incoming": True}
            with self._lock:
                if self.busy:
                    send_message(connection, MessageType.CHAT_BUSY)
                    connection.close()
                    return
                send_message(connection, MessageType.CHAT_ACCEPT, name=self.name)
                self._open(connection, peer)
        except _NETWORK_ERRORS:
            connection.close()

    # ================================================================ connecting

    def connect(self, mode: str, address: str, label: str = "") -> None:
        """Start a chat with another PC (in the background). label = name shown in errors."""
        with self._lock:
            if self.busy:
                return
            self._connecting = True
        threading.Thread(target=self._connect, args=(mode, address, label or address), daemon=True).start()

    def _connect(self, mode: str, address: str, label: str) -> None:
        sock = None
        try:
            sock = self._open_socket(mode, address)
            sock.settimeout(HANDSHAKE_TIMEOUT)
            send_message(sock, MessageType.CHAT_HELLO, name=self.name)
            header, _ = expect_message(sock, MessageType.CHAT_ACCEPT, MessageType.CHAT_BUSY)
            if header["type"] == MessageType.CHAT_BUSY:
                raise ConnectionError("that PC is already chatting with someone else")
            peer = {"name": header.get("name") or address, "address": address, "incoming": False}
            with self._lock:
                self._connecting = False
                self._open(sock, peer)
        except _NETWORK_ERRORS as error:
            if sock:
                sock.close()
            with self._lock:
                self._connecting = False
            self.events.put(("chat_failed", explain_connect_error(error, label)))

    @staticmethod
    def _open_socket(mode: str, address: str) -> socket.socket:
        """Connect; try once more after a short pause, because Windows Bluetooth often
        refuses a new link right after the previous one was closed."""
        try:
            return transport.connect_to_peer(mode, address, chat_port(mode))
        except OSError as error:
            if getattr(error, "winerror", None) not in RETRY_ERRORS:
                raise
        time.sleep(2)
        return transport.connect_to_peer(mode, address, chat_port(mode))

    # ================================================================ the conversation

    def _open(self, sock: socket.socket, peer: dict) -> None:
        """Both sides call this after the handshake. Caller holds self._lock."""
        sock.settimeout(None)   # a chat can be quiet for a long time
        self._sock, self._peer = sock, peer
        self.events.put(("chat_connected", dict(peer)))
        threading.Thread(target=self._read, args=(sock, peer), daemon=True).start()

    def _read(self, sock: socket.socket, peer: dict) -> None:
        """Reader thread: show every message the other PC sends."""
        reason = f"{peer['name']} left the chat."
        try:
            while True:
                header, _ = receive_message(sock)
                if header.get("type") == MessageType.CHAT_BYE:
                    break
                if header.get("type") == MessageType.CHAT_MSG:
                    self.events.put(("chat_message", {"name": peer["name"],
                                                      "text": str(header.get("text", ""))[:MAX_MESSAGE_LENGTH],
                                                      "time": header.get("time", "")}))
        except _NETWORK_ERRORS:
            reason = f"Connection to {peer['name']} was lost."
        self._close(sock, reason)

    def send(self, text: str) -> dict | None:
        """Send one message. Returns it (for showing in the chat), or None if it failed."""
        text = text.strip()[:MAX_MESSAGE_LENGTH]
        sock = self._sock
        if not text or sock is None:
            return None
        message = {"name": self.name, "text": text, "time": time.strftime("%H:%M")}
        try:
            send_message(sock, MessageType.CHAT_MSG, text=text, time=message["time"])
        except _NETWORK_ERRORS:
            self._close(sock, f"Connection to {self.peer_name} was lost.")
            return None
        return message

    def disconnect(self) -> None:
        """Leave the chat: say goodbye, then close."""
        sock = self._sock
        if sock is None:
            return
        try:
            send_message(sock, MessageType.CHAT_BYE)
        except _NETWORK_ERRORS:
            pass
        self._close(sock, "You left the chat.")

    def _close(self, sock: socket.socket, reason: str) -> None:
        """Close one conversation (only once, even if two threads get here)."""
        with self._lock:
            if self._sock is not sock:
                return                       # already closed
            self._sock, self._peer = None, None
        try:
            sock.shutdown(socket.SHUT_RDWR)  # wakes up the reader thread
        except OSError:
            pass
        sock.close()
        self.events.put(("chat_closed", reason))

    def close(self) -> None:
        """App is closing."""
        self.disconnect()
        self.stop_listening()
