import json

from PySide6.QtCore import QSettings

class Config:
    """Handles persistent application configuration and user preferences."""
    def __init__(self):
        self.settings = QSettings("Fabulor", "Fabulor") # Org, App

    def _safe_int(self, key, default):
        val = self.settings.value(key, default)
        if isinstance(val, (list, tuple)):
            val = val[0] if val else default
        return int(val)

    def _safe_float(self, key, default):
        val = self.settings.value(key, default)
        if isinstance(val, (list, tuple)):
            val = val[0] if val else default
        return float(val)

    def get_theme(self):
        return self.settings.value("theme", "default")

    def set_theme(self, name):
        self.settings.setValue("theme", name)

    # Panel backdrop, three states (2026-07-28). Widened from a blur on/off boolean.
    #   "transparent"  -> no blur; the theme's own panel_opacity_hover alpha
    #   "frosty"       -> blur;    the theme's own panel_opacity_hover alpha
    #   "opaque"       -> no blur; alpha forced to 1.0, overriding the theme
    # Stored under a NEW key. The old "blur_enabled" boolean is still read once, by
    # get_panel_backdrop's migration branch, so an existing install keeps the look it
    # had (True -> frosty, False -> transparent) instead of silently resetting.
    PANEL_BACKDROP_MODES = ("transparent", "frosty", "opaque")

    def get_panel_backdrop(self):
        v = self.settings.value("panel_backdrop", None)
        if v in self.PANEL_BACKDROP_MODES:
            return v
        # Migrate from the pre-2026-07-28 boolean, once.
        return "frosty" if self.settings.value("blur_enabled", "false") == "true" else "transparent"

    def set_panel_backdrop(self, mode):
        if mode not in self.PANEL_BACKDROP_MODES:
            mode = "transparent"
        self.settings.setValue("panel_backdrop", mode)
        # Keep the legacy key in step so a downgrade (or any reader still on the old
        # accessor) sees something sane rather than a stale value.
        self.settings.setValue("blur_enabled", str(mode == "frosty").lower())

    def get_blur_enabled(self):
        """Should the blur actually RUN. Kept as the predicate for all eleven blur
        call sites, so widening to three states did not touch any of them: only
        'frosty' blurs. 'opaque' deliberately returns False — a fully opaque panel
        hides whatever is behind it, so blurring it is invisible work (the same
        reasoning _panel_hides_everything already uses for the Timeline tab)."""
        return self.get_panel_backdrop() == "frosty"

    def set_blur_enabled(self, enabled):
        """Legacy setter, retained for the Settings toggle's On/Off path. Maps onto
        the three-state key: On -> frosty, Off -> transparent (never opaque, which is
        only reachable from the three-state control)."""
        self.set_panel_backdrop("frosty" if enabled else "transparent")

    def get_panel_alpha_override(self):
        """1.0 when the panel must paint fully opaque, else None to use the theme's
        own panel_opacity_hover. Read by get_settings_stylesheet."""
        return 1.0 if self.get_panel_backdrop() == "opaque" else None

    def get_theme_fade_duration(self):
        return self._safe_int("theme_fade_duration", 750)

    def set_theme_fade_duration(self, ms):
        self.settings.setValue("theme_fade_duration", ms)

    def get_volume(self):
        return self._safe_int("volume", 100)

    def set_volume(self, value):
        self.settings.setValue("volume", value)

    def get_skip_duration(self):
        return self._safe_int("skip_duration", 5)

    def set_skip_duration(self, seconds):
        self.settings.setValue("skip_duration", seconds)

    def get_long_skip_duration(self):
        return self._safe_int("long_skip_duration", 1)

    def set_long_skip_duration(self, minutes):
        self.settings.setValue("long_skip_duration", minutes)

    def get_smart_rewind_wait(self):
        return self._safe_int("smart_rewind_wait", 0)

    def set_smart_rewind_wait(self, minutes):
        self.settings.setValue("smart_rewind_wait", minutes)

    def get_smart_rewind_duration(self):
        return self._safe_int("smart_rewind_duration", 0)

    def set_smart_rewind_duration(self, seconds):
        self.settings.setValue("smart_rewind_duration", seconds)

    def get_speed_increment(self):
        return self._safe_float("speed_increment", 0.05)

    def set_speed_increment(self, value):
        self.settings.setValue("speed_increment", float(value))

    def get_default_speed(self):
        return self._safe_float("default_speed", 1.0)

    def set_default_speed(self, value):
        self.settings.setValue("default_speed", float(value))

    def get_book_speed(self, book_id):
        val = self._get_book_value("speed_", book_id)
        return float(val) if val is not None else None

    def set_book_speed(self, book_id, speed):
        self._set_book_value("speed_", book_id, speed)

    def get_day_start_hour(self):
        return self._safe_int("day_start_hour", 0)

    def set_day_start_hour(self, hour: int):
        self.settings.setValue("day_start_hour", hour)

    def get_default_timeline_view(self) -> str:
        """Returns 'streak' (default) or 'heatmap'."""
        return self.settings.value("default_timeline_view", "streak")

    def set_default_timeline_view(self, value: str) -> None:
        self.settings.setValue("default_timeline_view", value)

    def get_keyboard_marker_style(self) -> str:
        """Returns 'traveling' (default, the animated border marker) or
        'fill_highlight' (the focused control's own background tints toward a
        lighter/desaturated accent instead)."""
        return self.settings.value("keyboard_marker_style", "traveling")

    def set_keyboard_marker_style(self, value: str) -> None:
        self.settings.setValue("keyboard_marker_style", value)

    def get_last_shown_streak(self) -> int | None:
        """The streak value as of the last time the count-up animation
        actually ran (StreakGrid.animate_streak_count). None means it has
        never run — treated as "no prior value" (no pause-then-tick), not as 0,
        so a fresh install doesn't read a 0->N jump as a no-op count straight
        to N (see StreakGrid.animate_streak_count's previous-is-None handling)."""
        value = self.settings.value("last_shown_streak", None)
        return None if value is None else int(value)

    def set_last_shown_streak(self, value: int) -> None:
        self.settings.setValue("last_shown_streak", value)

    def get_streak_grid_cache_date(self):
        """Adjusted date the streak grid cache was last built for, or None."""
        val = self.settings.value("streak_grid_cache_date")
        return val if val else None

    def set_streak_grid_cache_date(self, date_str: str):
        self.settings.setValue("streak_grid_cache_date", date_str)

    def get_last_position(self, book_id):

        """Returns the saved timestamp for a specific file."""
        val = self._get_book_value("pos_", book_id)
        if val is None:
            return 0.0
        try:
            return float(val)
        except (TypeError, ValueError):
            return 0.0


    def set_last_position(self, book_id, pos):
        """Saves the current timestamp for a specific file."""
        self._set_book_value("pos_", book_id, pos)

    def get_kept_position(self, book_id):
        """The place in the book its files got too short for (relink.convert_kept), or None."""
        try:
            kept = json.loads(self._get_book_value("keptpos_", book_id) or "null")
            return {"file": kept["file"], "offset": float(kept["offset"]),
                    "end": float(kept["end"])}
        except (TypeError, ValueError, KeyError):
            return None

    def set_kept_position(self, book_id, kept):
        if kept is not None:
            self._set_book_value("keptpos_", book_id, json.dumps(kept))
        elif self._get_book_value("keptpos_", book_id) is not None:
            self._set_book_value("keptpos_", book_id, "")

    def get_last_book_id(self):
        """The book to restore at launch, or None. Keyed by books.id since 2026-11-18
        (review/Spec_261118_book_identity.md section 5); the old path-valued "last_book"
        key is converted once by migrate_path_keys_to_ids."""
        val = self.settings.value("last_book_id")
        try:
            return int(val) if val not in (None, "") else None
        except (TypeError, ValueError):
            return None

    def set_last_book_id(self, book_id):
        if book_id is None:
            self.settings.remove("last_book_id")
        else:
            self.settings.setValue("last_book_id", int(book_id))

    # --- Per-book keys (2026-11-18) ---------------------------------------------------------
    # Every per-book setting is keyed by books.id ("pos_id_42"), not by the book's folder path,
    # so a folder move or rename (the scanner relinks the row and keeps its id) cannot strand a
    # position, speed or EQ setting on a dead key. A None id means "no book": reads return the
    # caller's default, writes are dropped. See review/Spec_261118_book_identity.md section 5.
    _PATH_KEYED_PREFIXES = (
        "pos_", "speed_", "eq_mode_", "balance_",
        "eq_gain_100_", "eq_gain_300_", "eq_gain_1000_", "eq_gain_3000_", "eq_gain_8000_",
    )

    @staticmethod
    def _book_key(prefix, book_id):
        return None if book_id is None else f"{prefix}id_{int(book_id)}"

    def _get_book_value(self, prefix, book_id):
        key = self._book_key(prefix, book_id)
        return None if key is None else self.settings.value(key)

    def _set_book_value(self, prefix, book_id, value):
        key = self._book_key(prefix, book_id)
        if key is not None:
            self.settings.setValue(key, value)

    def migrate_path_keys_to_ids(self, path_to_id):
        """One-time conversion of the old path-keyed per-book settings to id keys.

        ``path_to_id`` maps every books.path (any flags) to its id. A key whose path has no
        row belongs to no book and is dropped. An id key that already exists wins over the
        old path key (it was written by this build). Before touching anything the settings
        file is copied once to ``<file>.bak-pre-id-keys``: dropping keys can't be undone, and
        an older build checked out later won't read the id keys. Guarded by the
        ``config_keys_by_id`` flag, so it runs once. Returns (converted, dropped) counts.
        """
        if self.settings.value("config_keys_by_id") in (True, "true"):
            return (0, 0)
        import os
        import shutil
        self.settings.sync()
        src = self.settings.fileName()
        backup = src + ".bak-pre-id-keys"
        if os.path.exists(src) and not os.path.exists(backup):
            shutil.copy2(src, backup)

        converted = dropped = 0
        for key in self.settings.allKeys():
            for prefix in self._PATH_KEYED_PREFIXES:
                # The path follows the prefix and is absolute, so the key reads
                # "<prefix>/<path...>" (QSettings splits on "/" into groups). Requiring the
                # "/" keeps unrelated keys like "speed_increment" out.
                if not key.startswith(prefix + "/"):
                    continue
                book_id = path_to_id.get(key[len(prefix):])
                if book_id is not None:
                    new_key = self._book_key(prefix, book_id)
                    if not self.settings.contains(new_key):
                        self.settings.setValue(new_key, self.settings.value(key))
                    converted += 1
                else:
                    dropped += 1
                self.settings.remove(key)
                break

        last = self.settings.value("last_book")
        if last is not None:
            if last and not self.settings.contains("last_book_id") and last in path_to_id:
                self.settings.setValue("last_book_id", path_to_id[last])
            self.settings.remove("last_book")

        self.settings.setValue("config_keys_by_id", True)
        self.settings.sync()
        return (converted, dropped)

    def sync(self):
        self.settings.sync()

    def get_sleep_duration(self):
        """Returns the last set sleep duration in minutes."""
        return self._safe_int("sleep_duration", 30) # Default to 30 minutes

    def set_sleep_duration(self, minutes):
        self.settings.setValue("sleep_duration", minutes)

    def get_sleep_mode(self):
        """Returns the last set sleep mode ('timed', 'end_of_chapter')."""
        return self.settings.value("sleep_mode", "timed")

    def set_sleep_mode(self, mode):
        self.settings.setValue("sleep_mode", mode)

    def get_sleep_fade_duration(self):
        return self._safe_int("sleep_fade_duration", 0)

    def set_sleep_fade_duration(self, seconds):
        self.settings.setValue("sleep_fade_duration", seconds)

    def get_sleep_fade_default_hint_done(self) -> bool:
        """True once a fade default was set by right-click: the fade buttons' "Right-click
        to set as default" tooltip has been learned and stops appearing (Pryme, 2026-12-23)."""
        return self.settings.value("sleep_fade_default_hint_done", "false") == "true"

    def set_sleep_fade_default_hint_done(self, done: bool):
        self.settings.setValue("sleep_fade_default_hint_done", str(done).lower())

    def get_sprint_grace_mode(self):
        """Returns the last set sprint grace mode ('percentage', 'fixed', 'custom', 'none')."""
        return self.settings.value("sprint_grace_mode", "percentage")

    def set_sprint_grace_mode(self, mode):
        self.settings.setValue("sprint_grace_mode", mode)

    def get_sprint_grace_percentage(self):
        return self._safe_int("sprint_grace_percentage", 2)

    def set_sprint_grace_percentage(self, pct):
        self.settings.setValue("sprint_grace_percentage", pct)

    def get_sprint_grace_fixed_s(self):
        return self._safe_int("sprint_grace_fixed_s", 5)

    def set_sprint_grace_fixed_s(self, seconds):
        self.settings.setValue("sprint_grace_fixed_s", seconds)

    def get_sprint_grace_custom_s(self):
        return self._safe_int("sprint_grace_custom_s", 0)

    def set_sprint_grace_custom_s(self, seconds):
        self.settings.setValue("sprint_grace_custom_s", seconds)

    def get_sprint_backward_seek_compensation(self):
        return self.settings.value("sprint_backward_seek_compensation", "true") == "true"

    def set_sprint_backward_seek_compensation(self, enabled):
        self.settings.setValue("sprint_backward_seek_compensation", str(enabled).lower())

    def get_theme_rotation_interval(self):
        return self._safe_int("theme_rotation_interval", 0) # 0 means Off

    def set_theme_rotation_interval(self, minutes):
        self.settings.setValue("theme_rotation_interval", minutes)

    def get_naming_pattern(self):
        return self.settings.value("naming_pattern", "Author - Title")

    def set_naming_pattern(self, pattern):
        self.settings.setValue("naming_pattern", pattern)

    def get_show_remaining_time(self):
        return self.settings.value("show_remaining_time", "true") == "true"

    def set_show_remaining_time(self, enabled):
        self.settings.setValue("show_remaining_time", str(enabled).lower())

    def get_scroll_mode(self):
        return self.settings.value("scroll_mode", "Slow")

    def set_scroll_mode(self, mode):
        self.settings.setValue("scroll_mode", mode)

    def get_hover_fade_mode(self):
        return self.settings.value("hover_fade_mode", "Slow")

    def set_hover_fade_mode(self, mode: str):
        self.settings.setValue("hover_fade_mode", mode)

    def get_chapter_hints_mode(self):
        return self.settings.value("chapter_hints_mode", "Sticky")

    def set_chapter_hints_mode(self, mode):
        self.settings.setValue("chapter_hints_mode", mode)

    def get_chapter_notches_enabled(self):
        return self.settings.value("chapter_notches_enabled", "true") == "true"

    def set_chapter_notches_enabled(self, enabled):
        self.settings.setValue("chapter_notches_enabled", str(enabled).lower())

    def get_chapter_notch_animation_enabled(self):
        return self.settings.value("chapter_notch_animation_enabled", "true") == "true"

    def set_chapter_notch_animation_enabled(self, enabled):
        self.settings.setValue("chapter_notch_animation_enabled", str(enabled).lower())

    def get_undo_duration(self):
        return self._safe_int("undo_duration", 3)

    def set_undo_duration(self, seconds):
        self.settings.setValue("undo_duration", seconds)

    def get_library_sort_key(self):
        return self.settings.value("library_sort_key", "Title")

    def set_library_sort_key(self, key):
        self.settings.setValue("library_sort_key", key)

    def get_library_sort_ascending(self):
        return self.settings.value("library_sort_ascending", "true") == "true"

    def set_library_sort_ascending(self, val):
        self.settings.setValue("library_sort_ascending", str(val).lower())

    def get_library_view_mode(self):
        return self.settings.value("library_view_mode", "3 per row")

    def set_library_view_mode(self, mode):
        self.settings.setValue("library_view_mode", mode)

    def get_cover_memory_mb(self):
        """The limit for covers in memory in MB (ui/cover_memory.py), or None for the automatic
        one. Settings file only: nothing in the app shows or writes it."""
        try:
            return max(0, self._safe_int("cover_memory_mb", 0)) or None
        except (TypeError, ValueError):             # "automatic", or a typo
            return None

    def get_voice_boost_enabled(self):
        return self.settings.value("voice_boost_enabled", "false") == "true"

    def set_voice_boost_enabled(self, enabled):
        self.settings.setValue("voice_boost_enabled", str(enabled).lower())

    def get_norm_enabled(self):
        return self.settings.value("norm_enabled", "false") == "true"

    def set_norm_enabled(self, enabled):
        self.settings.setValue("norm_enabled", str(enabled).lower())

    def get_mono_enabled(self):
        return self.settings.value("mono_enabled", "false") == "true"

    def set_mono_enabled(self, enabled):
        self.settings.setValue("mono_enabled", str(enabled).lower())

    def get_channels_swapped(self):
        return self.settings.value("channels_swapped", "false") == "true"

    def set_channels_swapped(self, enabled):
        self.settings.setValue("channels_swapped", str(enabled).lower())

    def get_balance(self):
        return self._safe_float("balance", 0.0)

    def set_balance(self, value):
        self.settings.setValue("balance", float(value))

    def get_eq_enabled(self):
        return self.settings.value("eq_enabled", "false") == "true"

    def set_eq_enabled(self, enabled):
        self.settings.setValue("eq_enabled", str(enabled).lower())

    def get_eq_gain_100(self):
        return self._safe_float("eq_gain_100", 0.0)

    def set_eq_gain_100(self, value):
        self.settings.setValue("eq_gain_100", float(value))

    def get_eq_gain_300(self):
        return self._safe_float("eq_gain_300", 0.0)

    def set_eq_gain_300(self, value):
        self.settings.setValue("eq_gain_300", float(value))

    def get_eq_gain_1000(self):
        return self._safe_float("eq_gain_1000", 0.0)

    def set_eq_gain_1000(self, value):
        self.settings.setValue("eq_gain_1000", float(value))

    def get_eq_gain_3000(self):
        return self._safe_float("eq_gain_3000", 0.0)

    def set_eq_gain_3000(self, value):
        self.settings.setValue("eq_gain_3000", float(value))

    def get_eq_gain_8000(self):
        return self._safe_float("eq_gain_8000", 0.0)

    def set_eq_gain_8000(self, value):
        self.settings.setValue("eq_gain_8000", float(value))

    # Per-book EQ+balance override (2026-10-02). Three states, NOT a plain on/off mirror of the
    # global toggle — "inherit whatever Settings > Audio currently has" and "force off for this
    # book regardless of global" are genuinely different and both needed:
    #   "global" (default/absent — no row exists at all until a book's mode is ever touched,
    #             same "None means use default" shape as get_book_speed below) — this book plays
    #             with Settings > Audio's current eq_enabled/gains/balance, live; no book-local
    #             values are read at all in this state.
    #   "off"    — this book never gets EQ/balance processing, even if global is On. A real
    #             per-book override, stored and read regardless of global's own state.
    #   "custom" — this book uses its OWN gains/balance (set_book_eq_gain_*/set_book_balance
    #             below), ignoring Settings > Audio entirely.
    def get_book_eq_mode(self, book_id):
        val = self._get_book_value("eq_mode_", book_id)
        return val if val in ("global", "off", "custom") else "global"

    def set_book_eq_mode(self, book_id, mode):
        self._set_book_value("eq_mode_", book_id, mode)

    def get_book_balance(self, book_id):
        val = self._get_book_value("balance_", book_id)
        return float(val) if val is not None else None

    def set_book_balance(self, book_id, value):
        self._set_book_value("balance_", book_id, float(value))

    def get_book_eq_gain_100(self, book_id):
        val = self._get_book_value("eq_gain_100_", book_id)
        return float(val) if val is not None else None

    def set_book_eq_gain_100(self, book_id, value):
        self._set_book_value("eq_gain_100_", book_id, float(value))

    def get_book_eq_gain_300(self, book_id):
        val = self._get_book_value("eq_gain_300_", book_id)
        return float(val) if val is not None else None

    def set_book_eq_gain_300(self, book_id, value):
        self._set_book_value("eq_gain_300_", book_id, float(value))

    def get_book_eq_gain_1000(self, book_id):
        val = self._get_book_value("eq_gain_1000_", book_id)
        return float(val) if val is not None else None

    def set_book_eq_gain_1000(self, book_id, value):
        self._set_book_value("eq_gain_1000_", book_id, float(value))

    def get_book_eq_gain_3000(self, book_id):
        val = self._get_book_value("eq_gain_3000_", book_id)
        return float(val) if val is not None else None

    def set_book_eq_gain_3000(self, book_id, value):
        self._set_book_value("eq_gain_3000_", book_id, float(value))

    def get_book_eq_gain_8000(self, book_id):
        val = self._get_book_value("eq_gain_8000_", book_id)
        return float(val) if val is not None else None

    def set_book_eq_gain_8000(self, book_id, value):
        self._set_book_value("eq_gain_8000_", book_id, float(value))

    def get_chapter_digit_mode(self):
        return self.settings.value("chapter_digit_mode", "by_name")

    def set_chapter_digit_mode(self, mode):
        self.settings.setValue("chapter_digit_mode", mode)

    def get_chapter_digit_autoplay(self):
        return self.settings.value("chapter_digit_autoplay", "true") == "true"

    def set_chapter_digit_autoplay(self, enabled):
        self.settings.setValue("chapter_digit_autoplay", str(enabled).lower())

    def get_cover_art_theme_mode(self) -> str:
        """Returns 'off', 'with_pool', or 'exclusive'."""
        return self.settings.value("cover_art_theme_mode", "off")

    def set_cover_art_theme_mode(self, mode: str):
        self.settings.setValue("cover_art_theme_mode", mode)

    def get_chapter_list_source(self) -> str:
        """Returns 'embedded' or 'cue'."""
        return self.settings.value("chapter_list_source", "embedded")

    def set_chapter_list_source(self, source: str):
        self.settings.setValue("chapter_list_source", source)

    def get_persist_filter_enabled(self) -> bool:
        return self.settings.value("persist_filter_enabled", "true") == "true"

    def set_persist_filter_enabled(self, enabled: bool):
        self.settings.setValue("persist_filter_enabled", str(enabled).lower())

    def get_persist_filter_tag(self) -> bool:
        return self.settings.value("persist_filter_tag", "true") == "true"

    def set_persist_filter_tag(self, enabled: bool):
        self.settings.setValue("persist_filter_tag", str(enabled).lower())

    def get_persist_filter_text(self) -> bool:
        return self.settings.value("persist_filter_text", "true") == "true"

    def set_persist_filter_text(self, enabled: bool):
        self.settings.setValue("persist_filter_text", str(enabled).lower())

    def get_persist_filter_year(self) -> bool:
        return self.settings.value("persist_filter_year", "true") == "true"

    def set_persist_filter_year(self, enabled: bool):
        self.settings.setValue("persist_filter_year", str(enabled).lower())

    def get_sidebar_hotspot_enabled(self) -> bool:
        return self.settings.value("sidebar_hotspot_enabled", "true") == "true"

    def set_sidebar_hotspot_enabled(self, enabled: bool):
        self.settings.setValue("sidebar_hotspot_enabled", str(enabled).lower())

    def get_media_skip_action(self) -> str:
        """What an earbud's (or media key's) Next and Previous do."""
        value = self.settings.value("media_skip_action", "skip")
        return value if value in ("skip", "long_skip", "chapter") else "skip"

    def set_media_skip_action(self, action: str):
        self.settings.setValue("media_skip_action", action)

    def get_stats_accel_scroll(self) -> bool:
        return self.settings.value("stats_accel_scroll", "true") == "true"

    def set_stats_accel_scroll(self, enabled: bool):
        self.settings.setValue("stats_accel_scroll", str(enabled).lower())

    def get_show_tassel(self) -> bool:
        return self.settings.value("show_tassel", "true") == "true"

    def set_show_tassel(self, enabled: bool):
        self.settings.setValue("show_tassel", str(enabled).lower())
