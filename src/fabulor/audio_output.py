"""The sound output, looked at from outside mpv: is there one, and how to free mpv from it.

Everything here is Linux (PulseAudio, or PipeWire's stand-in for it) and safe off the main
thread. Nothing here touches mpv. Background: NOTES.md, 2026-12-29 (audio server restarts).
"""
import logging
import os
import shutil
import socket
import stat
import subprocess
import threading
import time

logger = logging.getLogger(__name__)

READY = "ready"            # a real output is listed
NO_OUTPUT = "no output"    # only the dummy one, none, or the audio server doesn't answer
UNKNOWN = "unknown"        # pactl isn't installed

# What the audio server lists while it has no real output. It appears within ~2 ms of
# WirePlumber dying, which is exactly when opening an output hangs mpv.
_DUMMY_SINK = "auto_null"
_PACTL_TIMEOUT_S = 2.0     # pactl hangs too while WirePlumber is frozen: that is "no output"


def check_output():
    """READY, NO_OUTPUT or UNKNOWN. Blocks for up to 2 s: never call it on the main thread."""
    pactl = shutil.which("pactl")
    if pactl is None:
        return UNKNOWN
    try:
        proc = subprocess.run([pactl, "list", "short", "sinks"], capture_output=True, text=True,
                              errors="replace", timeout=_PACTL_TIMEOUT_S,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return NO_OUTPUT
    return READY if proc.returncode == 0 and has_real_sink(proc.stdout) else NO_OUTPUT


def has_real_sink(listing):
    """``listing``: `pactl list short sinks`, one tab-separated sink per line, name second."""
    names = [line.split("\t")[1] for line in listing.splitlines() if line.count("\t") >= 1]
    return any(name != _DUMMY_SINK for name in names)


def cut_pulse_connections():
    """Shut this process's own connections to the PulseAudio socket; returns how many.

    mpv opens its output with no timeout, so while no session manager answers its core stays
    stuck, and every ordinary mpv call blocks behind it (quitting too). Losing the connection
    makes that open fail at once: mpv drops the file and answers again (measured: 0.15 s).
    No other program is affected."""
    cut = 0
    try:
        fds = os.listdir("/proc/self/fd")
    except OSError:
        return 0
    for fd in fds:
        try:
            if not stat.S_ISSOCK(os.fstat(int(fd)).st_mode):
                continue
            sock = socket.socket(fileno=os.dup(int(fd)))
        except OSError:
            continue
        with sock:
            try:
                peer = sock.getpeername()
                if (sock.family == socket.AF_UNIX and isinstance(peer, str)
                        and peer.endswith("/pulse/native")):
                    sock.shutdown(socket.SHUT_RDWR)
                    cut += 1
            except OSError:
                continue
    return cut


class StuckWatch:
    """Frees mpv if it stops answering while it opens an output.

    Player pings mpv from the main thread every 200 ms; mpv's replies call ``replied``. A
    thread of its own cuts the PulseAudio connection when no reply has come for ``LIMIT_S``.
    It covers a main thread that is itself blocked in an mpv call, since then no ping goes
    out and no reply comes. The thread never calls mpv, so it can't touch a closed one."""

    LIMIT_S = 1.5
    _POLL_S = 0.1

    def __init__(self, seconds, alive, cut=cut_pulse_connections):
        self._until = time.monotonic() + seconds
        self._alive = alive                   # () -> False once that mpv has shut down
        self._cut = cut
        self._last_reply = time.monotonic()
        self.cuts = 0
        self._thread = threading.Thread(target=self._run, name="mpv-stuck-watch", daemon=True)
        self._thread.start()

    @property
    def active(self):
        return self._thread.is_alive()

    def replied(self, *_):
        self._last_reply = time.monotonic()

    def _run(self):
        while self._alive():
            now = time.monotonic()
            silent = now - self._last_reply
            if silent > self.LIMIT_S:
                n = self._cut()
                self.cuts += 1
                self._last_reply = now
                logger.warning(f"[AUDIO-RECOVERY] mpv didn't answer for {silent:.1f}s while "
                               f"opening the output: cut {n} own PulseAudio connection(s)")
            elif now >= self._until and silent < 0.5:
                return
            time.sleep(self._POLL_S)
