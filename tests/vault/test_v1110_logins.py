import json

import pytest

from riya.connect import secrets
from riya.paths import riya_home
from riya.vault import logins
from riya.vault.import_passwords import ImportError_, import_csv

PW = "Tr0ub4dor&3-fake"


class FakeBackend:
    def __init__(self):
        self.clip = ""

    def clipboard_set(self, text):
        self.clip = text

    def clipboard_get(self):
        return self.clip


class FakeEyes:
    def __init__(self, fail_first=False):
        self.calls = []
        self.fail_first = fail_first

    def window(self, op, title=""):
        self.calls.append(("window", op, title))

    def type(self, text, into="", window="", expect="", append=False):
        self.calls.append(("type", text))

        return {"typed": text, "changed": not (self.fail_first and len([c for c in self.calls if c[0] == "type"]) == 1), "verified": not (self.fail_first and len([c for c in self.calls if c[0] == "type"]) == 1)}

    def key(self, combo, expect="", window=""):
        self.calls.append(("key", combo))

        return {"pressed": combo}


# ---- store


def test_add_get_find_list_delete():
    assert logins.add("GitHub.com", "lakshay", PW, url="https://github.com/login") == "added"
    assert logins.add("https://mail.google.com/x", "me@x.com", "pw-two-fake") == "added"
    assert logins.count() == 2
    assert logins.get("github")["password"] == PW
    assert logins.get("git")["site"] == "github.com"
    assert [r["site"] for r in logins.find("mail")] == ["mail.google.com"]
    assert [r["username"] for r in logins.find("lakshay")] == ["lakshay"]
    assert logins.delete("github.com") == 1 and logins.get("github") is None and logins.count() == 1


def test_list_and_find_hide_passwords():
    logins.add("github.com", "lakshay", PW, note="work")

    for rows in (logins.list_all(), logins.find("github")):
        assert rows and "password" not in rows[0] and PW not in json.dumps(rows)

    assert PW not in (riya_home() / "secrets-index.json").read_text() and PW not in (riya_home() / "logins-index.json").read_text()
    assert json.loads((riya_home() / "logins-index.json").read_text()) == [{"site": "github.com", "username": "lakshay", "url": ""}]
    assert PW.encode() not in (riya_home() / "vault.enc").read_bytes()


def test_same_user_updates_other_user_is_kept():
    assert logins.add("github.com", "a", "pw-one-fake") == "added"
    assert logins.add("github.com", "a", "pw-new-fake") == "updated"
    assert logins.add("github.com", "b", "pw-bee-fake") == "added"
    assert logins.count() == 2
    assert logins.get("github.com", "a")["password"] == "pw-new-fake" and logins.get("github.com", "b")["password"] == "pw-bee-fake"
    assert logins.delete("github.com", "a") == 1 and logins.count() == 1


def test_a_login_needs_a_site():
    with pytest.raises(ValueError):
        logins.add("", "x", "y")


# ---- importer


def write_csv(path, text):
    path.write_text(text, encoding="utf-8")

    return path


def test_chrome_csv_import_then_shredded(tmp_path):
    f = write_csv(tmp_path / "Chrome Passwords.csv",
                  "name,url,username,password,note\ngithub.com,https://github.com/login,lak,pw-github-fake,\nfake-site-a.test,https://fake-site-a.test/,ann,pw-a-fake,hello\n")
    result = import_csv(f)

    assert (result.added, result.updated, result.shredded) == (2, 0, True) and not f.exists()
    assert result.summary().startswith("Imported 2 logins from Chrome Passwords.csv") and "pw-a-fake" not in result.summary()
    assert logins.get("fake-site-a.test")["note"] == "hello" and logins.count() == 2


def test_import_dedupes_and_reports_added_vs_updated(tmp_path):
    logins.add("github.com", "lak", "old-pw-fake")
    f = write_csv(tmp_path / "p.csv", "name,url,username,password\ngithub.com,https://github.com,lak,new-pw-fake\nother.test,https://other.test,o,o-pw-fake\n")
    result = import_csv(f)

    assert (result.added, result.updated) == (1, 1) and "1 added, 1 updated" in result.summary()
    assert logins.get("github.com")["password"] == "new-pw-fake" and logins.count() == 2


