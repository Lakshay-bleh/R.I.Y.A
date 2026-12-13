"""1.17.0: RIYA remembers the conversation. The in-chat summary used to be wiped on every wake and never
saved, so a new popup had no idea what was just said ("it didn't remember the previous chat"). Now it
persists for a few hours and every exchange is recorded, so follow-ups across wakes have context."""

import time

import riya.wake.session as S


def make(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "riya_home", lambda: tmp_path)
    return S.PopupSession(listen=lambda *a, **k: b"", transcribe=lambda *a, **k: {}, submit=lambda g: None,
                          speak=lambda t: None, chime=lambda *a, **k: None, open_view=lambda *a, **k: None)


def test_a_turn_is_recorded_and_persisted(tmp_path, monkeypatch):
    s = make(tmp_path, monkeypatch)
    s._remember_turn("open spotify", "Opening Spotify.")
    assert "open spotify" in s.context.text()
    assert (tmp_path / "chat.json").exists()


def test_a_new_wake_reloads_the_recent_conversation(tmp_path, monkeypatch):
    s = make(tmp_path, monkeypatch)
    s._remember_turn("play some music", "Playing on YouTube.")
    # a fresh session (new wake) loads what the last one saved
    s2 = make(tmp_path, monkeypatch)
    s2._load_context()
    assert "play some music" in s2.context.text()


def test_an_old_conversation_is_not_carried_over(tmp_path, monkeypatch):
    s = make(tmp_path, monkeypatch)
    s._remember_turn("what is the weather", "It is sunny.")
    # make the saved chat look old
    import json
    f = tmp_path / "chat.json"
    data = json.loads(f.read_text()); data["at"] = time.time() - 4 * 3600; f.write_text(json.dumps(data))
    s2 = make(tmp_path, monkeypatch)
    s2._load_context()
    assert not s2.context  # older than the 3h gap -> fresh start


def test_context_is_added_to_the_agent_goal(tmp_path, monkeypatch):
    s = make(tmp_path, monkeypatch)
    s._remember_turn("open the downloads folder", "Opened Downloads.")
    enriched = s._with_context("delete the newest file")
    assert "delete the newest file" in enriched and "downloads" in enriched.lower()
