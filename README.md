# herdr Windows Notify (WSL)

A local herdr plugin for herdr running inside WSL. It shows a Windows
notification when chosen agents (by default anything named `coordinator*`)
are blocked or done. Clicking the notification brings Windows Terminal to the
front and focuses that agent's pane in herdr.

## How it works

- `notify.py` runs on `pane.agent_status_changed`. It filters by status
  (`NOTIFY_ON`) and agent name (`NOTIFY_NAMES`), looks up the agent's task
  title with `herdr agent get`, and calls `toast.ps1` through `powershell.exe`.
- `toast.ps1` shows the notification through the WinRT toast API. The
  notification's tag is the pane ID, so a newer one for the same pane
  replaces the old one.
- Notifications are sent as "herdr", with herdr's logo. `install-handler`
  registers that identity under
  `HKCU\Software\Classes\AppUserModelId\Herdr.WinNotify`. It downloads the
  logo from the herdr source repo (`assets/logo.png` at a pinned tag) into
  `%LOCALAPPDATA%\herdr-win-notify`; the logo is not shipped in this repo.
  Until `install-handler` has run, notifications fall back to Windows
  PowerShell's identity and icon.
- Clicking the notification opens `herdr-focus:<pane_id>`. That link is
  registered under `HKCU\Software\Classes\herdr-focus` and runs
  `%LOCALAPPDATA%\herdr-win-notify\herdr-focus.vbs`. The script validates the
  pane ID, runs `wsl.exe -d <distro> --exec herdr agent focus <pane_id>`
  hidden, then brings Windows Terminal to the front.
- A notification that is still showing gets removed when the agent goes back
  to `working` or when you focus its pane (`pane.focused`).

## Setup

Requires herdr 0.9.0 or newer running inside WSL, and `python3` in WSL.

```sh
herdr plugin install echtish/herdr-win-notify
herdr plugin action invoke install-handler --plugin echtish.win-notify
herdr plugin action invoke test --plugin echtish.win-notify
```

To work on a local clone instead, run `herdr plugin link /path/to/clone` in
place of `plugin install`.

Name your coordinator so the filter matches it:

```sh
herdr agent rename <pane_id> coordinator
```

Settings go in `$(herdr plugin config-dir echtish.win-notify)/.env`. See
`.env.example` for the options and their defaults.

Re-run `install-handler` if the herdr binary moves or the WSL distro name
changes. Both values are written into the installed `.vbs` file.

Because notifications use their own identity, "herdr" appears as its own
entry in Windows Settings > System > Notifications once a notification has
been shown, so you can set banners, sound and priority separately from other
apps. Set `HERDR_ICON_URL` when running `install-handler` to use a different
PNG.

## Removing it

```sh
herdr plugin action invoke uninstall-handler --plugin echtish.win-notify
herdr plugin uninstall echtish.win-notify   # or `plugin unlink` for a linked clone
```

## Limitations

- Windows Terminal can't reliably be told to switch to one of its own tabs.
  If herdr is in a background tab, a click brings the window forward and
  herdr switches to the right pane, but you still have to select the herdr tab.
- The handler raises the first Windows Terminal process it finds. If you run
  several Windows Terminal processes, it may raise the wrong one.
- Windows caches app icons, so a changed icon may take a while to appear.
- Windows does not show notifications while Do Not Disturb is on. They still
  go to the notification centre, and clicking them there works the same way.

## Troubleshooting

```sh
herdr plugin log list --plugin echtish.win-notify --limit 10
```

If `powershell.exe` fails with `Exec format error` in WSL (common after a
distro upgrade), WSL's binfmt interop entry is missing. Run `wsl --shutdown`
from Windows to reset it, or check /etc/systemd/system/systemd-binfmt.service.d/
for stale overrides blocking WSLInterop and restart systemd-binfmt.
