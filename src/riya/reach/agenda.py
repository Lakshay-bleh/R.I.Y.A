"""Calendar: a local calendar file, .ics links (read only) and CalDAV (read and write). Changes always ask first (see the tools)."""

from __future__ import annotations

import base64
import datetime as dt
import re
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from riya.reach.store import ReachError, folder, load, save

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
HOW = ("Say 'connect my calendar' with a CalDAV address and password, or an .ics link. Until then I keep a calendar on this computer.")


def local_tz():
    return dt.datetime.now().astimezone().tzinfo


# ----------------------------------------------------------------------------- ics text


def unfold(text: str) -> list[str]:
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _escape(v: str) -> str:
    return v.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _when(value: str, params: dict):
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return dt.date(int(value[:4]), int(value[4:6]), int(value[6:8]))

    stamp = dt.datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")

    if value.endswith("Z"):
        return stamp.replace(tzinfo=dt.timezone.utc)

    tzid = params.get("TZID")

    if tzid:
        try:
            import zoneinfo

            return stamp.replace(tzinfo=zoneinfo.ZoneInfo(tzid))

        except Exception:
            pass

    return stamp.replace(tzinfo=local_tz())


def parse_ics(text: str, source: str = "", href: str = "") -> list[dict]:
    """Events (with their repeat rule) from calendar text. Ignores anything it does not understand."""

    events, current = [], None

    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            if "start" in current:
                start = current["start"]
                current.setdefault("end", start + (dt.timedelta(days=1) if isinstance(start, dt.date) and not isinstance(start, dt.datetime) else dt.timedelta(hours=1)))
                current.update(source=source, href=href, all_day=not isinstance(start, dt.datetime))
                current.setdefault("uid", uuid.uuid4().hex)
                events.append(current)

            current = None
        elif current is not None and ":" in line:
            head, _, value = line.partition(":")
            name, *plist = head.split(";")
            params = dict(p.split("=", 1) for p in plist if "=" in p)
            name = name.upper()

            try:
                if name == "DTSTART":
                    current["start"] = _when(value, params)
                elif name == "DTEND":
                    current["end"] = _when(value, params)
                elif name == "DURATION" and "start" in current:
                    m = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", value)

                    if m:
                        w, d, h, mi = (int(x or 0) for x in m.groups())
                        current["end"] = current["start"] + dt.timedelta(weeks=w, days=d, hours=h, minutes=mi)
                elif name == "SUMMARY":
                    current["title"] = _unescape(value)
                elif name == "LOCATION":
                    current["location"] = _unescape(value)
                elif name == "DESCRIPTION":
                    current["notes"] = _unescape(value)
                elif name == "UID":
                    current["uid"] = value
                elif name == "RRULE":
                    current["rrule"] = dict(p.split("=", 1) for p in value.split(";") if "=" in p)
                elif name == "EXDATE":
                    current.setdefault("exdate", []).extend(_when(v, params) for v in value.split(",") if v)
            except ValueError:
                continue

    for e in events:
        e.setdefault("title", "(no title)")

    return events


def _as_dt(v, end_of_day=False):
    if isinstance(v, dt.datetime):
        return v

    return dt.datetime.combine(v, dt.time(0), tzinfo=local_tz())


