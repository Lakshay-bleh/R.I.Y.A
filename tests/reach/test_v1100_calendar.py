import datetime as dt

import pytest

from riya.reach import agenda
from riya.reach.agenda import Calendar, parse_ics, parse_when
from riya.reach.store import ReachError
from tests.reach.conftest import MemVault

NOW = dt.datetime(2026, 12, 14, 10, 0, tzinfo=agenda.local_tz())  # a Monday


def cal(http=None):
    return Calendar(http=http or (lambda *a, **k: (404, {}, b"")), vault=MemVault(), now=lambda: NOW)


@pytest.mark.parametrize("said,expect", [
    ("tomorrow at 3", dt.datetime(2026, 12, 15, 15, 0)), ("tomorrow at 3pm", dt.datetime(2026, 12, 15, 15, 0)), ("today 15:00", dt.datetime(2026, 12, 14, 15, 0)),
    ("friday 10am", dt.datetime(2026, 12, 18, 10, 0)), ("monday at 9", dt.datetime(2026, 12, 21, 9, 0)), ("in 2 hours", dt.datetime(2026, 12, 14, 12, 0)),
    ("2026-12-20 08:30", dt.datetime(2026, 12, 20, 8, 30)), ("tomorrow morning", dt.datetime(2026, 12, 15, 9, 0)), ("tomorrow noon", dt.datetime(2026, 12, 15, 12, 0)),
    ("at 11:30am", dt.datetime(2026, 12, 14, 11, 30)),
])
def test_words_become_times(said, expect):
    assert parse_when(said, NOW).replace(tzinfo=None) == expect


def test_nonsense_time_is_explained():
    with pytest.raises(ReachError, match="tomorrow at 3"):
        parse_when("whenever", NOW)


def test_local_calendar_add_read_move_delete():
    c = cal()
    added = c.add("Meeting", "tomorrow at 3")

    assert "Meeting" in added["message"] and "tomorrow at 3 PM" in added["message"]
    assert c.day("tomorrow")["message"] == "1 on your calendar tomorrow: 3 pm Meeting."
    assert c.day("today")["message"] == "Nothing on your calendar today."
    assert c.next()["events"][0]["title"] == "Meeting"

    c.move("meeting", "wednesday at 4pm")

    assert c.day("tomorrow")["events"] == [] and c.week()["events"][0]["start"].startswith("2026-12-16T16:00")

    c.delete("meeting")

    assert c.week()["events"] == []


def test_two_events_matching_is_refused():
    c = cal()
    c.add("Dentist visit", "tuesday 9am")
    c.add("Dentist check", "wednesday 9am")

    with pytest.raises(ReachError, match="More than one"):
        c.delete("dentist")


ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:a1
DTSTART:20261214T090000Z
DTEND:20261214T093000Z
SUMMARY:Stand\\, up
RRULE:FREQ=DAILY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:a2
DTSTART;VALUE=DATE:20261215
SUMMARY:Holiday
END:VEVENT
BEGIN:VEVENT
UID:a3
DTSTART:20261214T100000Z
SUMMARY:Weekly sync
RRULE:FREQ=WEEKLY;BYDAY=MO,TH
END:VEVENT
END:VCALENDAR
"""


def test_ics_repeats_and_all_day():
    events = parse_ics(ICS, "x")

    assert [e["title"] for e in events] == ["Stand, up", "Holiday", "Weekly sync"]

    start = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
    daily = agenda.occurrences(events[0], start, start + dt.timedelta(days=10))
    weekly = agenda.occurrences(events[2], start, start + dt.timedelta(days=8))

    assert len(daily) == 3 and len(weekly) == 3  # Mon 14, Thu 17, Mon 21
    assert events[1]["all_day"]


def test_ics_link_is_read_only():
    seen = []

    def http(method, url, headers, body, auth):
        seen.append((method, url))

        return 200, {}, ICS.replace("20261214", "20261215").encode()

    c = cal(http)
    c.connect("ics", "https://example.test/cal.ics?token=abc", name="work")

    assert "token" not in str(c.sources())  # the secret part of the link is not shown
    assert "Stand, up" in [e["title"] for e in c.day("tomorrow")["events"]]
    assert any(m == "GET" for m, _ in seen)


MULTI = """<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>/cal/u/ev1.ics</d:href><d:propstat><d:prop>
<c:calendar-data>BEGIN:VCALENDAR
BEGIN:VEVENT
UID:ev1
DTSTART:20261215T080000Z
DTEND:20261215T090000Z
SUMMARY:Remote thing
END:VEVENT
END:VCALENDAR
</c:calendar-data></d:prop></d:propstat></d:response></d:multistatus>"""


def test_caldav_read_write_delete():
    calls = []

    def http(method, url, headers, body, auth):
        calls.append((method, url, auth))

        return {"REPORT": (207, {}, MULTI.encode()), "PUT": (201, {}, b""), "DELETE": (204, {}, b"")}[method]

    c = cal(http)
    c.connect("caldav", "https://dav.example.test/cal/u/", name="home", username="me", password="pw-123456")

    assert c.week()["events"][0]["title"] == "Remote thing"

    c.add("Call mum", "tomorrow at 5pm")
    c.delete("remote thing")

    put = next(x for x in calls if x[0] == "PUT")
    dele = next(x for x in calls if x[0] == "DELETE")

    assert put[1].startswith("https://dav.example.test/cal/u/") and put[2] == ("me", "pw-123456")
    assert dele[1] == "https://dav.example.test/cal/u/ev1.ics"


def test_caldav_bad_login_is_explained():
    with pytest.raises(ReachError, match="refused the login"):
        cal(lambda *a, **k: (401, {}, b"")).connect("caldav", "https://dav.example.test/c/", username="me", password="x")


def test_ics_cannot_be_changed():
    c = cal(lambda *a, **k: (200, {}, ICS.replace("20261214", "20261215").encode()))
    c.connect("ics", "https://example.test/c.ics", name="w")

    with pytest.raises(ReachError, match="read only"):
        c.delete("holiday")
