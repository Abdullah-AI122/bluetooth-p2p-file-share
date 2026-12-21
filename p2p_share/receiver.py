"""
The receiver side: connect to a sender, prove we know the sharing code,
download the file chunk by chunk and verify it with SHA-256.

The file is first written as '<name>.part'. It only gets its real name
once the hash matches, so a broken download never looks like a good file.
"""

import hashlib
import queue
import socket
import time
from pathlib import Path

from . import transport
from .protocol import MessageType, ProtocolError, expect_message, send_message
from .utils import BackgroundTask, format_size, unique_path


class FileReceiver(BackgroundTask):
    """
    Downloads one file from a sender.

    Extra events besides log/progress/finished:
        ("download_info", {"sender", "seeders"})   when the file information arrives
        ("received", {record for the history})    when the file is saved and verified
    """

    def __init__(self, mode: str, address: str, port: int, code: str,
                 save_folder: Path, events: queue.Queue, name: str = "Receiver"):
        super().__init__(events)
        self.mode = mode
        self.address = address
        self.port = port
        self.code = code
        self.save_folder = Path(save_folder)
        self.name = name
        self._socket: socket.socket | None = None

    def stop(self) -> None:
        """Cancel the download. Closing the socket wakes up a blocked recv()."""
        super().stop()
        if self._socket is not None:
            self._socket.close()

    # ------------------------------------------------------------ main flow

    def _run(self) -> None:
        self.log(f"Connecting to {self.address} ({self.mode}, port/channel {self.port})...")
        try:
            self._socket = transport.connect_to_peer(self.mode, self.address, self.port)
        except OSError as error:
            self.finish(False, f"Could not connect: {error}")
            return

        self.log("Connected.")
        try:
            with self._socket:
                if not self._send_code():
                    return
                metadata = self._receive_metadata()
                self._download(metadata)
        except (OSError, ConnectionError, ProtocolError, KeyError, ValueError) as error:
            message = "Download cancelled." if self.stopped else f"Transfer failed: {error}"
            self.finish(False, message)

    # ------------------------------------------------------------ steps

    def _send_code(self) -> bool:
        send_message(self._socket, MessageType.HELLO, code=self.code, name=self.name)
        header, _ = expect_message(self._socket, MessageType.ACCEPT, MessageType.REJECT)

        if header["type"] == MessageType.REJECT:
            self.finish(False, f"Sender rejected us: {header.get('reason', 'no reason given')}")
            return False

        self.log("Sharing code accepted by the sender.")
        return True

    def _receive_metadata(self) -> dict:
        metadata, _ = expect_message(self._socket, MessageType.METADATA)

        # Never trust a path from the network: keep only the file name,
        # so a sender cannot write to e.g. "..\..\Windows\file".
        metadata["name"] = Path(metadata["name"]).name or "received_file"

        metadata.setdefault("sender_name", self.address)
        metadata.setdefault("seeders", [metadata["sender_name"]])

        self.log(
            f"Incoming file: '{metadata['name']}', {format_size(metadata['size'])}, "
            f"{metadata['chunks']} chunk(s) from {metadata['sender_name']}"
        )
        self.log(f"Seeders of this file: {', '.join(metadata['seeders'])}")
        self.events.put(("download_info", {"sender": metadata["sender_name"],
                                           "seeders": list(metadata["seeders"])}))
        return metadata

    def _download(self, metadata: dict) -> None:
        final_path = unique_path(self.save_folder, metadata["name"])
        part_path = final_path.with_name(final_path.name + ".part")

        digest = hashlib.sha256()
        bytes_received = 0

        try:
            with open(part_path, "wb") as file:
                for expected_index in range(metadata["chunks"]):
                    header, data = expect_message(self._socket, MessageType.CHUNK)
                    if header.get("index") != expected_index:
                        raise ProtocolError(
                            f"Got chunk {header.get('index')}, expected {expected_index}"
                        )

                    file.write(data)
                    digest.update(data)  # hash while writing, no second pass needed
                    bytes_received += len(data)

                    send_message(self._socket, MessageType.ACK, index=expected_index)
                    self.progress(bytes_received, metadata["size"])

            expect_message(self._socket, MessageType.DONE)
        except BaseException:
            part_path.unlink(missing_ok=True)  # remove the half-written file
            raise

        self._verify(metadata, digest.hexdigest(), bytes_received, part_path, final_path)

    def _verify(self, metadata: dict, received_hash: str, bytes_received: int,
                part_path: Path, final_path: Path) -> None:
        self.log(f"Expected SHA-256: {metadata['sha256']}")
        self.log(f"Received SHA-256: {received_hash}")

        if received_hash == metadata["sha256"] and bytes_received == metadata["size"]:
            send_message(self._socket, MessageType.VERIFY_OK)
            part_path.rename(final_path)
            self.events.put(("received", {
                "name": final_path.name,
                "path": str(final_path),
                "size": metadata["size"],
                "sha256": received_hash,
                "sender": metadata["sender_name"],
                # We have the full file now, so we are a seeder too.
                "seeders": [*metadata["seeders"], f"{self.name} (you)"],
                "received_at": time.strftime("%Y-%m-%d %H:%M"),
            }))
            self.finish(True, f"File verified and saved to:\n{final_path}")
        else:
            send_message(self._socket, MessageType.VERIFY_FAIL)
            part_path.unlink(missing_ok=True)
            self.finish(False, "SHA-256 mismatch: the file was corrupted and has been deleted.")
