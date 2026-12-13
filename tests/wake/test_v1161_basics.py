"""1.16.1: basics that failed in real use.
- "open WhatsApp" opened the web version in Chrome instead of the installed app;
- "unmute audio" wasn't recognised (only "unmute the sound/volume" was), so it went to the slow planner."""

from riya.wake import intents
from riya.wake.apps import App


def _open(monkeypatch, apps):
    opened, launched = [], []
    monkeypatch.setattr(intents, "open_url", lambda url, opener=None: opened.append(url) or True)
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda system=None, env=None: apps)
    monkeypatch.setattr("riya.wake.apps.launch", lambda app, system=None, **k: launched.append(app.name))
    return opened, launched


def test_open_whatsapp_opens_the_app_not_the_website(monkeypatch):
    opened, launched = _open(monkeypatch, [App("WhatsApp", "/x/w.desktop", "whatsapp"), App("Google Chrome", "/x/c.desktop", "google-chrome")])
    assert intents.match("open WhatsApp", system="linux").run(None) == "Opening WhatsApp."
    assert launched == ["WhatsApp"] and opened == []


def test_open_whatsapp_web_fallback_when_no_app(monkeypatch):
    opened, launched = _open(monkeypatch, [App("Google Chrome", "/x/c.desktop", "google-chrome")])
    assert intents.match("open whatsapp", system="linux").run(None) == "Opening whatsapp."
    assert opened == ["https://web.whatsapp.com"] and launched == []


def test_open_google_stays_web_even_with_chrome(monkeypatch):
    opened, launched = _open(monkeypatch, [App("Google Chrome", "/x/c.desktop", "google-chrome")])
    assert intents.match("open google", system="linux").run(None) == "Opening google."
    assert opened == ["https://www.google.com"] and launched == []


def test_unmute_audio_is_recognised():
    for said in ("unmute audio", "unmute the audio", "unmute", "unmute the sound", "turn the sound back on", "turn audio on"):
        i = intents.match(said, system="linux")
        assert i is not None and i.name == "unmute", said
    for said in ("mute audio", "mute the audio", "mute", "silence"):
        i = intents.match(said, system="linux")
        assert i is not None and i.name == "mute", said


def test_unmute_calls_os_mute_false():
    calls = []
    intents.match("unmute audio", system="linux").run(lambda tool, args: calls.append((tool, args)) or {"muted": False})
    assert calls == [("os.mute", {"muted": False})]
