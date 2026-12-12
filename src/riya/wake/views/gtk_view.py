"""The popup window on Linux: GTK 3 (run by the system Python, under XWayland on Wayland).

Why GTK 3 through X11: a plain Wayland client may not place itself or stay on
top, but an X11 window under XWayland can do both, which a bottom-centre popup
needs. It follows the system dark/light theme and has rounded corners.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import PALETTES, WIDTH, Api, bottom_centre, describe, system_is_dark  # noqa: E402


def css(palette: dict) -> bytes:
    return f"""
    window {{ background: transparent; }}
    .card {{ background: {palette['bg']}; border-radius: 22px; padding: 18px 22px; border: 1px solid rgba(128,128,128,0.25); }}
    label {{ color: {palette['fg']}; }}
    .muted {{ color: {palette['muted']}; font-size: 13px; }}
    .answer {{ font-size: 17px; }}
    .heard {{ font-size: 15px; color: {palette['muted']}; }}
    entry {{ background: {palette['entry']}; color: {palette['fg']}; border-radius: 12px; padding: 8px 12px; font-size: 16px; }}
    button {{ background: {palette['button']}; color: {palette['button_fg']}; border-radius: 12px; padding: 6px 16px; border: none; box-shadow: none; }}
    """.encode()


def main(argv: list[str]) -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    info = argv[argv.index("--info") + 1] if "--info" in argv else os.path.expanduser("~/.riya/daemon.json")
    api = Api(info)
    palette = PALETTES["dark" if system_is_dark() else "light"]
    window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    window.set_title("RIYA")
    window.set_decorated(False)
    window.set_keep_above(True)
    window.set_skip_taskbar_hint(True)
    window.set_resizable(False)
    window.set_default_size(WIDTH, 10)
    window.set_type_hint(Gdk.WindowTypeHint.DIALOG)
    visual = window.get_screen().get_rgba_visual()

    if visual is not None:
        window.set_visual(visual)

    window.set_app_paintable(True)
    provider = Gtk.CssProvider()
    provider.load_from_data(css(palette))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    card.get_style_context().add_class("card")
    status, heard, steps, answer = Gtk.Label(xalign=0), Gtk.Label(xalign=0), Gtk.Label(xalign=0), Gtk.Label(xalign=0)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    close = Gtk.Button(label="✕")
    close.set_relief(Gtk.ReliefStyle.NONE)
    close.set_tooltip_text("Close (Esc)")
    close.connect("clicked", lambda w: (api.act("close"), Gtk.main_quit()))
    card.pack_start(header, False, False, 0)

    for label, klass in ((status, "muted"), (heard, "heard"), (steps, "muted"), (answer, "answer")):
        label.set_line_wrap(True)
        label.set_max_width_chars(60)
        label.set_selectable(False)
        label.get_style_context().add_class(klass)

        if label is status:
            header.pack_start(label, True, True, 0)
            header.pack_end(close, False, False, 0)
        else:
            card.pack_start(label, False, False, 0)

    entry = Gtk.Entry()
    entry.set_placeholder_text("Ask RIYA...")
    card.pack_start(entry, False, False, 0)
    buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    approve, reject = Gtk.Button(label="Approve"), Gtk.Button(label="Reject")
    buttons.pack_start(approve, False, False, 0)
    buttons.pack_start(reject, False, False, 0)
    card.pack_start(buttons, False, False, 0)
    window.add(card)
    state = {"focused": False, "shown": False, "seq": -1}

    def place() -> None:
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        window.resize(WIDTH, 1)
        _, natural = card.get_preferred_height()
        width, height = WIDTH, max(natural + 4, 60)
        window.move(*bottom_centre(area.x, area.y, area.width, area.height, width, height))

    def refresh() -> bool:
        try:
            snapshot = api.state()
            state["failures"] = 0

        except Exception:
            # a busy daemon can miss a poll: only give up after ~10 s without an answer
            state["failures"] = state.get("failures", 0) + 1

            if state["failures"] > 60:
                Gtk.main_quit()

                return False

            return True

        if snapshot["closed"]:
            Gtk.main_quit()

            return False

        if snapshot["seq"] != state["seq"]:
            state["seq"] = snapshot["seq"]
            view = describe(snapshot)

            for label, text in ((status, view["status"]), (heard, view["transcript"]), (steps, view["steps"]), (answer, view["answer"])):
                label.set_text(text)
                label.set_visible(bool(text))

            entry.set_visible(view["entry"])
            buttons.set_visible(bool(view["pending"]))

            if view["pending"]:
                status.set_text(view["pending"])
                status.set_visible(True)

            place()

            if not state["shown"]:
                window.show_all()
                state["shown"] = True
                entry.set_visible(view["entry"])
                buttons.set_visible(bool(view["pending"]))
                place()
                window.present()

                if view["entry"]:
                    entry.grab_focus()

        return True

    entry.connect("activate", lambda w: (api.act("submit", w.get_text()), w.set_text("")))
    approve.connect("clicked", lambda w: api.act("approve"))
    reject.connect("clicked", lambda w: api.act("reject"))

    def key(widget, event):
        if event.keyval == Gdk.KEY_Escape:
            api.act("close")
            Gtk.main_quit()

            return True

        return False

    def focus_in(*_):
        state["focused"] = True

    def focus_out(*_):
        # Losing focus (a click elsewhere, a browser RIYA just opened) must never cancel the
        # request: the answer still comes and is spoken. Esc closes; the popup also closes
        # by itself when the conversation is over.
        return False

    window.connect("key-press-event", key)
    window.connect("focus-in-event", focus_in)
    window.connect("focus-out-event", focus_out)
    window.connect("destroy", lambda *_: Gtk.main_quit())
    GLib.timeout_add(150, refresh)
    refresh()
    Gtk.main()

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
