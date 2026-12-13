"""1.5 BRAIN: the internet, learning, streamed answers with a time cap, and every language."""

import datetime
import json
import threading
import types

import pytest

from riya import web
from riya.wake import config
from riya.wake.brain import Brain, chat_messages, needs_web
from riya.wake.intents import Intent, match
from riya.wake.language import Translator, reply_rule, script_language
from riya.wake.learn import Memories, learn_intent, second_person
from riya.wake.session import PopupSession, STILL_WORKING, finished_sentences, friendly_step
from riya.wake.views.common import describe

LITE = """<table><tr><td><a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FPrime_Minister_of_India&amp;rut=x"
class='result-link'>Prime Minister of India - Wikipedia</a></td></tr><tr><td class='result-snippet'>The <b>prime minister</b> is the head.</td></tr>
<tr><td><a rel="nofollow" href="https://duckduckgo.com/y.js?ad=1" class='result-link'>An ad</a></td></tr>
<tr><td><a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.pmindia.gov.in%2Fen%2F&amp;rut=y" class='result-link'>PM India</a></td></tr>
<tr><td class='result-snippet'>Shri Narendra Modi.</td></tr></table>"""
NEWS = """<rss><channel><item><title>England beat Australia by seven runs - Sky Sports</title><link>https://news.google.com/rss/articles/abc</link>
<pubDate>Sun, 29 Nov 2026 10:00:00 GMT</pubDate><source url="https://www.skysports.com">Sky Sports</source></item></channel></rss>"""


class Response:
    def __init__(self, text="", status=200, data=None, kind="text/html"):
        self.text, self.status_code, self._data, self.headers = text, status, data, {"Content-Type": kind}

    def json(self):
        return self._data


def getter(routes, seen=None):
    def get(url, params=None):
        (seen if seen is not None else []).append(url)

        for part, response in routes.items():
            if part in url:
                return response

        return Response("", 404)

    return get


@pytest.fixture(autouse=True)
def calm_engines():
    web._resting.clear()
    yield
    web._resting.clear()


# ------------------------------------------------------------------------------- the internet


def test_duckduckgo_results_are_unwrapped_and_ads_dropped():
    found = web.duckduckgo("pm of india", getter=getter({"lite.duckduckgo": Response(LITE)}))

    assert [r.url for r in found] == ["https://en.wikipedia.org/wiki/Prime_Minister_of_India", "https://www.pmindia.gov.in/en/"]
    assert found[0].snippet == "The prime minister is the head." and found[0].site == "wikipedia.org" and found[1].site == "pmindia.gov.in"


def test_a_robot_check_rests_duckduckgo_instead_of_retrying_every_time():
    seen = []
    get = getter({"duckduckgo": Response("anomaly", 202)}, seen)

    assert web.duckduckgo("x", getter=get) == [] and web.duckduckgo("x", getter=get) == []
    assert len(seen) == 1  # the second search did not even ask


def test_search_puts_wikipedia_first_for_who_is_and_news_first_for_fresh_questions():
    wiki = {"query": {"search": [{"title": "Prime Minister of India", "snippet": "The <span>prime minister</span> of India"}]}}
    routes = {"lite.duckduckgo": Response(LITE), "wikipedia.org/w/api.php": Response(data=wiki), "news.google": Response(NEWS)}
    seen = []
    results = web.search("who is the prime minister of India", getter=getter(routes, seen))

    assert results[0].engine == "wikipedia" and results[0].title == "Prime Minister of India"
    assert any("wikipedia" in u for u in seen)
    fresh = web.search("who won the cricket match yesterday", getter=getter(routes))
    assert fresh[0].engine == "news" and fresh[0].site == "skysports.com" and fresh[0].title == "England beat Australia by seven runs"
    assert web.topic("Who is the prime minister of India?") == "prime minister of India"


def test_offline_mode_refuses_the_web_with_a_plain_message(monkeypatch):
    from riya.tools.builtin.web import web_read, web_search

    monkeypatch.setenv("RIYA_OFFLINE", "1")

    with pytest.raises(web.WebError, match="offline"):
        web.search("anything")

    assert web_search("anything") == {"ok": False, "message": web.OFFLINE_MESSAGE, "results": []}
    assert web_read("https://example.com")["message"] == web.OFFLINE_MESSAGE