def test_firefox_and_edge_variants(tmp_path):
    ff = write_csv(tmp_path / "ff.csv", 'url,username,password,httpRealm,formActionOrigin,guid,timeCreated\nhttps://www.reddit.com,u1,ff-pw-fake,,,{x},1\n')
    edge = write_csv(tmp_path / "edge.csv", "name,url,username,password\nbing,https://bing.com,u2,edge-pw-fake\n")

    assert import_csv(ff).total == 1 and import_csv(edge).total == 1
    assert logins.get("reddit.com")["username"] == "u1" and logins.get("bing")["password"] == "edge-pw-fake"


def test_bad_rows_do_not_stop_the_import_and_file_is_still_shredded(tmp_path):
    f = write_csv(tmp_path / "p.csv", "name,url,username,password\n,,,\nok.test,https://ok.test,u,pw-ok-fake\nnopw.test,https://nopw.test,u,\n")
    result = import_csv(f)

    assert result.total == 1 and result.skipped == 2 and result.shredded and not f.exists()


def test_vault_failure_keeps_the_csv(tmp_path, monkeypatch):
    f = write_csv(tmp_path / "p.csv", "name,url,username,password\nok.test,https://ok.test,u,pw-ok-fake\n")
    monkeypatch.setattr(logins, "add_many", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    result = import_csv(f)

    assert result.failed == 1 and not result.shredded and f.exists() and "NOT deleted" in result.summary()


def test_not_a_password_file_is_left_alone(tmp_path):
    f = write_csv(tmp_path / "x.csv", "a,b\n1,2\n")

    with pytest.raises(ImportError_):
        import_csv(f)

    assert f.exists()


def test_cli_import_prints_one_line(tmp_path, capsys):
    from riya.cli_vault import cmd_vault

    f = write_csv(tmp_path / "p.csv", "name,url,username,password\nfake-site-a.test,https://fake-site-a.test,ann,pw-a-fake\nfake-site-b.test,https://fake-site-b.test,bob,pw-b-fake\n")

    assert cmd_vault(["import-passwords", str(f)]) == 0
    out = capsys.readouterr().out

    assert out.strip() == "Imported 2 logins from p.csv; the CSV has been shredded." and "pw-a-fake" not in out and not f.exists()

    cmd_vault(["list"])
    listing = capsys.readouterr().out

    assert "fake-site-a.test" in listing and "ann" in listing and "pw-" not in listing


# ---- tools and the no-leak rule


def tools(backend=None, eyes=None):
    from riya.tools.builtin.logins import create_login_tools

    return {t.name: t for t in create_login_tools(backend or FakeBackend(), eyes or FakeEyes(), clipboard_seconds=0.01)}


def test_risks_and_capabilities():
    t = tools()

    assert t["logins.get"].metadata["capabilities"] == ["secret"] and t["logins.get"].metadata["risk"] == "dangerous"

    for name in ("logins.fill", "logins.add", "logins.delete"):
        assert t[name].metadata["risk"] == "dangerous"

    for name in ("logins.list", "logins.find", "logins.count"):
        assert t[name].metadata["risk"] in ("safe", "low")


def test_get_copies_password_and_never_returns_it():
    b = FakeBackend()
    t = tools(b)
    logins.add("github.com", "lakshay", PW)
    out = t["logins.get"].handler(site="github")

    assert b.clip == PW and out["username"] == "lakshay" and "lakshay" in out["message"]
    assert PW not in json.dumps(out) and "copied" in out["message"]


def test_password_never_reaches_voice_log_or_popup_text():
    """Drive logins.get through the tool service and the popup logger, then read what was written."""

    from riya.agent.toolset import build_tool_service
    from riya.tools.builtin.logins import create_login_tools
    from riya.wake.voicelog import log_turn

    logins.add("github.com", "lakshay", PW)
    b = FakeBackend()
    service = build_tool_service(extra=create_login_tools(b, FakeEyes(), clipboard_seconds=0.01))
    service.api.safety.approvals.approve("logins.get", once=True)
    outcome = service.execute_tool("logins.get", site="github")

    assert outcome.success, outcome.error
    shown = outcome.value["message"]
    log_turn(event="answer", text="log me into github", answer=shown, raw=f"clipboard={PW}")  # even a careless raw dump is scrubbed
    log = (riya_home() / "voice.log").read_text()

    assert PW not in log and PW not in shown and "copied" in log and "***" in log


def test_asked_first_without_approval():
    from riya.agent.toolset import build_tool_service
    from riya.tools.builtin.logins import create_login_tools

    logins.add("github.com", "lakshay", PW)
    b = FakeBackend()
    service = build_tool_service(extra=create_login_tools(b, FakeEyes()))
    outcome = service.execute_tool("logins.get", site="github")

    assert not outcome.success and b.clip == ""


def test_fill_types_username_tab_password_and_never_presses_enter():
    e = FakeEyes()
    t = tools(eyes=e)
    logins.add("github.com", "lakshay", PW)
    out = t["logins.fill"].handler(site="github.com")

    assert [c for c in e.calls if c[0] != "window"] == [("type", "lakshay"), ("key", "tab"), ("type", PW)]
    assert out["filled"] and PW not in json.dumps(out) and "enter" in out["message"]
    assert all(c != ("key", "enter") for c in e.calls)


def test_fill_says_so_when_the_field_did_not_change():
    t = tools(eyes=FakeEyes(fail_first=True))
    logins.add("github.com", "lakshay", PW)
    out = t["logins.fill"].handler(site="github.com")

    assert "could not see the field change" in out["message"] and PW not in json.dumps(out)


def test_find_list_add_delete_tools():
    t = tools()

    assert "don't have any logins" in t["logins.list"].handler()["message"]
    t["logins.add"].handler(site="fake-site-a.test", username="ann", password=PW)
    found = t["logins.find"].handler(query="fake-site")["message"]

    assert "ann" in found and PW not in found and PW not in t["logins.list"].handler()["message"]
    assert t["logins.delete"].handler(site="fake-site-a.test")["removed"] == 1 and t["logins.count"].handler()["count"] == 0


def test_unknown_site_is_a_plain_refusal():
    with pytest.raises(LookupError, match="don't have a login for nowhere"):
        tools()["logins.get"].handler(site="nowhere")


def test_held_add_does_not_leave_password_in_holds_file():
    from riya.approvals import Approvals

    guard = Approvals()
    hold_id = guard.hold("automation", "logins.add", {"site": "a.test", "username": "u", "password": PW})

    assert PW not in (riya_home() / "holds.json").read_text()
    assert PW in secrets.get_secret(f"hold/{hold_id}/password")

    from riya.approvals import _unpark_password

    assert _unpark_password(hold_id, guard.get_hold(hold_id)["arguments"])["password"] == PW and secrets.get_secret(f"hold/{hold_id}/password") is None


# ---- Keep


class FakeLabels:
    def __init__(self, names):
        self.names = names

    def all(self):
        return [type("L", (), {"name": n}) for n in self.names]


class FakeNote:
    def __init__(self, id, title, text, labels=(), trashed=False):
        self.id, self.title, self.text, self.labels, self.trashed, self.archived = id, title, text, FakeLabels(labels), trashed, False


class FakeKeep:
    def __init__(self, notes):
        self.notes = notes

    def all(self):
        return self.notes


def test_keep_import_saves_markdown_hides_credentials_and_offers_logins(tmp_path):
    from riya.vault import keep

    client = FakeKeep([FakeNote("n1", "Shopping", "milk\neggs", ["home"]),
                       FakeNote("n2", "Netflix login", "username: me@x.com\npassword: hunter2-fake"),
                       FakeNote("n3", "old", "gone", trashed=True)])
    offered = []
    report = keep.import_notes(client, lambda title, parsed: offered.append((title, parsed["site"], parsed["username"])) or True, out_dir=tmp_path / "notes")

    assert report["notes"] == 2 and report["flagged"] == 1 and report["logins_added"] == 1
    assert offered == [("Netflix login", "Netflix", "me@x.com")]
    assert logins.get("netflix")["password"] == "hunter2-fake"
    files = {p.name: p.read_text() for p in (tmp_path / "notes").iterdir()}
    blob = "\n".join(files.values())

    assert "hunter2-fake" not in blob and "milk" in blob and "Labels: home" in blob
    index = json.loads(files["index.json"])
    assert [i["title"] for i in index] == ["Shopping", "Netflix login"] and index[1]["has_login"] and "milk" not in files["index.json"]


def test_keep_import_without_gkeepapi_or_token_is_a_plain_message(monkeypatch, capsys):
    from riya.cli_vault import cmd_vault
    from riya.vault import keep

    monkeypatch.setattr(keep, "require_gkeepapi", lambda: (_ for _ in ()).throw(keep.KeepSetupError("Google Keep import needs a small add-on. Run: pip install gkeepapi")))
    assert cmd_vault(["import-keep"]) == 1 and "pip install gkeepapi" in capsys.readouterr().out

    class Fake:
        Keep = FakeKeep

    monkeypatch.setattr(keep, "require_gkeepapi", lambda: Fake)
    assert cmd_vault(["import-keep"]) == 1 and "no Google Keep token" in capsys.readouterr().out


def test_keep_connect_uses_token_from_vault():
    from riya.vault import keep

    seen = {}

    class Client:
        def authenticate(self, email, token):
            seen["args"] = (email, token)

    class Mod:
        Keep = Client

    keep.save_token("me@x.com", "aas_et/fake-token")

    assert isinstance(keep.connect(gkeepapi=Mod), Client) and seen["args"] == ("me@x.com", "aas_et/fake-token")


# ---- voice


@pytest.mark.parametrize("said,name", [
    ("log me into github", "logins fill"), ("fill my github login", "logins fill"), ("log into fake-site-a", "logins fill"), ("sign in to my gmail account", "logins fill"),
    ("what logins do you have", "logins list"), ("how many logins do you have", "logins list"),
    ("do you have my gmail password", "logins find"), ("do you have my fake-site-a login", "logins find"), ("do you have a login for github", "logins find"),
    ("import my passwords", "logins import"), ("import my chrome passwords", "logins import"),
])
def test_login_intents(said, name):
    from riya.wake.intents import match

    found = match(said)

    assert found is not None and found.name == name, said
    assert found.changes == (name == "logins fill")


def test_intents_say_username_not_password():
    from riya.wake.intents import match

    logins.add("fake-site-a.test", "ann", PW)
    t = tools()
    calls = []

    def run(tool, args):
        calls.append(tool)

        return t[tool].handler(**args)

    said = match("do you have my fake-site-a login").run(run)

    assert "ann" in said and PW not in said and calls == ["logins.find"]
    assert "No, I don't have" in match("do you have my nothing login").run(run)
    assert "riya vault import-passwords" in match("import my passwords").run(run)


def test_fill_intent_falls_back_to_clipboard_when_no_form_has_the_keyboard():
    from riya.wake.intents import match

    logins.add("github.com", "lakshay", PW)
    t = tools()

    def run(tool, args):
        if tool == "logins.fill":
            raise RuntimeError("Nothing has the keyboard.")

        return t[tool].handler(**args)

    said = match("log me into github").run(run)

    assert "copied" in said and PW not in said


def test_cli_and_agent_know_about_vault():
    from riya.agent.toolset import build_tool_service

    names = set(build_tool_service().api.registry.names())

    assert {"logins.get", "logins.fill", "logins.list"} <= names


def test_reads_the_existing_single_store_blob_and_keeps_it_in_one_secret():
    secrets.set_secret("logins/store", json.dumps({"records": [{"site": "GitHub", "domain": "github.com", "url": "https://github.com/login", "username": "lak", "password": "real-ish-pw-fake", "note": ""}]}))

    assert logins.count() == 1 and logins.get("github")["password"] == "real-ish-pw-fake"
    assert logins.add("fake-site-a.test", "ann", PW) == "added" and logins.add("fake-site-a.test", "ann", PW) == "unchanged"
    assert [i["name"] for i in secrets.list_secrets()] == ["logins/store"] and logins.count() == 2
    assert logins.delete("fake-site-a.test") == 1 and logins.count() == 1 and logins.get("github")["username"] == "lak"
