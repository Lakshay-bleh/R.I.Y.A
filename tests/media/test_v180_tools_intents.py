"""1.8: every tool is registered with sensible risk; spoken requests reach the right tool; the agent toolset has them."""

import pytest

from riya.agent.toolset import build_tool_service
from riya.tools.builtin.media import create_media_tools
from riya.wake.intents import match


def test_every_tool_is_registered_and_deleting_asks_first():
    tools = {t.name: t for t in create_media_tools()}

    assert {"files.delete", "files.restore", "doc.read", "image.edit_words", "media.subtitles", "mesh.info", "media.record_screen"} <= set(tools)
    assert tools["files.delete"].metadata["risk"] == "dangerous"
    assert tools["files.move"].metadata["risk"] in ("moderate", "dangerous")
    assert all(tools[n].metadata["risk"] in ("safe", "low") for n in ("files.read", "doc.read", "image.info", "mesh.info", "media.info", "image.resize"))
    assert len({t.name for t in create_media_tools()}) == len(create_media_tools())


def test_the_agent_can_use_them_and_undo_a_delete(tmp_path):
    from riya.approvals import approvals

    service = build_tool_service()
    target = tmp_path / "keep.txt"
    target.write_text("data")
    service.api.safety.approvals.approve("files.delete", once=True)
    outcome = service.execute_tool("files.delete", path=str(target))

    assert outcome.success and not target.exists()
    change = approvals().changes()[-1]

    assert change["tool"] == "files.delete"
    assert "Undone" in approvals().undo(change["id"], service) and target.read_text() == "data"


def test_a_media_error_reaches_the_agent_as_a_plain_sentence():
    service = build_tool_service()
    outcome = service.execute_tool("image.info", path="/no/such/picture.png")

    assert not outcome.success and "can't find" in str(outcome.error)


@pytest.mark.parametrize("said,name", [
    ("make this picture smaller", "edit picture"), ("make this picture brighter and crop it to a square", "edit picture"), ("convert this picture to png", "edit picture"),
    ("convert this video to mp4", "convert media"), ("convert this song to mp3", "convert media"),
    ("how big is my Downloads folder", "folder size"), ("how big is my documents folder", "folder size"),
    ("find the PDF about rent", "find files"), ("find a video called holiday", "find files"),
    ("what's in this image", "describe image"), ("describe the latest photo", "describe image"),
    ("add subtitles to this video", "subtitles"), ("how big is this 3D model", "3d info"), ("render a preview of this 3d model", "3d preview"),
    ("convert this model to obj", "3d convert"), ("compress this video", "compress video"), ("extract the audio from this video", "extract audio"),
    ("mute this video", "mute video"), ("how long is this video", "media info"), ("unzip this", "unzip"), ("summarize this pdf", "document summary"),
    ("what's in my downloads folder", "folder contents"), ("read the text from this image", "image text"),
])
def test_spoken_file_and_media_requests(said, name):
    found = match(said)

    assert found is not None and found.name == name


@pytest.mark.parametrize("said", ["make the screen brighter", "turn the brightness up", "what's the weather", "play despacito", "find my keys", "delete this file", "delete everything"])
def test_other_requests_are_left_alone(said):
    found = match(said)

    assert found is None or found.name in {"brightness up"} or not any(w in found.name for w in ("picture", "folder", "files", "media", "3d", "subtitles", "unzip"))


def test_picture_edit_is_not_dropped_for_having_two_steps():
    assert match("make this picture brighter and crop it to a square").changes is True


def runner(results):
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return results[tool]

    run.calls = calls

    return run


def test_find_looks_by_name_first_then_inside_the_files():
    run = runner({"files.search": {"count": 0, "summary": "I found nothing like that.", "items": []}})
    answer = match("find the pdf about rent").run(run)

    assert "found no pdf about rent" in answer
    assert run.calls[0][1]["name"] == "rent" and run.calls[0][1]["folder"] == "~" and any(a.get("content") == "rent" for _t, a in run.calls)


def test_describe_intent_says_what_the_vision_model_saw():
    run = runner({"image.describe": {"description": "A red car.", "summary": "A red car."}})

    assert match("what's in this image").run(run) == "A red car." and run.calls == [("image.describe", {"path": "this"})]
