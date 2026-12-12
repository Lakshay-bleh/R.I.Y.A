import json
import os
import random
import struct
import wave
from pathlib import Path

import pytest

from riya.wake.detector import BLOCK_BYTES, DECOYS, TARGETS, SpeechVAD, WakeDetector, build_recognizer, rms
from riya.wake.service import Capture

AUDIO = Path(__file__).resolve().parents[1] / "fixtures" / "audio"
POSITIVES = ["riya", "hey_riya", "riya_battery", "riya_run_on", "okay_riya", "riya_please", "hey_ria"]
NEGATIVES = ["korea", "area", "real", "reality", "maria", "mariah", "hello", "weather", "music", "radio", "diary", "arya", "sofia", "ryan",
             "serious", "yearly", "idea", "pizza", "later", "ria_money"]


def block(level: int, n: int = 1600) -> bytes:
    return struct.pack(f"<{n}h", *([level] * n))


def noise(seconds: float, level: int = 60, seed: int = 1) -> bytes:
    rnd = random.Random(seed)

    return struct.pack(f"<{int(16000 * seconds)}h", *[rnd.randint(-level, level) for _ in range(int(16000 * seconds))])


def read_wav(name: str) -> bytes:
    with wave.open(str(AUDIO / f"{name}.wav")) as handle:
        assert handle.getframerate() == 16000 and handle.getnchannels() == 1

        return handle.readframes(handle.getnframes())


def blocks(data: bytes):
    for i in range(0, len(data) - BLOCK_BYTES + 1, BLOCK_BYTES):
        yield data[i:i + BLOCK_BYTES]


# -- the gate and the matching rules (no speech model needed) -----------------------------------


class FakeRecognizer:
    """Stands in for Vosk: says whatever it is told once it has been fed `after` blocks."""

    def __init__(self, words, after=3):
        self.words, self.after, self.fed, self.resets = words, after, 0, 0

    def AcceptWaveform(self, data):
        self.fed += 1

        return False

    def Result(self):
        return json.dumps({"result": [{"word": w, "conf": c} for w, c in self.words]})

    FinalResult = Result

    def Reset(self):
        self.resets += 1
        self.fed = 0


def feed_all(detector, data):
    for chunk in blocks(data):
        hit = detector.feed(chunk)

        if hit:
            return hit

    return None


def utterance(level=3000, loud=8, quiet=12):
    return block(120) * 10 + block(level) * loud + block(100) * quiet


def test_silence_costs_nothing_and_never_wakes():
    recognizer = FakeRecognizer([("ria", 0.9)])
    detector = WakeDetector(recognizer)

    assert feed_all(detector, block(0) * 100) is None and detector.fed_blocks == 0 and recognizer.fed == 0


def test_a_steady_noisy_room_closes_the_gate_after_calibration():
    # a loud laptop microphone idles at ~1000: that must not keep the recogniser busy forever
    recognizer = FakeRecognizer([])
    detector = WakeDetector(recognizer)
    feed_all(detector, noise(8.0, level=1500))

    assert detector.fed_blocks < 12 and 400 < detector.floor < 2000


def test_wake_word_found_after_the_gate_opens():
    detector = WakeDetector(FakeRecognizer([("ria", 0.5), ("[unk]", 1.0)]))
    heard = feed_all(detector, utterance())

    assert heard and len(heard) >= 8 * BLOCK_BYTES and detector.last_hit["words"][0][0] == "ria"


@pytest.mark.parametrize("words", [[("[unk]", 1.0)], [("korea", 1.0)], [("hey", 1.0)], [("ria", 0.1)]])
def test_other_words_and_weak_matches_do_not_wake(words):
    assert feed_all(WakeDetector(FakeRecognizer(words)), utterance()) is None


def test_the_utterance_returned_keeps_the_run_up_so_nothing_is_clipped():
    detector = WakeDetector(FakeRecognizer([("ria", 0.9)]), preroll_blocks=15)
    data = block(100) * 12 + block(3000) * 6 + block(100) * 12
    heard = feed_all(detector, data)

    assert len(heard) >= 15 * BLOCK_BYTES  # about 1.5 s of run-up is kept in front


def test_sensitivity_moves_the_gate_and_the_confidence_bar():
    strict, eager = WakeDetector(FakeRecognizer([]), sensitivity=0.0), WakeDetector(FakeRecognizer([]), sensitivity=1.0)
    strict.floor = eager.floor = 1000

    assert eager.threshold < strict.threshold and eager.min_confidence < strict.min_confidence
    assert WakeDetector(FakeRecognizer([]), sensitivity=9).sensitivity == 1.0


def test_decoys_never_include_the_wake_word_and_the_swallowing_words_are_left_out():
    assert not set(TARGETS) & set(DECOYS)
    assert not {"real", "rear", "radio"} & set(DECOYS)  # these swallowed "Riya open ..." / "Riya remind ..."


def test_rms_gate_helper():
    assert rms(block(0)) == 0 and rms(block(1000)) == pytest.approx(1000, rel=0.01) and rms(b"") == 0


# -- the real recogniser on synthesised speech (skipped where the small model is not installed) --------