def test_read_keeps_the_article_and_drops_page_furniture():
    page = ("<html><head><title>Big news</title><script>var x = 1;</script></head><body><nav>Home Sign in Share</nav>"
            "<article><p>The prime minister addressed a large gathering of the Indian community on Saturday.</p>"
            "<p>Short.</p></article><footer>Copyright and many links here for everyone to see</footer></body></html>")
    out = web.read("https://news.example.com/a", getter=getter({"example": Response(page)}), resolve=lambda host, port: [(0, 0, 0, "", ("93.184.216.34", 0))])

    assert out["title"] == "Big news" and out["site"] == "news.example.com"
    assert "prime minister addressed" in out["text"] and "Sign in" not in out["text"] and "var x" not in out["text"] and "Copyright" not in out["text"]


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.1.5", "10.0.0.2", "169.254.1.1", "::1"])
def test_read_never_reaches_this_machine_or_the_local_network(address):
    with pytest.raises(web.WebError, match="local network|this computer"):
        web.read("http://router.home/admin", resolve=lambda host, port: [(0, 0, 0, "", (address, 0))])


def test_the_agent_has_web_search_and_read_tools():
    from riya.agent.toolset import build_tool_service

    names = {t.name for t in build_tool_service().list_tools()}

    assert {"web.search", "web.read"} <= names


# ------------------------------------------------------------------------------- routing


@pytest.mark.parametrize("text", ["who won the match yesterday", "price of bitcoin", "latest news about ISRO", "search for the best laptop 2026",
                                  "who is the prime minister of India", "what is the population of Japan", "look up train timings"])
def test_fresh_or_factual_questions_go_to_the_web(text):
    assert needs_web(text)


@pytest.mark.parametrize("text", ["what is the capital of France", "how are you", "explain photosynthesis", "set the volume to 30"])
def test_timeless_questions_do_not(text):
    assert not needs_web(text)


# ------------------------------------------------------------------------------- learning


class Store:
    """A memory manager with the parts Memories uses."""

    def __init__(self):
        self.items, self.n = {}, 0

    def remember(self, value, importance=1, tags=None, metadata=None, **kw):
        self.n += 1
        item = types.SimpleNamespace(id=f"m{self.n}", value=value, tags=list(tags or []), metadata=dict(metadata or {}), created_at=self.n)
        self.items[item.id] = item

        return item

    def list(self):
        return list(self.items.values())

    def delete(self, memory_id):
        return self.items.pop(memory_id, None) is not None


def memories():
    return Memories(Store(), embedder=False, today=lambda: datetime.date(2026, 12, 12))


def test_remember_then_recall_then_forget():
    mem = memories()
    said = learn_intent("Riya, remember that my favourite colour is blue", mem)

    assert said.name == "remember" and not said.changes
    assert said.run() == "Okay, I'll remember that your favourite colour is blue."
    assert learn_intent("my name is lakshay", mem).run() == "Nice to meet you, Lakshay! I'll remember that."
    assert learn_intent("I like cricket", mem).run() == "Got it, you like cricket. I'll remember that."
    assert mem.recall("what is my favourite colour") == ["The user told you: my favourite colour is blue"]
    assert "your favourite colour is blue" in learn_intent("what do you know about me", mem).run()
    forget = learn_intent("forget my favourite colour", mem)
    assert forget.changes and forget.run() == "Okay, I've forgotten that your favourite colour is blue."
    assert mem.about_me() == ["My name is Lakshay", "I like cricket"]
    assert learn_intent("forget everything", mem).run().startswith("Done, I've forgotten everything")
    assert "don't know anything about you" in learn_intent("what do you know about me", mem).run()


def test_questions_and_machine_talk_are_not_mistaken_for_facts():
    mem = memories()

    for text in ("what is my favourite colour", "my battery is low", "is my wifi on", "remember", "open youtube"):
        assert learn_intent(text, mem) is None, text

    assert second_person("I am happy with my car") == "you are happy with your car"


def test_web_facts_are_saved_with_source_and_date_and_not_listed_as_about_me():
    mem = memories()
    mem.remember("prime minister of India: Narendra Modi", source="https://en.wikipedia.org/wiki/X", site="wikipedia.org", question="who is the pm")
    item = mem.manager.list()[0]

    assert "web" in item.tags and item.metadata == {"date": "2026-12-12", "source": "https://en.wikipedia.org/wiki/X", "site": "wikipedia.org",
                                                    "question": "who is the pm"}
    assert mem.about_me() == []
    assert mem.recall("who is the prime minister of India") == ["prime minister of India: Narendra Modi (found on wikipedia.org, 2026-12-12)"]
    assert mem.recall("what is the capital of India") == []  # shares "India" only: not about the same thing