def occurrences(event: dict, start: dt.datetime, end: dt.datetime, limit: int = 400) -> list[dict]:
    """The times this event happens inside [start, end), repeating ones expanded."""

    first, last = event["start"], event["end"]
    length = _as_dt(last) - _as_dt(first)
    rule = event.get("rrule")
    out = []

    def add(s):
        s_dt = _as_dt(s)

        if s_dt + length > start and s_dt < end and not any(_as_dt(x) == s_dt for x in event.get("exdate", [])):
            copy = dict(event)
            copy["start"], copy["end"] = s, (s + length if isinstance(s, dt.datetime) else s + (last - first))
            copy.pop("rrule", None)
            out.append(copy)

    if not rule:
        add(first)

        return out

    freq, step = rule.get("FREQ", ""), int(rule.get("INTERVAL", 1))
    count = int(rule["COUNT"]) if "COUNT" in rule else None
    until = _when(rule["UNTIL"], {}) if "UNTIL" in rule else None
    byday = [DAYS[["MO", "TU", "WE", "TH", "FR", "SA", "SU"].index(d[-2:])] for d in rule.get("BYDAY", "").split(",") if d[-2:] in ("MO", "TU", "WE", "TH", "FR", "SA", "SU")]
    n, cursor = 0, first
    base = _as_dt(first)

    for _ in range(5000):
        if freq == "WEEKLY" and byday:
            monday = cursor - dt.timedelta(days=cursor.weekday())
            candidates = [monday + dt.timedelta(days=DAYS.index(d)) for d in byday]
            candidates = [c if isinstance(c, dt.datetime) else c for c in sorted(candidates)]
        else:
            candidates = [cursor]

        for c in candidates:
            if _as_dt(c) < base:
                continue

            n += 1

            if (count and n > count) or (until and _as_dt(c) > _as_dt(until)) or _as_dt(c) >= end:
                return out

            add(c)

            if len(out) >= limit:
                return out

        if freq == "DAILY":
            cursor += dt.timedelta(days=step)
        elif freq == "WEEKLY":
            cursor += dt.timedelta(weeks=step)
        elif freq in ("MONTHLY", "YEARLY"):
            months = step * (12 if freq == "YEARLY" else 1)
            m = cursor.month - 1 + months
            try:
                cursor = cursor.replace(year=cursor.year + m // 12, month=m % 12 + 1)
            except ValueError:
                cursor = cursor.replace(year=cursor.year + m // 12, month=m % 12 + 1, day=28)
        else:
            add(first) if not out else None

            return out

        if _as_dt(cursor) >= end and not byday:
            return out

    return out


def vevent(uid: str, title: str, start, end, location: str = "", notes: str = "") -> str:
    def stamp(v):
        if isinstance(v, dt.datetime):
            return v.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        return v.strftime("%Y%m%d")

    kind = ";VALUE=DATE" if not isinstance(start, dt.datetime) else ""
    lines = ["BEGIN:VEVENT", f"UID:{uid}", "DTSTAMP:" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"), f"DTSTART{kind}:{stamp(start)}", f"DTEND{kind}:{stamp(end)}",
             f"SUMMARY:{_escape(title)}"]

    if location:
        lines.append(f"LOCATION:{_escape(location)}")

    if notes:
        lines.append(f"DESCRIPTION:{_escape(notes)}")

    lines.append("END:VEVENT")

    return "\r\n".join(lines) + "\r\n"


def wrap(blocks: str) -> str:
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Personal assistant//Calendar//EN\r\n" + blocks + "END:VCALENDAR\r\n"


# ----------------------------------------------------------------------------- words to times


def parse_when(text: str, now: dt.datetime | None = None) -> dt.datetime | dt.date:
    """'tomorrow at 3', 'monday 10:30am', 'in 2 hours', 'today 15:00', '2026-12-14 09:00' -> a time (a date if no time was said and it is plain 'tomorrow')."""

    now = (now or dt.datetime.now().astimezone()).astimezone(local_tz())
    t = re.sub(r"\s+", " ", (text or "").lower().replace(",", " ")).strip()

    if not t:
        raise ReachError("When? Say a day and a time, like 'tomorrow at 3'.")

    try:
        parsed = dt.datetime.fromisoformat(text.strip())

        return parsed if parsed.tzinfo else parsed.replace(tzinfo=local_tz())

    except ValueError:
        pass

    m = re.fullmatch(r"in (\d+|an?|half an) (minute|min|hour|hr|day|week)s?", t)

    if m:
        n = {"a": 1, "an": 1, "half an": 0.5}.get(m.group(1)) or int(m.group(1))
        unit = {"minute": "minutes", "min": "minutes", "hour": "hours", "hr": "hours", "day": "days", "week": "weeks"}[m.group(2)]

        return now + dt.timedelta(**{unit: n})

    day = None

    if re.search(r"\btoday\b|\btonight\b", t):
        day = now.date()
    elif re.search(r"\bday after tomorrow\b", t):
        day = now.date() + dt.timedelta(days=2)
    elif re.search(r"\btomorrow\b", t):
        day = now.date() + dt.timedelta(days=1)
    else:
        m = re.search(r"\b(?:next |this )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t)

        if m:
            ahead = (DAYS.index(m.group(1)) - now.weekday()) % 7
            ahead = ahead or 7
            day = now.date() + dt.timedelta(days=ahead)
        else:
            m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)

            if m:
                day = dt.date(int(m[1]), int(m[2]), int(m[3]))

    clock = None
    m = re.search(r"\b(?:at |@ )?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", t) or re.search(r"\bat (\d{1,2})(?::(\d{2}))?\b", t) or re.search(r"\b(\d{1,2}):(\d{2})\b", t)

    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        ampm = m.group(3)[0] if len(m.groups()) >= 3 and m.group(3) else ""

        if ampm == "p" and hour < 12:
            hour += 12
        elif ampm == "a" and hour == 12:
            hour = 0
        elif not ampm and hour <= 7 and not re.search(r"\b(am|morning)\b", t):
            hour += 12  # "at 3" means the afternoon

        if hour > 23 or minute > 59:
            raise ReachError(f"I could not understand the time in '{text}'.")

        clock = dt.time(hour, minute)
    elif "noon" in t:
        clock = dt.time(12)
    elif "midnight" in t:
        clock = dt.time(0)
    elif re.search(r"\bmorning\b", t):
        clock = dt.time(9)
    elif re.search(r"\bafternoon\b", t):
        clock = dt.time(15)
    elif re.search(r"\bevening\b|\btonight\b", t):
        clock = dt.time(19)

    if day is None and clock is None:
        raise ReachError(f"I could not understand when '{text}' is. Try 'tomorrow at 3' or 'monday 10am'.")

    if day is None:
        day = now.date()
        candidate = dt.datetime.combine(day, clock, tzinfo=local_tz())
        day = day if candidate > now else day + dt.timedelta(days=1)

    if clock is None:
        return day

    return dt.datetime.combine(day, clock, tzinfo=local_tz())


def clock(d: dt.datetime) -> str:
    """3 pm, 3:30 pm (no leading zero, and the same on every operating system)."""

    text = f"{d.hour % 12 or 12}" + (f":{d.minute:02d}" if d.minute else "") + (" am" if d.hour < 12 else " pm")

    return text


def say_time(e: dict) -> str:
    s = e["start"]

    if e.get("all_day"):
        return "all day"

    return clock(s.astimezone(local_tz()))


def say_day(d: dt.date, today: dt.date) -> str:
    if d == today:
        return "today"

    if d == today + dt.timedelta(days=1):
        return "tomorrow"

    return f"{d:%A} {d.day} {d:%B}"


# ----------------------------------------------------------------------------- the calendar


def _http(method, url, headers=None, body=None, auth=None, timeout=30):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})

    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode())

    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()

    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


