"""1.8 FILES: create, edit, move, copy, rename, delete to the trash and undo, search, sizes, duplicates, zip."""

import os
import time
import zipfile

import pytest

from riya.approvals import Approvals
from riya.media.base import MediaError, pick
from riya.media.files import Files


@pytest.fixture
def files(tmp_path):
    return Files(approvals=Approvals(home=tmp_path / "riya-home"))


def test_create_read_append_and_edit_keep_the_original(files, tmp_path):
    path = tmp_path / "note.txt"
    files.create(str(path), "hello world")

    assert files.read(str(path))["text"] == "hello world"

    with pytest.raises(MediaError):
        files.create(str(path), "again")

    result = files.edit(str(path), "world", "there")

    assert path.read_text() == "hello world"
    assert (tmp_path / "note-edited.txt").read_text() == "hello there" and "untouched" in result["message"]

    done = files.append(str(path), "!!")

    assert path.read_text() == "hello world!!"
    files.restore(done["backup"], overwrite=True)
    assert path.read_text() == "hello world"


def test_edit_in_place_keeps_a_backup_that_undo_restores(files, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("one two")
    result = files.edit(str(path), "one", "1", replace_original=True)

    assert path.read_text() == "1 two"

    files.restore(result["backup"], overwrite=True)

    assert path.read_text() == "one two"


def test_delete_goes_to_trash_and_restore_brings_it_back(files, tmp_path):
    path = tmp_path / "gone.txt"
    path.write_text("precious")
    result = files.delete(str(path))

    assert not path.exists() and files.trash_list()["items"][0]["id"] == result["id"]

    files.restore(result["id"])

    assert path.read_text() == "precious" and files.trash_list()["items"] == []


def test_delete_is_recorded_so_the_undo_command_can_reverse_it(files, tmp_path):
    path = tmp_path / "x.txt"
    path.write_text("x")
    files.delete(str(path))
    change = files._approvals.changes()[-1]

    assert change["tool"] == "files.delete" and change["undo"]["tool"] == "files.restore"


def test_it_refuses_to_delete_the_home_folder(files):
    from pathlib import Path

    with pytest.raises(MediaError):
        files.delete(str(Path.home()))


def test_restore_never_overwrites_what_is_there_now(files, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("old")
    result = files.delete(str(path))
    path.write_text("new")
    out = files.restore(result["id"])

    assert path.read_text() == "new" and out["path"].endswith("a (2).txt")


def test_move_copy_rename_and_undo_of_move(files, tmp_path):
    (tmp_path / "d").mkdir()
    src = tmp_path / "f.txt"
    src.write_text("1")
    moved = files.move(str(src), str(tmp_path / "d"))

    assert not src.exists() and (tmp_path / "d" / "f.txt").exists()

    undo = files._approvals.changes()[-1]["undo"]["arguments"]
    files.move(**undo)

    assert src.exists()

    copied = files.copy(str(src), str(tmp_path / "d"))

    assert copied["path"].endswith("f.txt") and src.exists()
    assert files.copy(str(src), str(tmp_path / "d"))["path"].endswith("f (2).txt")

    files.rename(str(src), "g.txt")

    assert (tmp_path / "g.txt").exists() and moved["path"]

    with pytest.raises(MediaError):
        files.rename(str(tmp_path / "g.txt"), "d/x.txt")


def test_search_by_name_content_kind_age_and_size(files, tmp_path):
    (tmp_path / "rent-agreement.pdf").write_bytes(b"%PDF-1.4 fake")
    (tmp_path / "notes.txt").write_text("the landlord wants rent on the first")
    old = tmp_path / "old.txt"
    old.write_text("ancient")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    big = tmp_path / "big.bin"
    big.write_bytes(b"\x01" * 3_000_000)

    assert files.search(str(tmp_path), name="rent")["items"][0]["path"].endswith("rent-agreement.pdf")
    assert files.search(str(tmp_path), content="landlord")["items"][0]["path"].endswith("notes.txt")
    assert files.search(str(tmp_path), kind="pdf")["count"] == 1
    assert files.search(str(tmp_path), older_than_days=30)["count"] == 1
    assert files.search(str(tmp_path), min_mb=2)["items"][0]["path"].endswith("big.bin")
    assert files.search(str(tmp_path), name="nothing-like-this")["count"] == 0


def test_folder_size_duplicates_and_description(files, tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.bin").write_bytes(b"a" * 2048)
    (tmp_path / "b.bin").write_bytes(b"a" * 2048)
    (tmp_path / "c.png").write_bytes(b"x")

    assert files.folder_size(str(tmp_path))["bytes"] == 4097
    dup = files.duplicates(str(tmp_path))

    assert len(dup["groups"]) == 1 and len(dup["groups"][0]["files"]) == 2
    assert "1 image" in files.describe_folder(str(tmp_path))["summary"]


def test_zip_and_unzip_and_zip_slip(files, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text("A")
    made = files.zip([str(tmp_path / "docs")])
    out = files.unzip(made["path"], str(tmp_path / "out"))

    assert (tmp_path / "out" / "docs" / "a.txt").read_text() == "A" and out["files"] >= 1

    evil = tmp_path / "evil.zip"

    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("../../escape.txt", "no")

    with pytest.raises(MediaError):
        files.unzip(str(evil), str(tmp_path / "safe"))

    assert not (tmp_path.parent / "escape.txt").exists()


def test_this_means_the_file_just_made_then_the_newest_download(files, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    old = tmp_path / "Downloads" / "old.png"
    new = tmp_path / "Downloads" / "new.png"
    old.write_bytes(b"1")
    new.write_bytes(b"2")
    os.utime(old, (time.time() - 100,) * 2)

    assert pick("this", "image") == new

    files.create(str(tmp_path / "made.txt"), "x")

    assert pick("this").name == "made.txt" and pick("it", "image") == new

    with pytest.raises(MediaError):
        pick("nonexistent-file.xyz")