# ------------------------------------------------------------------------------- the brain


class Chat:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def stream(self, messages, **kw):
        self.prompts.append(messages)

        yield from self.replies.pop(0)


class FakeWeb:
    WebError = web.WebError

    def __init__(self):
        self.searched, self.read_urls = [], []

    def search(self, query):
        self.searched.append(query)

        return [web.Result("Prime Minister of India", "https://en.wikipedia.org/wiki/Prime_Minister_of_India", "head of government", "wikipedia"),
                web.Result("PM visits Canada", "https://www.nytimes.com", "Fri: PM visits Canada", "news")]

    def read(self, url, max_chars):
        self.read_urls.append(url)

        return {"url": url, "site": "wikipedia.org", "title": "Prime Minister of India", "text": "Narendra Modi is the prime minister."}


def test_a_fresh_question_is_searched_read_and_answered_with_sources_and_remembered():
    mem, net = memories(), FakeWeb()
    chat = Chat(["The prime minister ", "is Narendra Modi."])
    events = list(Brain(chat, mem, net, today=lambda: datetime.date(2026, 12, 12)).answer("who is the prime minister of India"))

    assert events[0] == ("step", "Searching the web") and ("sources", ["wikipedia.org", "nytimes.com"]) in events
    assert "".join(v for k, v in events if k == "text") == "The prime minister is Narendra Modi."
    assert net.read_urls == ["https://en.wikipedia.org/wiki/Prime_Minister_of_India"]  # news links are redirects: not read
    prompt = chat.prompts[0]
    assert "Saturday 12 December 2026" in prompt[0]["content"] and "Narendra Modi is the prime minister." in prompt[1]["content"]
    assert mem.manager.list()[0].metadata["site"] == "wikipedia.org"


def test_when_the_small_model_does_not_know_the_web_is_asked_before_anything_is_said():
    net = FakeWeb()
    chat = Chat(["I'm not sure, I don't have real-time data.", " More."], ["Narendra Modi."])
    events = list(Brain(chat, memories(), net).answer("tell me who leads india"))

    assert net.searched == ["tell me who leads india"]
    assert [v for k, v in events if k == "text"] == ["Narendra Modi."]


def test_a_known_answer_streams_with_recalled_facts_and_the_language_rule():
    mem = memories()
    mem.remember("my favourite colour is blue")
    chat = Chat(["Your favourite ", "colour is blue. ", "Nice!"])
    events = list(Brain(chat, mem, FakeWeb()).answer("what is my favourite colour", "hi"))

    assert [v for k, v in events if k == "text"] == ["Your favourite colour is blue. ", "Nice!"]  # first sentence held, then streamed
    system = chat.prompts[0][0]["content"]
    assert "my favourite colour is blue" in system and "Reply in Hindi" in system


def test_chat_messages_carry_date_and_search_escape_hatch():
    messages = chat_messages("hi", today=datetime.date(2026, 12, 12))

    assert "Saturday 12 December 2026" in messages[0]["content"] and "SEARCH" in messages[0]["content"]


# ------------------------------------------------------------------------------- the popup: streaming, hand-off, languages


class Job:
    def __init__(self, summary="done", status="running"):
        self.status, self.summary = status, summary

    def to_dict(self, since=0):
        return {"events": [], "event_count": 0, "pending": None}

    def answer(self, approve):
        return False


def session(fast=None, submit=None, clock=None, **kw):
    spoken, logged, notes = [], [], []
    popup = PopupSession(listen=lambda t, c=None: b"", transcribe=lambda pcm: {"text": ""}, submit=submit or (lambda goal: Job()),
                         speak=spoken.append, chime=lambda: None, open_view=lambda mode: None, fast=fast or (lambda goal: None),
                         log=lambda **f: logged.append(f), follow_up_seconds=0, heard_seconds=0,
                         notify=lambda title, text: notes.append((title, text)), **({"clock": clock} if clock else {}), **kw)

    return popup, spoken, logged, notes


def typed(popup, text, timeout=5):
    done = threading.Event()
    original = popup._run
    popup._run = lambda *a: (original(*a), done.set())
    popup.start_typed()
    popup.act("submit", text)
    assert done.wait(timeout), popup.snapshot()


