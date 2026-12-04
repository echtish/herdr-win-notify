"""Helpers for calling Windows PowerShell from WSL."""

import base64
import os
import subprocess

POWERSHELL = os.environ.get(
    "POWERSHELL_EXE",
    "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
)
PLUGIN_ROOT = os.path.dirname(os.path.abspath(__file__))
# Toast identity registered by setup_handler.py; toast.ps1 falls back to
# Windows PowerShell's identity when it is not registered.
APP_ID = "Herdr.WinNotify"


def wslpath(flag: str, path: str) -> str:
    return subprocess.run(
        ["wslpath", flag, path], check=True, capture_output=True, text=True
    ).stdout.strip()


def run_ps_command(script: str, timeout: float = 30) -> subprocess.CompletedProcess:
    """Run a PowerShell script passed as -EncodedCommand (no quoting issues)."""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd="/mnt/c",  # avoid running a Windows process from a \\wsl$ cwd
    )


def run_ps_file(path: str, *args: str, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            wslpath("-w", path),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd="/mnt/c",
    )


def b64_json(obj) -> str:
    import json

    return base64.b64encode(json.dumps(obj).encode("utf-8")).decode("ascii")
