"""1.14.1: "open WhatsApp" opened the web version in Chrome instead of the installed WhatsApp app.
An installed app now wins over its website; pure-web names (google/youtube/gmail/maps) still open in the browser."""

from riya.wake import intents
from riya.wake.apps import App


def setup(monkeypatch, apps):
    opened, launched = [], []
    monkeypatch.setattr(intents, "open_url", lambda url, opener=None: opened.append(url) or True)
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda system=None, env=None: apps)
    monkeypatch.setattr("riya.wake.apps.launch", lambda app, system=None, **k: launched.append(app.name))
    return opened, launched


def test_open_whatsapp_opens_the_installed_app_not_the_website(monkeypatch):
    apps = [App("WhatsApp", "/x/whatsapp.desktop", "whatsapp"), App("Google Chrome", "/x/chrome.desktop", "google-chrome")]
    opened, launched = setup(monkeypatch, apps)

    intent = intents.match("open WhatsApp", system="linux")
    assert intent is not None and intent.run(None) == "Opening WhatsApp."
    assert launched == ["WhatsApp"] and opened == []  # the app, never web.whatsapp.com


def test_open_whatsapp_falls_back_to_web_when_no_app(monkeypatch):
    opened, launched = setup(monkeypatch, [App("Google Chrome", "/x/chrome.desktop", "google-chrome")])

    assert intents.match("open whatsapp", system="linux").run(None) == "Opening whatsapp."
    assert opened == ["https://web.whatsapp.com"] and launched == []


def test_open_google_stays_on_the_web_even_with_chrome_installed(monkeypatch):
    opened, launched = setup(monkeypatch, [App("Google Chrome", "/x/chrome.desktop", "google-chrome")])

    assert intents.match("open google", system="linux").run(None) == "Opening google."
    assert opened == ["https://www.google.com"] and launched == []


def test_open_spotify_prefers_the_app(monkeypatch):
    apps = [App("Spotify", "/x/spotify.desktop", "spotify"), App("Google Chrome", "/x/chrome.desktop", "google-chrome")]
    opened, launched = setup(monkeypatch, apps)

    intents.match("open Spotify", system="linux").run(None)
    assert launched == ["Spotify"] and opened == []
