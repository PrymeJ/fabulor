#!/usr/bin/env python
"""Frame gaps during book switches and panel slides, with and without the change check's
passes (round F item 3, 2026-12-24). Live, on screen, against a COPY of the real library
database and config, with the real book folders read only.

Run it through tools/change_check_frame_probe.sh, which builds the scratch HOME/XDG folders
(the database, config and covers copied in) and starts this with them. Never run it with the
real HOME: it would play with the real config.

What is measured: a 5 ms QTimer on the main thread records when it fires; a gap between two
firings is a time the main thread was busy (a frame that could not be drawn). For each action
the longest gap is kept, and the action's gaps' 95th percentile. Actions:

  switch  open the Library, pick a book (the signal a click emits), wait for the Library to
          slide out, the book to load and the flow animation to end, plus 0.5 s.
  slide   open Stats and close it again.

Cells: action x book kind (multi-file, M4B) x cover theme (on, off) x check (off, off-again,
on). "off-again" is a second, independent batch without the check: the difference between
the two batches without it is the normal variation between runs, which the check's
difference is compared with. Cells run interleaved in a shuffled order, so drift over the
run (another program, thermal) falls on every cell alike.

"on": the passes are connected (start_passes), and a pass over every book is started right
before each action, so the action overlaps a running pass: the worst case, not the average.

Safety: book folders are never written. Deletes outside the scratch folder are refused (a
relink deletes the old thumbnail at the path the database holds, which in the copy is the
real cache), the audio output is null, and the script checks that every file under the scan
locations has the same size and time afterwards.
"""
import json
import os
import random
import statistics
import sys
import time

SCRATCH = os.environ.get("PROBE_SCRATCH")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
OUT = sys.argv[1]
REPS = int(os.environ.get("PROBE_REPS", "30"))
SEED = int(os.environ.get("PROBE_SEED", "1224"))


def guard_deletes():
    """No delete outside the scratch folder, from any module."""
    real_remove, real_unlink = os.remove, os.unlink

    def check(path):
        p = os.path.abspath(os.fspath(path))
        if not p.startswith(SCRATCH):
            raise PermissionError(f"probe: refused to delete {p}")

    def remove(path, *a, **k):
        check(path)
        return real_remove(path, *a, **k)

    def unlink(path, *a, **k):
        check(path)
        return real_unlink(path, *a, **k)
    os.remove, os.unlink = remove, unlink
    import pathlib
    real_path_unlink = pathlib.Path.unlink

    def path_unlink(self, missing_ok=False):
        check(self)
        return real_path_unlink(self, missing_ok=missing_ok)
    pathlib.Path.unlink = path_unlink


def listing(roots):
    out = {}
    for root in roots:
        for d, _dirs, files in os.walk(root):
            for f in files:
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                out[p] = (st.st_size, st.st_mtime_ns)
    return out


