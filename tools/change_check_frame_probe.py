#!/usr/bin/env python
"""Frame gaps during panel slides with and without the change check's passes (round F
item 3, re-run in rounds G and H, 2026-12-24/25). Live, on screen, against a COPY of the real
library database and config, with the real book folders read only.

Run it through tools/change_check_frame_probe.sh, which builds the scratch HOME/XDG folders
(the database, config and covers copied in) and starts this with them. Never run it with the
real HOME: it would play with the real config.

What is measured: a 5 ms QTimer on the main thread records when it fires; a gap between two
firings is a time the main thread was busy (a frame that could not be drawn). Round H: slides
only (switches were clean in round G), blur on (frosty). Each slide opens Stats, stays open,
and closes. Every gap is put in a phase, the busier of its two ends: sliding (a panel slide),
blurring (the blur alone) or still. Per phase: the worst gap, the gap p95, the time spent and
the folders the checker started.

Cells, 30 each, shuffled: stay short (0.3 s after the slide-in, as before) or long (4 s, so
a pass really starts) x check off / off-again (passes off, two batches: their difference is
the normal variation) / on (as the app runs them: start_passes() and its timer, and
view_changed() after each slide-in). Needs the passes connected in the tree
(MainWindow._visible_for_check).

Earlier runs (rounds F and G: switches, theme blocks, a forced cell) are in git history.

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

    from fabulor.app import MainWindow
    mw = MainWindow()
    mw.launch_scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: mw.launch_scans.append(a))
    wait_until(lambda: mw.launch_scans and not mw._launch_scan_active, 60)
    cc = mw.change_check
    # The launch pass and its re-reads finish first, so the cells don't overlap them.
    wait_until(lambda: cc._launch_done and not cc.is_active(), 600)
    if not hasattr(mw, "_visible_for_check"):
        sys.exit("the passes are not connected in this tree; nothing to compare")
    mw.config.set_panel_backdrop("frosty")
    settle(2.0)
    pm = mw.panel_manager
    from PySide6.QtCore import QAbstractAnimation
    running = QAbstractAnimation.State.Running

    # Folder checks, timed on the checker thread.
    checks = []
    real_check = cc.checker._check

    def timed_check(*a, **k):
        checks.append(time.perf_counter())
        return real_check(*a, **k)
    cc.checker._check = timed_check

    # Each tick records the phase: "sliding" (a panel slide), "blurring" (the blur alone),
    # or "still"; and whether a pass is running.
    ticks = []

    def on_tick():
        if pm.is_any_panel_animating():
            phase = "sliding"
        elif mw.blur_animation.state() == running:
            phase = "blurring"
        else:
            phase = "still"
        ticks.append((time.perf_counter(), phase, cc.pass_running()))
    tick = QTimer()
    tick.setInterval(5)
    tick.timeout.connect(on_tick)
    tick.start()
    order = {"sliding": 0, "blurring": 1, "still": 2}

    def phases(t0, t1):
        """Per phase: worst gap, gap p95, seconds spent, folders checked. A gap belongs to
        the busier phase of its two ends (sliding over blurring over still)."""
        ts = [x for x in ticks if t0 <= x[0] <= t1]
        out = {}
        for a, b in zip(ts, ts[1:]):
            ph = min(a[1], b[1], key=order.get)
            out.setdefault(ph, []).append((b[0] - a[0]) * 1000)
        res = {}
        for ph, g in out.items():
            g.sort()
            res[ph] = {"worst_ms": round(g[-1], 1), "p95_ms": round(g[int(0.95 * (len(g) - 1))], 1),
                       "s": round(sum(g) / 1000, 2)}
        # Folders checked in each phase (by the tick just before the check).
        for c in checks:
            if not t0 <= c <= t1:
                continue
            prev = [x for x in ts if x[0] <= c]
            if prev:
                res.setdefault(prev[-1][1], {}).setdefault("checked", 0)
                res[prev[-1][1]]["checked"] = res[prev[-1][1]].get("checked", 0) + 1
        res["pass_share"] = round(sum(1 for x in ts if x[2]) / len(ts), 2) if ts else 0.0
        return res

    def idle():
        return wait_until(lambda: not pm._any_panel_animating()
                          and not mw.library_panel._ui_busy(), 20)

    def set_check(mode):
        """off / off-again: the passes off and nothing of theirs still running. on: as the
        app runs them (start_passes() and its timer; view_changed() after each slide-in)."""
        if mode == "on":
            if not cc._passes_on:
                cc.start_passes()
        else:
            cc._passes_on = False
            cc._pass_timer.stop()
            cc._view_timer.stop()
            cc._view_pending = False
            wait_until(lambda: not cc.pass_running() and not cc.is_active(), 120)

    def slide(stay):
        t0 = time.perf_counter()
        pm._open_stats_flow()
        wait_until(lambda: mw.stats_panel.isVisible() and not pm.is_any_panel_animating(), 5)
        settle(stay)
        pm.hide_all_panels()
        wait_until(lambda: not pm.is_any_panel_visible() and not pm._any_panel_animating(), 6)
        settle(0.3)
        return t0, time.perf_counter()

    stays = {"short": 0.3, "long": 4.0}
    # PROBE_STAYS=long: only the 4 s variant (round J).
    only = os.environ.get("PROBE_STAYS")
    if only:
        stays = {k: v for k, v in stays.items() if k in only.split(",")}
    cells = [(v, ch) for v in stays for ch in ("off", "off-again", "on")]
    schedule = [c for c in cells for _ in range(REPS)]
    rng = random.Random(SEED)
    rng.shuffle(schedule)
    results = {f"{v}|{ch}": [] for v, ch in cells}
    print(f"[probe] {len(schedule)} slides, blur on", flush=True)
    for n, (variant, check) in enumerate(schedule, 1):
        set_check(check)
        idle()
        settle(0.3)
        t0, t1 = slide(stays[variant])
        r = phases(t0, t1)
        r["t"] = round(t0, 3)
        results[f"{variant}|{check}"].append(r)
        if n % 10 == 0:
            print(f"[probe] {n}/{len(schedule)}", flush=True)
        ticks[:] = [x for x in ticks if x[0] > time.perf_counter() - 30]
        checks[:] = [c for c in checks if c > time.perf_counter() - 30]
    set_check("off")
    after = listing(roots)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    with open(OUT, "w") as fh:
        json.dump({"results": results, "library_unchanged": not changed,
                   "changed_files": changed[:20], "reps": REPS, "stays": stays},
                  fh, indent=1)
    print(f"[probe] done; library files unchanged: {not changed}", flush=True)
    mw.close()


def summary(path):
    data = json.load(open(path))
    res = data["results"]
    print(f"library files unchanged: {data.get('library_unchanged')}")
    print(f"{'cell':16} {'phase':9} {'n':>3} {'worst med':>9} {'worst p95':>9} "
          f"{'worst max':>9} {'gap p95 med':>11} {'s med':>6} {'checked':>7}")
    for cell, rs in res.items():
        for ph in ("sliding", "blurring", "still"):
            got = [r[ph] for r in rs if ph in r and "worst_ms" in r[ph]]
            if not got:
                continue
            w = sorted(g["worst_ms"] for g in got)
            p = [g["p95_ms"] for g in got]
            secs = [g["s"] for g in got]
            chk = sum(r.get(ph, {}).get("checked", 0) for r in rs)
            print(f"{cell:16} {ph:9} {len(w):3} {statistics.median(w):9.1f} "
                  f"{w[int(0.95 * (len(w) - 1))]:9.1f} {w[-1]:9.1f} "
                  f"{statistics.median(p):11.1f} {statistics.median(secs):6.2f} {chk:7}")
        print(f"{cell:16} {'pass share':9} {statistics.mean(r['pass_share'] for r in rs):.2f}")
    print()
    print(f"{'stay':6} {'phase':9} {'metric':10} {'off':>6} {'again-off':>9} {'on-off':>7}")
    for stay in data.get("stays", {"short": 0, "long": 0}):
        for ph in ("sliding", "blurring", "still"):
            for metric, key in (("worst med", "worst_ms"), ("gap p95", "p95_ms")):
                med = {}
                for ch in ("off", "off-again", "on"):
                    vals = [r[ph][key] for r in res.get(f"{stay}|{ch}", [])
                            if ph in r and key in r[ph]]
                    med[ch] = statistics.median(vals) if vals else float("nan")
                print(f"{stay:6} {ph:9} {metric:10} {med['off']:6.1f} "
                      f"{med['off-again'] - med['off']:+9.1f} {med['on'] - med['off']:+7.1f}")


if __name__ == "__main__":
    if sys.argv[1] == "--summary":
        summary(sys.argv[2])
    else:
        main()
