"""Control an Android phone: ADB over Wi-Fi (or a cable) first, KDE Connect for ringing and texting when it is paired.

Every call says in plain words when no phone is connected. Nothing here pretends: a failed command raises ConnError.
Sending a text or placing a call are separate tools that the approval layer asks about first.
"""

from __future__ import annotations

import json
import re
import shlex
import time
from pathlib import Path

from riya.connectivity.base import Backend, ConnError
from riya.paths import riya_home

NO_PHONE = ("I cannot reach a phone. On the phone turn on Settings > Developer options > Wireless debugging, "
            "then say 'connect to my phone' (or run: riya phone connect <address:port>). Steps: docs/Phone.md.")

APPS = {
    "whatsapp": "com.whatsapp", "youtube": "com.google.android.youtube", "chrome": "com.android.chrome", "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps", "gmail": "com.google.android.gm", "instagram": "com.instagram.android", "telegram": "org.telegram.messenger",
    "spotify": "com.spotify.music", "play store": "com.android.vending", "photos": "com.google.android.apps.photos", "google photos": "com.google.android.apps.photos",
    "settings": "com.android.settings", "facebook": "com.facebook.katana", "twitter": "com.twitter.android", "x": "com.twitter.android", "snapchat": "com.snapchat.android",
    "netflix": "com.netflix.mediaclient", "paytm": "net.one97.paytm", "phonepe": "com.phonepe.app", "google pay": "com.google.android.apps.nbu.paisa.user", "gpay": "com.google.android.apps.nbu.paisa.user",
    "linkedin": "com.linkedin.android", "zoom": "us.zoom.videomeetings", "teams": "com.microsoft.teams", "drive": "com.google.android.apps.docs", "calendar": "com.google.android.calendar",
    "clock": "com.google.android.deskclock", "calculator": "com.google.android.calculator", "camera": "com.android.camera", "messages": "com.google.android.apps.messaging",
    "phone": "com.google.android.dialer", "dialer": "com.google.android.dialer", "contacts": "com.google.android.contacts", "files": "com.google.android.documentsui",
    "reddit": "com.reddit.frontpage", "amazon": "in.amazon.mShop.android.shopping", "flipkart": "com.flipkart.android", "swiggy": "in.swiggy.android", "zomato": "com.application.zomato",
    "uber": "com.ubercab", "ola": "com.olacabs.customer", "discord": "com.discord", "slack": "com.Slack", "notion": "notion.id", "meet": "com.google.android.apps.meetings",
}
KEYS = {"home": 3, "back": 4, "recents": 187, "recent apps": 187, "power": 26, "lock": 223, "wake": 224, "enter": 66, "menu": 82, "search": 84, "delete": 67, "tab": 61}
MEDIA = {"play_pause": 85, "play": 126, "pause": 127, "next": 87, "previous": 88, "stop": 86}
NUMBER = re.compile(r"^\+?[0-9][0-9 \-]{2,18}$")
ADDRESS = re.compile(r"^[A-Za-z0-9._-]+(:[0-9]{2,5})?$")


def config_file() -> Path:
    return riya_home() / "android.json"


def load_config() -> dict:
    try:
        return json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(**changes) -> None:
    config_file().write_text(json.dumps({**load_config(), **changes}, indent=2), encoding="utf-8")


def _unique(folder: Path, name: str) -> Path:
    target = folder / name
    n = 1

    while target.exists():
        target = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1

    return target


