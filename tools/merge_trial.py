"""Merge trial for feature/book-identity (review/Report_261225_merge_to_main.md).

Opens a COPY of the library with a given source tree (this branch or main), optionally runs
a Full scan, and snapshots the data before and after. Run it only through merge_trial.sh,
which sets HOME/XDG to a scratch folder holding the copies. The real book folders are read,
never written (the listing before and after is compared).

    python tools/merge_trial.py snapshot DB CONF OUT.json
    python tools/merge_trial.py run SRC_DIR LABEL OUT.json [--full-scan]
    python tools/merge_trial.py diff BEFORE.json AFTER.json
"""
import hashlib
import json
import os
import sqlite3
import sys
import time


def _q(conn, sql):
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []


def _base(p):
    return os.path.basename(p) if p else p


def snapshot(db_path, conf_path):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cols = {r[1] for r in conn.execute("PRAGMA table_info(books)")}
    books = {}
    for r in conn.execute("SELECT * FROM books"):
        d = dict(r)
        books[str(d["id"])] = {
            "path": d["path"], "title": d.get("title"), "author": d.get("author"),
            "narrator": d.get("narrator"), "year": d.get("year"),
            "progress": d.get("progress"), "duration": d.get("duration"),
            "locks": [d.get(f"{f}_locked") for f in ("title", "author", "narrator", "year")],
            "flags": [d.get("is_deleted"), d.get("is_excluded"), d.get("is_missing")],
            "cover": _base(d.get("cover_path")),
            "date_added": d.get("date_added"), "started_at": d.get("started_at"),
            "last_played": d.get("last_played"),
            "tag_notice": d.get("tag_notice") if "tag_notice" in cols else None,
        }
    sessions = {}
    for r in conn.execute("SELECT * FROM listening_sessions"):
        d = dict(r)
        sessions[str(d["id"])] = hashlib.sha1(
            json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:12]
    tags = sorted(f"{r[0]}|{r[1]}|{r[2]}" for r in _q(conn, "SELECT book_id, book_path, tag FROM book_tags"))
    tag_colors = sorted(f"{r[0]}|{r[1]}" for r in _q(conn, "SELECT name, color FROM tags"))
    events = sorted(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}" for r in _q(
        conn, "SELECT book_id, event_type, event_time, source FROM book_events"))
    covers = sorted(f"{r[0]}|{r[1]}|{_base(r[2])}|{r[3]}|{r[4]}|{r[5]}" for r in _q(
        conn, "SELECT book_path, sort_order, file_path, is_locked, is_active, fit_mode FROM book_covers"))
    files = {}
    for r in _q(conn, "SELECT book_path, file_path, duration_ms, title FROM book_files ORDER BY book_path, sort_order"):
        files.setdefault(r[0], []).append(f"{_base(r[1])}|{r[2]}|{r[3]}")
    files = {k: hashlib.sha1("\n".join(v).encode()).hexdigest()[:12] for k, v in files.items()}
    relinks = [list(r) for r in _q(conn, "SELECT book_id, old_path, new_path FROM book_relinks")]
    copies = [list(r) for r in _q(conn, "SELECT new_book_id, old_book_id, reason FROM book_copy_candidates")]
    conn.close()

    conf = {}
    if conf_path and os.path.exists(conf_path):
        # Read through QSettings itself: its INI encoding (path keys as groups, %-escapes)
        # is what the app reads.
        from PySide6.QtCore import QSettings
        qs = QSettings(conf_path, QSettings.Format.IniFormat)
        for key in qs.allKeys():
            if key.startswith(("pos_", "speed_", "eq_", "balance_", "last_book", "config_keys")):
                conf[key] = str(qs.value(key))
    return {"books": books, "sessions": sessions, "tags": tags, "tag_colors": tag_colors,
            "events": events, "covers": covers, "book_files": files, "relinks": relinks,
            "copy_candidates": copies, "config": conf}