def test_answers_are_shown_as_written_and_spoken_a_sentence_at_a_time():
    seen = []

    def stream():
        yield "step", "Searching the web"
        yield "sources", ["wikipedia.org"]

        for piece in ["Narendra Modi ", "is the prime minister. ", "He has led ", "since 2014."]:
            yield "text", piece
            seen.append(popup.snapshot()["partial"])

    intent = Intent("answer", lambda: "", False, "")
    intent.stream = stream
    popup, spoken, logged, _ = session(fast=lambda goal: intent)
    typed(popup, "who is the prime minister of india")
    snap = popup.snapshot()

    assert seen[0] == "Narendra Modi" and seen[-1] == "Narendra Modi is the prime minister. He has led since 2014."
    assert spoken == ["Narendra Modi is the prime minister.", "He has led since 2014."]
    assert snap["answer"] == "Narendra Modi is the prime minister. He has led since 2014." and snap["sources"] == ["wikipedia.org"]
    assert logged[-1]["sources"] == ["wikipedia.org"] and logged[-1]["path"] == "fast:answer"


def test_finished_sentences_split_only_at_real_ends():
    assert finished_sentences("It costs 3.5 lakh. Then") == (["It costs 3.5 lakh."], "Then")
    assert finished_sentences("भारत की राजधानी नई दिल्ली है। और") == (["भारत की राजधानी नई दिल्ली है।"], "और")


def test_a_long_agent_run_hands_off_after_the_cap_and_reports_when_done():
    now = [0.0]
    job = Job("Organised 40 files.")
    clock = lambda: now.__setitem__(0, now[0] + 5) or now[0]
    popup, spoken, logged, notes = session(submit=lambda goal: job, clock=clock, agent_cap=60)
    typed(popup, "organise my downloads folder by file type")

    assert popup.snapshot()["answer"] == STILL_WORKING and spoken == [STILL_WORKING]
    assert any(entry.get("event") == "handoff" for entry in logged)
    job.status = "done"

    for _ in range(100):
        if notes:
            break
        threading.Event().wait(0.05)

    assert notes == [("Riya finished", "organise my downloads folder by file type: Organised 40 files.")]


def test_a_hindi_request_is_matched_in_english_and_answered_in_hindi():
    asked = []
    intent = Intent("time", lambda: "It is 9 PM.", False, "")
    popup, spoken, logged, _ = session(fast=lambda goal: asked.append(goal) or intent,
                                       translate=lambda text, lang: "what time is it", localize=lambda text, lang: "रात के 9 बजे हैं।")
    typed(popup, "अभी कितने बजे हैं")

    assert asked == ["what time is it"] and popup.snapshot()["language"] == "hi"
    assert spoken == ["रात के 9 बजे हैं।"] and logged[-1]["english"] == "what time is it" and logged[-1]["language"] == "hi"


def test_a_request_in_another_language_reaches_the_agent_with_a_reply_rule():
    goals = []
    popup, *_ = session(submit=lambda goal: goals.append(goal) or Job("ठीक है", "done"), translate=lambda text, lang: "clean my desktop")
    typed(popup, "मेरा डेस्कटॉप साफ़ करो")

    assert goals == ["clean my desktop\n(Reply in Hindi, written in Hindi script, in simple spoken words.)"]


def test_steps_and_views_in_plain_words():
    assert friendly_step("web.search", {"query": "pm of india"}) == "Searching the web for pm of india"
    assert friendly_step("web.read", {"url": "https://www.bbc.com/news/x"}) == "Reading bbc.com"
    view = describe({"state": "working", "partial": "Narendra Modi is", "sources": ["wikipedia.org", "bbc.com"], "steps": ["Searching the web"]})
    assert view["answer"] == "Narendra Modi is ..." and view["steps"] == "- Searching the web\nFrom: wikipedia.org, bbc.com"


# ------------------------------------------------------------------------------- languages


def test_typed_language_comes_from_the_script():
    assert script_language("भारत की राजधानी क्या है") == "hi" and script_language("what is up") == "en"
    assert script_language("open youtube और गाना चलाओ") == "hi" and script_language("நன்றி") == "ta" and script_language("") == "en"
    assert reply_rule("en") == "" and "Tamil" in reply_rule("ta")


def test_translator_uses_the_small_model_and_leaves_english_alone():
    calls = []
    chat = types.SimpleNamespace(complete=lambda messages, **kw: calls.append(messages) or '"What time is it?"\nThis asks for the time.')
    tr = Translator(chat)

    assert tr.to_english("hello", "en") == "hello" and calls == []
    assert tr.to_english("कितने बजे हैं", "hi") == "What time is it?" and "Hindi" in calls[0][0]["content"]  # the translation only