def vosk_model():
    for path in (os.environ.get("RIYA_VOSK_MODEL"), str(Path.home() / ".riya" / "models" / "vosk-model-small-en-us-0.15")):
        if path and os.path.isdir(path):
            return path

    return None


needs_model = pytest.mark.skipif(vosk_model() is None or pytest.importorskip("vosk") is None, reason="Vosk model not installed")


def detect(data: bytes, **kw):
    detector = WakeDetector(build_recognizer(vosk_model()), **kw)

    return feed_all(detector, b"\x00\x00" * 16000 + data + b"\x00\x00" * 24000)


@needs_model
@pytest.mark.parametrize("name", POSITIVES)
def test_spoken_wake_phrases_wake_it(name):
    assert detect(read_wav(name)), name


@needs_model
@pytest.mark.parametrize("name", NEGATIVES)
def test_similar_sounding_words_and_other_speech_do_not(name):
    assert detect(read_wav(name)) is None, name


@needs_model
def test_silence_and_noise_do_not_wake_it():
    assert detect(b"\x00\x00" * 160000) is None and detect(noise(10, level=3000, seed=4)) is None


@needs_model
@pytest.mark.parametrize("sensitivity", [0.2, 0.5, 0.9])
def test_works_across_sensitivities(sensitivity):
    assert detect(read_wav("riya_battery"), sensitivity=sensitivity) and detect(read_wav("korea"), sensitivity=sensitivity) is None


# -- the command recorder --------------------------------------------------------------------------------------


def vad(threshold=1000):
    return lambda blk: rms(blk) >= threshold


def run(capture, pattern):
    """pattern: list of (level, blocks)."""

    for level, count in pattern:
        for _ in range(count):
            capture.add(block(level))

    return capture


def test_waits_for_speech_then_ends_after_a_pause():
    capture = run(Capture(vad(), start_timeout=8, silence=1.2), [(100, 10), (3000, 20), (100, 11)])

    assert capture.heard and not capture.done.is_set()
    capture.add(block(100))
    assert capture.done.is_set() and capture.speech_seconds == pytest.approx(2.0, abs=0.2)


def test_never_stops_while_the_person_is_still_talking():
    # short pauses between words (1.0 s < 1.2 s) must not end the command
    capture = run(Capture(vad(), silence=1.2), [(3000, 10), (100, 10), (3000, 10), (100, 10), (3000, 10), (100, 10), (3000, 10)])

    assert capture.heard and not capture.done.is_set()


def test_a_brief_click_is_not_a_command():
    capture = run(Capture(vad(), start_timeout=3, min_speech=0.6), [(100, 5), (3000, 3), (100, 40)])

    assert not capture.heard and capture.done.is_set()


def test_gives_up_when_nobody_speaks():
    capture = run(Capture(vad(), start_timeout=2.0), [(100, 30)])

    assert capture.done.is_set() and not capture.heard


def test_a_very_long_command_is_cut_at_the_maximum():
    capture = run(Capture(vad(), max_seconds=5), [(3000, 80)])

    assert capture.done.is_set() and capture.elapsed <= 5.2


def test_audio_already_heard_is_kept_in_front():
    capture = Capture(vad(), initial=b"AB" * 100)
    capture.add(block(0))

    assert bytes(capture.audio).startswith(b"AB" * 100)


def test_the_chime_window_cannot_start_a_command_but_the_audio_is_kept():
    capture = Capture(vad(), start_timeout=5, min_speech=0.3, deaf=0.35)
    run(capture, [(3000, 3)])  # the chime playing: ignored

    assert not capture.heard
    run(capture, [(3000, 5)])  # now real speech

    assert capture.heard and len(capture.audio) == 8 * BLOCK_BYTES  # nothing dropped, including the chime


def test_start_timeout_can_be_shortened_once_a_command_is_known():
    capture = Capture(vad(), start_timeout=6.0)
    run(capture, [(100, 5)])
    capture.start_timeout = capture.elapsed + 1.0
    run(capture, [(100, 11)])

    assert capture.done.is_set() and not capture.heard


def test_short_speech_after_the_wake_word_is_noticed_even_if_too_brief_to_count():
    capture = run(Capture(vad(), start_timeout=1.0, min_speech=0.6, deaf=0.0), [(3000, 4), (100, 8)])

    assert not capture.heard and capture.any_speech == pytest.approx(0.4, abs=0.1)


def test_wait_can_be_cancelled():
    import threading

    capture, cancel = Capture(vad()), threading.Event()
    cancel.set()

    assert capture.wait(timeout=5, cancel=cancel) == b""


def test_speech_vad_needs_both_the_detector_and_to_be_above_the_noise_floor():
    class Voiced:
        def __init__(self, answer):
            self.answer = answer

        def is_speech(self, frame, rate):
            return self.answer

    assert SpeechVAD(lambda: 1000, vad=Voiced(True))(block(3000)) is True
    assert SpeechVAD(lambda: 1000, vad=Voiced(False))(block(3000)) is False
    assert SpeechVAD(lambda: 1000, vad=Voiced(True))(block(900)) is False  # webrtc says speech, but it is only room noise
    assert SpeechVAD(lambda: 1000, vad=None)(block(3000)) is True  # without webrtcvad it falls back to loudness alone
