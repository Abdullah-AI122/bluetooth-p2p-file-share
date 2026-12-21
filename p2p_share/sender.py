"""
The sender side: share one file and wait for receivers to connect.

The sender acts as the *server*: it listens on a Bluetooth channel (or TCP
port) and, for every receiver that connects with the right sharing code,
sends the file in chunks.

It also keeps a list of "seeders": peers that have the complete, verified
file (the sender itself plus every receiver that finished). That list is
sent to each new receiver inside the METADATA message.
"""

import itertools
import math
import queue
import socket
from pathlib import Path

from . import transport
from .protocol import CHUNK_SIZE, MessageType, ProtocolError, expect_message, send_message
from .utils import BackgroundTask, format_size, generate_sharing_code, normalize_code, sha256_of_file


class PeerStatus:
    CONNECTING = "connecting"     # connected, code not checked yet
    REJECTED = "rejected"         # wrong sharing code
    DOWNLOADING = "downloading"
    SEEDING = "seeding"           # finished + verified: now has the full file
    FAILED = "failed"


class FileSender(BackgroundTask):
    """
    Shares one file until stop() is called.

    Extra event besides log/progress/finished:
        ("peer", {"id", "name", "address", "status", "percent"})
    sent whenever a receiver's state changes.
    """

    ACCEPT_POLL_SECONDS = 1.0  # how often we check whether stop() was called

    def __init__(self, file_path: Path, mode: str, port: int, events: queue.Queue,
                 name: str = "Sender"):
        super().__init__(events)
        self.file_path = Path(file_path)
        self.mode = mode
        self.port = port
        self.name = name
        self.sharing_code = generate_sharing_code()

        self.file_size = self.file_path.stat().st_size
        self.chunk_count = max(1, math.ceil(self.file_size / CHUNK_SIZE))
        self.file_hash = ""  # computed in the background, can be slow

        self.seeders = [name]               # who has the complete file
        self._peer_ids = itertools.count(1)

    # ------------------------------------------------------------ main loop

    def _run(self) -> None:
        self.log(f"Computing SHA-256 of '{self.file_path.name}' ({format_size(self.file_size)})...")
        try:
            self.file_hash = sha256_of_file(self.file_path)
        except OSError as error:
            self.finish(False, f"Could not read the file: {error}")
            return
        self.log(f"SHA-256: {self.file_hash}")

        try:
            server = transport.create_server_socket(self.mode, self.port)
        except OSError as error:
            self.finish(False, f"Could not start sharing: {error}")
            return

        server.settimeout(self.ACCEPT_POLL_SECONDS)
        self.log(f"Waiting for a receiver ({self.mode}, port/channel {self.port})...")

        with server:
            while not self.stopped:
                try:
                    connection, address = server.accept()
                except socket.timeout:
                    continue  # nobody yet, check stop() and wait again
                except OSError as error:
                    self.finish(False, f"Server error: {error}")
                    return

                with connection:
                    connection.settimeout(transport.TRANSFER_TIMEOUT)
                    self._serve_receiver(connection, address[0])

                if not self.stopped:
                    self.log("Still sharing. Waiting for the next receiver...")

        self.finish(True, "Sharing stopped.")

    # ------------------------------------------------------------ one receiver

    def _serve_receiver(self, connection: socket.socket, address: str) -> None:
        """Run the whole protocol with one connected receiver."""
        peer = {"id": next(self._peer_ids), "name": address, "address": address,
                "status": PeerStatus.CONNECTING, "percent": 0}
        self._update_peer(peer)
        self.log(f"Receiver connected: {address}")

        try:
            if not self._check_code(connection, peer):
                return
            self._send_metadata(connection)
            self._send_chunks(connection, peer)
            self._wait_for_verification(connection, peer)
        except (OSError, ConnectionError, ProtocolError) as error:
            self.log(f"Transfer to {peer['name']} failed: {error}")
            self._update_peer(peer, status=PeerStatus.FAILED)

    def _check_code(self, connection: socket.socket, peer: dict) -> bool:
        header, _ = expect_message(connection, MessageType.HELLO)
        peer["name"] = header.get("name") or peer["address"]

        if normalize_code(header.get("code", "")) != normalize_code(self.sharing_code):
            send_message(connection, MessageType.REJECT, reason="Wrong sharing code")
            self.log(f"Rejected {peer['name']}: wrong sharing code.")
            self._update_peer(peer, status=PeerStatus.REJECTED)
            return False

        send_message(connection, MessageType.ACCEPT)
        self.log(f"Sharing code accepted from {peer['name']}.")
        self._update_peer(peer, status=PeerStatus.DOWNLOADING)
        return True

    def _send_metadata(self, connection: socket.socket) -> None:
        send_message(
            connection,
            MessageType.METADATA,
            name=self.file_path.name,
            size=self.file_size,
            chunk_size=CHUNK_SIZE,
            chunks=self.chunk_count,
            sha256=self.file_hash,
            sender_name=self.name,
            seeders=list(self.seeders),
        )

    def _send_chunks(self, connection: socket.socket, peer: dict) -> None:
        self.log(f"Sending {self.chunk_count} chunk(s) to {peer['name']}...")
        bytes_sent = 0

        with open(self.file_path, "rb") as file:
            for index in range(self.chunk_count):
                if self.stopped:
                    raise ConnectionError("Sharing was stopped")

                data = file.read(CHUNK_SIZE)
                send_message(connection, MessageType.CHUNK, payload=data, index=index)

                # Wait until the receiver confirms this chunk.
                header, _ = expect_message(connection, MessageType.ACK)
                if header.get("index") != index:
                    raise ProtocolError(f"ACK for chunk {header.get('index')}, expected {index}")

                bytes_sent += len(data)
                self.progress(bytes_sent, self.file_size)

                percent = 100 if self.file_size == 0 else bytes_sent * 100 // self.file_size
                if percent != peer["percent"]:  # only report whole-percent changes
                    self._update_peer(peer, percent=percent)

        send_message(connection, MessageType.DONE)

    def _wait_for_verification(self, connection: socket.socket, peer: dict) -> None:
        header, _ = expect_message(connection, MessageType.VERIFY_OK, MessageType.VERIFY_FAIL)
        if header["type"] == MessageType.VERIFY_OK:
            self.log(f"{peer['name']} verified the file (SHA-256 matches) and is now a seeder.")
            if peer["name"] not in self.seeders:
                self.seeders.append(peer["name"])
            self._update_peer(peer, status=PeerStatus.SEEDING, percent=100)
        else:
            self.log(f"{peer['name']} reports a SHA-256 MISMATCH: the file was corrupted.")
            self._update_peer(peer, status=PeerStatus.FAILED)

    def _update_peer(self, peer: dict, **changes) -> None:
        peer.update(changes)
        self.events.put(("peer", dict(peer)))  # a copy: the GUI thread reads it later
