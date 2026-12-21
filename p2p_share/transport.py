"""
Transport layer: create the sockets used to carry the protocol.

Two modes are supported, both using ordinary Python sockets:

  * "bluetooth" - Bluetooth RFCOMM (the real project goal, works offline).
  * "tcp"       - TCP/IP over Wi-Fi/LAN or localhost. Useful for testing
                  on one PC and for capturing the protocol in Wireshark.

The rest of the app does not care which mode is used: both give back a
normal stream socket, so protocol.py works the same on top of either.

(Finding and pairing Bluetooth devices is in winbt.py.)
"""

import socket

BLUETOOTH = "bluetooth"
TCP = "tcp"

DEFAULT_BLUETOOTH_CHANNEL = 4   # RFCOMM channel (1-30)
DEFAULT_TCP_PORT = 50007

CONNECT_TIMEOUT = 20    # seconds to wait while connecting
TRANSFER_TIMEOUT = 30   # seconds without data before we give up


def create_server_socket(mode: str, port: int) -> socket.socket:
    """Create a listening socket that waits for a receiver to connect."""
    if mode == BLUETOOTH:
        server = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        address = (socket.BDADDR_ANY, port)
    else:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        address = ("0.0.0.0", port)

    try:
        server.bind(address)
        server.listen(1)
    except OSError:
        server.close()
        raise
    return server


def connect_to_peer(mode: str, address: str, port: int) -> socket.socket:
    """Connect to a sender that is waiting with create_server_socket()."""
    if mode == BLUETOOTH:
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    else:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    sock.settimeout(CONNECT_TIMEOUT)
    try:
        sock.connect((address, port))
    except OSError:
        sock.close()
        raise
    sock.settimeout(TRANSFER_TIMEOUT)
    return sock
