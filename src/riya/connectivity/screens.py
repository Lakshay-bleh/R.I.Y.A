"""Screens: list displays, mirror or extend to a second one, and put the layout back.

The layout is saved before any change and `restore` puts it back. Linux uses gdctl (GNOME 48+) when present, otherwise xrandr
(which only changes the layout on X11; on Wayland without gdctl the list works but changes are refused rather than guessed).
Windows uses DisplaySwitch.exe, macOS needs displayplacer."""

from __future__ import annotations

import json
import os
import re

from riya.connectivity.base import Backend, ConnError, Missing


class Screens(Backend):
    def __init__(self, *args, state_file=None, env=None, **kw):
        super().__init__(*args, **kw)
        self._state_file = state_file
        self.env = env if env is not None else os.environ

    def state_file(self):
        if self._state_file:
            return self._state_file

        from riya.paths import riya_home

        return riya_home() / "display-layout.json"

    def _x(self, cmd: list[str]) -> list[str]:
        """Run an X11 tool even from a service whose environment lost DISPLAY."""

        if self.env.get("DISPLAY") or self.system != "linux":
            return cmd

        import glob

        sockets = sorted(glob.glob("/tmp/.X11-unix/X*"))

        return (["env", "DISPLAY=:" + sockets[-1].rsplit("X", 1)[-1]] + cmd) if sockets else cmd

    def session(self) -> str:
        return (self.env.get("XDG_SESSION_TYPE") or "").lower()

    def _mutter(self) -> list[dict] | None:
        """The screens as GNOME (Wayland or X11) sees them, through its display service on the session bus."""

        if not self.which("busctl"):
            return None

        try:
            raw = self.run(["busctl", "--user", "--json=short", "call", "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                            "org.gnome.Mutter.DisplayConfig", "GetCurrentState"], 8)
            data = json.loads(raw)["data"]
        except (ConnError, ValueError, KeyError):
            return None

        placed = {}

        for x, y, scale, _t, primary, mons, _p in data[2]:
            for mon in mons:
                placed[mon[0]] = {"x": x, "y": y, "primary": bool(primary), "scale": scale}

        displays = []

        for spec, modes, props in data[1]:
            current = next((m for m in modes if (m[6].get("is-current") or {}).get("data")), None)
            pos = placed.get(spec[0], {})
            label = (props.get("display-name") or {}).get("data") or spec[0]
            displays.append({"name": spec[0], "label": label, "width": current[1] if current else None, "height": current[2] if current else None,
                             "refresh": round(current[3]) if current else None, "x": pos.get("x"), "y": pos.get("y"), "primary": pos.get("primary", False),
                             "builtin": bool((props.get("is-builtin") or {}).get("data")), "on": spec[0] in placed, "mode": f"{current[1]}x{current[2]}" if current else ""})

        return displays

    def list(self) -> dict:
        if self.system == "linux":
            mutter = self._mutter()

            if mutter:
                return self._answer(mutter)

            if self.which("xrandr"):
                out = self.run(self._x(["xrandr", "--query"]))
                displays = []

                for line in out.splitlines():
                    m = re.match(r"(\S+) (connected|disconnected)( primary)? ?(\d+)?x?(\d+)?\+?(\d+)?\+?(\d+)?", line)

                    if m and m.group(2) == "connected":
                        mode = re.search(r"^\s+(\d+x\d+)\S*\s+.*\*", out[out.index(line):], re.M)
                        displays.append({"name": m.group(1), "primary": bool(m.group(3)), "width": int(m.group(4)) if m.group(4) else None, "height": int(m.group(5)) if m.group(5) else None,
                                         "x": int(m.group(6)) if m.group(6) else None, "y": int(m.group(7)) if m.group(7) else None, "mode": mode.group(1) if mode else ""})

                return self._answer(displays)

            if self.which("gdctl"):
                names = re.findall(r"Monitor (\S+)", self.run(["gdctl", "show"]))

                return self._answer([{"name": n} for n in names])

            raise Missing("I need xrandr or gdctl to read the screens.")

        if self.system == "windows":
            out = self.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Screen]::AllScreens | ForEach-Object { $_.DeviceName + '|' + $_.Bounds.Width + 'x' + $_.Bounds.Height + '|' + $_.Primary }"])
            displays = []

            for line in out.splitlines():
                p = line.strip().split("|")

                if len(p) == 3:
                    w, _, h = p[1].partition("x")
                    displays.append({"name": p[0], "width": int(w), "height": int(h), "primary": p[2] == "True"})

            return self._answer(displays)

        out = self.run(["system_profiler", "SPDisplaysDataType"])
        displays = [{"name": n.strip()} for n in re.findall(r"^\s{8}(\S.*):\s*$", out, re.M)]

        return self._answer(displays)

    @staticmethod
    def _answer(displays: list[dict]) -> dict:
        def one(d):
            size = f" {d['width']}x{d['height']}" if d.get("width") else ""

            return d["name"] + size + (" (main)" if d.get("primary") else "")

        return {"displays": displays, "count": len(displays),
                "summary": f"{len(displays)} screen{'s' if len(displays) != 1 else ''}: " + ", ".join(one(d) for d in displays) + "." if displays else "I see no screens."}

    # ------------------------------------------------------------------ changing the layout

    def _save(self, now: dict) -> None:
        path = self.state_file()

        if not path.exists():  # keep the FIRST saved layout: a second change must not overwrite the owner's original
            path.write_text(json.dumps(now["displays"]), encoding="utf-8")

    def _linux_tool(self) -> str:
        if self.which("gdctl"):
            return "gdctl"

        if self.which("xrandr") and self.session() != "wayland":
            return "xrandr"

        if self.which("xrandr"):
            raise ConnError("This is a Wayland session and gdctl is not installed, so I cannot change the screen layout safely. I can still list the screens.")

        raise Missing("I need gdctl or xrandr to change the screens.")

    def _arrange(self, mode: str) -> dict:
        now = self.list()
        displays = now["displays"]

        if len(displays) < 2:
            raise ConnError("There is only one screen connected, so there is nothing to " + ("mirror to." if mode == "mirror" else "extend onto."))

        if self.system == "windows":
            self.run(["DisplaySwitch.exe", "/clone" if mode == "mirror" else "/extend"])

            return {"mode": mode, "message": f"Screens are now {'mirrored' if mode == 'mirror' else 'extended'}. Say 'restore my screens' to undo."}

        if self.system == "mac":
            self.need("displayplacer", "Install it with: brew install displayplacer")
            self.unsupported("Changing the layout")

        tool = self._linux_tool()
        self._save(now)
        main = next((d for d in displays if d.get("primary")), displays[0])
        others = [d for d in displays if d["name"] != main["name"]]

        if tool == "xrandr":
            for d in others:
                self.run(self._x(["xrandr", "--output", d["name"], "--same-as", main["name"], "--auto"] if mode == "mirror" else ["xrandr", "--output", d["name"], "--right-of", main["name"], "--auto"]))
        else:
            if mode == "mirror":
                self.run(["gdctl", "set", "--logical-monitor", "--primary"] + sum([["--monitor", d["name"]] for d in displays], []))
            else:
                cmd = ["gdctl", "set", "--logical-monitor", "--primary", "--monitor", main["name"]]
                left = main["name"]

                for d in others:
                    cmd += ["--logical-monitor", "--monitor", d["name"], "--right-of", left]
                    left = d["name"]

                self.run(cmd)

        return {"mode": mode, "via": tool, "message": f"Screens are now {'mirrored' if mode == 'mirror' else 'extended'}. Say 'restore my screens' to put them back."}

    def mirror(self) -> dict:
        return self._arrange("mirror")

    def extend(self) -> dict:
        return self._arrange("extend")

    def restore(self) -> dict:
        """Put the layout back as it was before the first change."""

        if self.system == "windows":
            self.run(["DisplaySwitch.exe", "/extend"])

            return {"message": "Screens set to extend, the usual Windows layout."}

        path = self.state_file()

        if not path.exists():
            return {"message": "I have not changed your screens, so there is nothing to restore."}

        saved = json.loads(path.read_text(encoding="utf-8"))
        tool = self._linux_tool()

        if tool == "xrandr":
            for d in saved:
                if d.get("width") is None:
                    continue

                cmd = ["xrandr", "--output", d["name"], "--mode", d.get("mode") or f"{d['width']}x{d['height']}", "--pos", f"{d['x']}x{d['y']}"]

                if d.get("primary"):
                    cmd.append("--primary")

                self.run(self._x(cmd))
        else:
            cmd = ["gdctl", "set"]

            for d in saved:
                cmd += ["--logical-monitor"] + (["--primary"] if d.get("primary") else []) + ["--monitor", d["name"]] + (["--x", str(d["x"]), "--y", str(d["y"])] if d.get("x") is not None else [])

            self.run(cmd)

        path.unlink()

        return {"message": "Screens are back the way they were."}
