"""A re-read that arrives during an inline edit in Book Detail (Pryme, round I item 1).

It used to be dropped: the header kept the old values after Esc, and a save wrote the old
values of the fields Pryme hadn't touched back over the re-read. Now it is remembered: Esc
applies it; a save writes only the fields Pryme changed and takes the others from the
database; the text being typed is never replaced; and a field the file changed while Pryme
was saving his own text in it gets the notice. Real panel, real database (temp)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_book_detail_file_notice import _panel, _settle, qapp  # noqa: E402,F401

from fabulor.db import FILE_RULES  # noqa: E402

PATH = '/x/book'
BASE = {'path': PATH, 'folder_name_raw': 'A - T', 'title': 'Old Title',
        'author': 'Douglas Adams', 'narrator': 'Simon Jones', 'duration': 3600.0,
        'progress': None, 'cover_path': None, 'year': 1985, 'file_title': 'Old Title',
        'file_author': 'Douglas Adams', 'file_narrator': 'Simon Jones', 'file_year': 1985,
        'file_rules': FILE_RULES}


def _open(qapp, tmp_path, locked=False):
    mw, bdp, _values = _panel(qapp, tmp_path)
    db = bdp.db
    bdp.file_details_provider = db.get_file_notice          # the app's provider
    db.upsert_book(BASE)
    db.set_metadata_locks(PATH, locked)
    bdp.load_book(db.get_book_dict(PATH))
    _settle(qapp, 100)
    return mw, bdp, db


def _reread(bdp, db, **changes):
    """What a scan's re-read does: the upsert with the file's new values, then the panel
    is told."""
    data = dict(BASE)
    for f, v in changes.items():
        data[f] = v
        if f in ('title', 'author', 'narrator', 'year'):
            data[f'file_{f}'] = v
    db.upsert_book(data)
    bdp.on_book_reread(PATH)


def _type(bdp, field, text):
    bdp._enter_edit_mode(focus_field=field)
    field.setText(text)
    bdp._check_dirty()


def test_esc_after_a_re_read_shows_the_re_read(qapp, tmp_path):
    """Pryme's first case: editing the title, the file's title changes and is re-read,
    then Esc."""
    mw, bdp, db = _open(qapp, tmp_path)
    _type(bdp, bdp._title_label, "Half-typed")
    _reread(bdp, db, title="New Title")
    assert bdp._title_label.text() == "Half-typed"            # never replaced while typing
    bdp._exit_edit_mode(save=False)
    assert db.get_book(PATH).title == "New Title"
    assert bdp._title_label.text() == "New Title"
    assert not any(db.get_metadata_locks(PATH).values())
    mw.close()


def test_saving_another_field_keeps_the_re_read(qapp, tmp_path):
    """Pryme's second case: editing the author, the file's title changes and is re-read,
    then save. The old title is not written back; the book locks; no notice (the title
    equals the file's)."""
    mw, bdp, db = _open(qapp, tmp_path)
    _type(bdp, bdp._author_label, "D. Adams")
    _reread(bdp, db, title="New Title")
    assert bdp._title_label.text() == "Old Title"             # left alone during the edit
    bdp._exit_edit_mode(save=True)
    book = db.get_book(PATH)
    assert (book.title, book.author) == ("New Title", "D. Adams")
    assert all(db.get_metadata_locks(PATH).values())
    assert bdp._title_label.text() == "New Title" and bdp._author_label.text() == "D. Adams"
    assert db.get_file_notice(PATH) == {}
    mw.close()


def test_the_same_field_saved_keeps_mine_and_offers_the_file(qapp, tmp_path):
    """The file changed the very field Pryme is saving: his text wins, and the notice
    appears with the file's value."""
    mw, bdp, db = _open(qapp, tmp_path)
    _type(bdp, bdp._title_label, "My Title")
    _reread(bdp, db, title="File Title")
    bdp._exit_edit_mode(save=True)
    _settle(qapp)
    assert db.get_book(PATH).title == "My Title"
    assert all(db.get_metadata_locks(PATH).values())
    assert db.get_file_notice(PATH) == {'title': 'File Title'}
    assert bdp._title_label.text() == "My Title"
    assert bdp._file_notice.isVisible()
    mw.close()


def test_the_same_field_saved_as_the_file_has_it_raises_nothing(qapp, tmp_path):
    mw, bdp, db = _open(qapp, tmp_path)
    _type(bdp, bdp._title_label, "File Title")
    _reread(bdp, db, title="File Title")
    bdp._exit_edit_mode(save=True)
    assert db.get_file_notice(PATH) == {}
    mw.close()


def test_a_locked_book_keeps_the_notice_for_an_unedited_field(qapp, tmp_path):
    """On a locked book the re-read raises the title's notice; saving the author doesn't
    answer it."""
    mw, bdp, db = _open(qapp, tmp_path, locked=True)
    _type(bdp, bdp._author_label, "D. Adams")
    _reread(bdp, db, title="File Title")
    bdp._exit_edit_mode(save=True)
    _settle(qapp)
    book = db.get_book(PATH)
    assert (book.title, book.author) == ("Old Title", "D. Adams")
    assert db.get_file_notice(PATH) == {'title': 'File Title'}
    assert bdp._file_notice.isVisible()
    mw.close()


def test_a_locked_book_s_field_changed_during_its_edit_keeps_the_notice(qapp, tmp_path):
    """Pryme is editing the title when the file's title changes: the notice raised by the
    re-read isn't answered by his save, since he couldn't have seen it."""
    mw, bdp, db = _open(qapp, tmp_path, locked=True)
    _type(bdp, bdp._title_label, "My Title")
    _reread(bdp, db, title="File Title")
    bdp._exit_edit_mode(save=True)
    assert db.get_book(PATH).title == "My Title"
    assert db.get_file_notice(PATH) == {'title': 'File Title'}
    mw.close()


def test_a_notice_showing_when_the_edit_began_is_still_answered_by_it(qapp, tmp_path):
    """Unchanged rule (round F): editing a noticed field answers it for that field."""
    mw, bdp, db = _open(qapp, tmp_path, locked=True)
    _reread(bdp, db, title="File Title")
    assert db.get_file_notice(PATH) == {'title': 'File Title'}
    _type(bdp, bdp._title_label, "My Title")
    bdp._exit_edit_mode(save=True)
    assert db.get_file_notice(PATH) == {}
    mw.close()


def test_a_re_read_during_an_edit_shows_the_new_duration_and_cover_at_once(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage
    mw, bdp, db = _open(qapp, tmp_path)
    before = bdp._duration_label.text()
    _type(bdp, bdp._title_label, "Typing")
    cover = str(tmp_path / "cover.jpg")
    img = QImage(60, 90, QImage.Format.Format_RGB32)
    img.fill(QColor("#C03030"))
    img.save(cover, "JPEG")
    db.upsert_cover(PATH, cover, is_locked=True, is_active=True, fit_mode="fit", sort_order=0)
    _reread(bdp, db, duration=7200.0, cover_path=cover)
    assert bdp._title_label.text() == "Typing" and bdp._editing
    assert bdp._duration_label.text() != before
    assert bdp._duration_label.text() == bdp._fmt(7200.0)
    shown = bdp._cover_label.pixmap().toImage()
    mid = shown.pixelColor(shown.width() // 2, shown.height() // 2)
    assert mid.red() > 150 and mid.green() < 90, mid.name()
    bdp._exit_edit_mode(save=False)
    assert bdp._title_label.text() == "Old Title"
    mw.close()
