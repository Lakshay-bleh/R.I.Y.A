# Eyes and hands (what works on this machine)

Ubuntu GNOME on Wayland. Everything goes through one short-lived helper process (`src/riya/eyes/helper.py`, run with the
system Python that has `gi`; OCR uses `~/.riya/eyes-venv`, a venv with the system packages plus EasyOCR), so the daemon itself
never imports torch.

| Job | What works here | Notes |
| --- | --- | --- |
| Screenshot | `org.freedesktop.portal.Screenshot` (non-interactive), about 0.5 s | `gnome-screenshot`, `grim`, the Shell screenshot D-Bus call are all refused or missing on GNOME 46 |
| Reading | AT-SPI accessibility tree (`Atspi`), about 0.3 s | GTK/Qt/Electron apps. Chrome only exposes its pages if it was started with accessibility on; otherwise `screen.read` adds OCR |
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
