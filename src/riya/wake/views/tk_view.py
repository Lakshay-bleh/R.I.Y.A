"""The popup window on Windows and macOS (and Linux with Tk): Tkinter, always on top, bottom centre."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import PALETTES, WIDTH, Api, bottom_centre, describe, system_is_dark  # noqa: E402


def main(argv: list[str]) -> int:
    import tkinter as tk

    info = argv[argv.index("--info") + 1] if "--info" in argv else os.path.expanduser("~/.riya/daemon.json")
    api = Api(info)
    colors = PALETTES["dark" if system_is_dark() else "light"]
    root = tk.Tk()
    root.title("RIYA")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=colors["bg"], padx=22, pady=16)
    font = ("Segoe UI" if sys.platform == "win32" else "Helvetica", 13)

    def label(size, fg, **kw):
        widget = tk.Label(root, bg=colors["bg"], fg=fg, justify="left", anchor="w", wraplength=WIDTH - 50, font=(font[0], size), **kw)

        return widget

    status, heard, steps, answer = label(11, colors["muted"]), label(12, colors["muted"]), label(11, colors["muted"]), label(14, colors["fg"])
    entry = tk.Entry(root, bg=colors["entry"], fg=colors["fg"], insertbackground=colors["fg"], relief="flat", font=(font[0], 14))
    row = tk.Frame(root, bg=colors["bg"])
    approve = tk.Button(row, text="Approve", bg=colors["button"], fg=colors["button_fg"], relief="flat", command=lambda: api.act("approve"))
    reject = tk.Button(row, text="Reject", bg=colors["button"], fg=colors["button_fg"], relief="flat", command=lambda: api.act("reject"))
    approve.pack(side="left", padx=(0, 8))
    reject.pack(side="left")
    closer = tk.Button(root, text="✕", bg=colors["bg"], fg=colors["muted"], relief="flat", bd=0,
                       command=lambda: (api.act("close"), root.destroy()))
    closer.place(relx=1.0, x=8, y=-8, anchor="ne")
    seen = {"seq": -1}

    def place() -> None:
        root.update_idletasks()
        height = root.winfo_reqheight()
        x, y = bottom_centre(0, 0, root.winfo_screenwidth(), root.winfo_screenheight(), WIDTH, height)
        root.geometry(f"{WIDTH}x{height}+{x}+{y}")

    def refresh() -> None:
        try:
            snapshot = api.state()
            seen["failures"] = 0

        except Exception:
            # a busy daemon can miss a poll: only give up after ~10 s without an answer
            seen["failures"] = seen.get("failures", 0) + 1

            if seen["failures"] > 60:
                root.destroy()

                return

            root.after(150, refresh)

            return

        if snapshot["closed"]:
            root.destroy()

            return

        if snapshot["seq"] != seen["seq"]:
            seen["seq"] = snapshot["seq"]
            view = describe(snapshot)

            for widget in (status, heard, steps, answer, entry, row):
                widget.pack_forget()

            for widget, text in ((status, view["pending"] or view["status"]), (heard, view["transcript"]), (steps, view["steps"]), (answer, view["answer"])):
                widget.config(text=text)

                if text:
                    widget.pack(fill="x", pady=2)

            if view["entry"]:
                entry.pack(fill="x", pady=6)
                entry.focus_force()

            if view["pending"]:
                row.pack(anchor="w", pady=6)

            place()

        root.after(150, refresh)

    entry.bind("<Return>", lambda e: (api.act("submit", entry.get()), entry.delete(0, "end")))
    root.bind("<Escape>", lambda e: (api.act("close"), root.destroy()))
    root.bind("<FocusOut>", lambda e: None)
    root.after(0, refresh)
    root.mainloop()

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