class Calendar:
    """`http(method, url, headers, body, auth)` returns (status, headers, bytes); it is replaceable so tests need no server."""

    def __init__(self, http=_http, vault=None, now=None):
        self.http = http
        self.vault = vault
        self.now = now or (lambda: dt.datetime.now().astimezone())

    def _vault(self):
        if self.vault is not None:
            return self.vault

        from riya.connect import secrets

        return secrets

    # ----------------------------------------------------------- sources

    @property
    def local_file(self) -> Path:
        return folder() / "calendar.ics"

    def sources(self) -> dict:
        cfg = load("calendar", {"sources": []})
        local = [{"name": "local", "kind": "local file", "url": str(self.local_file)}]

        return {"sources": local + [{"name": s["name"], "kind": s["kind"], "url": s.get("shown", "")} for s in cfg["sources"]],
                "message": "Calendars: " + ", ".join(["this computer"] + [s["name"] for s in cfg["sources"]]) + ("" if cfg["sources"] else f". Nothing online is connected. {HOW}")}

    def connect(self, kind: str, url: str, name: str = "", username: str = "", password: str = "", check: bool = True) -> dict:
        kind = (kind or "").lower().replace("webcal", "ics")
        url = (url or "").strip()

        if url.startswith("webcal://"):
            url, kind = "https://" + url[9:], kind or "ics"

        kind = kind or ("ics" if url.split("?")[0].endswith(".ics") else "caldav")

        if kind not in ("ics", "caldav") or not url.startswith(("http://", "https://")):
            raise ReachError(f"I need a web address for the calendar (CalDAV or an .ics link). {HOW}")

        name = (name or re.sub(r"\W+", "-", url.split("//")[1].split("/")[0])).lower()
        cfg = load("calendar", {"sources": []})
        entry = {"name": name, "kind": kind, "username": username, "shown": url.split("?")[0]}
        secret = {"url": url, "password": password}

        if check:
            self._fetch_source({**entry, "_secret": secret}, self.now() - dt.timedelta(days=1), self.now() + dt.timedelta(days=1))

        import json

        self._vault().set_secret(f"cal:{name}", json.dumps(secret))
        cfg["sources"] = [s for s in cfg["sources"] if s["name"] != name] + [entry]
        save("calendar", cfg)

        return {"connected": name, "message": f"Connected calendar '{name}' ({kind})."}

    def disconnect(self, name: str) -> dict:
        cfg = load("calendar", {"sources": []})

        if not any(s["name"] == name for s in cfg["sources"]):
            raise ReachError(f"There is no calendar called '{name}'.")

        cfg["sources"] = [s for s in cfg["sources"] if s["name"] != name]
        save("calendar", cfg)
        self._vault().delete_secret(f"cal:{name}")

        return {"message": f"Disconnected calendar '{name}'."}

    def _secret(self, entry) -> dict:
        import json

        if "_secret" in entry:
            return entry["_secret"]

        raw = self._vault().get_secret(f"cal:{entry['name']}")

        if not raw:
            raise ReachError(f"The login for calendar '{entry['name']}' is missing from the vault. Connect it again.")

        return json.loads(raw)

    def _fetch_source(self, entry: dict, start, end) -> list[dict]:
        sec = self._secret(entry)
        auth = (entry.get("username", ""), sec.get("password", "")) if entry.get("username") else None

        if entry["kind"] == "ics":
            status, _, body = self.http("GET", sec["url"], {}, None, auth)

            if status != 200:
                raise ReachError(f"The calendar link '{entry['name']}' answered {status}.")

            return parse_ics(body.decode("utf-8", "replace"), entry["name"])

        fmt = "%Y%m%dT%H%M%SZ"
        query = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/><c:calendar-data/></d:prop>'
                 '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range start="%s" end="%s"/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>'
                 % (start.astimezone(dt.timezone.utc).strftime(fmt), end.astimezone(dt.timezone.utc).strftime(fmt)))
        status, _, body = self.http("REPORT", sec["url"], {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"}, query.encode(), auth)

        if status in (401, 403):
            raise ReachError(f"The calendar server refused the login for '{entry['name']}'. Check the user name and app password.")

        if status not in (200, 207):
            raise ReachError(f"The calendar server answered {status} for '{entry['name']}'. The address should be the calendar's own CalDAV address.")

        found = []

        try:
            root = ET.fromstring(body)

        except ET.ParseError:
            raise ReachError(f"The calendar server's answer for '{entry['name']}' was not CalDAV.") from None

        for resp in root.iter("{DAV:}response"):
            href = (resp.findtext("{DAV:}href") or "")
            data = next((el.text for el in resp.iter("{urn:ietf:params:xml:ns:caldav}calendar-data") if el.text), "")

            if data:
                found += parse_ics(data, entry["name"], href)

        return found

    # ----------------------------------------------------------- reading

    def events(self, start: dt.datetime, end: dt.datetime) -> list[dict]:
        found = []
        failures = []

        if self.local_file.exists():
            found += parse_ics(self.local_file.read_text(encoding="utf-8"), "local")

        for entry in load("calendar", {"sources": []})["sources"]:
            try:
                found += self._fetch_source(entry, start, end)

            except ReachError as error:
                failures.append(str(error))

        out = []

        for e in found:
            out += occurrences(e, start, end)

        out.sort(key=lambda e: _as_dt(e["start"]))
        self.failures = failures

        return out

    def _range(self, days: int, start_day: dt.date | None = None):
        today = start_day or self.now().astimezone(local_tz()).date()
        a = dt.datetime.combine(today, dt.time(0), tzinfo=local_tz())

        return a, a + dt.timedelta(days=days)

    def _say(self, events, label: str, start_day) -> str:
        if not events:
            return f"Nothing on your calendar {label}."

        today = self.now().astimezone(local_tz()).date()
        parts = []

        for e in events[:12]:
            day = _as_dt(e["start"]).astimezone(local_tz()).date()
            prefix = "" if label in ("today", "tomorrow") else say_day(day, today) + " "
            parts.append(f"{prefix}{say_time(e)} {e['title']}")

        return f"{len(events)} on your calendar {label}: " + "; ".join(parts) + "."

    @staticmethod
    def _iso(v) -> str:
        return v.astimezone(local_tz()).isoformat() if isinstance(v, dt.datetime) else v.isoformat()

    def view(self, events) -> list[dict]:
        return [{"uid": e["uid"], "title": e["title"], "start": self._iso(e["start"]), "end": self._iso(e["end"]), "all_day": e["all_day"], "location": e.get("location", ""),
                 "calendar": e.get("source", "")} for e in events]

    def day(self, when: str = "today") -> dict:
        target = parse_when(when, self.now()) if when and when != "today" else self.now().date()
        target = target.date() if isinstance(target, dt.datetime) else target
        a, b = self._range(1, target)
        events = self.events(a, b)
        label = {"today": "today", "tomorrow": "tomorrow"}.get(say_day(target, self.now().astimezone(local_tz()).date()), "on " + say_day(target, self.now().date()))
        note = (" " + " ".join(self.failures)) if self.failures else ""

        return {"events": self.view(events), "message": self._say(events, label, target) + note}

    def week(self) -> dict:
        a, b = self._range(7)
        events = self.events(a, b)

        return {"events": self.view(events), "message": self._say(events, "in the next 7 days", a)}

    def next(self, count: int = 3) -> dict:
        now = self.now()
        events = [e for e in self.events(now, now + dt.timedelta(days=60)) if _as_dt(e["end"]) > now][:max(1, int(count))]

        if not events:
            return {"events": [], "message": "Nothing coming up in the next two months."}

        today = now.astimezone(local_tz()).date()

        return {"events": self.view(events), "message": "Next: " + "; ".join(f"{say_day(_as_dt(e['start']).astimezone(local_tz()).date(), today)} {say_time(e)} {e['title']}" for e in events) + "."}

    # ----------------------------------------------------------- changes

    def _local_blocks(self) -> list[str]:
        if not self.local_file.exists():
            return []

        return re.findall(r"BEGIN:VEVENT.*?END:VEVENT\r?\n?", self.local_file.read_text(encoding="utf-8"), flags=re.S)

    def _local_write(self, blocks: list[str]) -> None:
        self.local_file.write_text(wrap("".join(b if b.endswith("\n") else b + "\r\n" for b in blocks)), encoding="utf-8")

    def _writable(self) -> dict | None:
        for entry in load("calendar", {"sources": []})["sources"]:
            if entry["kind"] == "caldav":
                return entry

        return None

    def add(self, title: str, when: str, duration_minutes: int = 60, location: str = "", notes: str = "", end: str = "") -> dict:
        title = (title or "").strip()

        if not title:
            raise ReachError("What should the event be called?")

        start = parse_when(when, self.now())
        finish = parse_when(end, self.now()) if end else (start + (dt.timedelta(days=1) if not isinstance(start, dt.datetime) else dt.timedelta(minutes=int(duration_minutes))))
        uid = uuid.uuid4().hex + "@riya"
        block = vevent(uid, title, start, finish, location, notes)
        entry = self._writable()
        where = "your calendar on this computer"

        if entry:
            sec = self._secret(entry)
            base = sec["url"].rstrip("/") + f"/{uid}.ics"
            auth = (entry.get("username", ""), sec.get("password", ""))
            status, _, _ = self.http("PUT", base, {"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"}, wrap(block).encode(), auth)

            if status not in (200, 201, 204):
                raise ReachError(f"The calendar server would not add it (it answered {status}).")

            where = f"calendar '{entry['name']}'"
        else:
            self._local_write(self._local_blocks() + [block])

        shown = f"{say_day(start.astimezone(local_tz()).date(), self.now().astimezone(local_tz()).date())} at {clock(start.astimezone(local_tz())).upper()}" if isinstance(start, dt.datetime) else say_day(start, self.now().astimezone(local_tz()).date())

        return {"uid": uid, "message": f"Added '{title}' on {shown} to {where}."}

    def _find_event(self, key: str) -> dict:
        now = self.now()
        events = self.events(now - dt.timedelta(days=30), now + dt.timedelta(days=365))
        key_l = (key or "").lower().strip()
        hits = [e for e in events if e["uid"] == key or (key_l and key_l in e["title"].lower())]

        if not hits:
            raise ReachError(f"I could not find an event matching '{key}'.")

        upcoming = [e for e in hits if _as_dt(e["end"]) >= now] or hits

        if len({e["uid"] for e in upcoming}) > 1:
            names = "; ".join(f"{e['title']} ({e['start'].strftime('%d %b')})" for e in upcoming[:4])

            raise ReachError(f"More than one event matches '{key}': {names}. Say which.")

        return upcoming[0]

    def delete(self, event: str) -> dict:
        found = self._find_event(event)

        if found["source"] == "local":
            self._local_write([blk for blk in self._local_blocks() if not re.search(r"^UID:" + re.escape(found["uid"]) + r"\s*$", blk, re.M)])
        else:
            self._remote_delete(found)

        return {"message": f"Deleted '{found['title']}'."}

    def _remote_delete(self, found):
        entry = next(s for s in load("calendar", {"sources": []})["sources"] if s["name"] == found["source"])

        if entry["kind"] != "caldav" or not found.get("href"):
            raise ReachError(f"Calendar '{found['source']}' is read only, so I cannot change it.")

        sec = self._secret(entry)
        url = re.sub(r"^(https?://[^/]+).*$", r"\1", sec["url"]) + found["href"]
        status, _, _ = self.http("DELETE", url, {}, None, (entry.get("username", ""), sec.get("password", "")))

        if status not in (200, 204):
            raise ReachError(f"The calendar server would not delete it (it answered {status}).")

    def move(self, event: str, when: str, duration_minutes: int = 0) -> dict:
        found = self._find_event(event)
        start = parse_when(when, self.now())
        length = (_as_dt(found["end"]) - _as_dt(found["start"])) if not duration_minutes else dt.timedelta(minutes=int(duration_minutes))
        end = start + length if isinstance(start, dt.datetime) else start + dt.timedelta(days=1)

        if found["source"] != "local":
            self._remote_delete(found)

            entry = next(s for s in load("calendar", {"sources": []})["sources"] if s["name"] == found["source"])
            sec = self._secret(entry)
            auth = (entry.get("username", ""), sec.get("password", ""))
            status, _, _ = self.http("PUT", sec["url"].rstrip("/") + f"/{found['uid']}.ics", {"Content-Type": "text/calendar; charset=utf-8"},
                                     wrap(vevent(found["uid"], found["title"], start, end, found.get("location", ""), found.get("notes", ""))).encode(), auth)

            if status not in (200, 201, 204):
                raise ReachError(f"The calendar server would not take the new time (it answered {status}).")
        else:
            self.delete(found["uid"])
            self._local_write(self._local_blocks() + [vevent(found["uid"], found["title"], start, end, found.get("location", ""), found.get("notes", ""))])

        shown = f"{say_day(start.astimezone(local_tz()).date(), self.now().astimezone(local_tz()).date())} at {clock(start.astimezone(local_tz())).upper()}" if isinstance(start, dt.datetime) else say_day(start, self.now().astimezone(local_tz()).date())

        return {"message": f"Moved '{found['title']}' to {shown}."}
