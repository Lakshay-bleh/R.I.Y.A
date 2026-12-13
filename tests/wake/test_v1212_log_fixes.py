"""1.21.2: fixes from the real-use log.
- "sign in to Netflix for me" looked up "netflix for me" (the filler was in the site name);
- "open YouTube Music" went to the slow agent instead of opening music.youtube.com."""

import riya.wake.intents as I
from riya.wake.intents import match


def test_sign_in_strips_trailing_filler_from_the_site():
    calls = []
    match("sign in to netflix for me", system="linux").run(lambda tool, args: calls.append((tool, args)) or {"message": "ok"})
    assert calls == [("logins.fill", {"site": "netflix"})]
    calls.clear()
    match("sign in to spotify please", system="linux").run(lambda tool, args: calls.append((tool, args)) or {"message": "ok"})
    assert calls == [("logins.fill", {"site": "spotify"})]


def test_open_youtube_music_is_a_fast_open(monkeypatch):
    opened = []
    monkeypatch.setattr(I, "open_url", lambda url, opener=None: opened.append(url) or True)
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda system=None, env=None: [])
    intent = match("open youtube music", system="linux")
    assert intent is not None and intent.name == "open"
    intent.run(None)
    assert opened == ["https://music.youtube.com"]
