"""
Check whether Bluetooth / the network is available, and turn Bluetooth on.

  * Checking is done with a quick socket test (takes a few milliseconds),
    so the GUI can check every few seconds.
  * Turning Bluetooth on uses the Windows "Radios" API (the same switch as
    in Quick Settings). Python cannot call it directly, so we run a short
    PowerShell script. If Windows refuses, we open Bluetooth settings.
"""

import base64
import os
import socket
import subprocess

# Possible states
ON = "on"
OFF = "off"
NO_ADAPTER = "no_adapter"

_WSAENETDOWN = 10050         # "A socket operation encountered a dead network" = radio off
_WSAEAFNOSUPPORT = 10047     # Bluetooth sockets not supported = no adapter / driver

# PowerShell: switch the Bluetooth radio on and print the result ("Allowed" = success).
_TURN_ON_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($operation, [Type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.Wait(-1) | Out-Null
    $task.Result
}
[Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) `
    ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$bluetooth = $radios | Where-Object { $_.Kind -eq 'Bluetooth' } | Select-Object -First 1
if ($null -eq $bluetooth) { 'NoRadio'; exit }
Await ($bluetooth.SetStateAsync('On')) ([Windows.Devices.Radios.RadioAccessStatus])
"""


def bluetooth_state() -> str:
    """Return ON, OFF or NO_ADAPTER."""
    if not hasattr(socket, "AF_BLUETOOTH"):
        return NO_ADAPTER
    try:
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as probe:
            probe.bind((socket.BDADDR_ANY, 0))  # only works if the radio is on
        return ON
    except OSError as error:
        if getattr(error, "winerror", None) == _WSAENETDOWN:
            return OFF
        return NO_ADAPTER


def turn_on_bluetooth() -> bool:
    """Switch the Bluetooth radio on. Returns True if Windows allowed it."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _TURN_ON_SCRIPT],
            capture_output=True, text=True, timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.stdout.strip().endswith("Allowed")


def network_address() -> str | None:
    """This PC's IP address on the local network, or None when offline."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))  # sends nothing, just picks a route
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith("127.") else address


def rename_windows_pc(new_name: str) -> str:
    """
    Rename the computer in Windows (this is also its Bluetooth name).

    Windows only allows this for administrators, so Windows shows its
    "Do you want to allow this app to make changes?" prompt. The new name
    is used after the next restart.
    Returns "ok", "cancelled" (user said No) or "failed".

    `new_name` must already be checked with storage.is_valid_windows_name()
    (only letters, digits and hyphens), so it is safe to put in a command.
    """
    rename = f"Rename-Computer -NewName {new_name} -Force -ErrorAction Stop"
    script = (
        "try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden "
        f"-ArgumentList '-NoProfile','-Command','{rename}'; exit $p.ExitCode }} "
        "catch { exit 1223 }"  # Start-Process throws when the prompt is refused
    )
    # -EncodedCommand avoids every quoting problem: base64 of the UTF-16 script.
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded],
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return {0: "ok", 1223: "cancelled"}.get(result.returncode, "failed")


def open_bluetooth_settings() -> None:
    os.startfile("ms-settings:bluetooth")


def open_network_settings() -> None:
    os.startfile("ms-settings:network")