class Android(Backend):
    def __init__(self, *args, clock=time.strftime, pictures: Path | None = None, downloads: Path | None = None, **kw):
        super().__init__(*args, **kw)
        self.clock = clock
        self.pictures = pictures or Path.home() / "Pictures"
        self.downloads = downloads or Path.home() / "Downloads"

    # -- finding the phone --------------------------------------------------------------

    def serials(self) -> list[str]:
        if not self.which("adb"):
            return []

        lines = self.run(["adb", "devices"], 10, check=False).splitlines()[1:]

        return [p[0] for p in (l.split() for l in lines) if len(p) >= 2 and p[1] == "device"]

    def kde_id(self) -> str | None:
        if not self.which("kdeconnect-cli"):
            return None

        out = self.run(["kdeconnect-cli", "-a", "--id-name-only"], 10, check=False)
        found = [l.split(" ", 1)[0] for l in out.splitlines() if l.strip()]

        return found[0] if found else None

    def serial(self, name: str | None = None) -> str:
        """The phone to talk to. Tries the last Wi-Fi address again if nothing is attached (the phone may have just woken)."""

        if not self.which("adb"):
            raise ConnError("adb is not installed. Install Android platform-tools (sudo apt install adb) to control a phone.")

        found = self.serials()

        if not found and load_config().get("address"):
            self.run(["adb", "connect", load_config()["address"]], 8, check=False)
            found = self.serials()

        if not found:
            raise ConnError(NO_PHONE)

        return next((s for s in found if name and name.lower() in s.lower()), found[0])

    def adb(self, *args, serial: str | None = None, timeout: float = 25) -> str:
        return self.run(["adb", "-s", serial or self.serial(), *args], timeout)

    def sh(self, command: str, serial: str | None = None, timeout: float = 25) -> str:
        return self.adb("shell", command, serial=serial, timeout=timeout)

    # -- connecting ---------------------------------------------------------------------

    def connect(self, address: str | None = None) -> dict:
        self.need("adb", "Install Android platform-tools (sudo apt install adb).")

        if not address:
            address = self._discover() or load_config().get("address")

        if not address:
            if self.serials():
                return self.status()

            raise ConnError("I do not know your phone's address yet. On the phone open Settings > Developer options > Wireless debugging, "
                            "and tell me the 'IP address & port' it shows, for example: connect to my phone at 192.168.1.20:37215.")

        if not ADDRESS.fullmatch(address):
            raise ConnError(f"'{address}' does not look like an address such as 192.168.1.20:37215.")

        if ":" not in address:
            address += ":5555"

        out = self.run(["adb", "connect", address], 15, check=False)

        if "connected" not in out.lower() or "unable" in out.lower() or "failed" in out.lower():
            raise ConnError(f"The phone at {address} did not accept the connection ({out.strip()[:120] or 'no answer'}). "
                            "Is Wireless debugging on, and is the phone on the same Wi-Fi? The port changes each time it is switched on.")

        save_config(address=address)

        return self.status()

    def _discover(self) -> str | None:
        """Wireless debugging announces itself on the network; `adb mdns services` lists it."""

        out = self.run(["adb", "mdns", "services"], 8, check=False)
        m = re.search(r"_adb-tls-connect\._tcp\.?\s+(\S+:\d+)", out)

        return m.group(1) if m else None

    def pair(self, address: str, code: str) -> dict:
        self.need("adb", "Install Android platform-tools (sudo apt install adb).")

        if not ADDRESS.fullmatch(address or "") or not re.fullmatch(r"\d{6}", str(code or "")):
            raise ConnError("Pairing needs the address and port from 'Pair device with pairing code' on the phone, and its 6-digit code.")

        out = self.run(["adb", "pair", address, str(code)], 20, check=False)

        if "successfully paired" not in out.lower():
            raise ConnError(f"Pairing did not work ({out.strip()[:120] or 'no answer'}). The code and port expire quickly: open the pairing screen again and retry.")

        return {"message": "Paired. Now say 'connect to my phone' and give the address and port from the main Wireless debugging screen."}

    def disconnect(self) -> dict:
        self.need("adb")
        self.run(["adb", "disconnect"], 10, check=False)

        return {"message": "Disconnected from the phone."}

    def status(self) -> dict:
        s = self.serial()
        model = self.sh("getprop ro.product.model", s).strip() or s
        battery = self.battery(s)

        return {"connected": True, "serial": s, "model": model, "battery": battery["level"], "charging": battery["charging"],
                "kde_connect": bool(self.kde_id()), "message": f"{model} is connected, battery {battery['level']} percent{', charging' if battery['charging'] else ''}."}

    # -- reading ------------------------------------------------------------------------

    def battery(self, serial: str | None = None) -> dict:
        out = self.sh("dumpsys battery", serial)
        values = {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in out.splitlines()) if v}

        if "level" not in values:
            raise ConnError("The phone did not report its battery.")

        charging = values.get("status") == "2" or "true" in (values.get("AC powered"), values.get("USB powered"), values.get("Wireless powered"))
        level = int(values["level"])

        return {"level": level, "charging": charging, "message": f"Your phone is at {level} percent{' and charging' if charging else ''}."}

    def notifications(self, limit: int = 12) -> dict:
        out = self.sh("dumpsys notification --noredact", timeout=30)
        items = []

        for block in re.split(r"\n\s*NotificationRecord\(", out)[1:]:
            pkg = re.search(r"pkg=(\S+)", block)
            title = re.search(r"android\.title=(?:String \()?([^\n]*?)\)?\s*$", block, re.M)
            text = re.search(r"android\.text=(?:String \()?([^\n]*?)\)?\s*$", block, re.M)
            item = {"app": pkg.group(1) if pkg else "?", "title": title.group(1).strip() if title else "", "text": text.group(1).strip() if text else ""}

            if (item["title"] or item["text"]) and item["title"] != "null" and item not in items:
                items.append(item)

        items = items[:limit]

        if not items:
            return {"notifications": [], "message": "No notifications on your phone."}

        spoken = "; ".join(f"{self.app_label(i['app'])}: {i['title']} {i['text']}".strip() for i in items[:5])

        return {"notifications": items, "message": f"You have {len(items)} notifications. {spoken}."}

    @staticmethod
    def app_label(package: str) -> str:
        for name, pkg in APPS.items():
            if pkg == package:
                return name.title()

        return package.split(".")[-1]

    def apps(self, search: str = "") -> dict:
        out = self.sh("pm list packages -3")
        names = sorted(l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:"))

        if search:
            names = [n for n in names if search.lower() in n.lower()]

        return {"apps": names, "message": f"{len(names)} apps." + (" " + ", ".join(names[:10]) if names else "")}

    # -- doing --------------------------------------------------------------------------

    def resolve_app(self, name: str, serial: str) -> str:
        key = re.sub(r"\s+", " ", name.strip().lower())
        key = re.sub(r"^(?:the )?", "", key)

        if key in APPS:
            return APPS[key]

        if re.fullmatch(r"[a-z][\w]*(\.[\w]+)+", key):
            return key

        out = self.sh("pm list packages", serial)
        packages = [l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:")]
        squashed = re.sub(r"[^a-z0-9]", "", key)
        hits = [p for p in packages if squashed and squashed in p.lower().replace(".", "")]

        if not hits:
            raise ConnError(f"I could not find an app called {name} on your phone.")

        return sorted(hits, key=len)[0]

    def open_app(self, name: str) -> dict:
        s = self.serial()
        package = self.resolve_app(name, s)
        out = self.sh(f"monkey -p {shlex.quote(package)} -c android.intent.category.LAUNCHER 1", s)

        if "No activities found" in out or "monkey aborted" in out.lower():
            raise ConnError(f"{name} is not installed on your phone (or has no screen to open).")

        return {"package": package, "message": f"Opened {name} on your phone."}

    def open_url(self, url: str) -> dict:
        if not re.match(r"https?://", url):
            url = "https://" + url

        if not re.fullmatch(r"https?://[^\s]+", url):
            raise ConnError("That does not look like a web address.")

        self.sh(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)}")

        return {"message": "Opened the link on your phone."}

    def type_text(self, text: str) -> dict:
        self.sh("input text " + shlex.quote(text.replace(" ", "%s")))

        return {"message": "Typed it on your phone."}

    def key(self, name: str) -> dict:
        code = KEYS.get(name.strip().lower())

        if code is None:
            raise ConnError(f"Keys I know: {', '.join(sorted(KEYS))}.")

        self.sh(f"input keyevent {code}")

        return {"message": f"Pressed {name} on your phone."}

    def media(self, action: str) -> dict:
        action = action.strip().lower().replace(" ", "_").replace("/", "_")
        action = {"toggle": "play_pause", "playpause": "play_pause", "skip": "next", "previous_track": "previous", "back": "previous"}.get(action, action)

        if action not in MEDIA:
            raise ConnError(f"Media actions: {', '.join(MEDIA)}.")

        self.sh(f"input keyevent {MEDIA[action]}")

        return {"message": {"play_pause": "Toggled play and pause on your phone.", "next": "Next track.", "previous": "Previous track."}.get(action, f"Sent {action} to your phone.")}

    def volume(self, action: str, level: int | None = None) -> dict:
        s = self.serial()
        action = action.strip().lower()

        if action in ("set", "level") and level is not None:
            level = max(0, min(15, round(int(level) * 15 / 100)))
            self.sh(f"cmd media_session volume --stream 3 --set {level}", s)

            return {"message": "Set your phone's media volume."}

        code = {"up": 24, "down": 25, "mute": 164, "unmute": 164}.get(action)

        if code is None:
            raise ConnError("Volume: up, down, mute, or set with a level.")

        self.sh(f"input keyevent {code}", s)

        return {"message": f"Phone volume {action}."}

    def screenshot(self, path: str | None = None) -> dict:
        s = self.serial()
        target = Path(path).expanduser() if path else self.pictures / f"phone-{self.clock('%Y%m%d-%H%M%S')}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _unique(target.parent, target.name)
        self.sh("screencap -p /sdcard/riya-shot.png", s)
        self.adb("pull", "/sdcard/riya-shot.png", str(target), serial=s, timeout=40)
        self.run(["adb", "-s", s, "shell", "rm", "/sdcard/riya-shot.png"], 10, check=False)

        return {"path": str(target), "message": f"Saved a picture of your phone's screen to {target}."}

    def ring(self) -> dict:
        kde = self.kde_id()

        if kde:
            self.run(["kdeconnect-cli", "-d", kde, "--ring"], 15)

            return {"via": "kdeconnect", "message": "Ringing your phone now."}

        s = self.serial()
        # no KDE Connect: max out the alarm volume and play the default alarm sound through the phone's media player
        self.sh("cmd media_session volume --stream 4 --set 7", s)
        self.sh("am start -a android.intent.action.VIEW -t audio/* -d content://settings/system/alarm_alert", s)

        return {"via": "adb", "message": "I started your phone's alarm sound. If you hear nothing, pair KDE Connect for a proper ring."}

    def sms(self, number: str, message: str) -> dict:
        if not NUMBER.fullmatch(number or ""):
            raise ConnError("That does not look like a phone number.")

        if not message.strip():
            raise ConnError("What should the message say?")

        kde = self.kde_id()

        if kde:
            self.run(["kdeconnect-cli", "-d", kde, "--send-sms", message, "--destination", number], 30)

            return {"via": "kdeconnect", "sent": True, "message": f"Sent your text to {number}."}

        self.sh(f"am start -a android.intent.action.SENDTO -d {shlex.quote('sms:' + number)} --es sms_body {shlex.quote(message)} --ez exit_on_sent true")

        return {"via": "adb", "sent": False, "message": f"I opened a text to {number} on your phone with your words in it. Tap send there; "
                                                          "with KDE Connect paired I can send it myself."}

    def call(self, number: str) -> dict:
        if not NUMBER.fullmatch(number or ""):
            raise ConnError("That does not look like a phone number.")

        self.sh(f"am start -a android.intent.action.CALL -d {shlex.quote('tel:' + number)}")

        return {"message": f"Calling {number} from your phone."}

    def hangup(self) -> dict:
        self.sh("input keyevent 6")

        return {"message": "Ended the call."}

    # -- files --------------------------------------------------------------------------

    def files(self, path: str = "/sdcard") -> dict:
        out = self.sh(f"ls -la {shlex.quote(path)}")
        rows = [l for l in out.splitlines() if l and not l.startswith("total")]

        return {"path": path, "entries": rows[:200], "message": f"{len(rows)} items in {path}."}

    def pull(self, remote: str, folder: str | None = None) -> dict:
        s = self.serial()
        dest = Path(folder).expanduser() if folder else self.downloads
        dest.mkdir(parents=True, exist_ok=True)
        target = _unique(dest, Path(remote.rstrip("/")).name or "phone-file")
        self.adb("pull", remote, str(target), serial=s, timeout=300)

        return {"path": str(target), "message": f"Copied it from your phone to {target}."}

    def push(self, local: str, remote: str = "/sdcard/Download/") -> dict:
        source = Path(local).expanduser()

        if not source.exists():
            raise ConnError(f"I cannot find {local} on this computer.")

        self.adb("push", str(source), remote, timeout=300)

        return {"message": f"Copied {source.name} to {remote} on your phone."}
