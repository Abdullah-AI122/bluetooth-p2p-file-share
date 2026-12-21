"""
The wire protocol: how the two peers talk to each other.

Every message on the connection has the same three parts:

    +----------------+---------------------+------------------------+
    | 4 bytes        | N bytes             | M bytes                |
    | header length N| JSON header         | payload (optional)     |
    +----------------+---------------------+------------------------+

The JSON header always has a "type" field (see MessageType below) and a
"payload_len" field (M). Other fields depend on the message type.

Conversation (receiver = client, sender = server):

    Receiver                    Sender
       |  HELLO {code, name}       |   name = receiver's device name
       | ------------------------> |
       |  ACCEPT  or  REJECT       |
       | <------------------------ |
       |  METADATA {name, size,    |
       |   chunks, sha256,         |
       |   sender_name, seeders}   |   seeders = peers with the full file
       | <------------------------ |
       |  CHUNK {index} + bytes    |   repeated for every chunk
       | <------------------------ |
       |  ACK {index}              |
       | ------------------------> |
       |  DONE                     |
       | <------------------------ |
       |  VERIFY_OK / VERIFY_FAIL  |
       | ------------------------> |

Chat (same framing, its own channel/port, see chat.py):

    Caller                      Callee (always listening)
       |  CHAT_HELLO {name}        |
       | ------------------------> |
       |  CHAT_ACCEPT {name}       |   or CHAT_BUSY if already chatting
       | <------------------------ |
       |  CHAT_MSG {text, time}    |   any number, in both directions
       | <-----------------------> |
       |  CHAT_BYE                 |   either side, then the socket closes
       | <-----------------------> |
"""

import json
import socket
import struct

# Size of each file piece sent in one CHUNK message.
CHUNK_SIZE = 32 * 1024  # 32 KB

# Safety limit so a broken peer cannot make us allocate huge buffers.
MAX_HEADER_SIZE = 64 * 1024
MAX_PAYLOAD_SIZE = 1024 * 1024


class MessageType:
    HELLO = "HELLO"              # receiver -> sender: here is my sharing code
    ACCEPT = "ACCEPT"            # sender -> receiver: code is correct
    REJECT = "REJECT"            # sender -> receiver: code is wrong
    METADATA = "METADATA"        # sender -> receiver: file information
    CHUNK = "CHUNK"              # sender -> receiver: one piece of the file
    ACK = "ACK"                  # receiver -> sender: chunk received
    DONE = "DONE"                # sender -> receiver: all chunks sent
    VERIFY_OK = "VERIFY_OK"      # receiver -> sender: SHA-256 matches
    VERIFY_FAIL = "VERIFY_FAIL"  # receiver -> sender: SHA-256 does not match

    # Chat
    CHAT_HELLO = "CHAT_HELLO"    # caller -> callee: I want to chat, here is my name
    CHAT_ACCEPT = "CHAT_ACCEPT"  # callee -> caller: OK, here is my name
    CHAT_BUSY = "CHAT_BUSY"      # callee -> caller: already in another chat
    CHAT_MSG = "CHAT_MSG"        # either way: one text message
    CHAT_BYE = "CHAT_BYE"        # either way: leaving the chat


class ProtocolError(Exception):
    """Raised when the other peer sends something unexpected."""


def send_message(sock: socket.socket, msg_type: str, payload: bytes = b"", **fields) -> None:
    """Send one message (header + optional payload) over the socket."""
    header = {"type": msg_type, "payload_len": len(payload), **fields}
    header_bytes = json.dumps(header).encode("utf-8")

    # ">I" = 4-byte unsigned integer, big-endian (network byte order).
    sock.sendall(struct.pack(">I", len(header_bytes)) + header_bytes + payload)


def receive_message(sock: socket.socket) -> tuple[dict, bytes]:
    """Receive one message. Returns (header, payload)."""
    (header_len,) = struct.unpack(">I", _receive_exactly(sock, 4))
    if header_len > MAX_HEADER_SIZE:
        raise ProtocolError(f"Header too large: {header_len} bytes")

    header = json.loads(_receive_exactly(sock, header_len).decode("utf-8"))

    payload_len = header.get("payload_len", 0)
    if payload_len > MAX_PAYLOAD_SIZE:
        raise ProtocolError(f"Payload too large: {payload_len} bytes")

    payload = _receive_exactly(sock, payload_len) if payload_len else b""
    return header, payload


def expect_message(sock: socket.socket, *expected_types: str) -> tuple[dict, bytes]:
    """Receive one message and check that its type is one we expect."""
    header, payload = receive_message(sock)
    if header.get("type") not in expected_types:
        raise ProtocolError(
            f"Expected {' or '.join(expected_types)}, got {header.get('type')}"
        )
    return header, payload


def _receive_exactly(sock: socket.socket, count: int) -> bytes:
    """
    Read exactly `count` bytes.

    sock.recv() may return fewer bytes than asked for, because data
    arrives in pieces. So we keep reading until we have everything.
    """
    buffer = bytearray()
    while len(buffer) < count:
        piece = sock.recv(count - len(buffer))
        if not piece:
            raise ConnectionError("Connection closed by the other peer")
        buffer.extend(piece)
    return bytes(buffer)
