# P2P Share: Bluetooth File Sharing for Windows

P2P Share is a Windows desktop application for transferring files directly
between two nearby PCs over Bluetooth, with no internet connection and no
central server. A sender publishes a file under a short sharing code, the
receiver enters that code to download it, and every transfer is verified
with a SHA-256 checksum.

The application was developed as a Computer Networks lab project. It is
written in Python using only the standard library (Tkinter for the
interface, raw sockets for the transport).

## Quick Start

**Option 1: Install the app (no Python needed)**

Download `P2PShare-Setup.exe` from the [Releases](../../releases) page, run it,
and follow the setup wizard. See [Installation](#installation) for details.

**Option 2: Run from source (Python 3.10+)**

```powershell
git clone https://github.com/Abdullah-AI122/bluetooth-p2p-file-share.git
cd P2P_Network
python main.py
```

No additional packages are required. Open the app on both PCs, pair them with
**Add a device**, then use **Send a file** on one PC and **Receive a file** on
the other. See [Usage](#usage) for the full walkthrough.

## How It Works
- **Transport:** Raw Bluetooth sockets (RFCOMM) over Python standard library
- **Discovery:** Sender publishes a file under a short sharing code
- **Integrity:** Full-file SHA-256 checksum verification after transfer
- **UI:** Tkinter desktop interface

## Contributing
Contributions are welcome! Please keep the project **standard-library only** (no external pip dependencies).

1. Fork the repository and create a branch (`git checkout -b feature/your-feature`).
2. Test your changes on two Windows PCs (or loopback if applicable).
3. Open a Pull Request describing what changed and how you tested it.

### Good First Contributions
- [ ] Reconnect-and-resume support for dropped Bluetooth connections
- [ ] Progress bar with transfer speed and ETA
- [ ] Better error messages for pairing/timeout issues
- [ ] Support for transferring multiple files / folders

## Known Limitations
- Windows only
- Requires Bluetooth to be enabled and devices paired beforehand

## License
[MIT](LICENSE)

## Features

- **Direct peer-to-peer transfer** over Bluetooth RFCOMM, with no server or cloud service involved.
- **Sharing codes**: a receiver can only download a file if they have the sender's code.
- **Integrity verification**: files are sent in 32 KB chunks, acknowledged one by one, and checked with SHA-256.
- **Seeding**: anyone who has received a complete file can share it again, becoming a seeder.
- **Built-in device management**: scan, pair and remove Bluetooth devices from within the app.
- **Chat**: real-time text chat with a nearby PC, running alongside file transfers.
- **TCP mode**: the same protocol over TCP/IP, for testing and for traffic analysis in Wireshark.
- **Windows installer**: a setup wizard that installs the app per user, without admin rights.

## Requirements

- Windows 10 or Windows 11
- A Bluetooth adapter (not required in TCP mode)
- Python 3.10 or later, only to run or build from source

## Installation

1. Download `P2PShare-Setup.exe` from the [Releases](../../releases) page.
2. Run the installer. If Windows shows *"Windows protected your PC"*, click
   **More info**, then **Run anyway**. This warning appears because the
   executable is not digitally signed.
3. Follow the setup wizard: accept the license agreement, choose an install
   folder and shortcuts, then click **Install**.
4. Launch **Bluetooth P2P File Sharing** from the Desktop or the Start Menu.

The application is installed to `%LOCALAPPDATA%\Programs\P2PShare`.

To uninstall, open **Settings > Apps > Installed apps**, select
*Bluetooth P2P File Sharing* and click **Uninstall**. Received files are kept.

### Smart App Control

On Windows 11 PCs with **Smart App Control** enabled, unsigned applications
are blocked and no "Run anyway" option is offered. This does not indicate
that the application is harmful; Windows cannot verify its publisher. You can:

- **Run from source** (see [Running from source](#running-from-source)). The
  Python interpreter is signed, so it is not blocked.
- **Disable Smart App Control** in **Windows Security > App & browser control >
  Smart App Control settings**. Note that on many Windows versions it cannot be
  re-enabled without reinstalling Windows, so do this only on a test machine.

The permanent fix is to sign the installer with a trusted code-signing
certificate, such as one from Microsoft Trusted Signing. A self-signed
certificate does not help.

## Usage

### Pairing two PCs

1. Open P2P Share on both PCs with Bluetooth enabled. While the app is open,
   the PC is discoverable by nearby devices.
2. On one PC, click **Add a device** in the sidebar.
3. The app scans for about 10 seconds. Click **Pair** next to the other PC.
4. Both PCs display a Windows pairing prompt with a PIN. If the PINs match,
   confirm on both. The PC now appears in the **Sender device** list.

Paired devices can be removed from the same page. To stop this PC from
being discoverable, clear **Visible to nearby devices** at the bottom of the sidebar.

### Bluetooth status and device name

The sidebar shows the Bluetooth status and the name of this PC.

- If the status reads **Bluetooth is off**, click it and the app turns Bluetooth on.
- Click the edit button next to the device name to rename it. Select **Also
  rename this PC in Windows** to change the Windows computer and Bluetooth
  name as well. This requires administrator permission and a restart.

### Sending a file

1. Click **Send a file** in the sidebar and choose a file.
2. Click **Start sharing**. A sharing code such as `K7P-2QX` is generated;
   click **Copy code** and give it to the receiver.
3. Keep the app open until the transfer is complete, then click **Stop sharing**.

The **Receivers** tab shows each connected receiver and its live status
(*Downloading 45%*, *Wrong code* or *Seeder*), along with the list of peers
that hold the complete file.

### Receiving a file

1. Click **Receive a file** in the sidebar.
2. Select the sender PC under **Sender device**.
3. Enter the sharing code and click **Download**.
4. The file is saved (by default to your Downloads folder) once its SHA-256
   checksum has been verified.

The **Received files** tab keeps a history of received files, with the sender
and the known seeders. From there you can open a file, show it in its folder,
share it onward to become a seeder, or remove it from the list (the file itself is kept).

Both PCs must use the same RFCOMM channel (default: 4) or TCP port.

### Chat

1. Open P2P Share on both PCs in the same mode (Bluetooth or TCP). The app
   accepts incoming chats automatically while it is running.
2. Click **Chat**, select the other PC under **Device** and click **Connect**.
3. Type a message and press **Enter** or click **Send**.
4. Incoming messages received on another page are indicated as **Chat (1)** in
   the menu, together with a notification sound.
5. Click **Disconnect** to end the conversation.

Chat runs on its own channel (RFCOMM 5 / TCP 50008), separate from file
sharing (RFCOMM 4 / TCP 50007), so both can be used at the same time. Only one
chat session is allowed at a time; additional callers are told the peer is busy.

### TCP mode

Select **TCP** in the sidebar on both PCs, or run two instances on one PC and
connect to `127.0.0.1`. The protocol is identical to Bluetooth mode, so the
traffic can be captured in Wireshark with the display filter:

```
tcp.port == 50007 || tcp.port == 50008
```

## Development

### Running from source

```powershell
python main.py
```

No third-party packages are required to run the application.

### Building the installer

Run `build.bat`, or:

```powershell
python setup.py
```

The script removes any previous build and produces a fresh
`dist\P2PShare-Setup.exe`. PyInstaller is installed automatically if it is missing.

### Project structure

```
main.py                 Application entry point
build.bat               Builds the installer (wrapper around setup.py)
setup.py                Builds the app and installer with PyInstaller
assets/                 Application icon (.ico and .png)
tools/make_icon.py      Generates the icon (requires Pillow)
p2p_share/
    protocol.py         Message framing and message types
    transport.py        Bluetooth and TCP sockets (server and client)
    sender.py           FileSender: validates codes and sends file chunks
    receiver.py         FileReceiver: downloads and verifies files
    chat.py             ChatService: listener, connection and messaging
    chat_page.py        Chat page user interface
    winbt.py            Windows Bluetooth API: scan, pair, unpair, name, visibility
    radio.py            Bluetooth radio status, power and PC renaming
    storage.py          Settings and received-files history (%APPDATA%\P2PShare)
    device_page.py      Device discovery and pairing page
    dialogs.py          Rename dialog
    panels.py           Receivers/seeders and received-files lists
    utils.py            SHA-256 hashing, sharing codes, worker thread base class
    theme.py            Colors, fonts and icons
    widgets.py          Reusable UI components
    gui.py              Main window
installer/
    installer.py        Setup wizard
    license.txt         End user license agreement
```

### Protocol

Every message is framed as:

```
[4-byte header length][JSON header][payload bytes]
```

**File transfer**

| Message                     | Direction         | Fields                                                                     |
|-----------------------------|-------------------|----------------------------------------------------------------------------|
| `HELLO`                     | Receiver → Sender | `code`, `name`                                                             |
| `ACCEPT`                    | Sender → Receiver | none                                                                       |
| `REJECT`                    | Sender → Receiver | `reason`                                                                   |
| `METADATA`                  | Sender → Receiver | `name`, `size`, `chunk_size`, `chunks`, `sha256`, `sender_name`, `seeders` |
| `CHUNK`                     | Sender → Receiver | `index`, followed by up to 32 KB of file data                              |
| `ACK`                       | Receiver → Sender | `index`                                                                    |
| `DONE`                      | Sender → Receiver | none                                                                       |
| `VERIFY_OK` / `VERIFY_FAIL` | Receiver → Sender | none                                                                       |

**Chat** (same framing, separate channel/port)

| Message                     | Direction       | Fields                         |
|-----------------------------|-----------------|--------------------------------|
| `CHAT_HELLO`                | Caller → Callee | `name`                         |
| `CHAT_ACCEPT` / `CHAT_BUSY` | Callee → Caller | `name` (accept only)           |
| `CHAT_MSG`                  | Both directions | `text`, `time`                 |
| `CHAT_BYE`                  | Both directions | none; the socket is then closed |

### Threading model

The Tkinter window runs on the main thread. Sending and receiving run on
background threads so the interface stays responsive. Background threads never
access Tkinter directly; they post events (`log`, `progress`, `finished`) to a
`queue.Queue`, which the GUI polls every 100 ms.

Chat uses the same queue (`chat_connected`, `chat_message`, `chat_closed`) with
three kinds of threads: a listener that is always accepting connections, a
connect thread so that connecting never blocks the window, and a reader thread
per conversation. Outgoing messages are sent directly from the GUI thread.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Windows protected your PC" | Click **More info**, then **Run anyway**. The installer is not signed. |
| "Smart App Control blocked an app" | See [Smart App Control](#smart-app-control). |
| Status shows **Bluetooth is off** | Click the status indicator to turn Bluetooth on. |
| The sender device list is empty | Click **Add a device** and pair the other PC. |
| The other PC is not found when scanning | Make sure P2P Share is open on the other PC with Bluetooth on, then click **Scan again**. |
| Could not connect / connection timed out | The sender must click **Start sharing** first, both PCs must use the same channel, and the PCs should be close together. |
| "Wrong sharing code" | Confirm the code with the sender. Codes are not case-sensitive. |
| "Could not start the chat" | P2P Share must be running on the other PC in the same mode. In TCP mode, allow the app through Windows Firewall. |
| Windows Firewall prompt in TCP mode | Allow access on private networks. |
| Setup reports that P2PShare is running | Close P2P Share, including from the system tray, and run the setup again. |
| Explorer shows an old icon after rebuilding | Windows caches icons. Press **F5** in the folder, or sign out and back in. |
| Transfers are slow | Bluetooth typically achieves 100 to 250 KB/s. Use TCP mode for large files. |

## License

Distributed under the terms in [installer/license.txt](installer/license.txt).
Free for personal and educational use.