def main():
    if not SCRATCH or not os.environ.get("HOME", "").startswith(SCRATCH):
        sys.exit("refusing to run: HOME must be inside PROBE_SCRATCH (use the .sh wrapper)")
    guard_deletes()
    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)
    player_mod.MPV = mpv_without_audio

    from fabulor.logger_setup import setup_logging
    setup_logging()
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")
    from fabulor.db import LibraryDB

    db = LibraryDB()
    assert str(db.db_path).startswith(SCRATCH), db.db_path
    roots = db.get_scan_locations()
    before = listing(roots)

    def wait_until(pred, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(10, loop.quit)
            loop.exec()
            if pred():
                return True
        return pred()

    def settle(seconds):
        wait_until(lambda: False, seconds)

    # Books of each kind, from the copy, whose folders exist.
    with db._get_conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT b.id, b.path, (SELECT COUNT(*) FROM book_files f WHERE f.book_path = b.path)"
            " AS nfiles FROM books b WHERE is_deleted = 0 AND is_excluded = 0"
            " AND is_missing = 0")]
    multi, m4b = [], []
    for r in rows:
        if not os.path.isdir(r["path"]):
            continue
        names = os.listdir(r["path"])
        if r["nfiles"] > 1:
            multi.append(r["path"])
        elif any(n.lower().endswith(".m4b") for n in names):
            m4b.append(r["path"])
    rng = random.Random(SEED)
    rng.shuffle(multi)
    rng.shuffle(m4b)
    pools = {"multi": multi[:6], "m4b": m4b[:6]}
    print(f"[probe] {len(rows)} books; multi-file {len(multi)}, m4b {len(m4b)}", flush=True)

    from fabulor.app import MainWindow
    mw = MainWindow()
    mw.launch_scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: mw.launch_scans.append(a))
    wait_until(lambda: mw.launch_scans and not mw._launch_scan_active, 60)
    cc = mw.change_check
    # The launch pass and its re-reads finish first, so the cells don't overlap them.
    wait_until(lambda: cc._launch_done and not cc.is_active(), 600)
    settle(2.0)
    pm, lp = mw.panel_manager, mw.library_panel
    connected = hasattr(mw, "_visible_for_check")

    ticks = []
    tick = QTimer()
    tick.setInterval(5)
    tick.timeout.connect(lambda: ticks.append(time.perf_counter()))
    tick.start()

    def gaps(t0, t1):
        ts = [x for x in ticks if t0 <= x <= t1]
        g = [(b - a) * 1000 for a, b in zip(ts, ts[1:])]
        if not g:
            return 0.0, 0.0
        g.sort()
        return round(g[-1], 1), round(g[int(0.95 * (len(g) - 1))], 1)

    def idle():
        return wait_until(lambda: not pm.is_any_panel_animating() and not lp._ui_busy()
                          and not mw._switch.is_active, 20)

    def set_check(on):
        if on:
            cc._passes_on = False
            cc.start_passes()
        else:
            cc._passes_on = False
            cc._pass_timer.stop()

    def kick_pass():
        """A pass over every book running as the action starts (the worst case)."""
        cc._pass_paths = set()
        cc._pass_timer.stop()
        rows_ = db.get_fingerprint_rows()
        items = cc._make_items(rows_, None)
        cc._pass_paths = {it.path for it in items}
        cc._pass_started = cc._clock()
        cc._pass_scope = "all"
        cc._submit(items)

    def switch(target):
        pm._open_library_flow()
        wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
        settle(0.3)
        if kick:
            kick_pass()
        t0 = time.perf_counter()
        lp.book_selected.emit(target)
        wait_until(lambda: not lp.isVisible(), 5)
        wait_until(lambda: mw.current_file == target and not mw._switch.is_active
                   and not lp._ui_busy(), 15)
        settle(0.5)
        return t0, time.perf_counter()

    def slide():
        if kick:
            kick_pass()
        t0 = time.perf_counter()
        pm._open_stats_flow()
        wait_until(lambda: mw.stats_panel.isVisible() and not pm.is_any_panel_animating(), 5)
        settle(0.3)
        pm.hide_all_panels()
        wait_until(lambda: not pm.is_any_panel_visible() and not pm.is_any_panel_animating(), 5)
        settle(0.3)
        return t0, time.perf_counter()

    cells = [(a, k, th, ch) for a in ("switch", "slide") for k in ("multi", "m4b")
             for th in ("on", "off") for ch in ("off", "off-again", "on")]
    if not connected:
        cells = [c for c in cells if c[3] != "on"]
    schedule = [c for c in cells for _ in range(REPS)]
    rng.shuffle(schedule)
    results = {"|".join(c): [] for c in cells}
    loaded = {k: 0 for k in pools}
    print(f"[probe] {len(schedule)} actions, connected={connected}", flush=True)
    for n, (action, kind, theme, check) in enumerate(schedule, 1):
        # Read by apply_cover_theme at each load; set_cover_art_mode isn't called, since
        # it would restyle the window at once, outside the measured action.
        mw.config.set_cover_art_theme_mode("with_pool" if theme == "on" else "off")
        set_check(check == "on")
        kick = check == "on"
        idle()
        if action == "slide" and kind and mw.current_file not in pools[kind]:
            # The loaded book is of the cell's kind (loading it is not measured).
            loaded[kind] = (loaded[kind] + 1) % len(pools[kind])
            kick, k0 = False, kick
            switch(pools[kind][loaded[kind]])
            kick = k0
            idle()
            settle(0.5)
        if action == "switch":
            loaded[kind] = (loaded[kind] + 1) % len(pools[kind])
            t0, t1 = switch(pools[kind][loaded[kind]])
        else:
            t0, t1 = slide()
        worst, p95 = gaps(t0, t1)
        results["|".join((action, kind, theme, check))].append(
            {"worst_ms": worst, "p95_ms": p95, "t": round(t0, 3)})
        if n % 10 == 0:
            print(f"[probe] {n}/{len(schedule)}", flush=True)
        ticks[:] = [x for x in ticks if x > time.perf_counter() - 30]
    set_check(False)
    after = listing(roots)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    with open(OUT, "w") as fh:
        json.dump({"results": results, "pools": pools, "library_unchanged": not changed,
                   "changed_files": changed[:20], "reps": REPS, "connected": connected},
                  fh, indent=1)
    print(f"[probe] done; library files unchanged: {not changed}", flush=True)
    mw.close()


def summary(path):
    data = json.load(open(path))
    print(f"{'cell':34} {'n':>3} {'worst max':>9} {'worst p95':>9} {'worst med':>9} "
          f"{'gap p95 med':>11}")
    for cell, rs in data["results"].items():
        w = sorted(r["worst_ms"] for r in rs)
        p = sorted(r["p95_ms"] for r in rs)
        if not w:
            continue
        print(f"{cell:34} {len(w):3} {w[-1]:9.1f} {w[int(0.95 * (len(w) - 1))]:9.1f} "
              f"{statistics.median(w):9.1f} {statistics.median(p):11.1f}")


if __name__ == "__main__":
    if sys.argv[1] == "--summary":
        summary(sys.argv[2])
    else:
        main()
