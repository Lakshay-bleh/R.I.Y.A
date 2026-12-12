"""1.4.1: what went wrong the first time the owner used the voice assistant for real.

- a lone "Riya" never woke it (the small wake model hears "Korea");
- "how are you" answered "Done." (the popup lost focus and cancelled the request);
- "open Slack" / "open Chrome" did nothing (only a few built-in apps were known);
- a quiet laptop mic lost most of a sentence to the voice filter ("video").
"""

import json
from pathlib import Path

import numpy as np

from riya.voice.stt import normalise_level
from riya.wake import detector as D
from riya.wake.apps import App, find_app, installed_apps
from riya.wake.chat import QuickChat, is_question, small_talk
from riya.wake.intents import match


class FakeRecognizer:
    """Answers one fixed Vosk result when the utterance ends."""

    def __init__(self, words):
        self.words = words

    def AcceptWaveform(self, block):
        return False

    def Result(self):
        return json.dumps({})

    def FinalResult(self):
        return json.dumps({"result": [{"word": w, "conf": 1.0} for w in self.words], "text": " ".join(self.words)})


def run(detector, seconds=1.0):
    loud = (np.ones(D.BLOCK, dtype=np.int16) * 3000).tobytes()
    quiet = np.zeros(D.BLOCK, dtype=np.int16).tobytes()
    blocks = [quiet] * 10 + [loud] * int(seconds * 10) + [quiet] * 20

    return any(detector.feed(b) for b in blocks)


def test_lone_riya_heard_as_korea_is_checked_and_wakes():
    seen = []
    detector = D.WakeDetector(FakeRecognizer(["korea"]), calibration_blocks=2)
    detector.verify = lambda pcm: seen.append(len(pcm)) or True

    assert run(detector)
    assert seen and seen[0] <= int(2.5 * D.RATE) * 2  # only the first 2.5 s go to the full model


def test_korea_that_is_not_riya_stays_asleep():
    detector = D.WakeDetector(FakeRecognizer(["korea"]), calibration_blocks=2)
    detector.verify = lambda pcm: False

    assert not run(detector)


def test_lookalike_in_the_middle_of_a_sentence_is_never_checked():
    calls = []
    detector = D.WakeDetector(FakeRecognizer(["[unk]", "korea", "[unk]"]), calibration_blocks=2)
    detector.verify = lambda pcm: calls.append(1) or True

    assert not run(detector)
    assert calls == []


def test_no_verifier_keeps_the_old_strict_behaviour():
    assert not run(D.WakeDetector(FakeRecognizer(["korea"]), calibration_blocks=2))


def test_quiet_audio_is_brought_up_but_never_clipped_or_overboosted():
    quiet = (np.sin(np.linspace(0, 200, 16000)) * 0.02).astype(np.float32)
    louder = normalise_level(quiet)

    assert 0.6 <= float(np.max(np.abs(louder))) <= 0.75
    silence = np.zeros(1600, dtype=np.float32) + 1e-5
    assert float(np.max(np.abs(normalise_level(silence)))) < 0.01  # capped gain: hiss stays hiss
    loud = (np.sin(np.linspace(0, 200, 16000)) * 0.9).astype(np.float32)
    assert float(np.max(np.abs(normalise_level(loud)))) <= 0.91  # never made quieter, never clipped


def test_small_talk_is_answered_at_once():
    assert small_talk("How are you?", pick=lambda r: r[0]).startswith("I'm doing great")
    assert small_talk("hello Riya", pick=lambda r: r[0])
    assert small_talk("thank you") is not None
    assert small_talk("open chrome") is None


def test_questions_go_to_a_quick_answer_but_tasks_and_my_machine_do_not():
    assert is_question("what is the capital of France")
    assert is_question("who wrote Harry Potter?")
    assert not is_question("open chrome")
    assert not is_question("what is my battery")
    assert not is_question("set the volume to 30")
    assert not is_question("")


class FakeOllama:
    def __init__(self):
        self.calls = []

    def models(self):
        return [{"name": "qwen3.5:4b-q4_K_M"}, {"name": "qwen3.5:2b-q4_K_M"}]

    def chat(self, model, messages, **kwargs):
        self.calls.append((model, messages, kwargs))

        return {"message": {"content": "<think>x</think>**Paris** is the capital of France."}}


def test_quick_answer_uses_the_small_model_kept_loaded_and_plain_words():
    client = FakeOllama()
    chat = QuickChat(client=client)

    assert chat.answer("what is the capital of France") == "Paris is the capital of France."
    model, messages, kwargs = client.calls[-1]
    assert model == "qwen3.5:2b-q4_K_M"
    assert kwargs["keep_alive"] == "30m"
    assert messages[0]["role"] == "system"
    assert chat.warm()


