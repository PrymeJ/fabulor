"""Added covers get a filename no file uses (2026-12-22, from reading the code).

They are named md5(book path)_slot.jpg. After a rename the old name stays in use; a
different book that later sits at the old path and adds a cover in the same slot used to
overwrite the first book's file."""
from fabulor.library import cover_manager


def test_a_used_name_is_not_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_manager, "COVERS_DIR", tmp_path)
    first = cover_manager.unused_cover_path("abc", 1)
    assert first.name == "abc_1.jpg"
    first.write_bytes(b"the first book's cover")
    second = cover_manager.unused_cover_path("abc", 1)
    assert second.name == "abc_1_2.jpg"
    second.write_bytes(b"x")
    assert cover_manager.unused_cover_path("abc", 1).name == "abc_1_3.jpg"
    assert first.read_bytes() == b"the first book's cover"


def test_save_cover_image_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_manager, "COVERS_DIR", tmp_path / "covers")
    src = tmp_path / "pick.jpg"
    src.write_bytes(b"new")
    (tmp_path / "covers").mkdir()
    (tmp_path / "covers" / "abc_1.jpg").write_bytes(b"old")
    dest = cover_manager.save_cover_image("abc", 1, str(src))
    assert dest.endswith("abc_1_2.jpg")
    assert (tmp_path / "covers" / "abc_1.jpg").read_bytes() == b"old"
