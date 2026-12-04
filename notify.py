"""herdr-win-notify event hook and actions.

Hook:     python3 notify.py            (pane.agent_status_changed, pane.focused)
Actions:  python3 notify.py --test
          python3 notify.py --toggle | --on | --off

Settings come from $HERDR_PLUGIN_CONFIG_DIR/.env (see .env.example).
"""

import fcntl
import fnmatch
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager

from winutil import PLUGIN_ROOT, b64_json, run_ps_file

GROUP = "herdr"
TOAST_PS1 = os.path.join(PLUGIN_ROOT, "toast.ps1")
HERDR = os.environ.get("HERDR_BIN_PATH") or "herdr"
STATE_DIR = os.environ.get("HERDR_PLUGIN_STATE_DIR") or os.path.join(PLUGIN_ROOT, ".state")
CONFIG_DIR = os.environ.get("HERDR_PLUGIN_CONFIG_DIR") or PLUGIN_ROOT

DEFAULTS = {
    "NOTIFY_ON": "blocked,done",
    "NOTIFY_NAMES": "coordinator*",
    "SKIP_WHEN_VIEWING": "1",
    "DEBOUNCE_SECONDS": "3",
    "SILENT": "0",
    "CLEAR_ON": "working",
}


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def load_settings() -> dict:
    settings = dict(DEFAULTS)
    path = os.path.join(CONFIG_DIR, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                settings[key.strip()] = value.strip().strip('"').strip("'")
    for key in DEFAULTS:
        if key in os.environ:
            settings[key] = os.environ[key]
    return settings


def csv(value: str) -> list:
    return [v.strip() for v in value.split(",") if v.strip()]


def flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on")


# --- state -----------------------------------------------------------------

@contextmanager
def locked_state():
    os.makedirs(STATE_DIR, exist_ok=True)
    path = os.path.join(STATE_DIR, "toasts.json")
    with open(os.path.join(STATE_DIR, "toasts.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with open(path, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {}
        yield state
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, path)


def disabled_path() -> str:
    return os.path.join(STATE_DIR, "disabled")


def is_enabled() -> bool:
    return not os.path.exists(disabled_path())


def set_enabled(enabled: bool) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    if enabled:
        if os.path.exists(disabled_path()):
            os.remove(disabled_path())
    else:
        open(disabled_path(), "w").close()
    print("herdr-win-notify " + ("enabled" if enabled else "disabled"))


# --- herdr -----------------------------------------------------------------

def herdr_json(*args: str):
    try:
        out = subprocess.run(
            [HERDR, *args], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"herdr {' '.join(args)} failed: {exc}")
        return None
    if out.returncode != 0:
        log(f"herdr {' '.join(args)} exited {out.returncode}: {out.stderr.strip()}")
        return None
    try:
        return json.loads(out.stdout).get("result")
    except ValueError:
        return None


def workspace_label(workspace_id: str):
    result = herdr_json("workspace", "get", workspace_id) or {}
    ws = result.get("workspace") or {}
    label = (ws.get("label") or "").strip()
    if label and label != str(ws.get("number", "")):
        return label
    return None


# --- toasts ----------------------------------------------------------------

def call_toast(payload: dict) -> bool:
    try:
        out = run_ps_file(TOAST_PS1, b64_json(payload))
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"toast.ps1 failed: {exc}")
        return False
    if out.stdout.strip():
        log(out.stdout.strip())
    if out.returncode != 0:
        log(f"toast.ps1 exited {out.returncode}: {out.stderr.strip()}")
        return False
    return "shown" in out.stdout or payload["mode"] == "remove"


def show(pane_id: str, title: str, body, attribution, settings: dict, skip_fg: bool) -> bool:
    return call_toast({
        "mode": "show",
        "tag": pane_id,
        "group": GROUP,
        "title": title,
        "body": body,
        "attribution": attribution,
        "launch": f"herdr-focus:{pane_id}",
        "silent": flag(settings["SILENT"]),
        "skip_if_terminal_foreground": skip_fg,
    })


def clear(pane_id: str) -> None:
    with locked_state() as state:
        if pane_id not in state:
            return
        del state[pane_id]
    call_toast({"mode": "remove", "tag": pane_id, "group": GROUP})
    log(f"cleared toast for {pane_id}")


# --- hook ------------------------------------------------------------------

def name_matches(patterns: list, *candidates) -> bool:
    if not patterns:
        return True
    return any(
        fnmatch.fnmatchcase(c, pat)
        for pat in patterns
        for c in candidates
        if c
    )


def handle_event(settings: dict) -> None:
    try:
        event = json.loads(os.environ.get("HERDR_PLUGIN_EVENT_JSON") or "{}")
    except ValueError:
        event = {}
    data = event.get("data") if isinstance(event.get("data"), dict) else event
    event_name = os.environ.get("HERDR_PLUGIN_EVENT", "")
    pane_id = data.get("pane_id")
    if not pane_id:
        return

    if event_name == "pane.focused" or data.get("type") == "pane_focused":
        clear(pane_id)
        return

    status = (data.get("agent_status") or "").lower()
    if status in csv(settings["CLEAR_ON"]):
        clear(pane_id)
        return
    if status not in csv(settings["NOTIFY_ON"]):
        return

    agent = (herdr_json("agent", "get", pane_id) or {}).get("agent") or {}
    name = agent.get("name") or ""
    if not name_matches(csv(settings["NOTIFY_NAMES"]), name, pane_id):
        return

    now = time.time()
    debounce = float(settings["DEBOUNCE_SECONDS"] or 0)
    with locked_state() as state:
        prev = state.get(pane_id) or {}
        if prev.get("status") == status and now - prev.get("ts", 0) < debounce:
            log(f"debounced {status} for {pane_id}")
            return
        state[pane_id] = {"status": status, "ts": now}

    who = name or (data.get("display_agent") or agent.get("agent") or "agent")
    title = f"⚠️ {who} needs input" if status == "blocked" else (
        f"✅ {who} is done" if status == "done" else f"{who} is {status}"
    )
    body = (agent.get("terminal_title_stripped") or data.get("title") or "").strip() or None
    parts = []
    ws = workspace_label(data.get("workspace_id") or agent.get("workspace_id") or "")
    if ws:
        parts.append(ws)
    cwd = agent.get("cwd")
    if cwd:
        base = os.path.basename(cwd.rstrip("/"))
        if base and base != ws:
            parts.append(base)
    attribution = " · ".join(parts) or None

    skip_fg = flag(settings["SKIP_WHEN_VIEWING"]) and agent.get("focused") is True
    if not show(pane_id, title, body, attribution, settings, skip_fg):
        with locked_state() as state:
            state.pop(pane_id, None)


def test_toast(settings: dict) -> None:
    pane_id = os.environ.get("HERDR_PANE_ID")
    if not pane_id:
        pane_id = ((herdr_json("pane", "current") or {}).get("pane") or {}).get("pane_id", "")
    ok = show(
        pane_id,
        "🔔 herdr-win-notify test",
        f"Click to focus pane {pane_id}",
        "herdr",
        settings,
        skip_fg=False,
    )
    if ok:
        with locked_state() as state:
            state[pane_id] = {"status": "test", "ts": time.time()}
    print("test toast " + ("sent" if ok else "failed"))


def main() -> None:
    settings = load_settings()
    args = sys.argv[1:]
    if "--on" in args:
        set_enabled(True)
    elif "--off" in args:
        set_enabled(False)
    elif "--toggle" in args:
        set_enabled(not is_enabled())
    elif "--test" in args:
        test_toast(settings)
    elif is_enabled():
        handle_event(settings)


if __name__ == "__main__":
    main()