def test_language_detection_prefers_english_unless_clearly_another_language():
    from riya.voice.stt import pick_language

    assert pick_language([("hi", 0.6), ("en", 0.35)]) == ("en", 0.35)       # an Indian accent speaking English
    assert pick_language([("hi", 0.9), ("en", 0.05)]) == ("hi", 0.9)
    assert pick_language([("ur", 0.7), ("hi", 0.2)]) == ("hi", 0.9)        # Hindi written as Urdu: Hindi
    assert pick_language([("ta", 0.9), ("en", 0.1)], "en,hi") == ("en", 0.1)  # only the languages allowed


def test_multilingual_transcription_uses_the_detected_language_and_english_keeps_its_prompt():
    from riya.voice.stt import PROMPT, transcribe_with_details

    class Model:
        model = types.SimpleNamespace(is_multilingual=True)

        def __init__(self, guesses):
            self.guesses, self.calls = guesses, []

        def detect_language(self, audio, **kw):
            return self.guesses[0][0], self.guesses[0][1], self.guesses

        def transcribe(self, audio, **kw):
            self.calls.append(kw)
            # read in the language actually spoken, the model is sure; read in another one, it is not (1.5.3)
            sure = kw["language"] == self.guesses[0][0]

            return [types.SimpleNamespace(text=" भारत", start=0, end=1, avg_logprob=-0.2 if sure else -1.3, no_speech_prob=0.01)], None

    hindi = Model([("hi", 0.97), ("en", 0.01)])
    out = transcribe_with_details(hindi, b"\x10\x00" * 16000)
    # 1.5.3: English is read first; only because that reading is unsure is Hindi tried, and it wins
    assert out["language"] == "hi" and hindi.calls[0]["language"] == "en" and hindi.calls[-1]["language"] == "hi"
    assert hindi.calls[-1]["initial_prompt"] is None
    english = Model([("en", 0.98)])
    assert transcribe_with_details(english, b"\x10\x00" * 16000)["language"] == "en" and english.calls[0]["initial_prompt"] == PROMPT
    forced = Model([("hi", 0.99)])
    assert transcribe_with_details(forced, b"\x10\x00" * 16000, languages="en")["language"] == "en"  # the wake word check


def test_old_english_only_setting_moves_to_every_language_and_model_follows_the_hardware():
    from riya.paths import riya_home

    riya_home().mkdir(parents=True, exist_ok=True)
    (riya_home() / "wake.json").write_text(json.dumps({"stt_model": "base.en", "speak": True}))

    assert config.load()["stt_model"] == "auto"
    assert config.command_model({"stt_model": "auto", "languages": "auto"}, gpu=lambda: True) == "small"
    assert config.command_model({"stt_model": "auto", "languages": "auto"}, gpu=lambda: False) == "base"
    assert config.command_model({"stt_model": "auto", "languages": "en"}) == "small.en"  # this laptop has a card: the better English model
    assert config.command_model({"stt_model": "medium", "languages": "auto"}) == "medium"


def test_piper_picks_the_voice_for_the_language():
    from riya.paths import riya_home
    from riya.voice.tts import TextToSpeech

    voices = riya_home() / "voices"
    voices.mkdir(parents=True)

    for name in ("en_US-lessac-low.onnx", "hi_IN-pratham-medium.onnx"):
        (voices / name).write_bytes(b"x")

    assert TextToSpeech.piper_voice_path().endswith("en_US-lessac-low.onnx")
    assert TextToSpeech.piper_voice_path("hi").endswith("hi_IN-pratham-medium.onnx")
    assert TextToSpeech.piper_voice_path("ta") is None


def test_foreign_text_without_a_voice_uses_espeak_in_that_language():
    from riya.voice.tts import TextToSpeech

    ran = []
    speaker = TextToSpeech(runner=lambda cmd, input=None, timeout=120: ran.append(cmd) or True, which=lambda n: n if n == "espeak-ng" else None,
                           system="Linux")

    assert speaker.speak("வணக்கம்", language="ta") == "native" and ran == [["espeak-ng", "-v", "ta", "வணக்கம்"]]


CATALOGUE = {"hi_IN-pratham-medium": {"quality": "medium", "language": {"family": "hi"},
                                      "files": {"hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx": {"size_bytes": 63_000_000},
                                                "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx.json": {"size_bytes": 5000},
                                                "hi/hi_IN/pratham/medium/MODEL_CARD": {"size_bytes": 300}}},
             "hi_IN-rohan-medium": {"quality": "medium", "language": {"family": "hi"},
                                    "files": {"hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx": {"size_bytes": 63_000_000}}}}


