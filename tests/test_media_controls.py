"""Earbud gestures and media keys (media_controls.py, MainWindow._on_media_command).

The D-Bus half runs in its own process on a private bus (dbus-run-session), so no test ever shows
up as a player on the desktop. The command half binds the real MainWindow methods to a small fake.
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

from fabulor.app import MainWindow
from fabulor.config import Config

SRC = os.path.join(os.path.dirname(__file__), "..", "src")

SERVER = """
import sys
from PySide6.QtCore import QCoreApplication, QTimer
from fabulor.media_controls import MediaControls
app = QCoreApplication(sys.argv)
first, second = MediaControls(), MediaControls()
first.command.connect(lambda c: print("command", c, flush=True))
print("started", first.start(), first._service, flush=True)
first.update(False, True)
QTimer.singleShot(int(sys.argv[1]), lambda: first.update(True, True))
QTimer.singleShot(int(sys.argv[1]) + 100, lambda: first.update(True, True))
QTimer.singleShot(20000, app.quit)
app.exec()
"""

needs_bus = pytest.mark.skipif(
    not (shutil.which("dbus-run-session") and shutil.which("busctl")),
    reason="needs dbus-run-session and busctl")


def _on_private_bus(tmp_path, script, delay=60000):
    """Run `script` (bash) next to a MediaControls server on a private bus.
    Returns (server output, script output)."""
    server, log = tmp_path / "server.py", tmp_path / "server.log"
    server.write_text(SERVER)
    call = "busctl --user call org.mpris.MediaPlayer2.fabulor /org/mpris/MediaPlayer2"
    runner = tmp_path / "run.sh"
    runner.write_text(
        f'"{sys.executable}" "{server}" {delay} > "{log}" 2>&1 &\nserver=$!\n'
        f'for i in $(seq 100); do grep -q started "{log}" && break; sleep 0.05; done\n'
        f'call() {{ {call} "$@"; }}\n{script}\nsleep 0.3\nkill $server\n')
    env = {**os.environ, "PYTHONPATH": SRC, "QT_QPA_PLATFORM": "offscreen"}
    out = subprocess.run(["dbus-run-session", "--", "bash", str(runner)], env=env,
                         capture_output=True, text=True, timeout=30)
    return log.read_text(), out.stdout + out.stderr


@needs_bus
def test_commands_arrive(tmp_path):
    player = "org.mpris.MediaPlayer2.Player"
    server, _ = _on_private_bus(tmp_path, "\n".join(
        f"call {player} {m}" for m in ("PlayPause", "Play", "Pause", "Stop", "Next", "Previous")))
    assert "started True org.mpris.MediaPlayer2.fabulor\n" in server
    assert re.findall(r"command (\w+)", server) == [
        "play_pause", "play", "pause", "pause", "next", "previous"]


@needs_bus
def test_replies_have_exactly_the_types_the_standard_asks_for(tmp_path):
    """Whole lines, not substrings: a value wrapped in one list too many (`av 1 v s "Paused"`) made
    KDE skip Fabulor and send every earbud tap to the phone's player (2026-12-28)."""
    props, player = "org.freedesktop.DBus.Properties", "org.mpris.MediaPlayer2.Player"
    _, out = _on_private_bus(tmp_path, f"""
call {props} Get ss {player} PlaybackStatus
call {props} Get ss {player} CanGoNext
call {props} Get ss {player} Metadata
call {props} Get ss {player} Rate
call {props} Get ss org.mpris.MediaPlayer2 SupportedUriSchemes
call {props} GetAll s {player}
call {props} GetAll s org.mpris.MediaPlayer2
busctl --user get-property org.mpris.MediaPlayer2.fabulor /org/mpris/MediaPlayer2 {player} CanPlay
call {props} Get ss {player} Nonsense
""")
    lines = [l for l in out.splitlines() if not l.startswith("dbus-daemon")]
    assert lines[:5] == ['v s "Paused"', "v b true", "v a{sv} 0", "v d 1", "v as 0"], out
    assert lines[5].startswith("a{sv} 11 "), out
    assert lines[6].startswith("a{sv} 7 ") and '"Identity" s "Fabulor"' in lines[6], out
    assert lines[7] == "b true", out
    assert "is not supported" in lines[8], out


@needs_bus
def test_a_state_change_is_announced_once_and_well_typed(tmp_path):
    _, out = _on_private_bus(
        tmp_path, "timeout 2 busctl --user monitor org.mpris.MediaPlayer2.fabulor", delay=1000)
    assert out.count("Member=PropertiesChanged") == 1, out
    assert 'MESSAGE "sa{sv}as"' in out           # not `av`: strict receivers drop that
    assert 'STRING "Playing"' in out


# --- MainWindow._on_media_command ---

class _Player:
    def __init__(self, pause):
        self.pause, self.eof_reached = pause, False
        self.mp3_seek_visual_lock = self._is_vt_file_switch = self.silent = False


class _Config:
    def __init__(self, action):
        self.action = action

    def get_media_skip_action(self):
        return self.action


class _Controls:
    def __init__(self):
        self.updates = []

    def update(self, playing, has_book):
        self.updates.append((playing, has_book))


