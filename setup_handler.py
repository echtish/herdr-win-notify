"""Install or remove the Windows-side pieces (current user only, no admin).

install:
  - copies herdr-focus.vbs to %LOCALAPPDATA%\\herdr-win-notify and registers
    the herdr-focus: URL handler (HKCU\\Software\\Classes\\herdr-focus)
  - downloads herdr's logo from the herdr source repo and registers a "herdr"
    toast identity (HKCU\\Software\\Classes\\AppUserModelId\\Herdr.WinNotify)
uninstall: removes both registry keys and the copied files.
"""

import os
import shutil
import sys
import urllib.request

from winutil import APP_ID, PLUGIN_ROOT, run_ps_command, wslpath

APP_DIR_NAME = "herdr-win-notify"
KEY = r"HKCU:\Software\Classes\herdr-focus"
APP_ID_KEY = "HKCU:\\Software\\Classes\\AppUserModelId\\" + APP_ID
APP_DISPLAY_NAME = "herdr"
# The logo is fetched at install time rather than shipped in this repo.
ICON_URL = os.environ.get(
    "HERDR_ICON_URL",
    "https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/assets/logo.png",
)
ICON_FILE = "herdr.png"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def local_appdata_win() -> str:
    out = run_ps_command("[Environment]::GetFolderPath('LocalApplicationData')")
    path = out.stdout.strip()
    if out.returncode != 0 or not path:
        sys.exit(f"could not resolve LOCALAPPDATA: {out.stderr.strip()}")
    return path


def herdr_bin() -> str:
    path = os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr")
    if not path:
        sys.exit("could not find the herdr binary")
    return os.path.realpath(path)


def install() -> None:
    distro = os.environ.get("WSL_DISTRO_NAME")
    if not distro:
        sys.exit("WSL_DISTRO_NAME is not set; is this running under WSL?")

    app_dir_win = local_appdata_win() + "\\" + APP_DIR_NAME
    app_dir = wslpath("-u", app_dir_win)
    os.makedirs(app_dir, exist_ok=True)

    with open(os.path.join(PLUGIN_ROOT, "windows", "herdr-focus.vbs.in"), encoding="utf-8") as f:
        vbs = f.read().replace("@@DISTRO@@", distro).replace("@@HERDR_BIN@@", herdr_bin())
    vbs_path = os.path.join(app_dir, "herdr-focus.vbs")
    with open(vbs_path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(vbs)

    vbs_win = app_dir_win + "\\herdr-focus.vbs"
    command = f'wscript.exe //nologo "{vbs_win}" "%1"'
    ps = f"""
$ErrorActionPreference = 'Stop'
$key = '{KEY}'
New-Item -Path "$key\\shell\\open\\command" -Force | Out-Null
Set-Item -Path $key -Value 'URL:herdr focus'
New-ItemProperty -Path $key -Name 'URL Protocol' -Value '' -PropertyType String -Force | Out-Null
Set-Item -Path "$key\\shell\\open\\command" -Value '{command.replace("'", "''")}'
"""
    out = run_ps_command(ps)
    if out.returncode != 0:
        sys.exit(f"registry update failed: {out.stderr.strip()}")
    print(f"installed {vbs_win}")
    print(f"registered herdr-focus: -> {command}")

    install_app_identity(app_dir, app_dir_win)


def download_icon(app_dir: str):
    """Fetch herdr's logo; return the local path, or None if it fails."""
    try:
        with urllib.request.urlopen(ICON_URL, timeout=20) as resp:
            data = resp.read()
    except OSError as exc:
        print(f"warning: could not download icon from {ICON_URL}: {exc}")
        return None
    if not data.startswith(PNG_SIGNATURE):
        print(f"warning: {ICON_URL} did not return a PNG; skipping icon")
        return None
    path = os.path.join(app_dir, ICON_FILE)
    with open(path, "wb") as f:
        f.write(data)
    return path


def install_app_identity(app_dir: str, app_dir_win: str) -> None:
    icon_win = None
    if download_icon(app_dir):
        icon_win = app_dir_win + "\\" + ICON_FILE
    ps = f"""
$ErrorActionPreference = 'Stop'
$key = '{APP_ID_KEY}'
New-Item -Path $key -Force | Out-Null
New-ItemProperty -Path $key -Name 'DisplayName' -Value '{APP_DISPLAY_NAME}' -PropertyType String -Force | Out-Null
"""
    if icon_win:
        ps += (
            f"New-ItemProperty -Path $key -Name 'IconUri' -Value '{icon_win.replace(chr(39), chr(39) * 2)}'"
            " -PropertyType String -Force | Out-Null\n"
        )
    else:
        ps += "Remove-ItemProperty -Path $key -Name 'IconUri' -ErrorAction SilentlyContinue\n"
    out = run_ps_command(ps)
    if out.returncode != 0:
        sys.exit(f"app identity registration failed: {out.stderr.strip()}")
    print(f"registered toast identity {APP_ID} as '{APP_DISPLAY_NAME}'"
          + (f" with icon {icon_win}" if icon_win else " (no icon)"))


def uninstall() -> None:
    app_dir_win = local_appdata_win() + "\\" + APP_DIR_NAME
    out = run_ps_command(
        f"Remove-Item -Path '{KEY}' -Recurse -Force -ErrorAction SilentlyContinue\n"
        f"Remove-Item -Path '{APP_ID_KEY}' -Recurse -Force -ErrorAction SilentlyContinue"
    )
    if out.returncode != 0:
        sys.exit(f"registry removal failed: {out.stderr.strip()}")
    shutil.rmtree(wslpath("-u", app_dir_win), ignore_errors=True)
    print("removed herdr-focus: handler and herdr toast identity")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "install"
    if action == "install":
        install()
    elif action == "uninstall":
        uninstall()
    else:
        sys.exit(f"usage: {sys.argv[0]} install|uninstall")