def desktop(folder: Path, stem: str, name: str, extra: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={stem}\n{extra}", encoding="utf-8")


def test_installed_apps_are_found_by_what_people_say(tmp_path):
    apps_dir = tmp_path / "share" / "applications"
    desktop(apps_dir, "google-chrome", "Google Chrome")
    desktop(apps_dir, "code", "Visual Studio Code")
    desktop(apps_dir, "myapp", "My App")
    desktop(apps_dir, "hidden", "Hidden Thing", "NoDisplay=true")
    env = {"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "share"), "XDG_DATA_DIRS": str(tmp_path / "none"), "RIYA_EXTRA_APP_DIRS": ""}
    apps = installed_apps("linux", env)
    names = {a.name for a in apps}

    assert names == {"Google Chrome", "Visual Studio Code", "My App"}
    assert find_app("chrome", apps).app_id == "google-chrome"
    assert find_app("crome", apps).name == "Google Chrome"
    assert find_app("vs code", apps).name == "Visual Studio Code"
    assert find_app("the my app", apps).name == "My App"
    assert find_app("hidden thing", apps) is None
    assert find_app("spreadsheet", apps) is None


def test_open_an_installed_app_is_a_fast_intent(monkeypatch):
    fake = [App("Slack", "/x/slack.desktop", "slack"), App("Google Chrome", "/x/g.desktop", "google-chrome")]
    launched = []
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda system=None, env=None: fake)
    monkeypatch.setattr("riya.wake.apps.launch", lambda app, system=None, **k: launched.append(app.app_id))

    intent = match("open Slack", system="linux")
    assert intent is not None and intent.name == "open"
    assert intent.run(lambda tool, args: None) == "Opening Slack."
    assert launched == ["slack"]
    assert match("open some app that is not there", system="linux") is None


def test_the_popup_no_longer_closes_itself_when_it_loses_focus():
    source = (Path(__file__).resolve().parents[2] / "src/riya/wake/views/gtk_view.py").read_text(encoding="utf-8")
    focus_out = source.split("def focus_out", 1)[1].split("\n    window.connect", 1)[0]

    assert 'act("close")' not in focus_out


def test_bye_closes_the_popup_instead_of_asking_again():
    from riya.wake.session import PopupSession

    assert PopupSession._is_closer("Bye!") and PopupSession._is_closer("ok bye")
    assert PopupSession._doubt("Bye!", {"avg_logprob": -0.5, "no_speech_prob": 0.1}) == ""


def test_play_a_song_plays_the_first_youtube_result(monkeypatch):
    from riya.wake import intents

    opened = []
    monkeypatch.setattr(intents, "open_url", lambda url, opener=None: opened.append(url) or True)
    monkeypatch.setattr(intents, "first_video", lambda query, get=None: "abcdefghijk" if query == "tum se hi" else None)

    # the owner's real attempt: "on" was heard glued to the word before it
    assert intents.match("play tum se hi takon YouTube.").name == "youtube"
    intent = intents.match("play tum se hi on YouTube")
    assert intent.run(None) == "Playing tum se hi on YouTube."
    assert opened[-1] == "https://www.youtube.com/watch?v=abcdefghijk"
    assert intents.match("play shape of you").name == "youtube"
    assert intents.match("play music").name == "media play"  # still the media key
    assert intents.match("play something else entirely").run(None).startswith("Here are YouTube results")


def test_first_video_reads_the_id_and_fails_softly():
    from riya.wake.intents import first_video

    assert first_video("x", get=lambda q: '... "videoId":"Cb6wuzOurPc" ...') == "Cb6wuzOurPc"
    assert first_video("x", get=lambda q: "no results") is None
    assert first_video("x", get=lambda q: (_ for _ in ()).throw(OSError("offline"))) is None


def test_repeated_sentences_and_trailing_riya_are_tidied_into_one_request():
    from riya.wake.session import PopupSession

    assert PopupSession._strip_wake("Can you play music on YouTube? Can you play music on YouTube Riya? Riya.") == "play music on YouTube"
    assert PopupSession._is_closer("okay goodbye Riya, thank you")
    assert not PopupSession._is_closer("thank you for opening chrome, now play some music on youtube please")


def test_progress_steps_are_plain_words():
    from riya.wake.session import friendly_step

    assert friendly_step("os.media_control") == "Controlling the music"
    assert friendly_step("web.search") == "Searching the web"
