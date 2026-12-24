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

Second run (round G item 4): the cover theme setting is not shuffled with the rest, since
changing it restyles the window and that cost lands on whichever action comes next. The run
is four theme blocks (off, on, on, off), each starting with one unmeasured switch after the
setting changes. Inside a block, actions x book kind (multi-file, M4B) x check are shuffled:

  off, off-again  the passes off, two independent batches: their difference is the normal
                  variation between runs, which the check's difference is compared with.
  on              the passes as the app runs them: start_passes() (the timer), and the
                  panels' view_changed() once a slide-in ends. Whether a pass overlaps an
                  action is left to the app; each action records how much it did.
  forced          as "on", plus a pass over every book started right before the action
                  (unless one is already running): the worst case, kept as its own cell.

This needs the passes connected in the tree (MainWindow._visible_for_check).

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

    if not connected:
        sys.exit("the passes are not connected in this tree; nothing to compare")

    # Each tick records whether a pass is running, so an action's overlap can be read back.
    ticks = []
    tick = QTimer()
    tick.setInterval(5)
    tick.timeout.connect(lambda: ticks.append((time.perf_counter(), bool(cc._pass_paths))))
    tick.start()

    def gaps(t0, t1):
        ts = [x for x in ticks if t0 <= x[0] <= t1]
        g = sorted((b[0] - a[0]) * 1000 for a, b in zip(ts, ts[1:]))
        overlap = sum(1 for x in ts if x[1]) / len(ts) if ts else 0.0
        if not g:
            return 0.0, 0.0, 0.0
        return round(g[-1], 1), round(g[int(0.95 * (len(g) - 1))], 1), round(overlap, 2)

    def idle():
        return wait_until(lambda: not pm.is_any_panel_animating() and not lp._ui_busy()
                          and not mw._switch.is_active, 20)

    def set_check(mode):
        """off / off-again: the passes are off and nothing of theirs is still running.
        on / forced: the passes run as the app runs them; turning them on from off starts
        the timer (PASS_GAP_S), and the panels call view_changed() after a slide-in."""
        if mode in ("on", "forced"):
            if not cc._passes_on:
                cc.start_passes()
        else:
            cc._passes_on = False
            cc._pass_timer.stop()
            wait_until(lambda: not cc._pass_paths and not cc.is_active(), 60)
            cc._pass_paths = set()
            cc._pass_scope = None

    def kick_pass():
        """A pass over every book running as the action starts (the worst case). Not
        started when one is already running (a slide-in's view_changed() may have)."""
        if cc._pass_paths:
            return
        cc._pass_timer.stop()
        rows_ = db.get_fingerprint_rows()
        items = cc._make_items(rows_, None)
        cc._pass_paths = {it.path for it in items}
        cc._pass_started = cc._clock()
        cc._pass_scope = "all"
        cc._submit(items)

    def switch(target, kick=False):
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

    def slide(kick=False):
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

    def next_book(kind):
        loaded[kind] = (loaded[kind] + 1) % len(pools[kind])
        return pools[kind][loaded[kind]]

    # Theme blocks in the order off, on, on, off (drift over the run falls on both settings
    # alike), half the repetitions in each. Inside a block the check cells are shuffled.
    checks = ("off", "off-again", "on", "forced")
    cells = [(a, k, ch) for a in ("switch", "slide") for k in ("multi", "m4b") for ch in checks]
    blocks = ["off", "on", "on", "off"]
    per_block = max(1, REPS // 2)
    results = {f"{a}|{k}|{th}|{ch}": [] for th in ("on", "off") for a, k, ch in cells}
    loaded = {k: 0 for k in pools}
    total = len(blocks) * len(cells) * per_block
    print(f"[probe] {total} actions in {len(blocks)} theme blocks", flush=True)
    n = 0
    for b, theme in enumerate(blocks):
        # Read by apply_cover_theme at each load; then one unmeasured switch, so the
        # restyle the change brings is out of the way before the block's first action.
        mw.config.set_cover_art_theme_mode("with_pool" if theme == "on" else "off")
        set_check("off")
        idle()
        switch(next_book("multi"))
        idle()
        settle(1.0)
        schedule = [c for c in cells for _ in range(per_block)]
        rng.shuffle(schedule)
        for action, kind, check in schedule:
            n += 1
            set_check(check)
            idle()
            if action == "slide" and mw.current_file not in pools[kind]:
                # The loaded book is of the cell's kind (loading it is not measured).
                switch(next_book(kind))
                idle()
                settle(0.5)
            pass_at_start = bool(cc._pass_paths)
            if action == "switch":
                t0, t1 = switch(next_book(kind), kick=check == "forced")
            else:
                t0, t1 = slide(kick=check == "forced")
            worst, p95, overlap = gaps(t0, t1)
            results[f"{action}|{kind}|{theme}|{check}"].append(
                {"worst_ms": worst, "p95_ms": p95, "overlap": overlap,
                 "pass_at_start": pass_at_start, "block": b, "t": round(t0, 3)})
            if n % 10 == 0:
                print(f"[probe] {n}/{total}", flush=True)
            ticks[:] = [x for x in ticks if x[0] > time.perf_counter() - 30]
    set_check("off")
    after = listing(roots)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    with open(OUT, "w") as fh:
        json.dump({"results": results, "pools": pools, "library_unchanged": not changed,
                   "changed_files": changed[:20], "reps": REPS, "blocks": blocks},
                  fh, indent=1)
    print(f"[probe] done; library files unchanged: {not changed}", flush=True)
    mw.close()


def summary(path):
    data = json.load(open(path))
    res = data["results"]
    print(f"library files unchanged: {data.get('library_unchanged')}")
    print(f"{'cell':30} {'n':>3} {'worst med':>9} {'worst p95':>9} {'worst max':>9} "
          f"{'gap p95 med':>11} {'overlap':>7} {'pass@t0':>7}")
    for cell, rs in res.items():
        if not rs:
            continue
        w = sorted(r["worst_ms"] for r in rs)
        p = sorted(r["p95_ms"] for r in rs)
        ov = statistics.mean(r.get("overlap", 0) for r in rs)
        at0 = statistics.mean(1 if r.get("pass_at_start") else 0 for r in rs)
        print(f"{cell:30} {len(w):3} {statistics.median(w):9.1f} "
              f"{w[int(0.95 * (len(w) - 1))]:9.1f} {w[-1]:9.1f} {statistics.median(p):11.1f} "
              f"{ov:7.2f} {at0:7.2f}")
    # Each check cell against "off", next to the off-again difference (the normal variation).
    print()
    print(f"{'action|kind|theme':22} {'metric':10} {'off':>6} {'again-off':>9} "
          f"{'on-off':>7} {'forced-off':>10}")
    groups = sorted({c.rsplit("|", 1)[0] for c in res})
    for g in groups:
        for metric, key in (("worst med", "worst_ms"), ("gap p95", "p95_ms")):
            med = {}
            for ch in ("off", "off-again", "on", "forced"):
                rs = res.get(f"{g}|{ch}", [])
                med[ch] = statistics.median(r[key] for r in rs) if rs else float("nan")
            print(f"{g:22} {metric:10} {med['off']:6.1f} {med['off-again'] - med['off']:+9.1f} "
                  f"{med['on'] - med['off']:+7.1f} {med['forced'] - med['off']:+10.1f}")


if __name__ == "__main__":
    if sys.argv[1] == "--summary":
        summary(sys.argv[2])
    else:
        main()
