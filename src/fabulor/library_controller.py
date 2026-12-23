import os
import random
import logging
import time
from PySide6.QtCore import QObject, QTimer
from .book_quotes import BOOK_QUOTES

logger = logging.getLogger(__name__)

class LibraryController(QObject):
    """Handles library scanning, folder management, and idle UI states."""
    def __init__(self, db, config, scanner, ui, app, browser):
        super().__init__()
        self.db = db
        self.config = config
        self.scanner = scanner

        # Grouped Interfaces
        self.ui = ui
        self.app = app
        self.browser = browser

        # Guards against a queued progress signal landing after cancel: the
        # scan worker checks its stop flag once per loop iteration but emits
        # progress for the item it just finished at the BOTTOM of that same
        # iteration — so one straggling progress(N, total) for work already
        # done can be queued (cross-thread signal) before the worker's next
        # iteration notices the cancel and returns. That emit has no way to
        # know a cancel happened in between, so it silently overwrote the
        # "Scan cancelled." banner with "Loading library... (N/total)",
        # which then sat there forever since no further emit ever follows.
        self._scan_cancel_requested = False
        # Set by _on_scan_failed (scanner.failed arrives just before finished) and read
        # by _on_scan_finished, so a scan that raised reads as a failure, not a success.
        self._scan_failed = False

    def _on_scan_failed(self, reason):
        logger.warning(f"[SCAN-FAILED] reported to the UI: {reason}")
        self._scan_failed = True

    def _refresh_folder_list(self):
        """Updates the folder list widget with current scan locations."""
        locs = self.db.get_scan_locations()
        self.ui.update_folders(locs)

    def _on_remove_folder_clicked(self):
        """Removes all SELECTED folders (Remove button / Ctrl+click / Space-toggled rows) from
        the database and updates UI."""
        self._remove_folders(self.browser.get_selected_folders())

    def _remove_folder_at_cursor(self):
        """Removes only the CURRENT-ROW folder (Del key on folder_list_widget), regardless of
        selection — deliberately independent of Remove's selection-based path so Del can act
        immediately on whatever path the keyboard cursor is on without requiring the user to
        Space-select it first (reported live 2026-09-05: "it should delete the highlighted path
        without requiring the user to select it with Space first"). Must NOT read or mutate
        selectedItems() — a path could be highlighted while OTHER rows are separately selected,
        and Del should only ever act on the one under the cursor, not on that unrelated
        selection."""
        path = self.browser.get_current_folder()
        if path is None:
            return
        self._remove_folders([path])

    def _remove_folders(self, paths):
        """Shared removal core for both the selection-based Remove button and the cursor-based
        Del key — see the two callers above for why they pass different path lists."""
        if not paths:
            return
        self.scanner.stop()

        current_file = self.app.get_current_file()

        # Determine upfront whether a book unload is needed, before any DB changes.
        # Unload if the current book is inside any removed folder, OR if removing all
        # selected would leave zero folders remaining.
        remaining = [loc for loc in self.db.get_scan_locations() if loc not in paths]
        no_folders_left = len(remaining) == 0
        needs_unload = False
        if current_file:
            for path in paths:
                path_p = path if path.endswith(os.sep) else path + os.sep
                if current_file.startswith(path_p):
                    needs_unload = True
                    break
            if no_folders_left:
                needs_unload = True

        for path in paths:
            self.db.remove_scan_location(path)

        if needs_unload:
            self.app.on_book_removed()

        self._refresh_folder_list()
        self.app.scan_locations_changed()
        self._check_library_status(manual=True)
        self.ui.refresh_panel(force=True)

    def _on_scan_now_clicked(self):
        """Triggers a folder picker and starts scanning."""
        folder = self.browser.pick_folder()
        if folder:
            new_path = os.path.abspath(folder)
            existing = self.db.get_scan_locations()
            
            # Redundancy logic
            is_redundant = False
            for loc in existing:
                loc_p = loc if loc.endswith(os.sep) else loc + os.sep
                new_p = new_path if new_path.endswith(os.sep) else new_path + os.sep
                
                if new_p.startswith(loc_p): 
                    is_redundant = True
                    break
                if loc_p.startswith(new_p):
                    self.db.remove_scan_location(loc)
            
            if not is_redundant:
                self.scanner.stop()
                self.db.add_scan_location(new_path)
                # Re-adding a location should bring back books that were only
                # soft-deleted because the location was removed — without this,
                # a routine scan's known_paths skip leaves them hidden until a
                # manual force rescan (see scanner.py known_paths note).
                self.db.restore_books_under_path(new_path)
                # Resurrection is a synchronous DB write — refresh stats/tags
                # immediately rather than waiting on _on_scan_finished, which
                # may not fire promptly (or at all, if a scan is already running).
                self.app.refresh_stats()
                self.app.refresh_tag_manager()
                self._check_library_status(manual=True)
                self._refresh_folder_list()
                self.app.scan_locations_changed()

    def _on_rescan_clicked(self):
        """Rescans selected paths, or all configured paths if none selected."""
        if not self.db.get_scan_locations():
            return
        selected = self.browser.get_selected_folders()
        state = self.apply_current_state()
        if selected:
            self.handle_background_tasks(state, manual=True, force_refresh=True, locations=selected)
        else:
            self.handle_background_tasks(state, manual=True, force_refresh=True)

    def _on_cancel_scan_clicked(self):
        """Stops the current scan."""
        self._scan_cancel_requested = True
        self.scanner.stop()
        self.ui.set_scan_buttons_enabled(True)
        self.ui.update_status("Scan cancelled.", show_banner=True, show_cancel=False, auto_hide=True)

    def _on_scan_progress(self, current, total):
        """Updates the status banner with scan progress."""
        # A cancel may have already been requested while this progress signal
        # (for work the worker finished just before noticing the cancel) was
        # still queued — see _scan_cancel_requested's own comment. Drop it so
        # "Scan cancelled." isn't silently overwritten with no further update
        # ever following.
        if self._scan_cancel_requested:
            return
        # Logic for banner updates is now handled by the callback which checks visibility
        self.ui.update_status(f"Loading library... ({current}/{total})",
                             show_banner=None, show_cancel=None)

        if current == 1:
            self._check_library_status()

    def _on_scan_finished(self, total, cancelled=False):
        """Finalizes scan and hides banner."""
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _on_scan_finished: "
                     f"ENTRY total={total} cancelled={cancelled}")
        self.ui.set_scan_buttons_enabled(True)
        if self._scan_failed:
            # The scan raised (logged with its traceback by the worker). Whatever it wrote
            # before the failure is committed, so the refreshes below still run.
            self._scan_failed = False
            self.ui.update_status("Scan failed.", show_banner=True, show_cancel=False,
                                  auto_hide=True)
        elif not cancelled:
            # A cancelled scan already has its own banner text ("Scan cancelled.", set by
            # _on_cancel_scan_clicked) — don't overwrite it with a completion-style message.
            # Everything below (teardown/refreshes) still runs regardless: any books upserted
            # before the cancel was noticed are real, committed DB state and should be
            # reflected either way.
            self.ui.update_status(f"Library updated: {total} books.",
                                 show_banner=None, show_cancel=False, auto_hide=True)

        # If a scan flagged the currently-loaded book as either missing OR
        # excluded, it's gone from the library but still open in the player.
        # Unload it and drop to the no-book-selected state. Both flags are
        # independent, legitimate reasons to tear down (see CLAUDE.md's
        # is_missing/is_excluded split):
        #   - is_missing=1: a force rescan found the book's folder gone from disk
        #     (db.mark_books_missing). This is the common case here.
        #   - is_excluded=1: the user trashed the book from the library UI,
        #     possibly while it was the loaded/playing book.
        # Before the 2026-06-27 flag split, missing-detection wrote is_excluded=1,
        # so checking is_excluded alone covered both; it no longer does — a
        # missing book now carries is_missing=1 only. on_book_removed() closes the
        # session (preserving stats), terminates the player, clears UI, and runs
        # apply_current_state itself — so return early to skip the now-moot cover
        # refresh below.
        # Spec 5.1 (Pryme, 2026-12-22): a scan never unloads the loaded book for being
        # MISSING. mpv still has its file open (a deleted file stays readable while open;
        # Pryme's live check on the FUSE NTFS drive), so it plays on until its next file
        # open fails, which runs the failed-open retry. Its cover reload below is skipped.
        # An EXCLUDED loaded book still unloads (the user trashed it).
        current = self.app.get_current_file()
        if current and self.db.is_book_excluded(current):
            self.app.on_book_removed()
            self.ui.refresh_panel(force=True)
            self.app.refresh_tag_manager()
            self.app.refresh_stats()
            self.app.refresh_excluded_books()
            self._refresh_folder_list()
            return

        QTimer.singleShot(0, self.apply_current_state)
        self.ui.refresh_panel(force=True)
        self.app.refresh_tag_manager()
        self.app.refresh_stats()
        self.app.refresh_excluded_books()
        self._refresh_folder_list()

        # Refresh player cover after scan — ensures the active book_covers entry
        # is used, not a stale cache entry from before the scan.
        if current and not self.db.is_book_missing(current):
            self.app.load_cover_art(current)

    def compute_library_state(self):
        """Computes the current logical state of the library."""
        locs = self.db.get_scan_locations()
        has_locations = len(locs) > 0
        has_indexed_books = self.db.get_visible_book_count() > 0
        has_book = bool(self.app.get_current_file())

        # A loaded book keeps the player: flagging the only visible book missing (it plays
        # on, spec 5.1) must not turn the screen into the empty-library prompt.
        if not has_locations or (not has_indexed_books and not has_book):
            mode = "empty"
        elif self.scanner.is_full_scan_running():
            mode = "scanning"
        else:
            mode = "ready"

        return {
            "mode": mode,
            "has_book": has_book,
            "has_locations": has_locations,
            "has_indexed_books": has_indexed_books
        }

    def apply_library_state(self, state):
        """Updates the UI components based on the provided state object."""
        self.ui.set_visible(state["has_book"])

        # Empty-like state covers both "no library folders" and "folders exist but
        # zero indexed audiobooks" — both warrant the scan/quote prompt rather than
        # the no-book carousel (which leads to a Library that has nothing to show).
        # Note: compute_library_state already collapses both into mode == "empty",
        # so the `not has_indexed_books` clause is currently redundant but kept as a
        # guard against future mode-logic changes.
        if state["mode"] == "empty":
            self.ui.set_visible(False)  # empty state never coexists with player chrome
            self.ui.set_library_btn_visible(False)  # nothing to browse — hide Library
            self.ui.hide_carousel()
            self.ui.set_bg_suppressed(True)  # strip theme bg image behind scan prompt/quote
            # Discriminate by has_locations: no paths vs. paths-with-no-books.
            if not state["has_locations"]:
                self.ui.set_prompt_text("No library folders.")
            elif self.scanner.is_full_scan_running():
                self.ui.set_prompt_text("Scanning for audiobooks...")
            else:
                self.ui.set_prompt_text("No audiobooks in the folders added.")
            self.ui.set_quote_rotation(True)
            self._rotate_quote()
            self.ui.update_prompts(True)
            # Clear any stale banner (e.g. "Library updated: N books.") left over
            # from a prior scan when all folders are removed.
            if not state["has_locations"]:
                self.ui.update_status("", show_banner=False, show_cancel=False)
            self.ui.update_metadata(None, show_metadata=False, show_go_to_lib=False)
        else:
            self.ui.set_library_btn_visible(True)  # books indexed — Library is useful
            self.ui.update_prompts(False)
            self.ui.update_quote(None, show_quote=False)
            self.ui.set_quote_rotation(False)

            if not state["has_book"]:
                self.ui.update_metadata(None, show_metadata=False, show_go_to_lib=True)
                # Strip theme bg image before showing the carousel so visual_area is
                # transparent when the stripe stacks under it.
                self.ui.set_bg_suppressed(True)
                # Ambient cover carousel — reshuffled on each no-book entry.
                self.ui.show_carousel()
            else:
                # Leave metadata_label visibility to _load_cover_art (it keeps it
                # hidden; no-cover title/author are painted by the cover placeholder).
                self.ui.update_metadata(None, show_go_to_lib=False)
                self.ui.hide_carousel()
                self.ui.set_bg_suppressed(False)  # restore theme bg image for the loaded book

    def handle_background_tasks(self, state, manual=False, force_refresh=False, locations=None):
        """Triggers scans based on current mode and location status.

        A scan runs ONLY when explicitly requested (manual/force) or when the library
        has no indexed books yet — matching CLAUDE.md's documented contract for
        _check_library_status. It must NOT run on a normal launch of an
        already-indexed library: that path used to start a full scan every launch
        (scanner.start() was outside this predicate — it only gated the banner
        message), whose completion fired _on_scan_finished -> a second
        load_cover_art -> apply_cover_theme that, when it landed inside the book-load
        flow-animation window, froze it (~200-300ms setStyleSheet on the main thread).
        Gating the scan itself removes that entire chain on normal launches (fixed
        2026-07-17). Externally-added book folders now surface on the next manual
        Rescan rather than automatically on the following launch — an accepted trade.
        """
        if state["mode"] != "scanning" and state["has_locations"]:
            if manual or force_refresh or not state["has_indexed_books"]:
                logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} handle_background_tasks: "
                             f"STARTING SCAN manual={manual} force_refresh={force_refresh} "
                             f"has_indexed_books={state.get('has_indexed_books')}")
                if locations is not None:
                    n = len(locations)
                    msg = f"Rescanning {n} folder{'s' if n != 1 else ''}..."
                else:
                    msg = "Rescanning all folders..." if force_refresh else "Library scanning..."
                self.ui.update_status(msg, show_banner=True, show_cancel=True)
                self.ui.set_scan_buttons_enabled(False)
                self._scan_cancel_requested = False
                self._scan_failed = False
                self.scanner.start(force_refresh=force_refresh, locations=locations)

    def apply_current_state(self):
        """Compute and apply library UI state. No background-task/scan side effects.
        Returns the computed state so callers that also need it (e.g. background
        task scheduling) can reuse it without recomputing."""
        state = self.compute_library_state()
        self.apply_library_state(state)
        return state

    def _check_library_status(self, manual=False, force_refresh=False):
        """Main entry point for verifying library health and starting scans."""
        state = self.apply_current_state()
        self.handle_background_tasks(state, manual, force_refresh)

    def _rotate_quote(self):
        """Update metadata label with a random quote when idle.
        Called only from the empty-like branch of apply_library_state, so it applies
        to both sub-cases: no folders configured, and folders with zero audiobooks.
        (The old `if not get_scan_locations()` guard suppressed quotes in the latter.)"""
        text, title, text_size, title_size, color, text_align = random.choice(BOOK_QUOTES)
        styled_quote = (
            f"<div style='font-size: {text_size}px; color: {color}; text-align: {text_align}; width: 100%;'>{text}</div>"
            f"<div style='text-align: right; font-size: {title_size}px; color: #ddd;'><br>{title}</div>"
        )
        self.ui.update_quote(styled_quote, show_quote=True)