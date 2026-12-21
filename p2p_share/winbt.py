"""
Windows Bluetooth functions (pairing, scanning, radio name), called with ctypes.

Windows has a classic C library for Bluetooth, "bluetoothapis.dll". Python's
socket module can connect, but cannot scan or pair, so we call the library
directly. Everything here works without admin rights.

Main functions:
    radio_info()              -> (name, address) of this PC's Bluetooth radio
    set_discoverable(True)    -> let other PCs find this PC while scanning
    find_devices(scan=True)   -> nearby / paired devices
    pair(address)             -> pair with a device (Windows shows a PIN check)
    unpair(address)           -> remove a paired device
"""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

_bt = ctypes.WinDLL("bluetoothapis.dll")
_bt_ui = ctypes.WinDLL("bthprops.cpl")  # pairing (shows Windows' own PIN window)
_kernel32 = ctypes.WinDLL("kernel32")

ERROR_SUCCESS = 0
ERROR_CANCELLED = 1223
SECONDS_PER_TIMEOUT_UNIT = 1.28  # scan time is given in units of 1.28 s


# ======================================================================= C structures

class _SystemTime(ctypes.Structure):
    _fields_ = [(name, wintypes.WORD) for name in
                ("year", "month", "day_of_week", "day", "hour", "minute", "second", "ms")]


class _DeviceInfo(ctypes.Structure):          # BLUETOOTH_DEVICE_INFO
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("Address", ctypes.c_ulonglong),
        ("ulClassofDevice", wintypes.ULONG),
        ("fConnected", wintypes.BOOL),
        ("fRemembered", wintypes.BOOL),
        ("fAuthenticated", wintypes.BOOL),
        ("stLastSeen", _SystemTime),
        ("stLastUsed", _SystemTime),
        ("szName", wintypes.WCHAR * 248),
    ]


class _SearchParams(ctypes.Structure):        # BLUETOOTH_DEVICE_SEARCH_PARAMS
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("fReturnAuthenticated", wintypes.BOOL),
        ("fReturnRemembered", wintypes.BOOL),
        ("fReturnUnknown", wintypes.BOOL),
        ("fReturnConnected", wintypes.BOOL),
        ("fIssueInquiry", wintypes.BOOL),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", wintypes.HANDLE),
    ]


class _RadioInfo(ctypes.Structure):           # BLUETOOTH_RADIO_INFO
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("address", ctypes.c_ulonglong),
        ("szName", wintypes.WCHAR * 248),
        ("ulClassofDevice", wintypes.ULONG),
        ("lmpSubversion", wintypes.USHORT),
        ("manufacturer", wintypes.USHORT),
    ]


class _FindRadioParams(ctypes.Structure):     # BLUETOOTH_FIND_RADIO_PARAMS
    _fields_ = [("dwSize", wintypes.DWORD)]


def _declare(name, restype, *argtypes, library=_bt):
    function = getattr(library, name)
    function.restype, function.argtypes = restype, list(argtypes)


_declare("BluetoothFindFirstRadio", wintypes.HANDLE, ctypes.POINTER(_FindRadioParams), ctypes.POINTER(wintypes.HANDLE))
_declare("BluetoothFindRadioClose", wintypes.BOOL, wintypes.HANDLE)
_declare("BluetoothGetRadioInfo", wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(_RadioInfo))
_declare("BluetoothIsDiscoverable", wintypes.BOOL, wintypes.HANDLE)
_declare("BluetoothEnableDiscovery", wintypes.BOOL, wintypes.HANDLE, wintypes.BOOL)
_declare("BluetoothEnableIncomingConnections", wintypes.BOOL, wintypes.HANDLE, wintypes.BOOL)
_declare("BluetoothFindFirstDevice", wintypes.HANDLE, ctypes.POINTER(_SearchParams), ctypes.POINTER(_DeviceInfo))
_declare("BluetoothFindNextDevice", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_DeviceInfo))
_declare("BluetoothFindDeviceClose", wintypes.BOOL, wintypes.HANDLE)
_declare("BluetoothAuthenticateDeviceEx", wintypes.DWORD, wintypes.HWND, wintypes.HANDLE,
         ctypes.POINTER(_DeviceInfo), ctypes.c_void_p, ctypes.c_int, library=_bt_ui)
_declare("BluetoothRemoveDevice", wintypes.DWORD, ctypes.POINTER(ctypes.c_ulonglong))
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


# ======================================================================= helpers

@dataclass
class Device:
    name: str
    address: str          # "AA:BB:CC:DD:EE:FF"
    kind: str             # "Computer", "Phone", "Audio", ...
    paired: bool
    connected: bool