class _Window:
    _on_media_command = MainWindow._on_media_command
    _is_playing_for_media_controls = MainWindow._is_playing_for_media_controls
    _sync_media_controls = MainWindow._sync_media_controls
    _was_playing = MainWindow._was_playing

    def __init__(self, pause=True, action="skip", book="/b"):
        self.player, self.config, self.current_file = _Player(pause), _Config(action), book
        self.waiting, self.calls, self._media_controls = None, [], _Controls()

    def _current_book_id(self):
        return 1

    def _waiting_state_for(self, book_id):
        return self.waiting

    def toggle_play_pause(self, *, hide_panels=True):
        self.calls.append(("toggle", hide_panels))
        self.player.pause = not self.player.pause

    def handle_forward(self, long_skip=False, *, hide_panels=True):
        self.calls.append(("forward", long_skip, hide_panels))

    def handle_rewind(self, long_skip=False, *, hide_panels=True):
        self.calls.append(("rewind", long_skip, hide_panels))

    def handle_next(self, *, hide_panels=True):
        self.calls.append(("next", hide_panels))

    def handle_prev(self, *, hide_panels=True):
        self.calls.append(("prev", hide_panels))


@pytest.mark.parametrize("command, paused, toggles", [
    ("play_pause", True, True), ("play_pause", False, True),
    ("play", True, True), ("play", False, False),        # already playing: must not pause
    ("pause", False, True), ("pause", True, False),      # already paused: must not play
])
def test_play_and_pause(command, paused, toggles):
    mw = _Window(pause=paused)
    mw._on_media_command(command)
    assert mw.calls == ([("toggle", False)] if toggles else [])
    assert mw._media_controls.updates[-1] == (not mw.player.pause, True)


@pytest.mark.parametrize("command, wanted, toggles", [
    ("play", False, True), ("play", True, False), ("pause", True, True), ("pause", False, False),
])
def test_with_no_sound_output_the_wish_decides(command, wanted, toggles):
    """The book is always paused there: a Play already waiting must not be taken back."""
    mw = _Window(pause=True)
    mw.player.silent, mw._wants_playing = True, wanted
    mw._on_media_command(command)
    assert mw.calls == ([("toggle", False)] if toggles else [])


def test_every_command_is_logged(caplog):
    """So a pause that came from outside can be told from one of Fabulor's own."""
    with caplog.at_level("INFO"):
        _Window(pause=False)._on_media_command("pause")
    assert "[MEDIA] 'pause': playing=True book=True" in caplog.messages


def test_pause_at_the_end_of_a_book_does_not_restart_it():
    mw = _Window(pause=False)
    mw.player.eof_reached = True
    mw._on_media_command("pause")
    assert mw.calls == []


def test_a_book_being_resolved_counts_as_how_it_will_come_back():
    mw = _Window(pause=True)
    mw.waiting = {"playing": True}
    mw._on_media_command("play")
    assert mw.calls == []
    mw._on_media_command("pause")
    assert mw.calls == [("toggle", False)]


@pytest.mark.parametrize("action, following, previous", [
    ("skip", ("forward", False, False), ("rewind", False, False)),
    ("long_skip", ("forward", True, False), ("rewind", True, False)),
    ("chapter", ("next", False), ("prev", False)),
])
def test_next_and_previous_follow_the_setting(action, following, previous):
    mw = _Window(action=action)
    mw._on_media_command("next")
    mw._on_media_command("previous")
    assert mw.calls == [following, previous]


def test_nothing_happens_without_a_book():
    mw = _Window(book="")
    for command in ("play_pause", "play", "pause", "next", "previous"):
        mw._on_media_command(command)
    assert mw.calls == []


def test_a_long_mp3_seek_is_not_announced_as_a_pause():
    mw = _Window(pause=True)
    mw.player.mp3_seek_visual_lock = True
    mw._sync_media_controls()
    assert mw._media_controls.updates == []


@pytest.mark.parametrize("method, args", [
    ("toggle_play_pause", ()), ("handle_rewind", ()), ("handle_forward", ()),
    ("handle_prev", ()), ("handle_next", ()),
])
def test_only_the_buttons_and_keys_close_open_panels(method, args):
    class Panels:
        closed = 0

        def hide_all_panels(self):
            self.closed += 1

    class Hints:
        def get_chapter_hints_mode(self):
            return "Off"

    class Fake:
        player, config = None, Hints()

    mw = Fake()
    mw.panel_manager = Panels()
    getattr(MainWindow, method)(mw, *args, hide_panels=False)
    assert mw.panel_manager.closed == 0
    getattr(MainWindow, method)(mw, *args)
    assert mw.panel_manager.closed == 1


def test_the_setting_defaults_to_skip_and_survives_a_bad_value():
    config = Config()
    assert config.get_media_skip_action() == "skip"
    config.set_media_skip_action("chapter")
    assert config.get_media_skip_action() == "chapter"
    config.set_media_skip_action("nonsense")
    assert config.get_media_skip_action() == "skip"


def test_only_main_py_registers_on_the_bus():
    """A window made by a test must never appear on the desktop's bus."""
    app_source = open(os.path.join(SRC, "fabulor", "app.py")).read()
    assert "self.start_media_controls()" not in app_source
    assert "window.start_media_controls()" in open(os.path.join(SRC, "..", "main.py")).read()
