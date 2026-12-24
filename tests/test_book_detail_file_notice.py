"""Book Detail's file-details notice (review/Plan_261224_locked_field_notice.md, Pryme's design):
nothing above or below it moves, in any state, and the three links keep their slots.

Real BookDetailPanel on a temp DB, with the app's font (Open Sans Condensed, as main.py loads it)
and the real stats stylesheet, so widths are the ones the app gets."""
import os

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QApplication, QWidget

from fabulor.ui import file_notice

LONG = "The Hitchhiker's Guide to the Galaxy: The Original Radio Scripts, Volume 1"
LONG_FILE = LONG[:-1] + "2"           # one letter changed near the end
assert LONG_FILE != LONG
FONTS = os.path.join(os.path.dirname(__file__), "..", "src", "fabulor", "assets", "fonts")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    old = QFont(app.font())
    fid = QFontDatabase.addApplicationFont(os.path.join(FONTS, "OpenSans-CondensedRegular.ttf"))
    fams = QFontDatabase.applicationFontFamilies(fid) if fid != -1 else []
    target = next((f for f in fams if "Condensed" in f), None)
    if target:
        app.setFont(QFont(target, 11))
    yield app
    app.setFont(old)


def _panel(qapp, tmp_path, tags=()):
    from unittest.mock import MagicMock

    from fabulor.db import LibraryDB
    from fabulor.themes import _resolve_theme, get_stats_stylesheet
    from fabulor.ui.book_detail_panel import BookDetailPanel
    db = LibraryDB(str(tmp_path / "t.db"))
    db.upsert_book({'path': '/x/book', 'folder_name_raw': 'A - T', 'title': LONG,
                    'author': 'Douglas Adams', 'narrator': 'Simon Jones', 'duration': 3600.0,
                    'progress': None, 'cover_path': None, 'year': 1985})
    for t in tags:
        db.add_book_tag('/x/book', t)
    cfg = MagicMock()
    cfg.get_book_speed.return_value = None
    cfg.get_default_speed.return_value = 1.0
    cfg.get_book_eq_mode.return_value = "global"
    cfg.get_day_start_hour.return_value = 0
    mw = QWidget()
    mw.setFixedSize(300, 564)
    bdp = BookDetailPanel(db, cfg, parent=mw)
    bdp.setGeometry(0, 32, 300, 532)
    theme = "The Color Purple"
    bdp.setStyleSheet(get_stats_stylesheet(theme))
    bdp.on_theme_changed(_resolve_theme(theme))
    values = {}
    bdp.file_details_provider = lambda path: values or None
    mw.show()
    qapp.processEvents()
    bdp.load_book(db.get_book_dict('/x/book'))
    qapp.processEvents()
    return mw, bdp, values


def _positions(bdp):
    """Every widget that must not move, by its rect in panel coordinates."""
    def rect(w):
        p = w.mapTo(bdp, QPoint(0, 0))
        return (p.x(), p.y(), w.width(), w.height())
    n = bdp._file_notice
    widgets = {
        'cover': bdp._cover_label, 'title': bdp._title_label, 'author': bdp._author_label,
        'narrator': bdp._narrator_label, 'year': bdp._year_label,
        'duration': bdp._duration_label, 'strip': bdp._tag_display_label,
        'tabs': bdp.tabs, 'tab_bar': bdp.tabs.tabBar(),
        'notice': n, 'notice_text': n.text_label, 'toggle': n.toggle_link,
        'use': n.use_button, 'keep': n.keep_button,
    }
    return {k: rect(w) for k, w in widgets.items()}


def _settle(qapp, ms=300):
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    qapp.processEvents()


