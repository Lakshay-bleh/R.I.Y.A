# Eyes and hands (what works on this machine)

Ubuntu GNOME on Wayland. Everything goes through one short-lived helper process (`src/riya/eyes/helper.py`, run with the
system Python that has `gi`; OCR uses `~/.riya/eyes-venv`, a venv with the system packages plus EasyOCR), so the daemon itself
never imports torch.

| Job | What works here | Notes |
| --- | --- | --- |
| Picture (silent) | `org.gnome.Shell.Screencast` for about 0.5 s, first frame by `ffmpeg` (helper command `grab`), about 1 s | No shutter sound, no flash. The recorder is tied to the caller's D-Bus connection, so the helper stays connected until it stops it (a one-shot `gdbus call` makes GNOME show 'Screencast ended unexpectedly'). Used only when the tree is thin |
| Picture (last resort) | `org.freedesktop.portal.Screenshot` (non-interactive) | Plays the camera-shutter sound. Only if the silent capture fails; `RIYA_ALLOW_SHUTTER=0` forbids it. `gnome-screenshot`, `grim`, the Shell screenshot call are refused or missing on GNOME 46 |
| Reading | AT-SPI accessibility tree (`Atspi`), about 0.3 s | GTK/Qt/Electron apps. Every element and text line comes with its screen box `[x, y, w, h]`. Chrome only exposes its pages if it was started with `--force-renderer-accessibility` (RIYA adds it when it opens Chrome, Chromium, Brave, Edge, Vivaldi or Opera); a browser already open without it is asked again once, then `screen.read` adds OCR from a silent picture and says so in `hint`. Do not set the accessibility bus `ScreenReaderEnabled` to nudge it: GNOME then starts Orca, which talks |
| OCR | EasyOCR (CPU, canvas 1280): about 4 s warm machine, 10 to 15 s when loaded | `tesseract` is used instead if installed and there is no `eyes-venv` |
| Click | AT-SPI `do_action` first (no pointer needed, works in background windows) | else the element's box, else OCR text position, then a pointer click |
| Type | AT-SPI `EditableText` for a named field; keyboard keysyms otherwise | typing with no named field is refused unless a text field has the keyboard |
| Keys, pointer | GNOME Mutter RemoteDesktop D-Bus session (no permission prompt for your own session) | `xdotool`, `ydotool`, `wtype`, `/dev/uinput` are not available; XTest only reaches XWayland windows |
| Window list / close / minimise / maximise | AT-SPI window actions (`window.close` ...) for GTK4; `alt+F4`, `super+h`, `super+Up` after focusing otherwise | |
| Window focus | Alt+Tab with the Remote Desktop keyboard until the window is active (checked) | Wayland lets nobody raise a window directly; `wmctrl` sees no windows |

Coordinates: native Wayland windows report window-relative boxes, so the accessibility action is used instead of a pointer
click whenever possible; OCR positions are screen pixels scaled by the display scale.

RIYA's own popup window (`gtk_view.py`) is never "the screen": before keys are sent it hands the keyboard back with Alt+Tab.
Keys always go to the window that has the focus: pass `window` to `screen.key` / `screen.scroll` to bring a window forward first.

Reading is read-only: `screen.read`, `snapshot` and `window.list` only query the accessibility tree (and, last, take a silent
picture). Only `screen.click`, `screen.type`, `screen.key`, `screen.scroll` and `window.*` actions touch the pointer or keyboard
(a test checks that `read` sends no `input`, `click`, `settext` or `winop`). When RIYA's own popup has the focus, `read` uses
the last window you were in (remembered in `~/.riya/tmp/last_active_window.json`) instead of pressing Alt+Tab.

Frames: `screen.watch` (helper command `frames`) takes accessibility snapshots about 4 times a second (`fps` up to 8, 1 to 60 s,
`nice 10`) and keeps only the moments where the set of elements/text lines (with their boxes) changed: `added` and `removed`
items, each with its `[x, y, w, h]`. About 4 looks a second on Chrome here, no picture, no sound, no input. Voice: "watch the
screen" / "watch the screen for 30 seconds".
