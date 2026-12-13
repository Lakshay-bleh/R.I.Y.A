import json

import pytest

from riya.reach.mail import Mail
from riya.reach.store import ReachError
from tests.reach import fakes
from tests.reach.conftest import MemVault


@pytest.fixture
def world(home):
    imap, smtp = fakes.start_imap(), fakes.start_smtp()
    fakes.add(imap, fakes.make_mail("Asha <asha@example.test>", subject="Invoice 42", body="Please pay the invoice by Friday.", attach=("inv.txt", b"total 42")))
    fakes.add(imap, fakes.make_mail("Bo <bo@example.test>", subject="Lunch?", body="Are you free for lunch", msgid="<2@x>"))
    fakes.add(imap, fakes.make_mail("Cy <cy@example.test>", subject="Old news", body="nothing", msgid="<3@x>"), seen=True)
    vault = MemVault()
    mail = Mail(vault=vault, summarise=lambda digest, total: "")
    mail.connect("me@example.test", "app-pass-1234", name="t", imap_host="127.0.0.1", smtp_host="127.0.0.1", imap_port=imap.server_address[1],
                 smtp_port=smtp.server_address[1], smtp_security="none")
    yield mail, imap, smtp, vault
    imap.shutdown(); smtp.shutdown()


def test_password_goes_to_the_vault_not_the_settings_file(world, home):
    mail, _, _, vault = world

    assert vault.data["mail:t"] == "app-pass-1234"
    assert "app-pass-1234" not in (home / "riya" / "reach" / "mail.json").read_text()


def test_bad_password_is_explained(home):
    imap = fakes.start_imap()
    mail = Mail(vault=MemVault())

    with pytest.raises(ReachError, match="could not sign in"):
        mail.connect("me@example.test", "wrong", imap_host="127.0.0.1", smtp_host="127.0.0.1", imap_port=imap.server_address[1])

    imap.shutdown()


def test_no_account_says_how_to_connect(home):
    with pytest.raises(ReachError, match="app password"):
        Mail(vault=MemVault()).list_unread()


def test_unread_search_read(world):
    mail = world[0]
    unread = mail.list_unread()

    assert unread["count"] == 2 and unread["messages"][0]["subject"] == "Lunch?" and "2 unread" in unread["message"]
    assert mail.search("invoice")["messages"][0]["subject"] == "Invoice 42"
    assert mail.search("from:bo")["count"] == 1

    got = mail.read(unread["messages"][1]["uid"])

    assert "pay the invoice" in got["body"] and got["attachments"] == ["inv.txt"]
    assert mail.list_unread()["count"] == 1  # reading marked it read
    assert mail.latest()["subject"] == "Old news"


def test_summary_falls_back_to_a_plain_list(world):
    out = world[0].summarise_inbox()

    assert out["count"] == 2 and "Lunch?" in out["summary"]


def test_summary_uses_the_model_when_given(world):
    mail = world[0]
    mail.summarise_with = lambda digest, total: "Two emails: pay Asha, answer Bo."

    assert mail.summarise_inbox()["summary"].startswith("Two emails")


def test_draft_then_send(world):
    mail, imap, smtp, _ = world
    made = mail.draft("friend@example.test", "Hi", "See you soon")

    assert not smtp.sent and "Nothing is sent" in made["message"]
    assert mail.drafts()["drafts"][0]["draft_id"] == made["draft_id"]

    mail.send(made["draft_id"])

    assert smtp.sent[0]["to"] == ["friend@example.test"] and b"See you soon" in smtp.sent[0]["data"]
    assert mail.drafts()["drafts"] == []
    assert len(imap.box["Sent"]) == 1


def test_reply_keeps_the_thread(world):
    mail, _, smtp, _ = world
    uid = mail.search("invoice")["messages"][0]["uid"]
    mail.reply(uid, "Paid.")

    data = smtp.sent[0]["data"].decode()

    assert "Subject: Re: Invoice 42" in data and "In-Reply-To: <1@example.test>" in data and smtp.sent[0]["to"] == ["asha@example.test"]


def test_send_needs_an_address(world):
    with pytest.raises(ReachError):
        world[0].send(to="nobody", body="x")


def test_move_archive_delete(world):
    mail, imap, _, _ = world
    mail.move("2", "Receipts")
    mail.archive("1")
    mail.delete("3")

    assert len(imap.box["Receipts"]) == 1 and len(imap.box["Archive"]) == 1 and len(imap.box["Trash"]) == 1 and imap.box["INBOX"] == []


def test_attachments_are_saved_without_overwriting(world, tmp_path):
    mail = world[0]
    first = mail.attachments_save("1", str(tmp_path / "out"))
    second = mail.attachments_save("1", str(tmp_path / "out"))

    assert first["saved"][0].endswith("inv.txt") and second["saved"][0].endswith("inv-1.txt")
    assert open(first["saved"][0], "rb").read() == b"total 42"


def test_disconnect_removes_the_password(world):
    mail, _, _, vault = world
    mail.disconnect("t")

    assert "mail:t" not in vault.data and mail.accounts()["accounts"] == []


def test_presets_fill_in_servers(home):
    mail = Mail(vault=MemVault(), imap_factory=lambda a, p: type("C", (), {"logout": lambda s: None})())
    mail.connect("x@gmail.com", "abcd efgh ijkl mnop")
    mail.connect("me@zoho.in", "pw12345678")

    cfg = json.loads((home / "riya" / "reach" / "mail.json").read_text())["accounts"]

    assert cfg["gmail"]["imap_host"] == "imap.gmail.com" and cfg["zoho.in"]["smtp_host"] == "smtp.zoho.in"


def test_unknown_draft_number_falls_back_to_the_given_message(world):
    mail, _, smtp, _ = world
    mail.send(draft_id="draft_123", to="friend@example.test", subject="Hi", body="Hello")

    assert smtp.sent[0]["to"] == ["friend@example.test"]

    with pytest.raises(ReachError, match="no draft"):
        mail.send(draft_id="nope")