@pytest.mark.parametrize("tags", [(), ("fantasy", "humour", "radio", "classics", "space")])
def test_nothing_moves_in_any_state(qapp, tmp_path, tags):
    mw, bdp, values = _panel(qapp, tmp_path, tags)
    base = _positions(bdp)
    states = {}
    values.update({'title': LONG_FILE, 'author': 'D. N. Adams', 'narrator': 'Stephen Moore',
                   'year': '1978'})
    bdp.notify_file_details('/x/book')               # arrives while open: fades in
    qapp.processEvents()
    states['fading in'] = _positions(bdp)
    assert bdp._notice_fade is not None
    _settle(qapp)
    states['notice'] = _positions(bdp)
    assert bdp._file_notice.isVisible() and not bdp._tag_display_label.isVisible()
    bdp._file_notice.toggle_link.clicked.emit()
    states["file's"] = _positions(bdp)
    bdp._file_notice.toggle_link.clicked.emit()
    states['mine, comparing'] = _positions(bdp)
    bdp._file_notice.keep_button.click()
    qapp.processEvents()
    states['fading out'] = _positions(bdp)
    _settle(qapp)
    states['after'] = _positions(bdp)
    assert not bdp._file_notice.isVisible() and bdp._tag_display_label.isVisible()
    for name, pos in states.items():
        assert pos == base, name
    mw.close()


