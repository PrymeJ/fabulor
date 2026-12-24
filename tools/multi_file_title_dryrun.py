#!/usr/bin/env python
"""Which multi-file books' titles the round G title rule would change (2026-12-24). Read
only: the database is opened read-only, the book folders' tags are only read.

Usage: python tools/multi_file_title_dryrun.py [path/to/library.db]

For every visible multi-file book, the title as a Full scan would set it under the old rule
(the first file's title tag) and under the new one (scanner.multi_file_title), each with the
folder-name fallback the scanner applies. Prints the books whose result differs, with the
title stored now and whether the book is locked (a locked book keeps its stored title)."""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import mutagen  # noqa: E402

from fabulor.library import relink  # noqa: E402
from fabulor.library.scanner import (ScannerWorker, _tag_text, is_book_audio,  # noqa: E402
                                     multi_file_title)


def scanner_title(tag_title, tag_author, folder):
    if tag_title and tag_author:
        return tag_title
    name = folder.name
    folder_title = name.split(" - ", 1)[1] if " - " in name else name
    return tag_title or folder_title


def main():
    db_path = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
        "~/.local/share/fabulor/library.db")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT path, title, title_locked OR author_locked OR narrator_locked "
                        "OR year_locked AS locked FROM books WHERE is_deleted = 0 "
                        "AND is_excluded = 0 AND is_missing = 0 ORDER BY path").fetchall()
    exts = ScannerWorker.AUDIO_EXTS
    multi = changed = no_title_tags = 0
    for r in rows:
        folder = Path(r["path"])
        try:
            audio = sorted([f for f in folder.iterdir() if f.is_file()
                            and is_book_audio(f.name, exts)], key=relink.file_order_key)
        except OSError:
            continue
        if len(audio) < 2:
            continue
        multi += 1
        titles, albums, author = [], [], None
        for i, af in enumerate(audio):
            try:
                m = mutagen.File(af)
            except Exception:
                m = None
            tags = getattr(m, "tags", None) if m is not None else None
            titles.append(_tag_text(tags, ("\xa9nam", "TIT2")) if tags else None)
            albums.append(_tag_text(tags, ("\xa9alb", "TALB")) if tags else None)
            if i == 0 and tags:
                author = _tag_text(tags, ("\xa9ART", "TPE1"))
        if not any(titles):
            no_title_tags += 1
        old = scanner_title(titles[0], author, folder)
        new = scanner_title(multi_file_title(titles, albums), author, folder)
        if old != new:
            changed += 1
            lock = " [locked: keeps its stored title]" if r["locked"] else ""
            print(f"{folder.name}\n    {old!r} -> {new!r}  (stored now: {r['title']!r}){lock}")
    print(f"\n{multi} multi-file books, {changed} titles would change; "
          f"{no_title_tags} have no title tag in any file")


if __name__ == "__main__":
    main()
