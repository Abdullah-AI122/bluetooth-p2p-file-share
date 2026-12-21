"""
Build the installer to send to users.

Usage (from the project folder):

    python setup.py

Result:
    dist/P2PShare-Setup.exe   <- send THIS file to users

What happens:
  1. The app (main.py) is built into P2PShare.exe with PyInstaller.
  2. The installer (installer/installer.py) is built into P2PShare-Setup.exe,
     with P2PShare.exe and README.md packed inside it.

When a user runs P2PShare-Setup.exe it installs the app into its own folder,
adds Desktop / Start Menu shortcuts and an uninstaller.
If PyInstaller is missing, this script installs it first.
"""

import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP_NAME = "P2PShare"
SETUP_NAME = "P2PShare-Setup"

APP_VERSION = (1, 0, 0, 0)
PUBLISHER = "Computer Networks Lab Project"

PROJECT_DIR = Path(__file__).resolve().parent
DIST_DIR = PROJECT_DIR / "dist"
BUILD_DIR = PROJECT_DIR / "build"
ICON = PROJECT_DIR / "assets" / "icon.ico"

# The "Details" tab in a .exe's Properties window (PyInstaller version-file format).
VERSION_INFO_TEMPLATE = """
VSVersionInfo(
  ffi=FixedFileInfo(filevers={version}, prodvers={version}),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{publisher}'),
      StringStruct('FileDescription', '{description}'),
      StringStruct('FileVersion', '{dotted}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('OriginalFilename', '{name}.exe'),
      StringStruct('ProductName', 'P2P Share - Bluetooth File Sharing'),
      StringStruct('ProductVersion', '{dotted}'),
      StringStruct('LegalCopyright', 'Academic project. Free for educational use.')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def ensure_pyinstaller() -> None:
    """Install PyInstaller with pip if it is not available yet."""
    if importlib.util.find_spec("PyInstaller") is None:
        print("PyInstaller not found, installing it...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])


def write_version_file(name: str, description: str) -> Path:
    """Create the version-info file that PyInstaller embeds into the .exe."""
    path = BUILD_DIR / f"{name}_version.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(VERSION_INFO_TEMPLATE.format(
        version=APP_VERSION, dotted=".".join(map(str, APP_VERSION)),
        publisher=PUBLISHER, description=description, name=name,
    ), encoding="utf-8")
    return path


def pyinstaller(script: Path, name: str, description: str, *extra_args: str,
                output_dir: Path = DIST_DIR) -> Path:
    """Build one GUI .exe from a script into output_dir and return its path."""
    import PyInstaller.__main__

    PyInstaller.__main__.run([
        str(script),
        "--name", name,
        "--onefile",          # everything inside one .exe
        "--windowed",         # GUI app: no black console window
        "--clean",            # start from a clean cache
        "--noconfirm",        # overwrite old builds without asking
        "--icon", str(ICON),  # the .exe file icon (Explorer, taskbar, shortcuts)
        "--version-file", str(write_version_file(name, description)),
        "--add-data", f"{ICON};assets",                       # title-bar icon
        "--add-data", f"{ICON.with_suffix('.png')};assets",   # logo inside the window
        "--distpath", str(output_dir),
        "--workpath", str(BUILD_DIR / name),
        "--specpath", str(BUILD_DIR),
        *extra_args,
    ])
    return output_dir / f"{name}.exe"


def refresh_windows_icon_cache() -> None:
    """Make Explorer show the new icon instead of an old cached one."""
    subprocess.run(["ie4uinit.exe", "-show"], check=False)


def remove_old_build() -> None:
    """Delete the previous setup so every run builds a brand-new one."""
    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    for old_file in (f"{SETUP_NAME}.exe", f"{APP_NAME}.exe"):
        try:
            (DIST_DIR / old_file).unlink(missing_ok=True)
        except PermissionError:
            sys.exit(f"Cannot replace dist\\{old_file}: it is open. Close it and run again.")


def main() -> None:
    if sys.platform != "win32":
        sys.exit("This app uses Windows Bluetooth APIs: build it on Windows.")

    ensure_pyinstaller()
    remove_old_build()

    # Step 1: the application itself
    print("\n=== Step 1/2: building the app ===")
    # Built into build/ (not dist/): it is only an ingredient of the setup.
    app_exe = pyinstaller(PROJECT_DIR / "main.py", APP_NAME, "P2P Share - Bluetooth File Sharing",
                          output_dir=BUILD_DIR / "app")

    # Step 2: the installer wizard, with the app, README and license bundled
    # into "payload/" (PyInstaller's --add-data format on Windows is "source;destination").
    # --paths lets the installer import the shared theme from p2p_share/.
    print("\n=== Step 2/2: building the installer ===")
    setup_exe = pyinstaller(
        PROJECT_DIR / "installer" / "installer.py", SETUP_NAME, "P2P Share Setup",
        "--paths", str(PROJECT_DIR),
        "--add-data", f"{app_exe};payload",
        "--add-data", f"{PROJECT_DIR / 'README.md'};payload",
        "--add-data", f"{PROJECT_DIR / 'installer' / 'license.txt'};payload",
    )

    # Clean up the temporary build files (the app .exe lives inside the setup now)
    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    for leftover in (f"{APP_NAME}.exe", f"{APP_NAME}-windows.zip"):  # from older builds
        (DIST_DIR / leftover).unlink(missing_ok=True)
    refresh_windows_icon_cache()

    size_mb = setup_exe.stat().st_size / (1024 * 1024)
    print(f"\nBuild finished at {time.strftime('%Y-%m-%d %H:%M:%S')}. Send this file to users:")
    print(f"  {setup_exe}  ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
