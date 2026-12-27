"""Watch probe for the folder-watch spec, step 5 (review/Spec_261222_folder_watch.md 5.3).

Watches one or more folders with QFileSystemWatcher, the way the planned watcher would: each
root, plus every folder that appears directly inside a root while the probe runs. Logs every
Qt event with a millisecond timestamp, and lists each root two levels deep every 100 ms,
logging every name that appears or disappears and every size change.

    python tools/watch_probe.py ROOT [ROOT ...] [--seconds N] [--quiet-sizes]

Read-only: it never writes, renames or deletes anything. Output goes to stdout.
"""
import argparse
import os
import signal
import sys
import time

from PySide6.QtCore import QCoreApplication, QFileSystemWatcher, QTimer


def listing(roots):
    """{path: size or 'dir'} for each root's entries and their entries (two levels)."""
    out = {}
    for root in roots:
        try:
            first = list(os.scandir(root))
        except OSError:
            out[root] = "GONE"
            continue
        for e in first:
            try:
                if e.is_dir(follow_symlinks=False):
                    out[e.path] = "dir"
                    for f in os.scandir(e.path):
                        try:
                            out[f.path] = "dir" if f.is_dir(follow_symlinks=False) else f.stat().st_size
                        except OSError:
                            out[f.path] = "?"
                else:
                    out[e.path] = e.stat().st_size
            except OSError:
                out[e.path] = "?"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--quiet-sizes", action="store_true",
                    help="log a growing file's size at most once a second")
    args = ap.parse_args()
    roots = [os.path.abspath(r) for r in args.roots]

    app = QCoreApplication(sys.argv)
    t0 = time.monotonic()

    def log(msg):
        print(f"{(time.monotonic() - t0) * 1000:9.0f} ms  {msg}", flush=True)

    w = QFileSystemWatcher()
    watched = set()

    def watch(path):
        w.removePath(path)
        ok = w.addPath(path)
        watched.add(path)
        log(f"WATCH {'ok' if ok else 'FAILED'} {path}")

    for r in roots:
        watch(r)
    w.directoryChanged.connect(lambda p: log(f"EVENT directoryChanged {p}"))
    w.fileChanged.connect(lambda p: log(f"EVENT fileChanged {p}"))

    state = {"prev": listing(roots), "size_logged": {}}
    log(f"START {len(state['prev'])} entries")

    def poll():
        cur = listing(roots)
        prev = state["prev"]
        for p in sorted(cur.keys() - prev.keys()):
            log(f"APPEAR {p} [{cur[p]}]")
            if cur[p] == "dir" and os.path.dirname(p) in roots and p not in watched:
                watch(p)
        for p in sorted(prev.keys() - cur.keys()):
            log(f"VANISH {p}")
            if p in watched:
                log(f"  (watch still listed by Qt: {p in w.directories()})")
        for p in sorted(cur.keys() & prev.keys()):
            if cur[p] != prev[p]:
                now = time.monotonic()
                last = state["size_logged"].get(p, 0)
                if not args.quiet_sizes or now - last >= 1.0:
                    log(f"SIZE {p} {prev[p]} -> {cur[p]}")
                    state["size_logged"][p] = now
        state["prev"] = cur

    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(100)
    QTimer.singleShot(int(args.seconds * 1000), lambda: (log("STOP"), app.quit()))
    # Ctrl+C stops the probe. Python's default raises KeyboardInterrupt inside whatever slot
    # is running (poll), where Qt prints it and carries on. The 100 ms poll timer is what lets
    # Python run this handler while Qt's loop waits.
    signal.signal(signal.SIGINT, lambda *_: (log("STOP (Ctrl+C)"), app.quit()))
    app.exec()


if __name__ == "__main__":
    main()