def diff(a, b):
    out = []
    ba, bb = a["books"], b["books"]
    out.append(f"books: {len(ba)} -> {len(bb)}; visible "
               f"{sum(1 for x in ba.values() if not any(x['flags'] or [0]))} -> "
               f"{sum(1 for x in bb.values() if not any(x['flags'] or [0]))}")
    for i in sorted(set(ba) - set(bb), key=int):
        out.append(f"  book gone: id {i} {ba[i]['title']!r}")
    for i in sorted(set(bb) - set(ba), key=int):
        out.append(f"  book new: id {i} {bb[i]['title']!r} path={bb[i]['path']}")
    for i in sorted(set(ba) & set(bb), key=int):
        x, y = ba[i], bb[i]
        for k in x:
            if x[k] != y.get(k):
                out.append(f"  id {i} {x['title']!r}: {k} {x[k]!r} -> {y.get(k)!r}")
    for name in ("sessions",):
        sa, sb = a[name], b[name]
        out.append(f"{name}: {len(sa)} -> {len(sb)}; changed rows "
                   f"{sum(1 for k in sa if k in sb and sa[k] != sb[k])}; "
                   f"gone {len(set(sa) - set(sb))}; new {len(set(sb) - set(sa))}")
    for name in ("tags", "tag_colors", "events", "covers", "relinks", "copy_candidates"):
        sa = [json.dumps(x) if not isinstance(x, str) else x for x in a[name]]
        sb = [json.dumps(x) if not isinstance(x, str) else x for x in b[name]]
        gone, new = sorted(set(sa) - set(sb)), sorted(set(sb) - set(sa))
        out.append(f"{name}: {len(sa)} -> {len(sb)}; gone {len(gone)}; new {len(new)}")
        for g in gone[:40]:
            out.append(f"  - {g}")
        for n in new[:40]:
            out.append(f"  + {n}")
    fa, fb = a["book_files"], b["book_files"]
    ch = [k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k)]
    out.append(f"book_files (per book): {len(fa)} -> {len(fb)}; differing {len(ch)}")
    for k in sorted(ch)[:40]:
        out.append(f"  ~ {k}: {fa.get(k)} -> {fb.get(k)}")
    ca, cb = a["config"], b["config"]
    out.append(f"config per-book keys: {len(ca)} -> {len(cb)}")
    for k in sorted(set(ca) | set(cb)):
        if ca.get(k) != cb.get(k):
            out.append(f"  {k}: {ca.get(k)!r} -> {cb.get(k)!r}")
    return out


def guard_deletes(scratch):
    real_remove, real_unlink = os.remove, os.unlink

    def check(path):
        p = os.path.abspath(os.fspath(path))
        if not p.startswith(scratch):
            raise PermissionError(f"trial: refused to delete {p}")

    os.remove = lambda p, *a, **k: (check(p), real_remove(p, *a, **k))[1]
    os.unlink = lambda p, *a, **k: (check(p), real_unlink(p, *a, **k))[1]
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


def run(src, label, out, full_scan):
    scratch = os.environ.get("PROBE_SCRATCH")
    if not scratch or not os.environ.get("HOME", "").startswith(scratch):
        sys.exit("refusing to run: HOME must be inside PROBE_SCRATCH (use merge_trial.sh)")
    sys.path.insert(0, os.path.abspath(src))
    guard_deletes(scratch)
    import locale

    import fabulor
    assert os.path.abspath(fabulor.__file__).startswith(os.path.abspath(src)), fabulor.__file__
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
    assert str(db.db_path).startswith(scratch), db.db_path
    roots = db.get_scan_locations()
    before = listing(roots)

    def wait_until(pred, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(20, loop.quit)
            loop.exec()
            if pred():
                return True
        return pred()

    from fabulor.app import MainWindow
    t0 = time.monotonic()
    mw = MainWindow()
    report = {"label": label, "src": src, "opened": True}
    sc = mw.scanner
    full_running = getattr(sc, "is_full_scan_running", None) or sc.is_running
    # Launch work first: this branch's launch scan and change check; on main, nothing.
    if hasattr(mw, "_launch_scan_active"):
        wait_until(lambda: not mw._launch_scan_active and not sc.is_running(), 600)
        cc = getattr(mw, "change_check", None)
        if cc is not None:
            wait_until(lambda: cc._launch_done and not cc.is_active(), 900)
    wait_until(lambda: False, 2.0)
    report["launch_s"] = round(time.monotonic() - t0, 1)
    report["visible_after_launch"] = db.get_visible_book_count()
    report["current_file"] = mw.current_file
    if full_scan:
        done = []
        sc.finished.connect(lambda n, c: done.append((n, c)))
        t1 = time.monotonic()
        lc = mw.library_controller
        if hasattr(lc, "start_full_scan"):
            lc.start_full_scan()
        else:
            lc._check_library_status(manual=True, force_refresh=True)
        wait_until(lambda: done and not full_running(), 3600)
        cc = getattr(mw, "change_check", None)
        if cc is not None:
            wait_until(lambda: not cc.is_active(), 600)
        wait_until(lambda: False, 3.0)
        report["full_scan"] = {"processed": done[0][0] if done else None,
                               "cancelled": done[0][1] if done else None,
                               "s": round(time.monotonic() - t1, 1)}
    report["visible_after"] = db.get_visible_book_count()
    mw.close()
    wait_until(lambda: False, 1.0)
    after = listing(roots)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    report["library_files_unchanged"] = not changed
    report["changed_files"] = changed[:20]
    with open(out, "w") as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps(report, indent=1), flush=True)
    os._exit(0)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "snapshot":
        snap = snapshot(sys.argv[2], sys.argv[3])
        with open(sys.argv[4], "w") as fh:
            json.dump(snap, fh, indent=0)
    elif cmd == "run":
        run(sys.argv[2], sys.argv[3], sys.argv[4], "--full-scan" in sys.argv)
    elif cmd == "diff":
        a, b = (json.load(open(p)) for p in sys.argv[2:4])
        print("\n".join(diff(a, b)))