def test_setup_languages_shows_sizes_asks_and_downloads(tmp_path):
    from riya.local.languages import setup_languages, voice_for
    from riya.paths import riya_home

    choice = voice_for("hi", CATALOGUE)
    assert choice["key"] == "hi_IN-pratham-medium" and choice["mb"] == 63 and choice["language"] == "Hindi" and len(choice["files"]) == 2
    assert voice_for("xx", CATALOGUE) is None
    printed, fetched, loaded = [], [], []

    def hf(repo_id, filename):
        fetched.append(filename)
        path = tmp_path / filename.rsplit("/", 1)[-1]
        path.write_bytes(b"x")

        return str(path)

    assert setup_languages(["hi"], input_fn=lambda prompt: "n", out=printed.append, voices=CATALOGUE) == 1 and fetched == []
    assert any("~63 MB" in line for line in printed)
    assert setup_languages(["hi"], assume_yes=True, out=printed.append, hf_download=hf, voices=CATALOGUE,
                           whisper_loader=lambda *a, **k: loaded.append(a)) == 0
    assert (riya_home() / "voices" / "hi_IN-pratham-medium.onnx").exists() and loaded and config.load()["languages"] == "auto"


def test_a_recording_handed_to_the_popup_is_answered_as_if_spoken():
    heard = []
    popup = PopupSession(listen=lambda t, c=None: b"", transcribe=lambda pcm: heard.append(pcm) or {"text": "what time is it", "language": "en"},
                         submit=lambda goal: Job(), speak=lambda text: None, chime=lambda: None, open_view=lambda mode: None,
                         fast=lambda goal: Intent("time", lambda: "Noon.", False, goal), follow_up_seconds=0, heard_seconds=0)
    done = threading.Event()
    original = popup._run
    popup._run = lambda *a: (original(*a), done.set())

    assert popup.start_recording(b"PCM") and done.wait(5)
    assert heard == [b"PCM"] and popup.snapshot()["answer"] == "Noon."
    assert not popup.start_recording(b"")


def test_hindi_words_count_as_words_and_the_hindi_wake_word_is_dropped():
    from riya.voice.assistant import normalize

    assert normalize("भारत की राजधानी क्या है?") == ["भारत", "की", "राजधानी", "क्या", "है"]
    assert PopupSession._strip_wake("रिया, आज मौसम कैसा है?") == "आज मौसम कैसा है"
    assert PopupSession._doubt("भारत की राजधानी क्या है", {"avg_logprob": -0.3, "no_speech_prob": 0.01}) == ""


def test_tasks_that_mention_the_web_still_go_to_the_agent():
    from riya.wake.chat import looks_like_task

    assert looks_like_task("find the 5 largest files in my Downloads folder, then search the web for each type")
    assert not looks_like_task("latest news about ISRO") and not looks_like_task("price of bitcoin today")


def test_failed_runs_are_not_recalled_as_advice():
    from riya.ai.memory_integration import MemoryIntegration

    memory = MemoryIntegration()
    memory.remember("Goal 'news' did not finish: I cannot browse the internet.", tags=["agent", "outcome"])
    memory.remember("Goal 'news today' succeeded: Searched and summarised.", tags=["agent", "outcome"])

    assert memory.recall("news today") == ["Goal 'news today' succeeded: Searched and summarised."]


def test_speech_models_load_from_riyas_own_folder_without_the_network_first():
    from riya.paths import riya_home
    from riya.voice.stt import load_whisper

    calls = []

    def loader(size, **kw):
        calls.append(kw)

        if kw.get("local_files_only"):
            raise RuntimeError("not downloaded yet")

        return "MODEL"

    assert load_whisper("small", loader=loader) == "MODEL"
    assert calls[0]["local_files_only"] and "local_files_only" not in calls[1]
    assert calls[1]["download_root"] == str(riya_home() / "models" / "whisper")


def test_embeddings_run_on_the_processor_so_the_answer_model_keeps_the_graphics_card():
    from riya.local.ollama import OllamaClient

    sent = {}

    class Session:
        def post(self, url, json=None, timeout=None):
            sent.update(json)

            return types.SimpleNamespace(status_code=200, json=lambda: {"embeddings": [[0.1]]})

    assert OllamaClient(session=Session()).embed("nomic-embed-text", ["hi"]) == [[0.1]]
    assert sent["options"] == {"num_gpu": 0} and sent["keep_alive"] == "30m"