def test_the_link_and_buttons_fit_at_the_normal_size_within_38_px(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    values.update({'title': LONG_FILE})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    n = bdp._file_notice
    parts = (n.text_label, n.toggle_link, n.use_button, n.keep_button)
    assert {w.font().pixelSize() for w in parts} == {12}
    fm = QFontMetrics(n.text_label.font())
    left = max(fm.horizontalAdvance(t) for t in (file_notice.TEXT_HIDDEN,
                                                    file_notice.TEXT_SHOWN))
    assert n.text_label.x() + left < n.use_button.x(), "row 1 runs into the buttons"
    assert n.toggle_link.x() + n.toggle_link.width() < n.use_button.x()
    assert n.use_button.x() + n.use_button.width() < n.keep_button.x()
    assert n.keep_button.x() + n.keep_button.width() <= n.width() - 10
    for b in (n.use_button, n.keep_button):
        bfm = QFontMetrics(b.font())
        assert bfm.horizontalAdvance(b.text()) + 2 * file_notice.BUTTON_PAD <= b.width()
        assert b.height() == 22
        assert b.y() >= 0 and b.y() + b.height() <= n.height() == 38
        assert abs((b.y() + b.height() / 2) - n.height() / 2) <= 0.5, "not centred"
    lfm = QFontMetrics(n.toggle_link.font())
    assert all(lfm.horizontalAdvance(t) <= n.toggle_link.width() for t in n.toggle_link._texts)
    mw.close()


def test_a_late_difference_in_a_long_title_shows_in_both_versions(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    values.update({'title': LONG_FILE})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    title = bdp._title_label
    assert title._shown_start == 0, "before the first comparison: from the start"
    bdp._file_notice.toggle_link.clicked.emit()
    start = title._shown_start
    assert start > 0 and title._shown_text == LONG_FILE
    assert title.toolTip() == LONG_FILE
    fm = QFontMetrics(title.font())
    d = next(i for i, (a, b) in enumerate(zip(LONG, LONG_FILE)) if a != b)
    assert fm.horizontalAdvance("…" + LONG_FILE[start:d + 1]) <= title.width() - 5
    bdp._file_notice.toggle_link.clicked.emit()      # mine: same place
    assert title._shown_start == start and title._shown_text is None
    assert title.toolTip() == LONG
    mw.close()


def test_editing_and_closing_switch_back_to_mine(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    values.update({'author': 'D. N. Adams'})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    bdp._file_notice.toggle_link.clicked.emit()
    assert bdp._author_label._shown_text == 'D. N. Adams'
    bdp._enter_edit_mode(bdp._author_label)
    assert bdp._author_label._shown_text is None
    assert bdp._author_label.text() == 'Douglas Adams'
    bdp._exit_edit_mode(save=False)
    bdp._file_notice.toggle_link.clicked.emit()
    bdp.hide()
    assert bdp._author_label._shown_text is None and bdp._file_shown is False
    mw.close()


def test_newer_file_values_replace_the_shown_ones(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    values.update({'narrator': 'Stephen Moore'})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    bdp._file_notice.toggle_link.clicked.emit()
    values['narrator'] = 'Peter Jones'
    bdp.notify_file_details('/x/book')
    assert bdp._narrator_label._shown_text == 'Peter Jones' and bdp._file_shown
    mw.close()


def test_use_takes_every_differing_field_and_only_their_locks(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    bdp._locks = {'title': True, 'author': True, 'narrator': False, 'year': True}
    values.update({'title': LONG_FILE, 'year': '1978'})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    saved = []
    bdp.metadata_saved.connect(lambda *a: saved.append(a))
    bdp._file_notice.use_button.click()
    assert bdp._title_label.text() == LONG_FILE and bdp._year_label.text() == '1978'
    assert bdp._locks == {'title': False, 'author': True, 'narrator': False, 'year': False}
    book = bdp.db.get_book_dict('/x/book')
    assert (book['title'], book['author'], book['year']) == (LONG_FILE, 'Douglas Adams', 1978)
    assert bdp.db.get_metadata_locks('/x/book') == bdp._locks
    assert saved and saved[0][1:] == (LONG_FILE, 'Douglas Adams', 'Simon Jones', 1978)
    _settle(qapp)
    assert not bdp._file_notice.isVisible()
    mw.close()


def test_a_waiting_notice_is_simply_there_on_opening(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    values.update({'year': '1978'})
    bdp.load_book(bdp.db.get_book_dict('/x/book'))
    assert bdp._notice_fade is None and bdp._notice_on
    assert file_notice.TEXT_HIDDEN == bdp._file_notice.text_label.text()
    mw.close()


def _hidden_panel(qapp, tmp_path):
    """As at launch: the panel built and hidden, never shown, before its first opening."""
    from unittest.mock import MagicMock

    from fabulor.db import LibraryDB
    from fabulor.themes import _resolve_theme, get_stats_stylesheet
    from fabulor.ui.book_detail_panel import BookDetailPanel
    db = LibraryDB(str(tmp_path / "t.db"))
    db.upsert_book({'path': '/x/book', 'folder_name_raw': 'A - T', 'title': 'Title',
                    'author': 'Author', 'narrator': 'Narrator', 'duration': 3600.0,
                    'progress': None, 'cover_path': None, 'year': 1985})
    cfg = MagicMock()
    cfg.get_book_speed.return_value = None
    cfg.get_default_speed.return_value = 1.0
    cfg.get_book_eq_mode.return_value = "global"
    cfg.get_day_start_hour.return_value = 0
    mw = QWidget()
    mw.setFixedSize(300, 564)
    bdp = BookDetailPanel(db, cfg, parent=mw)
    bdp.hide()
    bdp.setStyleSheet(get_stats_stylesheet("The Color Purple"))
    bdp.on_theme_changed(_resolve_theme("The Color Purple"))
    values = {}
    bdp.file_details_provider = lambda path: dict(values) or None
    mw.show()
    qapp.processEvents()
    bdp.setGeometry(0, 32, 300, 532)
    return mw, bdp, values


def _assert_notice_in_the_strips_place(bdp):
    """Read straight from the widgets, no grab() (which delivers Qt's held-back events and
    hid this bug in screenshots): the notice lies right under the header, across the
    panel, above the tabs, and its links lie inside it."""
    header = bdp.findChild(QWidget, "book_detail_header")
    top = header.mapTo(bdp, QPoint(0, 0)).y() + header.height()
    bottom = bdp.tabs.mapTo(bdp, QPoint(0, 0)).y()
    n = bdp._file_notice
    p = n.mapTo(bdp, QPoint(0, 0))
    assert (p.x(), p.y(), n.width(), n.height()) == (0, top, bdp.width(), 38)
    assert p.y() + n.height() <= bottom
    for child in (n.text_label, n.toggle_link, n.use_button, n.keep_button):
        g = child.geometry()
        assert g.x() >= 10 and g.y() >= 0, child
        assert g.x() + g.width() <= n.width() - 10 and g.y() + g.height() <= n.height()


def test_a_notice_waiting_at_the_first_opening_after_launch_is_in_place(qapp, tmp_path):
    mw, bdp, values = _hidden_panel(qapp, tmp_path)
    values.update({'year': '1978'})
    bdp.load_book(bdp.db.get_book_dict('/x/book'))
    bdp.show()
    qapp.processEvents()
    assert bdp._file_notice.isVisible() and not bdp._tag_display_label.isVisible()
    _assert_notice_in_the_strips_place(bdp)
    mw.close()


def test_a_notice_arriving_after_the_first_opening_is_in_place(qapp, tmp_path):
    mw, bdp, values = _hidden_panel(qapp, tmp_path)
    bdp.load_book(bdp.db.get_book_dict('/x/book'))
    bdp.show()
    qapp.processEvents()
    values.update({'year': '1978'})
    bdp.notify_file_details('/x/book')
    qapp.processEvents()
    _assert_notice_in_the_strips_place(bdp)        # during the fade
    _settle(qapp)
    _assert_notice_in_the_strips_place(bdp)
    mw.close()


def test_changed_fields_keep_their_colour_and_get_a_bar_in_the_cover_gap(qapp, tmp_path):
    mw, bdp, values = _panel(qapp, tmp_path)
    header = bdp._header
    assert header.bar_rects() == []
    values.update({'title': LONG_FILE, 'year': '1978'})
    bdp.notify_file_details('/x/book')
    _settle(qapp)
    for shown in (False, True):                       # mine, then the file's
        if shown:
            bdp._file_notice.toggle_link.clicked.emit()
        rects = header.bar_rects()
        assert len(rects) == 2
        cover = bdp._cover_label
        gap = (cover.x() + cover.width(), bdp._title_label.mapTo(header, QPoint(0, 0)).x())
        for r, field in zip(rects, (bdp._title_label, bdp._year_label)):
            assert r.width() == 2 and gap[0] < r.x() and r.x() + r.width() < gap[1]
            top = field.mapTo(header, QPoint(0, 0)).y()
            assert top <= r.y() and r.y() + r.height() <= top + field.height()
        for f in (bdp._title_label, bdp._year_label):
            assert f._shown_color is None, "the text keeps its normal colour"
        img = header.grab().toImage()
        accent = bdp._header.bar_color
        r = rects[0]
        assert img.pixelColor(r.x(), r.y() + r.height() // 2).rgb() == accent.rgb()
    bdp._file_notice.keep_button.click()
    assert header.bar_rects() == []
    mw.close()


def test_a_reread_while_open_updates_the_notice_from_the_database_with_the_fade(qapp, tmp_path):
    mw, bdp, _values = _panel(qapp, tmp_path)
    bdp.file_details_provider = bdp.db.get_file_notice          # the app's own provider
    db = bdp.db
    data = {'path': '/x/book', 'folder_name_raw': 'A - T', 'title': LONG,
            'author': 'Douglas Adams', 'narrator': 'Simon Jones', 'duration': 3600.0,
            'progress': None, 'cover_path': None, 'year': 1985, 'file_title': LONG,
            'file_author': 'Douglas Adams', 'file_narrator': 'Simon Jones', 'file_year': 1985}
    db.upsert_book(data)                                         # the tags as last read
    db.set_metadata_locks('/x/book', title=True, author=False, narrator=False, year=False)
    db.upsert_book({**data, 'title': LONG_FILE, 'file_title': LONG_FILE})   # a re-read
    bdp.on_book_reread('/x/book')
    assert bdp._notice_fade is not None and bdp._file_values == {'title': LONG_FILE}
    _settle(qapp)
    assert bdp._file_notice.isVisible()
    bdp._file_notice.keep_button.click()
    assert db.get_file_notice('/x/book') == {}
    db.upsert_book({**data, 'title': LONG_FILE, 'file_title': LONG_FILE})   # same tags
    bdp.on_book_reread('/x/book')
    _settle(qapp)
    assert not bdp._file_notice.isVisible()
    assert db.get_book_dict('/x/book')['title'] == LONG
    mw.close()


# --- The lock while a notice waits (round F item 1) -----------------------------------------

def _waiting_on_title(qapp, tmp_path):
    """The app's provider; the title locked and the file's title different: a notice."""
    mw, bdp, _values = _panel(qapp, tmp_path)
    db = bdp.db
    bdp.file_details_provider = db.get_file_notice
    data = {'path': '/x/book', 'folder_name_raw': 'A - T', 'title': LONG,
            'author': 'Douglas Adams', 'narrator': 'Simon Jones', 'duration': 3600.0,
            'progress': None, 'cover_path': None, 'year': 1985, 'file_title': LONG,
            'file_author': 'Douglas Adams', 'file_narrator': 'Simon Jones', 'file_year': 1985}
    db.upsert_book(data)
    db.set_metadata_locks('/x/book', title=True, author=False, narrator=False, year=False)
    db.upsert_book({**data, 'title': LONG_FILE, 'file_title': LONG_FILE})
    bdp.load_book(db.get_book_dict('/x/book'))
    _settle(qapp)
    assert bdp._notice_on and bdp._meta_action_btn.isVisible()
    return mw, bdp, db


def _edit(bdp, field, text):
    bdp._enter_edit_mode(focus_field=field)
    field.setText(text)
    bdp._check_dirty()


def test_the_lock_does_nothing_while_a_notice_waits(qapp, tmp_path):
    from PySide6.QtCore import Qt as _Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    assert bdp._lock_held()
    bdp._meta_action_btn.click()
    bdp.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, _Qt.Key.Key_K, _Qt.KeyboardModifier.NoModifier))
    _settle(qapp)
    assert db.get_metadata_locks('/x/book')['title']
    assert db.get_file_notice('/x/book') == {'title': LONG_FILE}
    assert bdp._notice_on
    mw.close()


def test_a_double_click_on_save_does_not_unlock(qapp, tmp_path):
    """Pryme's lost lock and notice: the second click of a double-click on the save icon
    landed on the lock the save had just shown, and unlocked every field."""
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    _edit(bdp, bdp._author_label, "D. Adams")
    bdp._meta_action_btn.click()          # save
    bdp._meta_action_btn.click()          # the second click of the double-click
    _settle(qapp)
    assert db.get_metadata_locks('/x/book') == {'title': True, 'author': True,
                                                'narrator': False, 'year': False}
    assert db.get_file_notice('/x/book') == {'title': LONG_FILE}
    mw.close()


def test_the_lock_shown_mid_edit_does_not_unlock(qapp, tmp_path):
    """Typing a field back to its original shows the lock where the save icon was."""
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    db.clear_tag_notice('/x/book')                 # no notice: only the edit guard is tested
    bdp._refresh_file_notice()
    _edit(bdp, bdp._author_label, "D. Adams")
    bdp._author_label.setText("Douglas Adams")
    bdp._check_dirty()
    bdp._meta_action_btn.click()
    assert db.get_metadata_locks('/x/book')['title']
    mw.close()


def test_editing_another_field_leaves_the_notice_waiting(qapp, tmp_path):
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    _edit(bdp, bdp._author_label, "D. Adams")
    bdp._on_inline_save()
    _settle(qapp)
    assert db.get_file_notice('/x/book') == {'title': LONG_FILE}
    assert bdp._notice_on and bdp._lock_held()
    mw.close()


def test_editing_the_noticed_field_answers_it_and_keeps_mine_locked(qapp, tmp_path):
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    _edit(bdp, bdp._title_label, "My Own Title")
    bdp._on_inline_save()
    _settle(qapp)
    assert db.get_file_notice('/x/book') == {}
    assert not bdp._notice_on
    book = db.get_book_dict('/x/book')
    assert book['title'] == "My Own Title" and book['title_locked']
    assert not bdp._lock_held()                     # the lock works again
    mw.close()


def test_escape_changes_nothing(qapp, tmp_path):
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    _edit(bdp, bdp._title_label, "My Own Title")
    bdp._exit_edit_mode(save=False)
    _settle(qapp)
    assert db.get_book_dict('/x/book')['title'] == LONG
    assert db.get_file_notice('/x/book') == {'title': LONG_FILE}
    assert bdp._notice_on and bdp._lock_held()
    mw.close()


def test_the_lock_unlocks_normally_with_no_notice(qapp, tmp_path):
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    bdp._file_notice.keep_button.click()
    _settle(qapp)
    assert not bdp._lock_held()
    bdp._last_save_at = float('-inf')
    bdp._meta_action_btn.click()
    assert not any(db.get_metadata_locks('/x/book').values())
    mw.close()


def test_a_double_click_on_save_does_not_unlock_without_a_notice_either(qapp, tmp_path):
    mw, bdp, db = _waiting_on_title(qapp, tmp_path)
    bdp._file_notice.keep_button.click()
    _settle(qapp)
    _edit(bdp, bdp._author_label, "D. Adams")
    bdp._meta_action_btn.click()
    bdp._meta_action_btn.click()
    assert db.get_metadata_locks('/x/book')['author']
    mw.close()