# "Major device class" bits 8-12 of the Class of Device number.
_DEVICE_KINDS = {1: "Computer", 2: "Phone", 3: "Network", 4: "Audio", 5: "Input", 6: "Imaging", 7: "Wearable"}


def _address_to_text(value: int) -> str:
    return ":".join(f"{(value >> shift) & 0xFF:02X}" for shift in range(40, -8, -8))


def _text_to_address(text: str) -> int:
    return int(text.replace(":", ""), 16)


class _Radio:
    """Context manager that opens the first Bluetooth radio (or gives None)."""

    def __enter__(self) -> wintypes.HANDLE | None:
        params = _FindRadioParams(ctypes.sizeof(_FindRadioParams))
        self.handle = wintypes.HANDLE()
        finder = _bt.BluetoothFindFirstRadio(ctypes.byref(params), ctypes.byref(self.handle))
        if not finder:
            self.handle = None
            return None
        _bt.BluetoothFindRadioClose(finder)
        return self.handle

    def __exit__(self, *_):
        if self.handle:
            _kernel32.CloseHandle(self.handle)


# ======================================================================= public functions

def radio_info() -> tuple[str, str] | None:
    """(name, address) of this PC's Bluetooth radio, or None if it is off / missing."""
    with _Radio() as radio:
        if radio is None:
            return None
        info = _RadioInfo(ctypes.sizeof(_RadioInfo))
        if _bt.BluetoothGetRadioInfo(radio, ctypes.byref(info)) != ERROR_SUCCESS:
            return None
        return info.szName, _address_to_text(info.address)


def is_discoverable() -> bool:
    with _Radio() as radio:
        return bool(radio and _bt.BluetoothIsDiscoverable(radio))


def set_discoverable(enabled: bool) -> bool:
    """Let other PCs find this PC when they scan. Returns True on success."""
    with _Radio() as radio:
        if radio is None:
            return False
        if enabled:
            _bt.BluetoothEnableIncomingConnections(radio, True)  # required before discovery
        return bool(_bt.BluetoothEnableDiscovery(radio, enabled))


def find_devices(scan: bool, scan_seconds: float = 8) -> list[Device]:
    """
    List Bluetooth devices.
      scan=False: only devices already paired (instant).
      scan=True:  also search for nearby devices (takes about scan_seconds).
    """
    params = _SearchParams(
        dwSize=ctypes.sizeof(_SearchParams),
        fReturnAuthenticated=True,
        fReturnRemembered=True,
        fReturnUnknown=scan,
        fReturnConnected=True,
        fIssueInquiry=scan,
        cTimeoutMultiplier=max(1, min(48, round(scan_seconds / SECONDS_PER_TIMEOUT_UNIT))),
        hRadio=None,  # search with all radios
    )
    info = _DeviceInfo(dwSize=ctypes.sizeof(_DeviceInfo))
    finder = _bt.BluetoothFindFirstDevice(ctypes.byref(params), ctypes.byref(info))
    if not finder:
        return []

    devices: dict[str, Device] = {}
    try:
        while True:
            address = _address_to_text(info.Address)
            kind = _DEVICE_KINDS.get((info.ulClassofDevice >> 8) & 0x1F, "Device")
            devices[address] = Device(
                name=info.szName or address, address=address, kind=kind,
                paired=bool(info.fAuthenticated), connected=bool(info.fConnected),
            )
            info = _DeviceInfo(dwSize=ctypes.sizeof(_DeviceInfo))
            if not _bt.BluetoothFindNextDevice(finder, ctypes.byref(info)):
                break
    finally:
        _bt.BluetoothFindDeviceClose(finder)

    # Computers first (only they can run this app), then by name.
    return sorted(devices.values(), key=lambda d: (d.kind != "Computer", d.name.lower()))


def pair(address: str, parent_window: int = 0) -> int:
    """
    Pair with a device. Windows shows its own small window to confirm the
    PIN on both PCs. Blocks until done; returns ERROR_SUCCESS (0) on success.
    """
    info = _DeviceInfo(dwSize=ctypes.sizeof(_DeviceInfo), Address=_text_to_address(address))
    with _Radio() as radio:
        if radio is None:
            return 1  # any non-zero = failed
        mitm_protection_required_general_bonding = 0x03
        return _bt_ui.BluetoothAuthenticateDeviceEx(parent_window, radio, ctypes.byref(info), None,
                                                 mitm_protection_required_general_bonding)


def unpair(address: str) -> bool:
    value = ctypes.c_ulonglong(_text_to_address(address))
    return _bt.BluetoothRemoveDevice(ctypes.byref(value)) == ERROR_SUCCESS
