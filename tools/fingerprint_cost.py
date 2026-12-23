"""Time fingerprinting every book folder (folder-watch step 6 measurements, 2026-12-23).

Read-only: lists the locations and stats the files, reads no file content; the database is
opened with mode=ro. Prints one JSON line per run, in the order run (the first run after
dropping caches is the cold one; sorting would hide it). Results:
review/Report_261223_fingerprint_check_cost.md.

    fingerprint_cost.py DB [runs] [--locations a,b] [--variant both|sig|scandir]

sig is today's content_sig path (Path.iterdir, is_file, stat: two stats per file);
scandir gives the same fingerprint with one stat per file.
"""
import hashlib
import json
import os
import sqlite3
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from fabulor.library.scanner import content_sig, is_hidden_name, is_temporary_name, _IMAGE_EXTS  # noqa

AUDIO = {".m4b", ".mp3", ".flac", ".m4a"}


def sig_scandir(folder):
    """The same fingerprint as content_sig, one stat per file via os.scandir."""
    wanted = AUDIO | _IMAGE_EXTS
    entries = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                n = e.name
                if os.path.splitext(n)[1].lower() not in wanted or is_hidden_name(n) \
                        or is_temporary_name(n):
                    continue
                if not e.is_file():
                    continue
                st = e.stat()
                entries.append(b"\0".join((os.fsencode(n), str(st.st_size).encode(),
                                           str(st.st_mtime_ns).encode())))
    except OSError:
        return None
    return hashlib.sha1(b"\n".join(sorted(entries))).hexdigest()


def sig_current(folder):
    try:
        files = [f for f in Path(folder).iterdir() if f.is_file()]
    except OSError:
        return None
    return content_sig(files, AUDIO)


def main():
    db = sys.argv[1]
    runs = int(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else 1
    args = sys.argv[1:]
    variant = args[args.index("--variant") + 1] if "--variant" in args else "both"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    if "--locations" in args:
        locs = args[args.index("--locations") + 1].split(",")
    else:
        locs = [r[0] for r in con.execute("SELECT path FROM scan_locations")]
    stored = dict(con.execute("SELECT path, content_sig FROM books WHERE is_deleted = 0"))
    con.close()
    for run in range(runs):
        for name, fn in (("current", sig_current), ("scandir", sig_scandir)):
            if variant not in ("both", {"current": "sig", "scandir": "scandir"}[name]):
                continue
            t0 = time.perf_counter()
            folders = []
            for loc in locs:
                with os.scandir(loc) as it:
                    folders += [e.path for e in it if e.is_dir() and not is_hidden_name(e.name)]
            t_list = time.perf_counter() - t0
            per, same, diff, unknown, failed, empty = [], 0, [], 0, 0, 0
            for f in folders:
                t = time.perf_counter()
                s = fn(f)
                per.append(time.perf_counter() - t)
                st = stored.get(f)
                if s is None:
                    failed += 1
                elif f not in stored:
                    unknown += 1
                elif st == s:
                    same += 1
                else:
                    diff.append(f)
                if st == "":
                    empty += 1
            total = time.perf_counter() - t0
            per.sort()
            print(json.dumps({
                "run": run, "variant": name, "folders": len(folders),
                "total_s": round(total, 3), "list_roots_s": round(t_list, 3),
                "per_folder_ms": {"p50": round(statistics.median(per) * 1000, 2),
                                  "p95": round(per[int(len(per) * .95)] * 1000, 2),
                                  "max": round(per[-1] * 1000, 2)},
                "same": same, "differs": len(diff), "not_in_db": unknown,
                "unlistable": failed, "stored_empty": empty, "differs_paths": diff[:10]}),
                flush=True)


if __name__ == "__main__":
    main()
