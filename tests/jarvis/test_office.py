import datetime as dt
import email

import pytest

from riya.jarvis.settings import JarvisSettings
from riya.tools.builtin import office
from riya.tools.builtin.office import Mail, OfficeError, create_office_tools, parse_time

icalendar = pytest.importorskip("icalendar")


@pytest.fixture
def settings():
    return JarvisSettings()


@pytest.fixture
def tools(settings):
    return {t.name: t for t in create_office_tools(lambda: settings)}


def run(tools, name, **args):
    return tools[name].handler(**args)


def test_tools_have_the_right_safety_class(tools):
    meta = {name: tool.metadata for name, tool in tools.items()}

    assert "always-confirm" in meta["mail.send"].tags and meta["mail.send"].risk == "dangerous"
    assert meta["calendar.delete"].risk == "dangerous"
    assert meta["mail.read"].risk == "low" and meta["todo.list"].risk == "safe"
    assert "untrusted" in tools["mail.read"].description.lower()


def test_parse_time_is_local_and_a_bare_date_is_nine_am():
    assert parse_time("2026-10-21T15:30").hour == 15 and parse_time("2026-10-21T15:30").tzinfo
    assert parse_time("2026-10-21").hour == 9
    assert parse_time("2026-10-21T10:00Z").utcoffset() == dt.timedelta(0)

    with pytest.raises(OfficeError, match="Could not read"):
        parse_time("next tuesday-ish")


def test_local_calendar_round_trip(tools):
    added = run(tools, "calendar.add", title="Dentist", start="2026-10-20T15:30", duration_minutes=45, location="Main St")
    run(tools, "calendar.add", title="Later", start="2026-12-01T10:00")

    week = run(tools, "calendar.list", days=7, start="2026-10-19")

    assert [e["title"] for e in week["events"]] == ["Dentist"]
    assert week["events"][0]["location"] == "Main St" and week["source"] == "local calendar"
    assert week["events"][0]["end"][11:16] == "16:15"

    run(tools, "calendar.delete", id=added["id"])
    assert run(tools, "calendar.list", days=7, start="2026-10-19")["events"] == []

    with pytest.raises(OfficeError, match="No event"):
        run(tools, "calendar.delete", id="nope")


def test_events_must_end_after_they_start(tools):
    with pytest.raises(OfficeError, match="end after"):
        run(tools, "calendar.add", title="x", start="2026-10-20T15:00", end="2026-10-20T14:00")


def test_todos(tools):
    first = run(tools, "todo.add", text="  Buy   milk ", due="2026-10-19")
    run(tools, "todo.add", text="Call mum")
    run(tools, "todo.add", text="Earlier", due="2026-10-18")

    assert first["text"] == "Buy milk" and first["due"].startswith("2026-10-19T17:00")
    assert [t["text"] for t in run(tools, "todo.list")["todos"]] == ["Earlier", "Buy milk", "Call mum"]

    run(tools, "todo.done", id=first["id"])
    assert [t["text"] for t in run(tools, "todo.list")["todos"]] == ["Earlier", "Call mum"]
    assert run(tools, "todo.list", include_done=True)["count"] == 3

    run(tools, "todo.remove", id=2)
    assert run(tools, "todo.list", include_done=True)["count"] == 2

    with pytest.raises(OfficeError):
        run(tools, "todo.remove", id=99)

    with pytest.raises(OfficeError):
        run(tools, "todo.add", text="   ")


def test_mail_says_how_to_set_it_up(tools):
    with pytest.raises(OfficeError, match="jarvis config mail_imap"):
        run(tools, "mail.list")

    with pytest.raises(OfficeError, match="jarvis config mail_smtp"):
        run(tools, "mail.send", to="a@b.co", subject="s", body="b")


def test_mail_arguments_are_validated_before_any_connection(settings):
    settings.mail_imap = settings.mail_smtp = "127.0.0.1:1"
    settings.mail_user, settings.mail_password = "u", "p"
    mail = Mail(settings)

    for bad in ("not an address", "a@b.co, <x>", ""):
        with pytest.raises(OfficeError, match="valid recipient"):
            mail.send(bad, "s", "b")

    with pytest.raises(OfficeError, match="folder"):
        mail.list(folder='IN"BOX')

    for bad in ("1;2", "abc", ""):
        with pytest.raises(OfficeError):
            mail.read(bad)


    with pytest.raises(OfficeError, match="Could not reach"):
        mail.list()


def test_sent_mail_is_well_formed_and_a_subject_cannot_smuggle_headers(settings):
    pytest.importorskip("aiosmtpd")
    import socket

    from aiosmtpd.controller import Controller
    from aiosmtpd.smtp import AuthResult, LoginPassword

    got = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            got.append(envelope)

            return "250 OK"

    def auth(server, session, envelope, mechanism, data):
        return AuthResult(success=isinstance(data, LoginPassword) and data.password == b"pw")

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    controller = Controller(Handler(), hostname="127.0.0.1", port=port, authenticator=auth,
                            auth_required=True, auth_require_tls=False)
    controller.start()

    try:
        settings.mail_smtp = f"127.0.0.1:{port}"
        settings.mail_user = "riya@local"
        settings.mail_password = "pw"
        result = Mail(settings).send("a@b.co, c@d.io", "Hi\nBcc: evil@x.com", "Line one.\nLine two.", cc="e@f.org")
    finally:
        controller.stop()

    message = email.message_from_bytes(got[0].content)

    assert result["sent"] and sorted(got[0].rcpt_tos) == ["a@b.co", "c@d.io", "e@f.org"]
    assert message["Subject"] == "Hi Bcc: evil@x.com" and message["Bcc"] is None
    assert message["Date"] and message["Message-ID"] and message["From"] == "riya@local"
    assert "Line two." in message.get_payload()


def test_html_mail_is_reduced_to_text_and_flagged_untrusted(monkeypatch, settings):
    settings.mail_imap, settings.mail_user, settings.mail_password = "127.0.0.1:1143", "u", "p"
    raw = (b"From: a@b.co\r\nTo: me@x.io\r\nSubject: Hi\r\nDate: Sun, 18 Oct 2026 10:00:00 +0000\r\n"
           b"Content-Type: text/html\r\n\r\n<style>p{}</style><p>Hello <b>there</b></p><script>x()</script>")

    class Client:
        def select(self, *a, **k):
            return "OK", [b"1"]

        def uid(self, *a):
            return "OK", [(b"1 (UID 5)", raw), b")"]

        def logout(self):
            pass

    monkeypatch.setattr(Mail, "_imap", lambda self: Client())
    result = Mail(settings).read("5")

    assert result["body"] == "Hello there" and "untrusted" in result["note"].lower()
    assert result["date"].startswith("2026-10-18")
