import logging
import random
import time
import warnings
from PySide6.QtWidgets import QLabel, QGraphicsOpacityEffect, QComboBox, QWidget
from PySide6.QtCore import Qt, QPropertyAnimation, QTimer, Signal, QObject, QEasingCurve, QRect
from PySide6.QtGui import QFont, QFontMetrics, QColor, QCursor, QPainter
from ..themes import (
    get_base_stylesheet, get_title_bar_stylesheet, get_player_stylesheet,
    get_library_stylesheet, get_settings_stylesheet, get_speed_stylesheet,
    get_sleep_stylesheet, get_sprint_stylesheet, get_sidebar_stylesheet,
    get_stats_stylesheet, get_tags_stylesheet, THEMES
)
from .title_bar import ThemeItem
from ..logger_setup import record_tripwire

logger = logging.getLogger(__name__)

# Spurious-enterEvent guard window (2026-07-20) — see the try/finally block
# around settings_panel.setStyleSheet() in _apply_stylesheets for the full
# mechanism. Sized with real margin over the measured ~8-15ms gap between that
# call completing and the spurious enterEvent/leaveEvent pair firing.
_SPURIOUS_ENTER_GUARD_S = 0.05

def _theme_distance(name_a: str, name_b: str) -> float:
    """
    Perceptual distance between two themes based on bg_main hue, saturation,
    lightness delta, and accent hue. Returns 0.0–1.0 (higher = more different).
    """
    import colorsys

    def hex_to_hsl(hex_color: str):
        hex_color = hex_color.lstrip('#')
        r, g, b = [int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
        h, lum, s = colorsys.rgb_to_hls(r, g, b)
        return h * 360, s, lum

    def hue_dist(h1, h2):
        d = abs(h1 - h2)
        return min(d, 360 - d) / 180.0

    t_a = THEMES.get(name_a, {})
    t_b = THEMES.get(name_b, {})
    bg_a = t_a.get('bg_main', '#1A1A1A')
    bg_b = t_b.get('bg_main', '#1A1A1A')
    acc_a = t_a.get('accent', '#FFFFFF')
    acc_b = t_b.get('accent', '#FFFFFF')

    h_bg_a, s_bg_a, l_bg_a = hex_to_hsl(bg_a)
    h_bg_b, s_bg_b, l_bg_b = hex_to_hsl(bg_b)
    h_acc_a = hex_to_hsl(acc_a)[0]
    h_acc_b = hex_to_hsl(acc_b)[0]

    return (hue_dist(h_bg_a, h_bg_b) * 0.45 +
            abs(s_bg_a - s_bg_b)      * 0.15 +
            abs(l_bg_a - l_bg_b)      * 0.25 +
            hue_dist(h_acc_a, h_acc_b) * 0.15)


_THEME_SWITCH_FADE_MS = 750       # fade duration for non-hover theme switches
_SNAPBACK_FADE_MS     = 200       # fade duration when reverting a hover preview
_PANEL_ANIM_GUARD_MS  = 700       # delay before retrying a theme change mid-panel-animation
_HOVER_DEBOUNCE_MS    = 150        # coalesce rapid hover sweeps into one preview restyle
# Re-check cadence for call_when_theme_settled's settle watch (2026-08-05, corrected
# snapback-timing spec v2 — see review/Design_260805_snapback_timing_v2.md). Same
# value/reasoning as panels.py's _SETTLE_POLL_MS: predicate-driven, not a bare
# `finished` subscription, because QPropertyAnimation.stop() does not reliably emit
# `finished` on this codebase's own documented history.
_THEME_SETTLE_POLL_MS = 16
# Hard ceiling on call_when_theme_settled's wait, past which it force-settles via
# snap_theme_forward() rather than waiting indefinitely. This is a TERMINATION
# GUARANTEE, not a UX tuning constant — it exists solely so a fade that genuinely
# never completes (Qt drops the animation's finished/tick delivery for some reason,
# a future bug reintroduces a stranded _fade_in_flight, etc.) cannot hang a dismiss
# forever. Sized generously above the worst-case OBSERVED normal settle time, not
# tuned by feel: review/Investigation_260804_animation_latency.md measured
# animation-start latency (dominated by _apply_stylesheets) at up to ~810ms live,
# plus the 200ms snapback fade itself = ~1010ms worst-case normal settle. 2000ms is
# roughly double that — far enough above the normal path that it will never
# false-trigger on legitimate slow hardware/contention, but still short enough that
# a genuinely stuck fade doesn't leave a dismiss looking unresponsive for long.
_THEME_SETTLE_TIMEOUT_MS = 2000
# Cursor movement at or below this (Chebyshev distance, px) counts as "unmoved" when
# deciding whether a swatch_box leaveEvent was a real mouse-out or a blur-grab synthetic
# (see _on_themes_tab_left). Sized for sub-pixel/±1px OS-level mouse-reporting jitter,
# which would otherwise read as genuine movement and fire a spurious snapback while the
# user is holding still. Deliberately tiny: a real mouse-out of the swatch box crosses
# far more than 2px, so this cannot swallow one. Do NOT widen without re-checking that a
# slow, deliberate mouse-out still registers.
_MOUSE_JITTER_PX      = 2
# Backstop for a leaveEvent's own boundary-crossing case falling inside the jitter above
# (see review/Design_260803_swatch_leave_jitter_backstop.md — a genuine departure whose
# reported leave position happens to land within _MOUSE_JITTER_PX of the recorded enter,
# not from the cursor failing to move, but from a swatch sitting near swatch_box's own
# edge). Armed only while a hover preview is genuinely applied (see _mark_theme_applied);
# ticks a periodic ABSOLUTE cursor-vs-rect containment check, structurally different from
# both 2026-07-28 failed redesigns (neither compares two time-adjacent samples against
# each other — see the design doc for why that distinction is what makes this safe).
_SWATCH_LEAVE_BACKSTOP_MS = 500


class ThemeComboBox(QComboBox):
    """Custom QComboBox that provides signals for popup visibility events."""
    aboutToShowPopup = Signal()
    aboutToHidePopup = Signal()

    def showPopup(self):
        # Ensure mouse tracking is enabled for the popup view to trigger highlighted signals
        self.view().setMouseTracking(True)
        self.view().viewport().setMouseTracking(True)
        self.aboutToShowPopup.emit()
        super().showPopup()

    def hidePopup(self):
        super().hidePopup()
        self.aboutToHidePopup.emit()

class _CrossfadeBacking(QWidget):
    """Old background image with the new one drawn over it at (1 - opacity): the same mix
    the theme-fade overlay produces around it. See ThemeManager._grab_vol_backing_old."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.old = self.new = None
        self.opacity = 1.0
        self.hide()

    def paintEvent(self, event):
        if self.old is None or self.new is None:
            return
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.old)
        p.setOpacity(1.0 - self.opacity)
        p.drawPixmap(self.rect(), self.new)


class ThemeManager(QObject):
    """Manages theme application, previews, and multi-selection pool."""
    theme_applied = Signal(dict)

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.config = main_window.config
        self._is_hover_active = False
        
        # Load selection pool from config
        saved = self.config.get_theme()
        if "," in saved:
            self.selected_themes = [t.strip() for t in saved.split(",") if t.strip()]
        else:
            self.selected_themes = [saved] if saved else ["The Color Purple"]
            
        # Filter invalid themes and ensure fallback
        self.selected_themes = [t for t in self.selected_themes if t in THEMES]
        if not self.selected_themes:
            self.selected_themes = ["The Color Purple"]

        # Initial selection for this session: pick a random one from the pool
        if len(self.selected_themes) > 1:
            self._current_theme_name = random.choice(self.selected_themes)
        else:
            self._current_theme_name = self.selected_themes[0]

        from collections import deque
        self._recent_themes: deque[str] = deque(maxlen=10)

        self._theme_fade_anim = None
        self.theme_widgets = {} # theme_name -> QPushButton
        self.interval_widgets = {} # minutes -> QPushButton
        self.cover_art_mode_widgets = {} # mode -> QPushButton
        self.pool_container = None # QWidget hidden when exclusive mode is active
        self.cover_pool_btn = None # ThemeItem for cover art entry in the pool first row
        self.swatch_box = None # QWidget — the sole hover-active region; read by _check_swatch_still_hovered
        self._packed_themes_cache = None
        self._packed_themes_limit = None
        # Keyboard-cursor position inside the swatch grid (see swatch_grid_rows,
        # MainWindow._handle_themes_swatch_arrows). None means "not currently navigating
        # the grid" — distinct from (0, 0), which is a real position on the cover-pool row.
        # Cleared on every EXIT from the grid (up/left/tab-away) so re-entering always
        # starts fresh at (0, 0), matching folder_list_widget's own "no memory across
        # exits" behaviour there is no live design call for the grid to remember a
        # mid-list position across a full exit-and-reenter.
        self._kbdnav_swatch_pos: tuple[int, int] | None = None
        # The one ThemeItem currently wearing the synthetic keyboard-hover look (see
        # _set_kbdnav_swatch_hover) — tracked separately from _kbdnav_swatch_pos so the
        # PREVIOUS widget can always be found and un-hovered even after the position has
        # already moved on.
        self._kbdnav_hovered_widget_ref = None
        self._active_display_theme_internal = self._current_theme_name

        # Cover-art derived theme (dict or None)
        self._cover_theme: dict | None = None
        self._cover_theme_active = False  # True when cover theme is currently displayed

        # Rotation Timer
        self._pending_rotation = False
        # True while a rotation waits for a volume mute/unmute transition to end
        # (_rotate_theme); repeated T presses / timer fires in that window coalesce.
        self._rotation_waiting_for_volume = False
        self._pending_clear_cover_theme = False  # set by request_clear_cover_theme while a panel is open
        # Stashed _on_theme_changed call, set only by the _fade_in_flight guard branch
        # (never by the _any_animating branch, which uses _panel_guard_timer instead).
        # Resumed by _on_fade_finished via a full re-call to _on_theme_changed — see
        # that guard branch's comment for why a full re-call (not a direct apply) is
        # required for race safety between the two defer-and-resume mechanisms.
        self._pending_fade_call = None
        self.rotation_timer = QTimer()
        self.rotation_timer.timeout.connect(self._rotate_theme)
        self.set_rotation_interval(self.config.get_theme_rotation_interval())

        # Panel animation guard timer — deduplicated, replaces QTimer.singleShot in _on_theme_changed
        self._panel_guard_timer = QTimer(self)
        self._panel_guard_timer.setSingleShot(True)
        self._panel_guard_timer.setInterval(_PANEL_ANIM_GUARD_MS)

        # Hover-preview debounce: sweeping the cursor across several theme names
        # fires one enterEvent per name crossed. Coalesce them so the (heavy)
        # restyle pipeline runs once, for the name the cursor settles on.
        self._hover_debounce_timer = QTimer(self)
        self._hover_debounce_timer.setSingleShot(True)
        self._hover_debounce_timer.setInterval(_HOVER_DEBOUNCE_MS)
        self._hover_debounce_timer.timeout.connect(self._fire_pending_hover)
        self._pending_hover_theme = None
        self._hover_seen_at = None  # perf_counter of the most recent enterEvent
        # Cursor position at the last genuine swatch ENTER — the anchor for
        # _on_themes_tab_left's secondary "visible but unmoved" check. Written ONLY by
        # _on_theme_hovered; never updated on a leave and never consumed. Both of those
        # variants were tried and both broke (see _on_themes_tab_left's docstring).
        self._last_swatch_pos = None

        # Swatch-leave jitter backstop (2026-08-03) — see _SWATCH_LEAVE_BACKSTOP_MS above
        # and review/Design_260803_swatch_leave_jitter_backstop.md. Armed/disarmed only in
        # _mark_theme_applied (the sole writer of _is_hover_active) on its False<->True
        # transitions — never started/stopped from any other site, so its lifetime is
        # always exactly "a hover preview is genuinely showing," nothing broader.
        self._swatch_leave_backstop_timer = QTimer(self)
        self._swatch_leave_backstop_timer.setInterval(_SWATCH_LEAVE_BACKSTOP_MS)
        self._swatch_leave_backstop_timer.timeout.connect(self._check_swatch_still_hovered)

        self._save_on_fade = False
        self._fade_in_flight = False

        # Settle-watch for call_when_theme_settled (2026-08-05, corrected snapback-
        # timing spec v2 — see review/Design_260805_snapback_timing_v2.md). Mirrors
        # PanelManager.call_when_panels_settled's shape: predicate-driven (re-checks
        # _fade_in_flight every tick), never restarts a running timer (deadline is
        # absolute, not retriggerable), immediate synchronous call when nothing is
        # in flight. `_theme_settled_deadline` tracks when the CURRENT wait must give
        # up and force-settle via snap_theme_forward() — see
        # _on_theme_settled_watch_tick's termination-guarantee branch.
        self._theme_settled_watch_timer = QTimer(self)
        self._theme_settled_watch_timer.setSingleShot(True)
        self._theme_settled_watch_timer.setInterval(_THEME_SETTLE_POLL_MS)
        self._theme_settled_watch_timer.timeout.connect(self._on_theme_settled_watch_tick)
        self._theme_settled_watch_armed = False
        self._theme_settled_waiters: list = []
        self._theme_settled_deadline = None

        # SELECTION MARKER (2026-07-28). True only for the duration of a deliberate
        # user selection's _on_theme_changed call. A snapback is indistinguishable from
        # a click by (user_initiated, hover) alone — both are (True, False) — so the
        # three selection sites mark themselves rather than the guard inferring it.
        # Read by _on_theme_changed to let a selection INTERRUPT an in-flight fade
        # instead of stashing behind it: live-measured, ten consecutive right-clicks
        # each applied ~340ms late against the previous click's theme, which reads
        # exactly as "my clicks are missing".
        self._selection_in_progress = False

        # SNAPBACK MARKER (2026-08-05, corrected snapback-timing spec v2 — see
        # review/Design_260805_snapback_timing_v2.md). Same shape as
        # _selection_in_progress above: a snapback (_on_theme_unhovered's
        # _on_theme_changed call) is a hover=False call and is not otherwise
        # distinguishable from an ordinary rotation/idle-timer change, so hovering
        # out while the ORIGINAL preview's own fade was still running (up to the
        # user's configured hover-fade duration, as long as 1500ms) would get
        # STASHED behind that fade instead of cutting it short immediately — a
        # dismiss (Esc/gutter-click) triggered during that window could then close
        # before the theme had actually reverted. Marked only for the duration of
        # _on_theme_unhovered()'s own _on_theme_changed call, so only a GENUINE
        # hover-out interrupts — an ordinary rotation/idle-timer theme change must
        # still stash exactly as before.
        self._snapback_in_progress = False



        # perf_counter() timestamp bracketing the most recent _apply_stylesheets()
        # call — stamped at BOTH entry and exit of that method (not just exit; a
        # 2026-07-19 live bug showed exit-only stamping leaves a restyle
        # IN PROGRESS invisible to any reader, since the previous call's stale
        # exit stamp is all that's available until the current call finishes).
        # Read (never written here) by ui/transport_bar_blur.py's refresh_dirty()
        # to skip a tick while Qt's post-restyle repaint/repolish backlog is still
        # likely mid-flight OR still settling — main_window.grab() forces that
        # backlog to resolve synchronously if called too soon after, measured
        # live at 250-350ms per occurrence (vs. a normal 5-10ms grab). This is a
        # pure observation point: nothing here changes when/how often
        # _apply_stylesheets itself runs.
        self._last_apply_stylesheets_at = None

        # Deferred invisible-surface restyle batch (see _schedule_deferred_restyle /
        # plans/going-forward-on-this-twinkly-corbato.md). _pending is the coalescing
        # flag; _theme is the last-write-wins theme to apply when the batch runs.
        self._deferred_restyle_pending = False
        # Settings/speed/sleep sheet a HIDDEN panel missed while _apply_stylesheets
        # skipped it — applied by apply_pending_panel_sheet() before that panel is
        # next shown. See that method for why flush_deferred_restyle cannot cover it.
        self._pending_panel_sheet = None
        self._deferred_restyle_theme = None

    def get_displayed_theme(self):
        """Live-computed answer to 'what theme should be shown right now', re-derived
        from scratch on every call. Returns a raw theme name (str) or a cover-derived
        theme (dict) — same return shape get_active_theme() has always returned.

        No stored hover-active flag is read or written here. The three facts below are
        read fresh from Qt/the OS on every call; if any is false, there is no live
        preview and the answer is simply the real active theme (or the live cover
        theme, if one is active) — there is no 'stuck' state to reach, because there
        is no state.

        STEP 1 OF MIGRATION (see review/Design_260804_hover_state_computed_read_path.md):
        this method is currently UNUSED. It exists to be verified against the existing
        stored-state behavior via a shadow/log-only check (step 2) before anything is
        redirected to depend on it. Do not wire this into get_active_theme()/
        get_current_theme() or any other call site until that verification step has
        landed and been observed across real usage.
        """
        settings_panel = getattr(self.main_window, 'settings_panel', None)
        tabs = getattr(self.main_window, 'tabs', None)
        swatch_box = getattr(self, 'swatch_box', None)

        if (settings_panel is not None and settings_panel.isVisible()
                and tabs is not None and tabs.currentIndex() == 0
                and swatch_box is not None and swatch_box.isVisible()):
            local = swatch_box.mapFromGlobal(QCursor.pos())
            if swatch_box.rect().contains(local):
                target = swatch_box.childAt(local)
                if isinstance(target, ThemeItem):
                    if target is self.cover_pool_btn:
                        if self._cover_theme_active and self._cover_theme is not None:
                            return self._cover_theme
                        # cover-pool entry hovered but no cover theme exists -- falls
                        # through to the real active theme below, same as today's
                        # _on_cover_pool_btn_hovered early-return when _cover_theme is None
                    else:
                        return target.theme_name

        if self._cover_theme_active and self._cover_theme is not None:
            return self._cover_theme
        return self._current_theme_name

    def get_committed_theme(self):
        """The theme committed by a deliberate right-click / rotation / future
        Enter-equivalent — NEVER touched by hover. Distinct from
        get_displayed_theme()/get_active_theme()/get_current_theme(), which
        are hover-INCLUSIVE (they answer "what is genuinely painted right
        now," live preview included) — this answers "what did the user
        actually choose," full stop.

        Added 2026-08-04 (write-path confinement fix — see
        review/Design_260804_write_path_confinement.md) after live testing
        found several consumers (Library's view-mode/search/refresh paths,
        Speed/Sleep's preset-ramp color functions, the Excluded Books popup)
        calling get_current_theme() directly from ordinary UI events that
        have nothing to do with a theme change — panels that are invisible
        during any hover (Settings and Library/Speed/Sleep/Stats/Tags are
        mutually exclusive; see CLAUDE.md) were baking a live-hover value
        into their own cached state anyway, with nothing to ever correct it
        except an unrelated later theme-apply cycle. The fix is not to catch
        and correct that after the fact — it is for these consumers to never
        be able to observe a hover in the first place.

        CORRECTED (2026-08-05, live-reported by Pryme: cover-art theme modes
        blocking/mistiming Esc/gutter-dismiss). This method used to return
        `self._current_theme_name` unconditionally — correct for the plain
        no-cover-art case, but WRONG whenever cover-art theme mode is active:
        `_on_theme_unhovered()` (this class, ~line 2489) targets
        `self._cover_theme` — a dict, not `_current_theme_name` — whenever
        `self._cover_theme_active` is True, exactly mirroring
        `get_displayed_theme()`'s own existing `_cover_theme_active` check a
        few lines above this method. `_current_theme_name` bare is correct
        ONLY in the non-cover-art case; it is still, and always was, never
        touched by hover in EITHER case (confirmed by direct trace of every
        write site: theme_manager.py:__init__, _do_rotate,
        toggle_theme_selection, _on_theme_right_clicked, apply_cover_theme's
        `_cover_theme`/`_cover_theme_active` writes — all deliberate commit
        actions, never a hover path). Returning the bare string while cover-art
        mode was active meant ThemeManager.call_when_theme_settled's own
        settled-predicate (`_active_display_theme_internal ==
        get_committed_theme()`) compared a dict against a string and could
        never see a genuine settle via that path — live-confirmed to only
        "work" by accident, via a DIFFERENT, older no-op guard in
        `_on_theme_changed` coincidentally matching first; without that
        accidental match, the dismiss would silently fall through to
        `call_when_theme_settled`'s 2000ms termination-guarantee timeout
        instead of closing promptly.

        `_mark_theme_applied`'s own docstring confirms it is the SOLE writer
        of `_active_display_theme_internal`/`_is_hover_active` and never
        touches either `_current_theme_name` or the cover-theme fields — this
        method still adds no new state, it only resolves to the SAME value
        `_on_theme_unhovered()` itself targets, in both modes.

        Consequence for callers, named explicitly rather than left implicit:
        all five current call sites (`library.py` x2, `sleep_timer.py`,
        `speed_controls.py`, `app.py`'s `_reload_excluded_books`) route this
        return value straight into `themes._resolve_theme()` before doing
        anything else with it, and that function already has an explicit
        `isinstance(theme_name, dict)` branch (it must — `get_displayed_theme()`
        already returns cover-theme dicts whenever a hover happens to be live
        in cover-art mode) — confirmed by direct read of every site, not
        assumed, before this change was made. None of them break."""
        if self._cover_theme_active and self._cover_theme is not None:
            return self._cover_theme
        return self._current_theme_name

    def get_current_theme(self) -> dict:
        """Resolved-dict form of the currently displayed theme. Hover-safe by
        construction (2026-08-03, confinement-gap fix) — resolves through
        get_active_theme() rather than reading _active_display_theme_internal
        directly, so it can never return a hover-preview-only theme to a
        caller outside theme_manager.py. Previously read the raw internal
        field with no hover check at all, which let a hover preview's theme
        leak into Library/Sleep/Speed/the panel-backdrop frost/the Excluded
        Books popup/the Speed shimmer whenever _is_hover_active got stuck True
        (a hover completes, then the swatch's leaveEvent fires while hidden by
        a panel transition and is classified as a blur-grab synthetic rather
        than a genuine mouse-out, so _on_theme_unhovered() never runs to
        correct it). See review/Investigation_260803_settings_open_hover_
        preview_inconsistency.md and the design doc that followed it. Every
        call site keeps its existing `.get(...)`-style access unchanged — this
        return type/contract (a fully resolved dict) is unchanged, only the
        input to _resolve_theme is now hover-safe."""
        from ..themes import _resolve_theme
        return _resolve_theme(self.get_active_theme())

    def get_active_theme(self):
        """Sole sanctioned way for code outside theme_manager.py to read the
        current theme. Hover-safe by construction — NEVER returns a
        hover-preview-only value to an external caller unless a preview is
        genuinely showing on screen right now, in which case it correctly
        returns that (see get_displayed_theme()'s docstring: this is the
        deliberate, intended behavior change of the 2026-08-04 redesign, not
        a regression of the older hover-concealment contract). Return type
        matches get_displayed_theme()'s: a str theme name, or a dict
        (a cover-derived theme) when a cover theme is active.

        REDIRECTED (2026-08-04, step 4 of the migration — see
        review/Design_260804_hover_state_computed_read_path.md §6/§9/§10):
        previously resolved against stored fields (_is_hover_active /
        _active_display_theme_internal), which could go stale whenever a
        swatch leaveEvent was misclassified (see the design doc's Context
        section for the three distinct misclassification mechanisms found
        the same night this redesign was scoped). Now delegates directly to
        get_displayed_theme(), which re-derives the answer from live Qt/OS
        state on every call instead of trusting stored bookkeeping — there is
        no stale value to reach, because there is no stored state to read.

        Migration history: added 2026-07-20 (theme-bleed audit, Mechanism A /
        Pass 1) to close the one confirmed cross-file read of the old
        (pre-rename) bare _active_display_theme field (app.py's
        _set_bg_suppressed), which read it directly with no hover check at
        all. See review/Review_260720_theme_reach.md. Verified via a
        shadow/log-only comparison (step 2, now removed) across multiple real
        sessions — every disagreement between the old stored-state path and
        this live-computed one traced to one of five understood mechanisms
        (see the design doc §7-§7e), none of them a defect in this method;
        no sixth mechanism ever appeared despite substantial call volume
        (a temporary resting-hover probe, also now removed, pushed this past
        400+ calls in a single session with zero unexplained disagreements)."""
        return self.get_displayed_theme()
    
    def initialize_fade_overlay(self):
        self._fade_overlay = QLabel(self.main_window)
        self._fade_overlay.setObjectName("theme_fade_overlay")
        self._fade_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._fade_overlay.hide()

        self._fade_effect = QGraphicsOpacityEffect(self._fade_overlay)
        self._fade_overlay.setGraphicsEffect(self._fade_effect)

        self._fade_anim = QPropertyAnimation(self._fade_effect, b"opacity", self._fade_overlay)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._on_fade_finished)
        # The vol_stack backing (see _grab_vol_backing_old) follows the overlay frame by frame
        # and goes away with it, however the fade ends (stop() emits stateChanged, not
        # finished).
        self._vol_backing = None
        self._fade_anim.valueChanged.connect(self._update_vol_backing)
        self._fade_anim.stateChanged.connect(
            lambda new, _old: new != QPropertyAnimation.State.Running
            and self._hide_vol_backing())

    def abort_theme_fade(self):
        if hasattr(self, '_fade_anim') and self._fade_anim.state() == QPropertyAnimation.Running:
            self._fade_anim.stop()
            self._fade_overlay.hide()
            self._fade_effect.setOpacity(0.0)
        self._unfreeze_fade_labels()
        if hasattr(self, '_slider_anims'):
            for anims in self._slider_anims.values():
                for anim in anims.values():
                    if anim.state() == QPropertyAnimation.Running:
                        anim.stop()

    def _on_fade_finished(self):
        # TEMP VERIFICATION LOGGING (2026-07-20): this method previously had ZERO
        # logging of its own, which is why the no-op-guard-masks-stashed-apply
        # investigation (review/Investigation_260720_noop_guard_masks_stashed_apply.md)
        # could not confirm whether THIS is the drain path that hits the guard.
        # Remove once confirmed.
        logger.warning(
            f"[FADE-FINISHED-TRACE] _on_fade_finished ENTRY "
            f"_pending_fade_call={getattr(self, '_pending_fade_call', None)!r} "
            f"_active_display_theme_internal={getattr(self, '_active_display_theme_internal', None)!r} "
            f"_is_hover_active={getattr(self, '_is_hover_active', None)!r}"
        )
        self._fade_in_flight = False
        self._fade_overlay.hide()
        self._unfreeze_fade_labels()
        if self._save_on_fade:
            self._cached_theme_pixmap = self.main_window.grab()
        # Mirror the flow animation's own finished->_run_deferred_restyle wiring
        # (app.py) for the fade: a deferred restyle held back ONLY by
        # _fade_in_flight (no flow animation running at all) must be re-checked
        # here, or it stays pending forever. See _run_deferred_restyle's docstring.
        self._run_deferred_restyle()
        # Resume a theme-change call that arrived while this fade was still running
        # (_on_theme_changed's _fade_running guard branch). A FULL re-call, not a
        # direct apply — _on_theme_changed re-checks _any_animating fresh, so if a
        # panel animation started in the meantime, it correctly re-defers into the
        # panel_guard_timer branch instead of applying here. See the race-safety
        # note on that guard block for why this matters.
        if self._pending_fade_call is not None:
            pending = self._pending_fade_call
            self._pending_fade_call = None
            # Hover-preview confinement (2026-07-21, see CLAUDE.md "Hover-preview theme
            # application must never reach _schedule_deferred_restyle or any panel-level
            # stylesheet"): a stashed call whose hover flag is True is an abandoned
            # preview, not a genuine selection — by the time this drain runs the user
            # has moved on (cursor elsewhere, panel dismissed), so there is no correct
            # later moment to apply it. Discard rather than replay. pending[3] is hover
            # (the 6-tuple is theme_name, save, fade_ms, hover, user_initiated,
            # bypass_panel_open_guard — widened 2026-07-22 so a stashed snapback's
            # bypass_panel_open_guard=True survives to replay; see the CLAUDE.md rule on
            # this stash for why omitting it stranded snapbacks behind the panel-guard timer).
            if pending[3]:
                logger.warning(
                    f"[FADE-FINISHED-TRACE] _on_fade_finished DISCARDING hover-flagged "
                    f"pending_fade_call={pending!r} (confinement — not replayed)"
                )
            # REMOVED 2026-07-28: a "superseded snapback" discard used to sit here
            # (048ae3a), gated on `self._is_hover_active and self._pending_hover_theme
            # is None`. It was WRONG and is reverted — do not reintroduce any
            # hover-state-based discard at this site.
            #
            # Why it was wrong: _is_hover_active does NOT mean "a hover is live now" —
            # it means "the last APPLIED theme was a preview" (sole writer,
            # _mark_theme_applied). After a GENUINE mouse-out it stays True, because
            # only an apply clears it and a discarded snapback never applies. So the
            # guard read a real leave as "a preview is showing, protect it" and ate the
            # legitimate snapback, stranding the UI on a preview. Live-confirmed 3x
            # (2026-07-28, 00:27:54 / 00:28:02 / 00:28:07), each with `leaveEvent
            # vis=True` — a real mouse-out — followed by the correct snapback being
            # discarded ~5ms later.
            #
            # The 775ms flash-then-revert it was trying to fix is now handled
            # structurally instead, at the interrupt site in _on_theme_changed: the
            # stash is cleared when a newer call claims the fade slot, keying on
            # supersession as a fact rather than inferring it from hover state here.
            else:
                logger.warning(
                    f"[FADE-FINISHED-TRACE] _on_fade_finished DRAINING pending_fade_call={pending!r} "
                    f"— about to re-call _on_theme_changed; watch for its own [BLEED-TRACE] entry line "
                    f"and whether it EARLY-RETURNs via the no-op guard"
                )
                self._on_theme_changed(*pending)
        else:
            logger.warning("[FADE-FINISHED-TRACE] _on_fade_finished: nothing pending, no drain")

    def snap_theme_forward(self):
        if not hasattr(self, '_fade_anim'):
            return
        if self._fade_anim.state() == QPropertyAnimation.Running:
            self._fade_anim.stop()
        # Clear _fade_in_flight UNCONDITIONALLY, right after the stop above —
        # NOT only inside the `_pending_fade_call is not None` drain branch below.
        # QPropertyAnimation.stop() does NOT emit `finished`, so _on_fade_finished
        # (the only other clearer) never runs for a fade stopped here; if we left
        # the flag set whenever there was nothing to drain, it would strand True
        # with no live fade — and the NEXT non-bypass _on_theme_changed (e.g. a T-key
        # rotation) would hit the _fade_running guard, stash itself into
        # _pending_fade_call, and orphan there forever with no fade to drain it.
        # That is exactly the "T does nothing" bug found live 2026-07-21: the
        # settings-close snap-back (_on_theme_unhovered) starts a real 750ms fade
        # via the themes-tab-visible path, this method immediately stops it, and
        # with no pending call the old in-branch-only clear left _fade_in_flight
        # stranded. The stop guarantees no fade is running past this point, so the
        # flag MUST be False regardless of whether a drain happened. Mirrors
        # complete_main_fade, which also clears the flag before/independently of its
        # own stop. See NOTES.md, 2026-07-21.
        self._fade_in_flight = False
        # Drain any stash left by _on_theme_changed's _fade_running guard branch
        # (e.g. an unhover snapback that arrived while THIS fade was still
        # running) via a FULL re-call to _on_theme_changed(*pending) — mirroring
        # complete_main_fade's own drain exactly — rather than a hand-rolled
        # partial apply. history: the first version of this fix (2026-07-20)
        # manually set _active_display_theme_internal/_is_hover_active and called
        # _apply_stylesheets directly, discarding fade_ms/save/user_initiated,
        # specifically to get an INSTANT apply with no new animation left running
        # past this method's return. That was only half the fix: _on_theme_changed
        # ALSO schedules the deferred invisible-surface batch (_schedule_deferred_
        # restyle, theme_manager.py ~line 667, which drives library_panel/
        # stats_panel/tags_panel/book_detail_panel's own restyle, the theme_applied
        # signal, and _refresh_panel_visuals -> sleep/speed panels' per-button
        # colors) — the hand-rolled apply skipped that call entirely, so a theme
        # settled via THIS drain path never propagated to those surfaces. Confirmed
        # live (2026-07-20, same session): a Rose Code selection resolved via this
        # drain left Stats/Tags/Library/Sleep's preset buttons showing the PREVIOUS
        # theme indefinitely — not a hover-preview bleed, a plain stale-theme bug,
        # reproducible on pre-blur code too. See
        # review/Investigation_260720_snap_drain_deferred_gap.md for the full trace.
        #
        # Forcing fade_ms=0 gets back the same "instant, no new animation" behavior
        # the original fix needed (theme_manager.py's fade_ms==0 branch applies
        # _apply_stylesheets synchronously, no _fade_anim.start()) while ALSO
        # reaching the shared _schedule_deferred_restyle call that every branch of
        # _on_theme_changed falls through to afterward — one correct call instead
        # of two partial ones. save/user_initiated are NOT reused from the stash
        # (matching the original fix's own reasoning: this is a forced instant
        # settle, not a replay of the original animated intent) — save=False (no
        # cache-pixmap side effect wanted here) and user_initiated=True (the safe
        # default; this drain doesn't need the auto-rotation/themes-tab special
        # case, which only ever narrows fade_ms, already 0 here).
        #
        # (_fade_in_flight is already cleared unconditionally above — the
        # _on_theme_changed(*pending) re-call below therefore won't re-hit the
        # _fade_running guard and re-stash itself. This is required for the drain
        # to work: this method runs immediately after _on_theme_unhovered(), in the
        # same call stack with no intervening event-loop turn, so without the clear
        # above _fade_in_flight would still be True here.)
        #
        # This closes the settings-panel-dismiss theme-bleed race: _close_settings_flow
        # (panels.py) calls _on_theme_unhovered() then this method, synchronously,
        # before starting the panel slide-out/blur-reduction animations. The FAST-
        # pass surfaces (main_window/content_container/sidebar/settings/speed/sleep
        # panel-level QSS) still apply synchronously here, before
        # _schedule_deferred_restyle is even reached — the panel-dismiss/blur-grab
        # constraint from the original fix is unaffected; only the deferred batch,
        # which was never part of that constraint, is now correctly scheduled too.
        if self._pending_fade_call is not None:
            pending = self._pending_fade_call
            self._pending_fade_call = None
            pending_theme_name, _save, _fade_ms, pending_hover, _user_initiated, pending_bypass = pending
            # Hover-preview confinement (2026-07-21, see CLAUDE.md "Hover-preview theme
            # application must never reach _schedule_deferred_restyle or any panel-level
            # stylesheet"): a stashed call whose hover flag is True is an abandoned
            # preview (e.g. the cursor merely transited a swatch on its way to
            # dismissing the panel) — discard rather than replay it. Confirmed live
            # (screen-recorded repro, 2026-07-21): without this check, this exact site
            # applied a never-selected, merely-transited-over theme to every panel on
            # settings-dismiss.
            if pending_hover:
                logger.warning(
                    f"[SNAP-DRAIN-TRACE] snap_theme_forward DISCARDING hover-flagged "
                    f"pending_fade_call theme_name={pending_theme_name!r} (confinement — not replayed)"
                )
            else:
                # TEMP VERIFICATION LOGGING (2026-07-20): confirms the drain actually
                # engaged during live testing, not just that no visible bug occurred —
                # absence of a symptom on one run is weaker evidence than confirming
                # this branch ran. Remove once live-verified against the settings-
                # dismiss repro sequence.
                logger.warning(
                    f"[SNAP-DRAIN-TRACE] snap_theme_forward DRAINING pending_fade_call "
                    f"theme_name={pending_theme_name!r} hover={pending_hover!r} "
                    f"bypass_panel_open_guard={pending_bypass!r} via _on_theme_changed(fade_ms=0)"
                )
                self._on_theme_changed(pending_theme_name, save=False, fade_ms=0,
                                        hover=pending_hover, user_initiated=True,
                                        bypass_panel_open_guard=pending_bypass)
        self._unfreeze_fade_labels()
        if hasattr(self, '_slider_anims'):
            for anims in self._slider_anims.values():
                for anim in anims.values():
                    if anim.state() == QPropertyAnimation.Running:
                        anim.stop()
                        end = anim.endValue()
                        if end is not None:
                            anim.targetObject().setProperty(
                                anim.propertyName().data().decode(), end
                            )
        if hasattr(self, '_fade_overlay') and self._fade_overlay.isVisible():
            self._fade_overlay.hide()
            self._apply_stylesheets(self._active_display_theme_internal, hover=self._is_hover_active)
            if hasattr(self.main_window, '_refresh_panel_visuals'):
                self.main_window._refresh_panel_visuals(self._active_display_theme_internal)

    def get_packed_themes(self, limit=230, spacing=0, padding=0):
        if self._packed_themes_cache is not None and self._packed_themes_limit == limit:
            return self._packed_themes_cache
        self._packed_themes_limit = limit

        bold_font = QFont()
        bold_font.setBold(True)
        bold_font.setPixelSize(12)
        metrics = QFontMetrics(bold_font)

        themes_to_pack = [
            {'name': name, 'width': metrics.horizontalAdvance(name) + padding}
            for name in THEMES.keys()
        ]
        themes_to_pack.sort(key=lambda x: x['width'], reverse=True)

        rows = []
        remaining = list(themes_to_pack)
        while remaining:
            row = []
            current_w = 0
            idx = 0
            while idx < len(remaining):
                item = remaining[idx]
                needed = item['width'] + (spacing if current_w > 0 else 0)
                if current_w + needed <= limit:
                    row.append(item)
                    current_w += needed
                    remaining.pop(idx)
                else:
                    idx += 1

            # Safety break: If the limit is so small that no item can fit, 
            # force the first remaining item into its own row to prevent an infinite loop.
            if not row and remaining:
                row.append(remaining.pop(0))

            rows.append(row)

        self._packed_themes_cache = rows
        return rows

    def swatch_grid_rows(self) -> list:
        """The swatch grid's widgets grouped into the SAME visual rows `build_themes_tab`
        actually laid out, for MainWindow._handle_themes_swatch_arrows's Left/Right/Up/Down.
        Row 0 is always `[cover_pool_btn]` alone (a real one-item row, same shape the cover
        art entry has always had); every row after that mirrors get_packed_themes()'s bin-
        packed rows, name-for-name, via `theme_widgets` — reconstructed from theme_manager
        state rather than by walking swatch_box_layout, since get_packed_themes() is already
        the single source of truth for "which themes share a visual row" (its own cache) and
        `theme_widgets[name]` is populated in exactly that row-then-column order at build
        time (main_window_builders.build_themes_tab) — confirmed same order, not assumed.

        Reads `_packed_themes_cache` DIRECTLY rather than calling `get_packed_themes(limit=...)`
        with a freshly recomputed limit — this was a real, live-reproduced bug (2026-09-06):
        `build_themes_tab` calls `get_packed_themes(limit=max(230, settings_panel.width()-20))`
        exactly ONCE, at construction time, when `settings_panel` has not yet been laid out to
        its real final width (measured 270px pre-show vs. its genuine displayed width) — so the
        actual on-screen `QHBoxLayout` rows were built against THAT narrower limit and never
        rebuilt afterward. Recomputing the limit here from the panel's CURRENT (wider,
        post-show) width silently invalidated `get_packed_themes`'s own limit-keyed cache and
        returned a DIFFERENT, differently-packed set of rows — internally consistent, but
        disagreeing with what was actually painted on screen, which is what made Right/Left
        inside a row jump to the wrong swatch (confirmed live: from Goldfinch, Right landed on
        Sunspear because that pairing is real, just on a DIFFERENT limit's row than the one
        the user was actually looking at). Falls back to a fresh call only if the cache
        genuinely doesn't exist yet (defensive — build_themes_tab always populates it before
        this can be reached in practice).

        Rows can have DIFFERENT lengths (this is a bin-packed layout, not a fixed grid) — a
        short row's trailing columns simply don't exist; callers must clamp a carried-over
        column index against the LANDING row's own length, not assume every row is the same
        width. Skips any theme name the cache lists but `theme_widgets` doesn't yet have
        (can't happen in practice — both are populated together at build time — but a cache
        readable before the widgets exist would otherwise KeyError here)."""
        rows = [[self.cover_pool_btn]] if self.cover_pool_btn is not None else []
        packed = self._packed_themes_cache
        if packed is None:
            limit = max(230, self.main_window.settings_panel.width() - 20)
            packed = self.get_packed_themes(limit=limit)
        for packed_row in packed:
            row = [self.theme_widgets[item['name']] for item in packed_row
                   if item['name'] in self.theme_widgets]
            if row:
                rows.append(row)
        return rows

    def _rotate_theme(self):
        # TEMP INSTRUMENTATION (2026-07-21, [T-KEY-TRACE]): see app.py's keyPressEvent
        # instrumentation — investigating T sometimes swallowed/firing late while a panel
        # is open. Remove once the mechanism is confirmed/fixed.
        logger.warning(f"[T-KEY-TRACE] _rotate_theme ENTRY t={time.perf_counter():.6f}")
        mode = self.config.get_cover_art_theme_mode()
        if mode == "exclusive" and self._cover_theme:
            logger.warning("[T-KEY-TRACE] _rotate_theme EARLY-RETURN reason=exclusive_cover_theme")
            return
        # A volume mute/unmute transition (fill drain/grow plus the bar fade) would ghost
        # under the theme overlay, so the rotation waits it out. It lasts about a second;
        # re-check rather than wait on a signal (see call_when_panels_settled's notes).
        volume_busy = getattr(self.main_window, "_volume_mute_transition_running", None)
        if volume_busy is not None and volume_busy():
            if not self._rotation_waiting_for_volume:
                self._rotation_waiting_for_volume = True
                logger.warning("[T-KEY-TRACE] _rotate_theme DEFERRED (volume transition)")
                QTimer.singleShot(50, self._retry_rotation_after_volume)
            return
        if self.main_window.panel_manager and self.main_window.panel_manager.is_any_panel_visible():
            self._pending_rotation = True
            logger.warning(
                f"[T-KEY-TRACE] _rotate_theme DEFERRED (panel open) t={time.perf_counter():.6f} "
                f"_pending_rotation=True"
            )
            return
        self._do_rotate()

    def _retry_rotation_after_volume(self):
        self._rotation_waiting_for_volume = False
        self._rotate_theme()

    def _do_rotate(self, user_initiated=False):
        self._pending_rotation = False
        mode = self.config.get_cover_art_theme_mode()
        candidates = list(self.selected_themes)
        if mode == "with_pool" and self._cover_theme:
            candidates.append(None)
        if len(candidates) > 1:
            current = None if self._cover_theme_active else self._current_theme_name
            pool = [c for c in candidates if c != current]

            _EXCLUSION_THRESHOLD = 0.5
            _MIN_POOL = 4

            named = [c for c in pool if c is not None]
            has_cover = None in pool

            # Step 1: calculate recent exclusion window from full available pool
            full_named_count = len(named)
            recent_exclude_n = min(full_named_count // 4, 8)

            # Step 2: remove recently shown themes
            recent_set = set(list(self._recent_themes)[-recent_exclude_n:]) if recent_exclude_n > 0 else set()
            named_after_recent = [c for c in named if c not in recent_set]

            # Step 3: relax recent exclusion if pool would drop below _MIN_POOL
            if len(named_after_recent) < _MIN_POOL:
                # Re-admit oldest recent themes until we have enough
                recent_ordered = list(self._recent_themes)  # oldest first
                for candidate in recent_ordered:
                    if candidate in named and candidate not in named_after_recent:
                        named_after_recent.append(candidate)
                    if len(named_after_recent) >= _MIN_POOL:
                        break
            named = named_after_recent

            # Step 4: distance exclusion — only when pool large enough
            if current is not None and len(named) > _MIN_POOL:
                distances = {c: _theme_distance(current, c) for c in named}
                filtered = [c for c in named if distances[c] <= _EXCLUSION_THRESHOLD]
                if len(filtered) >= _MIN_POOL:
                    named = filtered
                    distances = {c: distances[c] for c in named}
            else:
                distances = {c: _theme_distance(current, c)
                             for c in named} if current is not None else {}

            # Step 5: inverse-distance weights with power curve
            epsilon = 1e-6
            weights = [1.0 / (distances.get(c, 0.25) ** 1.0 + epsilon)
                       for c in named]

            if has_cover:
                cover_weight = sorted(weights)[len(weights) // 2] if weights else 1.0
                named.append(None)
                weights.append(cover_weight)

            chosen = random.choices(named, weights=weights, k=1)[0]
            # user_initiated already correctly distinguishes the automatic rotation
            # timer (_rotate_theme -> _do_rotate(), default False — a GENERAL
            # trigger, must stay blocked while a panel is open) from the "Change
            # now" button (main_window_builders.py:730,
            # _do_rotate(user_initiated=True) — a Themes-tab-local click, must
            # apply live while its own panel is open). Found live 2026-07-21:
            # without this, "Change now" set _current_theme_name synchronously
            # then got its own _on_theme_changed call deferred by the panel-open
            # guard — an unrelated hover-unhover side effect (leaving whatever
            # swatch the cursor happened to be over) then read the
            # already-mutated _current_theme_name and applied IT instead, with
            # its own (correct, but coincidental) bypass — producing exactly the
            # haphazard "sometimes works, underline doesn't move, panel flickers"
            # symptom reported. See NOTES.md.
            if chosen is None:
                self._cover_theme_active = True
                self._on_theme_changed(self._cover_theme, save=False, user_initiated=user_initiated,
                                        bypass_panel_open_guard=user_initiated)
            else:
                self._current_theme_name = chosen
                self._cover_theme_active = False
                self._on_theme_changed(chosen, save=False, user_initiated=user_initiated,
                                        bypass_panel_open_guard=user_initiated)
            # Record chosen theme in recent history (named themes only)
            if chosen is not None:
                self._recent_themes.append(chosen)
            self._restart_rotation_timer()

    def _restart_rotation_timer(self):
        interval = self.config.get_theme_rotation_interval()
        if interval > 0:
            self.rotation_timer.start(interval * 60 * 1000)

    def _fire_pending_rotation(self):
        # Two independent checks, not elif: a rotation AND a cover-theme clear can both
        # be pending at once (e.g. a rotation was already queued when the book got
        # excluded too) — each fires its own 3s-after-close timer. _on_theme_changed's
        # own _any_animating/_fade_in_flight guard (not this method) is what prevents
        # the two resulting fades from ever overlapping if they land close together.
        # TEMP INSTRUMENTATION (2026-07-21, [T-KEY-TRACE]): see app.py's keyPressEvent /
        # _rotate_theme instrumentation. Remove once the mechanism is confirmed/fixed.
        if self._pending_rotation:
            logger.warning(
                f"[T-KEY-TRACE] _fire_pending_rotation: panel closed, ARMING 3s delayed "
                f"_rotate_theme t={time.perf_counter():.6f}"
            )
            self._pending_rotation = False
            QTimer.singleShot(3000, self._rotate_theme)
        if self._pending_clear_cover_theme:
            self._pending_clear_cover_theme = False
            QTimer.singleShot(3000, self.clear_cover_theme)

    def request_clear_cover_theme(self):
        """Revert to the pool theme, deferring like _rotate_theme if a panel is open —
        used when a book's cover disappears (excluded/removed) while a panel is still
        showing, so the revert doesn't visibly snap into an open panel. Mirrors
        _rotate_theme / _fire_pending_rotation exactly; do not invent a second
        deferral mechanism. Call sites: app.py's _load_cover_art empty-file_path
        (teardown) branch only — the book-SWITCH no-cover case
        (_show_no_cover_state) already has its own, different, correct deferral
        (_pending_cover_pixmap / _apply_pending_cover_theme) — do not route that
        call site through this method too."""
        if self.main_window.panel_manager and self.main_window.panel_manager.is_any_panel_visible():
            self._pending_clear_cover_theme = True
            return
        self.clear_cover_theme()

    def _mark_theme_applied(self, theme_name, hover):
        """Sole writer of _active_display_theme_internal/_is_hover_active. Call
        ONLY immediately after _apply_stylesheets has genuinely run for
        (theme_name, hover) — never before. This is what makes the no-op guard's
        comparison (_active_display_theme_internal == theme_name and
        _is_hover_active == hover, near the top of _on_theme_changed) correct by
        construction: these fields must only ever reflect a theme/hover pair that
        was actually painted, not merely requested.

        Added 2026-07-20 to fix the guard-masking bug: previously both fields were
        written unconditionally BEFORE _on_theme_changed decided whether to apply
        or stash the call (the _any_animating/_fade_running branches). A call that
        got stashed still left the fields claiming the new theme/hover was already
        active, so when the stash was later drained and replayed with the same
        theme_name/hover, the guard matched and silently skipped the real apply —
        confirmed live to strand a theme's stylesheet unapplied for 75+ seconds,
        across Library/Stats/Tags/Book-Detail and Sleep/Speed's per-button colors.
        See review/Investigation_260720_noop_guard_masks_stashed_apply.md for the original
        diagnosis and the plan file's audit for the full write/read-site trace
        that confirmed no code path depends on the old (pre-apply) write timing.

        Every real-apply call site calls this immediately after its own
        _apply_stylesheets call: _on_theme_changed's three branches (themes-tab
        overlay fade, slider-animated fade via _do_fade_with_slider_animation,
        instant/no-fade) and apply_full_pass (a separate startup-only path with
        its own direct _apply_stylesheets call, reached both from
        _on_theme_changed's pre-fade-overlay early branch and directly from
        app.py). Do NOT add a fifth inline assignment anywhere else — route any
        new real-apply path through this method instead, at the point its own
        paint call has genuinely completed.

        Also the sole arm/disarm point for _swatch_leave_backstop_timer (2026-08-03):
        being the sole writer of _is_hover_active makes this the one place that can see
        every False->True and True->False transition, regardless of which of the four
        call sites above triggered it — a hover ending via a genuine leave, this
        backstop's own correction, a Settings-panel dismiss, or a rotation/selection
        that happens to land while hover=True is being cleared, all arrive here."""
        was_hover_active = self._is_hover_active
        self._active_display_theme_internal = theme_name
        self._is_hover_active = hover
        if hover and not was_hover_active:
            self._swatch_leave_backstop_timer.start()
        elif not hover and was_hover_active:
            self._swatch_leave_backstop_timer.stop()

    def apply_full_pass(self, theme_name, hover=False):
        """Apply BOTH the fast visible-surface pass and the deferred invisible-surface
        batch, synchronously, in one call. This is the complete "first styling" a theme
        must receive at least once — the visible pass alone (_apply_stylesheets) never
        touches library_panel/stats_panel/book_detail_panel; only the deferred pass
        does. (settings_panel/speed_panel/sleep_panel live on the fast/visible pass
        itself as of the hover-regression fix below, so they're already covered
        without this helper — this docstring's panel list reflects the CURRENT split,
        not the one at the time this helper was written.) Two callers, both
        startup-only contexts where nothing is animating/interactive and there's no
        panel-open race to avoid: (1) _on_theme_changed's early branch, before
        initialize_fade_overlay exists; (2) _setup_ui, directly after all panels are
        constructed.

        BUG (found 2026-07-17, live-traced): _setup_ui used to call _apply_stylesheets
        alone at that point, setting _active_display_theme_internal to the pool theme
        name. Any LATER startup call into _on_theme_changed with that SAME theme name
        (e.g. clear_cover_theme() when cover-theme mode is "off", or when a book has no
        cover) hit the "already this theme" no-op guard and returned immediately,
        NEVER reaching the deferred pass — so every invisible-surface panel stayed
        completely unstyled (bare Qt chrome) for the whole session, until something
        unrelated (manual theme rotation, hover, a genuinely different cover theme)
        first called _on_theme_changed with a different theme name. Confirmed live via
        a temporary trace on the no-op guard: it fired at startup with
        theme_name==_active_display_theme_internal=='<pool theme>', proving _apply_stylesheets_
        deferred was never reached. Fix: _setup_ui now calls this shared helper too, so
        the invisible pass runs once at true startup regardless of cover-theme mode —
        the later same-name no-op guard is then correct to skip re-styling, because
        nothing was actually skipped."""
        # force_all_panels: this is the documented COMPLETE first styling a theme
        # must receive, and it is startup-only — the settings/speed/sleep panels are
        # all hidden at that moment, so the visibility gate in _apply_stylesheets
        # would skip every one of them and leave them built with no stylesheet at
        # all (seen live as the settings panel opening unstyled on some launches).
        self._apply_stylesheets(theme_name, hover=hover, force_all_panels=True)
        self._mark_theme_applied(theme_name, hover)
        if not hover:
            self._apply_stylesheets_deferred(theme_name)
            if hasattr(self.main_window, '_refresh_panel_visuals'):
                self.main_window._refresh_panel_visuals(theme_name)
            from ..themes import _resolve_theme
            self.theme_applied.emit(_resolve_theme(theme_name))
            self.update_theme_list_visuals()

    def apply_panel_alpha_pass(self, theme_name):
        """Restyle ONLY the surfaces whose stylesheet actually reads
        `panel_opacity_hover` — the panel-backdrop mode's entire effect.

        Backdrop mode (transparent/frosty/opaque) changes one thing: the panel
        alpha, injected by themes.set_panel_alpha_override into _resolve_theme.
        It sets no colours. So a mode change does NOT need the full theme pass
        apply_full_pass runs — which cost a measured ~1040ms per click (2026-08-02),
        long enough that the button appeared to not respond.

        The five functions below are the complete set of alpha consumers, verified
        by diffing every get_*_stylesheet's output with the override set to None vs
        1.0 rather than by reading the call sites:

            get_library_stylesheet   get_settings_stylesheet   get_stats_stylesheet
            get_tags_stylesheet      get_sidebar_stylesheet

        (2026-08-03: get_settings_stylesheet was split into get_panel_base_stylesheet
        + get_settings_stylesheet/get_speed_stylesheet/get_sleep_stylesheet. The
        panel_opacity_hover rule lives in the shared base, read by all three panel
        functions — so calling any of the three still reaches it; the code below
        calls all three explicitly rather than relying on one name to cover all
        three panels, unlike before the split.)

        Equally load-bearing is what is NOT here. get_base_stylesheet,
        get_player_stylesheet and get_title_bar_stylesheet produce BYTE-IDENTICAL
        output either way, so restyling them is pure waste on this path — and
        mw.setStyleSheet(base) alone was 482ms of the 1040ms, re-polishing all ~642
        descendants to arrive at the same pixels. _reload_button_icons and
        chapter_list_widget.update_theme are likewise colour-only and excluded.

        If a future theme key becomes backdrop-dependent, re-run that same diff and
        add its owner here — do NOT widen this back to apply_full_pass.

        Panel visibility is NOT gated here, deliberately: unlike a hover preview
        (which repeats many times per second), a backdrop change is a single
        discrete click, and every one of these panels is reachable immediately
        afterwards. The cost of styling the hidden ones is paid once and removes any
        need for a catch-up path.
        """
        mw = self.main_window
        _dbg = logger.isEnabledFor(logging.DEBUG)
        _t0 = time.perf_counter()
        _steps = []
        _t = _t0

        def _mark(label):
            nonlocal _t
            if _dbg:
                now = time.perf_counter()
                _steps.append((label, (now - _t) * 1000))
                _t = now

        if hasattr(mw, 'sidebar'):
            mw.sidebar.setStyleSheet(get_sidebar_stylesheet(theme_name))
        _mark("sidebar")
        panel_sheets = {
            'settings_panel': get_settings_stylesheet(theme_name),
            'speed_panel': get_speed_stylesheet(theme_name),
            'sleep_panel': get_sleep_stylesheet(theme_name),
            'sprint_panel': get_sprint_stylesheet(theme_name),
        }
        _mark("build settings/speed/sleep/sprint ss")
        # Mirrors _apply_stylesheets' stash so a panel skipped there is still caught
        # up correctly; here every panel is styled, so the stash just stays truthful.
        self._pending_panel_sheet = dict(panel_sheets)
        for attr, sheet in panel_sheets.items():
            w = getattr(mw, attr, None)
            if w:
                w.setStyleSheet(sheet)
                _mark(attr)
        if hasattr(mw, 'library_panel'):
            mw.library_panel.setStyleSheet(get_library_stylesheet(theme_name))
        _mark("library_panel")
        ss_stats = get_stats_stylesheet(theme_name)
        _mark("build stats ss")
        for attr in ('stats_panel', 'book_detail_panel'):
            w = getattr(mw, attr, None)
            if w:
                w.setStyleSheet(ss_stats)
                _mark(attr)
        if hasattr(mw, 'tags_panel'):
            mw.tags_panel.setStyleSheet(get_tags_stylesheet(theme_name))
        _mark("tags_panel")

        if _dbg:
            parts = "  ".join(f"{lbl}={ms:.1f}ms" for lbl, ms in _steps)
            logger.debug(
                f"[apply_panel_alpha_pass] total={(time.perf_counter() - _t0) * 1000:.1f}ms  {parts}"
            )

    def _on_theme_changed(self, theme_name, save=True, fade_ms=None, hover=False, user_initiated=True,
                           bypass_panel_open_guard=False):
        """Update the appearance with a subtle fade transition.

        bypass_panel_open_guard: True ONLY for calls that are themselves a direct,
        Themes-tab-local user action or settle-step (hover excepted — already exempt
        via `hover`) — i.e. a call that must reach the currently-open Settings panel
        immediately, because that panel IS the thing the call is about. Set from
        exactly 7 call sites (see the per-site audit in NOTES.md /
        Investigation_PanelOpenThemeGuard_260721.md): toggle_theme_selection,
        _on_theme_right_clicked, _on_theme_unhovered (x2), set_cover_art_mode (x2,
        incl. its internal clear_cover_theme() call), _on_cover_pool_btn_right_clicked,
        _on_cover_pool_btn_clicked's clear_cover_theme() call, and
        snap_theme_forward's drain. Every other caller (rotation, deferred-rotation
        replay, _on_fade_finished's drain, complete_main_fade's drain, cover-theme
        changes driven by book-load) is a GENERAL trigger with no relationship to
        whatever panel happens to be open — those must NOT bypass. Do not set this
        True from a new call site without confirming, by name, which category it
        is — this parameter exists specifically because conflating `hover=False`
        with 'safe while a panel is open' caused a real regression once already
        (2026-07-21)."""

        # Backstop: every deferred hover call (queued waiter, panel-guard timer, fade-stash
        # drains) resumes through here, so none can apply once a Settings close has started.
        # _fire_pending_hover's guard should stop them first; reaching this means another path.
        if self._hover_call_is_stale(theme_name, hover):
            return

        if fade_ms is None:
            fade_ms = _THEME_SWITCH_FADE_MS if not hover else self.config.get_theme_fade_duration()

        # Only guard if both the theme and hover state match AND no same-key call is
        # still queued in PanelManager.call_when_panels_settled's waiter list. Added
        # 2026-08-03 (snapback-stuck-theme fix, second half): _active_display_theme_
        # internal/_is_hover_active are only updated by _mark_theme_applied, which a
        # DEFERRED call (queued via call_when_panels_settled while a panel/blur
        # animation is running) has not reached yet. Without this check, a later call
        # for a DIFFERENT theme/hover state (e.g. an unhover snapback reverting to the
        # theme that was active BEFORE a still-queued hover preview) can coincidentally
        # match that stale pair and get silently swallowed here — dropping the snapback
        # and leaving the queued preview to apply unopposed once it resumes. See
        # PanelManager.has_settled_waiter's docstring for the full mechanism.
        _pm = getattr(self.main_window, 'panel_manager', None)
        _theme_change_queued = bool(_pm and _pm.has_settled_waiter("theme_change"))
        if (not _theme_change_queued
                and getattr(self, "_active_display_theme_internal", None) == theme_name
                and self._is_hover_active == hover):
            # TEMP VERIFICATION LOGGING (2026-07-20): _theme_ever_applied (set ONLY
            # at the point _apply_stylesheets actually runs, below) distinguishes a
            # genuine duplicate-call no-op (theme really was already painted) from
            # the no-op-guard-masks-stashed-apply bug (theme_name was only ever
            # assigned to _active_display_theme_internal by a call that got
            # stashed and never reached _apply_stylesheets) — see
            # review/Investigation_260720_noop_guard_masks_stashed_apply.md. Remove once
            # confirmed/fixed.
            _ever_applied = getattr(self, '_theme_ever_applied', None)
            _suspect_masked_stash = (_ever_applied != theme_name)
            logger.warning(
                f"[GUARD-MASK-TRACE] _on_theme_changed: EARLY-RETURN no-op guard "
                f"theme_name={theme_name!r} hover={hover} "
                f"_theme_ever_applied={_ever_applied!r} "
                f"SUSPECT_MASKED_STASH={_suspect_masked_stash!r} "
                f"— _apply_stylesheets NEVER CALLED this invocation"
            )
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _on_theme_changed: "
                         f"EARLY-RETURN no-op guard theme_name={theme_name!r} "
                         f"_active_display_theme_internal={getattr(self, '_active_display_theme_internal', None)!r} "
                         f"hover={hover} _is_hover_active={self._is_hover_active} "
                         f"— _apply_stylesheets NEVER CALLED this invocation")
            return

        # Guard against theme changes during panel animation (hitches) AND, for
        # calls that are NOT hover and NOT a Themes-tab-local action/settle-step
        # (bypass_panel_open_guard), while a full panel is simply open and settled —
        # themes must never visibly change while the user has an unrelated panel
        # open. See bypass_panel_open_guard's docstring above for the full
        # category breakdown and why `hover` alone was NOT a sufficient
        # discriminator (found live 2026-07-21 — see NOTES.md).
        _any_animating = bool(
            self.main_window.panel_manager and self.main_window.panel_manager._any_panel_animating()
        )
        _panel_open = bool(
            not hover
            and not bypass_panel_open_guard
            and self.main_window.panel_manager
            and self.main_window.panel_manager.is_any_full_panel_visible()
        )
        _fade_running = getattr(self, '_fade_in_flight', False)
        # True only while a deliberate user SELECTION (click / right-click) is being
        # applied — marked at its source, see _selection_in_progress's declaration.
        _is_selection = bool(getattr(self, '_selection_in_progress', False))
        # True only while _on_theme_unhovered()'s own _on_theme_changed call is in
        # progress — marked at its source, see _snapback_in_progress's declaration
        # (2026-08-05, corrected snapback-timing spec v2).
        _is_snapback = bool(getattr(self, '_snapback_in_progress', False))
        # HOVER-INTERRUPT PREDICATE. A genuine hover ALWAYS interrupts whatever fade is
        # running. Computed here so the GUARD/BLEED-TRACE log lines correctly report
        # "interrupting" instead of the misleading "stashing" when this call is about to
        # skip the stash and fall through to a fresh apply instead.
        #
        # History, because this narrowed twice before landing here:
        #   - originally `hover and self._is_hover_active` (2026-07-21): a hover could
        #     only interrupt another HOVER's fade. A snapback sets _is_hover_active
        #     False, so a hover during a snapback fade was stashed and then discarded —
        #     the preview never appeared at all (live-confirmed 2026-07-28).
        #   - then `hover and not self._fade_is_selection` (earlier the same day): fixed
        #     the snapback case but still protected a genuine SELECTION's settle-fade.
        #     That protection came from the 2026-07-21 entry, which preserved it as
        #     scope discipline — "exactly the pre-existing, working behavior" — with the
        #     parenthetical "(a preview must never interrupt a real selection)" and NO
        #     recorded symptom, bug, or requirement behind it.
        #
        # Removed 2026-07-28 after it was live-confirmed to swallow real previews:
        # selecting a theme and continuing to browse discarded every hover for the whole
        # 750ms settle-fade (01:50:17,921 'Fire and Blood' -> 01:50:18,653 DISCARDING).
        # The selection is already applied AND persisted the instant the click runs; the
        # settle-fade is cosmetic, so interrupting it costs a visual flourish while
        # protecting it costs the user their previews at exactly the moment they are
        # most likely to keep hovering.
        #
        # The requirement this was mistakenly believed to serve — a preview must never
        # survive panel dismissal, the active theme must be reverted — is enforced
        # somewhere else entirely: the hover-confinement discard (pending[3]) at
        # snap_theme_forward/complete_main_fade, which are reached ONLY from panel
        # close/open flows and are untouched by anything here.
        # A HOVER may interrupt (2026-07-28, see the history above).
        #
        # So may a GENUINE SELECTION (added later the same day, and it is the more
        # user-visible half). Live-measured: right-clicking theme swatches, ten
        # consecutive selections each logged `applied=False` with `ever_applied`
        # naming the PREVIOUS click's theme — every one stashed behind a fade and
        # drained ~340ms later. Reported as "my right-clicks are missing", and it is
        # the bug that survived a day of investigating lost presses: nothing was ever
        # lost at the input level (100/100 in a bare-widget harness, and every click
        # here reached Qt, the widget AND the handler). The click applied — one step
        # late, against a theme the user had already moved on from.
        #
        # Why hover-then-click makes this near-universal rather than an edge case:
        # the hover ITSELF starts a 375ms preview fade, and the click that follows
        # ~400ms later lands inside it. Hovering then clicking is simply how the
        # swatch grid is used, so almost every selection queued.
        #
        # A deliberate selection is the one call that must never wait: it is explicit
        # user intent, and it makes the preview fade it would queue behind obsolete by
        # definition. `user_initiated and not hover` is exactly the click/right-click
        # paths (_on_theme_right_clicked, toggle_theme_selection,
        # _on_cover_pool_btn_right_clicked).
        #
        # A SNAPBACK also interrupts (2026-08-05, corrected snapback-timing spec v2
        # — see review/Design_260805_snapback_timing_v2.md; same fix as the
        # 2026-08-04 attempt reverted earlier this session, this half of it was
        # correct). Hovering out while the ORIGINAL preview's own fade was still
        # running (up to the user's configured hover-fade duration, as long as
        # 1500ms) would otherwise get STASHED behind that fade instead of cutting
        # it short immediately, so a dismiss (Esc/gutter-click) triggered during
        # that window could close before the theme had actually reverted.
        # `_snapback_in_progress` is marked ONLY for the duration of
        # `_on_theme_unhovered()`'s own call, so an ordinary rotation/idle-timer
        # theme change (hover=False, not a snapback) still stashes exactly as
        # before — this does not widen interruption to every non-hover call, only
        # to the one that represents a genuine hover ending.
        _hover_may_interrupt = bool(hover or _is_selection or _is_snapback)
        logger.debug(
            f"t={time.perf_counter():.6f} [_on_theme_changed GUARD] "
            f"any_panel_animating={_any_animating} panel_open={_panel_open} "
            f"bypass_panel_open_guard={bypass_panel_open_guard} "
            f"fade_in_flight={_fade_running} "
            f"hover_may_interrupt={_hover_may_interrupt}"
            + (" -> queuing deferred retry (panel_guard_timer)" if _any_animating or _panel_open
               else " -> interrupting in-flight fade" if _fade_running and _hover_may_interrupt
               else " -> stashing for fade completion" if _fade_running else "")
        )
        # INVESTIGATION LOGGING (2026-07-20, Option A bleed-trace) — same info as
        # the DEBUG line above, at WARNING so it's visible without full DEBUG mode.
        logger.warning(
            f"[BLEED-TRACE] _on_theme_changed theme_name={theme_name!r} hover={hover} "
            f"any_panel_animating={_any_animating} panel_open={_panel_open} "
            f"bypass_panel_open_guard={bypass_panel_open_guard} "
            f"fade_in_flight={_fade_running} "
            f"hover_may_interrupt={_hover_may_interrupt}"
        )
        # if/elif/elif, NOT independent ifs: a single call must only ever be claimed by
        # ONE of the THREE defer-and-resume mechanisms below, never more (which could
        # fire it twice). All three resume via a FULL re-call to _on_theme_changed
        # (never a direct apply) — see each branch's comment — so ownership correctly
        # transfers to whichever condition is still true at resume time; no branch
        # needs to know about the others.
        #
        # ORDER MATTERS: _any_animating is tested before _panel_open. When both are
        # true the animating branch claims the call, and its full re-call re-evaluates
        # both fresh — so a still-open panel correctly re-defers into the _panel_open
        # branch on the second pass. (Was two branches until 2026-07-28, when the
        # combined `if _any_animating or _panel_open:` was split; see each branch.)
        if _any_animating:
            # SPLIT from the _panel_open case 2026-07-28. These two used to share one
            # flat 700ms retry timer, but they are different kinds of wait: this one
            # ends when an ANIMATION finishes (a clock), the one below ends when the
            # USER closes a panel (an action). Polling the animation case against a
            # 1500ms blur-in guaranteed two retry rounds and up to 700ms of overshoot —
            # the first hover after opening Settings took ~2.1s to preview, every time.
            #
            # PanelManager.call_when_panels_settled resumes within ~16ms of the true
            # settle instant. See its docstring for why it re-checks the predicate
            # instead of subscribing to `finished` (stop() emits no `finished`, and
            # blur_animation.stop() runs on every panel open — a signal-based resume
            # would be dropped, exactly as it was three times against _fade_anim).
            #
            # Resume is a FULL re-call, never a direct apply — same rule as the two
            # branches below, and what makes interleaving safe: it re-evaluates
            # _any_animating AND _panel_open fresh, so if the panel is still open when
            # the animation settles, the call correctly re-defers into the elif below.
            # ALL SIX ARGS must be forwarded; dropping bypass_panel_open_guard is what
            # caused the 2026-07-22 hang (see CLAUDE.md's stash-tuple rule).
            #
            # coalesce_key="theme_change" (2026-08-03, snapback-stuck-theme fix): a
            # hover-preview call and a later unhover-snapback call issued while this
            # branch's animating window is still open used to queue as two independent
            # FIFO waiters and replay in ISSUE order — so the hover's stale call could
            # resume and apply AFTER the unhover's, leaving the theme stuck on the
            # hover preview even though the user had already left it. This key makes
            # the later call replace the earlier one in the queue, so only the most
            # recent intent ever survives to apply. See
            # review/Investigation_260803_fallback_necessity.md and the design that
            # superseded its attribution — the existing snap_theme_forward fallback
            # does not catch this (its guard, _fade_overlay.isVisible(), is False
            # throughout: no _fade_anim ever starts in this mechanism).
            self.main_window.panel_manager.call_when_panels_settled(
                lambda: self._on_theme_changed(theme_name, save, fade_ms, hover, user_initiated,
                                                bypass_panel_open_guard),
                coalesce_key="theme_change"
            )
            return
        elif _panel_open:
            # Unchanged. This wait is NOT animation-driven — it ends when the user
            # closes the panel, and there is no signal to subscribe to for that, so a
            # re-check cadence is the right shape and 700ms is a cadence rather than an
            # overshoot. Note this branch now requires `not hover and not
            # bypass_panel_open_guard` (see _panel_open's computation above), so hover
            # can no longer reach this timer at all — which removes the trigger for the
            # 2026-07-22 starvation, since mouse motion was what drove the re-arming.
            self._panel_guard_timer.stop()
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    self._panel_guard_timer.timeout.disconnect()
            except (TypeError, RuntimeError):
                pass
            self._panel_guard_timer.timeout.connect(
                lambda: self._on_theme_changed(theme_name, save, fade_ms, hover, user_initiated,
                                                bypass_panel_open_guard)
            )
            self._panel_guard_timer.start()
            return
        elif _fade_running and not _hover_may_interrupt:
            # A theme fade is already in flight. A flat-timer retry (like the panel-
            # animation branch above) would be a real mismatch here — _PANEL_ANIM_GUARD_MS
            # (700ms) is SHORTER than _THEME_SWITCH_FADE_MS (750ms), so a blind retry would
            # almost always fire ~50ms too early and need a second full wait, taking up to
            # ~1400ms instead of landing right at 750ms. Resume via the fade's own
            # `finished` signal instead (_on_fade_finished re-calls _on_theme_changed with
            # these stashed args) — zero polling delay, fires exactly when it's safe.
            # last-write-wins if something is already stashed (mirrors _schedule_deferred_
            # restyle's own coalescing comment elsewhere in this file — nothing invisible
            # was shown in between, so only the latest request matters).
            #
            # EXCEPTION, widened 2026-07-28 from `not (hover and self._is_hover_active)`
            # to simply `not hover`. The rule is now: a genuine hover interrupts ANY
            # in-flight fade. Previously it could only interrupt another HOVER's fade.
            #
            # WHY (live-confirmed twice, 2026-07-28 — 'Fire and Blood' at 00:11:14 and
            # 'Razorgirl' at 00:11:23, identical shape): a snapback applies with
            # hover=False, so it sets _is_hover_active=False via _mark_theme_applied.
            # A hover arriving during that snapback's own fade therefore evaluated
            # `_hover_interrupts_hover` False, got stashed here, and was then DISCARDED
            # by _on_fade_finished's confinement rule (pending[3]) — so the preview never
            # appeared AT ALL, and nothing retried it. Holding the cursor still did not
            # help: only a NEW enterEvent can re-trigger a preview, and the cursor had
            # not left. Trace:
            #     23,127  snapback applied      -> _is_hover_active=False, fade starts
            #     23,679  hover, fade_in_flight=True, interrupts=False -> STASHED
            #     23,933  drain: pending[3] True -> DISCARDED -> no preview, ever
            #
            # _is_hover_active was the wrong discriminator: it reports what was last
            # APPLIED, not what the RUNNING fade is.
            #
            # An intermediate fix kept a `_fade_is_selection` flag so a genuine
            # SELECTION's settle-fade stayed protected. That protection was removed the
            # same day — see the predicate's own comment above for why: it had no
            # recorded requirement behind it and was live-confirmed to swallow real
            # previews for the whole 750ms after every click. This branch no longer
            # discriminates by fade origin at all; only `hover` matters.
            #
            # This adds NO member to the _pending_fade_call tuple, so CLAUDE.md's
            # stash-tuple rule is satisfied trivially, no exclusivity re-check needed.
            #
            # A genuine, debounce-cleared hover that IS allowed to interrupt falls
            # through instead to the normal stop-and-apply flow below (the
            # `_fade_anim.stop()` at the "Clear any in-progress animation" block a few
            # lines down, then a fresh fade for the new
            # theme). The original 2026-07-21 case this exception was built for is
            # unchanged and still covered: hovering theme A, then genuinely resting on
            # theme B while A's preview fade was still running, used to stash B's call
            # and then discard it at drain time, leaving the user staring at A's stale
            # colors while deliberately hovering B.
            #
            # What still reaches the stash below: any non-interrupting call arriving
            # mid-fade — as of 2026-08-05, that's ONLY a rotation/idle-timer theme
            # change (hover=False, not a selection, not a snapback). Selections
            # (_is_selection) and snapbacks (_is_snapback) both now interrupt too,
            # for the same reason: each represents a moment the user has already
            # moved past whatever fade is running, so waiting for it to finish
            # first produces a visible lag between the user's action and the theme
            # actually changing.
            #
            # 6-tuple as of 2026-07-22 (was a 5-tuple: theme_name, save, fade_ms, hover,
            # user_initiated). bypass_panel_open_guard is now carried through too — see
            # CLAUDE.md's rule on this stash. Without it, a stashed _on_theme_unhovered()
            # snapback (always bypass_panel_open_guard=True) replayed with the default
            # False at every drain site (_on_fade_finished / snap_theme_forward /
            # complete_main_fade), so the replay incorrectly hit the _panel_open guard
            # while the Settings/Themes panel was still open and got queued into the
            # single-slot _panel_guard_timer instead of applying — which then kept getting
            # clobbered/re-armed by ongoing hover activity, so the snapback could hang
            # indefinitely instead of firing once the fade ended. Confirmed via live DEBUG
            # trace, 2026-07-22 (see the [BLEED-TRACE]/[FADE-FINISHED-TRACE] logs from that
            # session). Exclusivity checked before this fix, both statically (every direct
            # _on_theme_changed call site enumerated) and empirically (every observed
            # hover=True call in the trace carried bypass_panel_open_guard=False, no
            # exceptions): no call site ever passes hover=True and
            # bypass_panel_open_guard=True together, so widening this tuple cannot let an
            # abandoned hover preview bypass the panel-open guard on replay — the
            # hover-preview confinement discard rule (pending[3], unchanged) still catches
            # every hover-flagged stash before it would ever reach the bypass path.
            self._pending_fade_call = (theme_name, save, fade_ms, hover, user_initiated, bypass_panel_open_guard)
            return

        if not hasattr(self, '_fade_anim') or getattr(self.main_window, '_reveal_pending', False):
            # The window hasn't been shown yet: a launch held back for the small scan
            # (MainWindow._reveal_window) applies its book's cover theme like any launch.
            # Called before initialize_fade_overlay (e.g. on startup cover load) — apply
            # silently and FULLY SYNCHRONOUSLY (both the fast visible half and the
            # deferred invisible half + TAIL). At startup nothing is animating or
            # interactive, so there is no stutter to avoid and no panel-open race — the
            # deferred split's whole reason (keep invisible work off the animation path)
            # doesn't apply here. Do NOT route this through _schedule_deferred_restyle.
            self.apply_full_pass(theme_name, hover=hover)
            return

        # Clear any in-progress animation
        if self._fade_anim.state() == QPropertyAnimation.Running:
            self._fade_anim.stop()
            # SUPERSEDED-STASH CLEAR (2026-07-28). QPropertyAnimation.stop() does NOT
            # emit `finished`, so _on_fade_finished never runs for the fade just
            # stopped — and any call stashed against it is therefore never drained by
            # the site that was supposed to drain it. Left in place, it survives and
            # fires against the NEXT fade instead: live-confirmed 2026-07-27 as a
            # preview appearing correctly and then reverting ~775ms later with the
            # cursor sitting perfectly still (a stashed snapback draining onto a
            # freshly-applied preview).
            #
            # A stash whose fade slot has just been claimed by a newer call is
            # superseded BY CONSTRUCTION. Dropping it here keys on that structural
            # fact, at the moment it becomes true. The earlier attempt at this
            # (048ae3a, reverted) instead tried to INFER supersession at drain time
            # from _is_hover_active — which reports the last APPLIED theme, not
            # whether a hover is live, so it read a genuine mouse-out as "a preview is
            # showing, protect it" and ate the legitimate snapback, stranding the UI
            # on a preview. Do not reintroduce a hover-state-based test here.
            #
            # Scope note: this drops ANY stash, including a stashed genuine selection.
            # That is correct — its fade slot is gone — but it IS a behaviour change,
            # and the case to watch is a click's settle-fade being interrupted before
            # its stashed call ever replays. The selection itself is unaffected (it was
            # applied when the click ran; only the queued RE-call is dropped).
            self._pending_fade_call = None

        # Automatic theme changes (cover art, rotation) snap instantly when the Themes tab
        # is active — avoids the overlay dissolving the tab's live preview widgets. Other
        # tabs are already tamed (no custom-painted widgets), so the overlay runs normally.
        pm = getattr(self.main_window, 'panel_manager', None)
        tabs = getattr(self.main_window, 'tabs', None)
        themes_tab_active = (tabs is not None and tabs.currentIndex() == 0
                             and hasattr(self.main_window, 'settings_panel')
                             and self.main_window.settings_panel.isVisible())
        if not user_initiated and fade_ms > 0 and themes_tab_active:
            fade_ms = 0

        _dbg = logger.isEnabledFor(logging.DEBUG)
        _pipe_t0 = time.perf_counter()
        _fade_started_at = None

        if fade_ms > 0 and themes_tab_active:
            # Themes tab visible — user is deliberately previewing themes, nothing is
            # moving. Full overlay fade including sliders (original behavior).
            pix = self.main_window.grab()
            self._fade_overlay.setPixmap(pix)
            self._fade_overlay.setGeometry(self.main_window.rect())

            from PySide6.QtGui import QRegion
            if pm and pm.is_any_panel_visible():
                logger.debug(
                    f"t={time.perf_counter():.6f} [mask-build themes-tab-visible path] "
                    f"sidebar_expanded={pm.sidebar_expanded} "
                    f"sidebar.geometry()={pm.sidebar.geometry()}"
                )
                mask = QRegion(self.main_window.rect())
                panels = ['library_panel', 'tags_panel', 'speed_panel',
                          'sleep_panel', 'sprint_panel', 'stats_panel', 'book_detail_panel']
                for attr in panels:
                    p = getattr(pm, attr, None)
                    if p and p.isVisible():
                        mask -= QRegion(p.geometry())
                if pm.sidebar_expanded:
                    mask -= QRegion(pm.sidebar.geometry())
                self._fade_overlay.setMask(mask)
                logger.debug(f"t={time.perf_counter():.6f} [mask-build themes-tab-visible path] mask set")
            else:
                self._fade_overlay.clearMask()

            self._fade_overlay.show()
            logger.debug(f"t={time.perf_counter():.6f} [fade_overlay.raise_ BEFORE themes-tab-visible path]")
            self._fade_overlay.raise_()
            logger.debug(f"t={time.perf_counter():.6f} [fade_overlay.raise_ AFTER themes-tab-visible path]")

            self._save_on_fade = save
            self._fade_in_flight = True
            self._fade_sliders = []   # themes-tab path animates no sliders separately
            self._fade_anim.setDuration(fade_ms)
            self._theme_fade_anim = self._fade_anim
            # Restyle happens invisibly beneath the raised overlay; start the fade
            # AFTER it so the animation clock isn't consumed by the synchronous
            # restyle block (previously the fade could fully elapse before the
            # first rendered frame, degrading it to a late snap).
            self._apply_stylesheets(theme_name, hover=hover)
            self._mark_theme_applied(theme_name, hover)
            self._fade_anim.start()
            _fade_started_at = time.perf_counter()
        elif fade_ms > 0:
            # Auto-rotation (or any non-themes-tab fade): sliders may be mid-interaction.
            # Exclude them from the overlay and animate their color properties instead.
            self._do_fade_with_slider_animation(theme_name, hover, save, fade_ms)
        else:
            self._fade_overlay.hide()
            if save:
                self._cached_theme_pixmap = self.main_window.grab()
            self._apply_stylesheets(theme_name, hover=hover)
            self._mark_theme_applied(theme_name, hover)

        # Hidden-panel visual sync (settings-button states, tags/book-detail/stats
        # via theme_applied, theme-list dimming) is skipped on hover: none of it is
        # visible during a themes-tab preview, and the hover-exit full restyle
        # re-runs all of it before any of those surfaces can be shown again.
        #
        # NARROWED: this whole block (the "TAIL") plus the invisible-panel QSS work
        # (_apply_stylesheets_deferred) now runs in ONE deferred batch off the
        # synchronous visible-apply path — after the flow animation on book-load, or
        # on the next event-loop turn for rotation/T. See _schedule_deferred_restyle.
        # The fast visible surfaces were already applied synchronously above.
        if not hover:
            self._schedule_deferred_restyle(theme_name)

        if _dbg:
            now = time.perf_counter()
            total_ms = (now - _pipe_t0) * 1000
            if _fade_started_at is not None:
                fade_delay_ms = (_fade_started_at - _pipe_t0) * 1000
                logger.debug(
                    f"[_on_theme_changed hover={hover}] pipeline={total_ms:.1f}ms  "
                    f"fade_anim.start() at +{fade_delay_ms:.1f}ms (after restyle)  "
                    f"fade_ms={fade_ms}"
                )
            else:
                logger.debug(
                    f"[_on_theme_changed hover={hover}] pipeline={total_ms:.1f}ms  "
                    f"(no themes-tab overlay fade this call)  fade_ms={fade_ms}"
                )

    def _get_slider_anims(self, slider) -> dict:
        """Lazily create and cache QPropertyAnimation instances for a slider's color properties."""
        if not hasattr(self, '_slider_anims'):
            self._slider_anims = {}
        sid = id(slider)
        if sid not in self._slider_anims:
            self._slider_anims[sid] = {
                'bg':    QPropertyAnimation(slider, b"bg_color",    self),
                'fill':  QPropertyAnimation(slider, b"fill_color",  self),
                'notch': QPropertyAnimation(slider, b"notch_color", self),
            }
            for anim in self._slider_anims[sid].values():
                anim.setEasingCurve(QEasingCurve.OutCubic)
        return self._slider_anims[sid]

    # All five labels frozen for the full fade: text cannot change under the overlay,
    # eliminating ghosts. Chapter label is force-refreshed on unfreeze in case a chapter
    # change was missed while frozen.
    _FADE_LABEL_ATTRS = ('current_chapter_label', 'current_time_label', 'total_time_label',
                         'chap_elapsed_label', 'chap_duration_label')

    def _freeze_fade_labels(self):
        self._frozen_labels = []
        for attr in self._FADE_LABEL_ATTRS:
            w = getattr(self.main_window, attr, None)
            if w is not None and hasattr(w, 'freeze'):
                w.freeze()
                self._frozen_labels.append(w)

    def _unfreeze_fade_labels(self):
        for w in getattr(self, '_frozen_labels', ()):
            w.unfreeze()
        self._frozen_labels = []
        # Force chapter label to reflect current chapter, in case it changed while frozen.
        mw = self.main_window
        if hasattr(mw, '_update_chapter_label_from_index') and hasattr(mw, 'player') and mw.player:
            chaps = mw.player.chapter_list
            pos = mw.player.time_pos
            if chaps and pos is not None:
                idx = next((i for i in range(len(chaps) - 1, -1, -1)
                            if chaps[i].get('time', 0) <= pos + 0.35), 0)
                mw._update_chapter_label_from_index(idx)

    def _grab_vol_backing_old(self, vol_stack, top_left):
        """Backing behind the vol_stack punch-out, so the hole doesn't show the new theme's
        background while everything around it is still fading. Around it, the overlay (old
        snapshot at opacity o) sits over the live new theme: o*old + (1-o)*new. The backing
        paints exactly that from two real grabs of the background under vol_stack (old now,
        new after the restyle, _grab_vol_backing_new) on the same animation's valueChanged,
        so gradients and images match too, frame for frame. vol_stack is hidden for each
        grab so its icon/slider aren't baked in; hide/show inside one call stack never
        paints (see CLAUDE.md, the emit()/.show() same-call-stack rule)."""
        mw = self.main_window
        rect = QRect(top_left, vol_stack.size())
        vol_stack.hide()
        old = mw.grab(rect)
        vol_stack.show()
        parent = vol_stack.parentWidget()
        if self._vol_backing is None or self._vol_backing.parentWidget() is not parent:
            self._vol_backing = _CrossfadeBacking(parent)
        b = self._vol_backing
        b.old, b.new, b.opacity = old, None, 1.0
        b.setGeometry(vol_stack.geometry())
        b.stackUnder(vol_stack)
        self._vol_backing_rect = rect
        self._vol_backing_stack = vol_stack

    def _grab_vol_backing_new(self):
        b = self._vol_backing
        if b is None or b.old is None or getattr(self, '_vol_backing_stack', None) is None:
            return
        vol_stack = self._vol_backing_stack
        self._vol_backing_stack = None
        mw = self.main_window
        overlay_shown = self._fade_overlay.isVisible()
        self._fade_overlay.hide()
        vol_stack.hide()
        b.new = mw.grab(self._vol_backing_rect)
        vol_stack.show()
        if overlay_shown:
            self._fade_overlay.show()
            self._fade_overlay.raise_()
        b.show()

    def _update_vol_backing(self, value):
        b = self._vol_backing
        if b is None or not b.isVisible():
            return
        b.opacity = float(value)
        b.update()

    def _hide_vol_backing(self):
        b = self._vol_backing
        if b is not None:
            b.hide()
            b.old = b.new = None

    def _do_fade_with_slider_animation(self, theme_name, hover, save, fade_ms):
        """Auto-rotation fade: exclude sliders from the overlay via mask and animate their
        colors. Labels are frozen (text pinned) for the fade so their text cannot change
        under the overlay, eliminating the ghost without any overlay trick."""
        mw = self.main_window

        # Freeze labels BEFORE the grab so screenshot text == live text.
        self._freeze_fade_labels()

        # Read start colors before anything changes
        sliders = []
        start_colors = {}
        # volume_slider joined 2026-11-02 (with the vol_stack punch-out below): mute/unmute
        # can't wait for a theme fade, and any change under the overlay ghosts.
        for attr in ('progress_slider', 'chapter_progress_slider', 'volume_slider'):
            s = getattr(mw, attr, None)
            if s is not None and s.isVisible():
                if attr == 'chapter_progress_slider' and not mw._chapter_ui_active:
                    continue   # inactive (ghosted) — keep covered by overlay, no punch-through
                sliders.append(s)
                start_colors[id(s)] = {
                    'bg':    QColor(s.bg_color),
                    'fill':  QColor(s.fill_color),
                    'notch': QColor(s.notch_color),
                }

        # The status banner is kept out of the snapshot and raised above the overlay below:
        # caught mid-slide (a retry's "Looking for the moved book…" dismissed right before a
        # switch's cover theme), the snapshot's copy faded while the live banner slid out
        # underneath, seen only through the cut-outs (Pryme, 2026-12-22; confirmed on the
        # real app: the snapshot matched the screen with the banner, 10800/10800 pixels).
        banner = getattr(mw, 'status_banner', None)
        banner_shown = banner is not None and banner.isVisible()
        if banner_shown:
            banner.hide()
        pix = mw.grab()
        if banner_shown:
            banner.show()
        self._fade_overlay.setPixmap(pix)
        self._fade_overlay.setGeometry(mw.rect())

        from PySide6.QtGui import QRegion
        from PySide6.QtCore import QPoint
        pm = getattr(mw, 'panel_manager', None)
        if pm and pm.is_any_panel_visible():
            logger.debug(
                f"t={time.perf_counter():.6f} [mask-build slider-animation path] "
                f"sidebar_expanded={pm.sidebar_expanded} "
                f"sidebar.geometry()={pm.sidebar.geometry()}"
            )
            mask = QRegion(mw.rect())
            panels = ['library_panel', 'tags_panel', 'speed_panel',
                      'sleep_panel', 'sprint_panel', 'stats_panel', 'book_detail_panel']
            for attr in panels:
                p = getattr(pm, attr, None)
                if p and p.isVisible():
                    mask -= QRegion(p.geometry())
            if pm.sidebar_expanded:
                mask -= QRegion(pm.sidebar.geometry())
        else:
            mask = QRegion(mw.rect())

        # Punch slider regions out of the overlay so new colors show through immediately
        for s in sliders:
            top_left = s.mapTo(mw, QPoint(0, 0))
            mask -= QRegion(top_left.x(), top_left.y(), s.width(), s.height())
        # The whole volume stack too, whichever page is up (slider, muted icon, sleep/sprint
        # label): m during the fade drains/fills/fades or swaps pages, and that must render
        # live. The icon and label snap to the new theme's colors instead of crossfading.
        vol_stack = getattr(mw, 'vol_stack', None)
        if vol_stack is not None and vol_stack.isVisible():
            top_left = vol_stack.mapTo(mw, QPoint(0, 0))
            mask -= QRegion(top_left.x(), top_left.y(), vol_stack.width(), vol_stack.height())
            self._grab_vol_backing_old(vol_stack, top_left)
        self._fade_overlay.setMask(mask)
        logger.debug(f"t={time.perf_counter():.6f} [mask-build slider-animation path] mask set")

        self._fade_overlay.show()
        logger.debug(f"t={time.perf_counter():.6f} [fade_overlay.raise_ BEFORE slider-animation path]")
        self._fade_overlay.raise_()
        logger.debug(f"t={time.perf_counter():.6f} [fade_overlay.raise_ AFTER slider-animation path]")
        self._save_on_fade = save
        self._fade_anim.setDuration(fade_ms)
        self._fade_anim.start()
        self._theme_fade_anim = self._fade_anim

        # Apply new stylesheet — qproperty colors land on next event loop tick
        self._apply_stylesheets(theme_name, hover=hover)
        self._mark_theme_applied(theme_name, hover)
        # New background under vol_stack, now that the new stylesheet is in place.
        self._grab_vol_backing_new()
        if banner_shown:
            # The live banner moves on top of the fading snapshot. After the vol backing
            # grab, which re-raises the overlay.
            banner.raise_()

        # Track the in-flight fade so it can be completed cleanly if a panel
        # opens before it finishes (see complete_main_fade). _fade_in_flight
        # also gates the deferred _start_color_anims below — if the fade was
        # already completed/cancelled in this same event-loop turn, the
        # deferred callback must NOT then re-reset the sliders to the OLD
        # start colors and re-animate (which was the stranding bug).
        self._fade_in_flight = True
        self._fade_sliders = list(sliders)

        # Defer color animation until QSS has applied
        def _start_color_anims():
            if not self._fade_in_flight:
                return  # fade already completed/interrupted; do not re-strand sliders
            remaining_ms = max(50, fade_ms - 16)
            for s in sliders:
                sid = id(s)
                if sid not in start_colors:
                    continue
                start = start_colors[sid]
                end = {
                    'bg':    QColor(s.bg_color),
                    'fill':  QColor(s.fill_color),
                    'notch': QColor(s.notch_color),
                }
                # Reset to start so the qproperty snap is invisible
                s.bg_color    = start['bg']
                s.fill_color  = start['fill']
                s.notch_color = start['notch']

                anims = self._get_slider_anims(s)
                for key in ('bg', 'fill', 'notch'):
                    anim = anims[key]
                    if anim.state() == QPropertyAnimation.Running:
                        anim.stop()
                    anim.setDuration(remaining_ms)
                    anim.setStartValue(start[key])
                    anim.setEndValue(end[key])
                    anim.start()

        QTimer.singleShot(0, _start_color_anims)

    def complete_main_fade(self):
        """Instantly finish an in-flight main-window theme fade, leaving every
        slider on its correct NEW-theme color. Safe to call any time (no-op if
        no fade is in flight). This is the main-window counterpart to the
        Settings-panel-oriented snap_theme_forward — it must be called whenever
        a panel/sidebar opens mid-fade, because opening a panel while the fade's
        slider color animation is mid-flight (or its deferred start is still
        queued) otherwise strands the slider at an old/intermediate color while
        the rest of the UI is already the new theme. The new-theme slider colors
        live in the applied QSS (as qproperty-bg_color/etc.), so re-applying the
        stylesheet for _active_display_theme_internal re-polishes them to the correct
        values, overriding whatever the stopped animation left behind."""
        # INVESTIGATION LOGGING (2026-07-20 — Option A confirmed NOT sufficient
        # under blur-on live testing; tracing why). Read-only, no logic change.
        logger.warning(
            f"[BLEED-TRACE] complete_main_fade ENTRY "
            f"_fade_in_flight={getattr(self, '_fade_in_flight', None)!r} "
            f"_pending_fade_call={getattr(self, '_pending_fade_call', None)!r} "
            f"_active_display_theme_internal={getattr(self, '_active_display_theme_internal', None)!r} "
            f"_current_theme_name={getattr(self, '_current_theme_name', None)!r} "
            f"_is_hover_active={getattr(self, '_is_hover_active', None)!r}"
        )
        # Panel-open compensation (deferred-restyle narrowing): flush any pending
        # invisible-surface batch synchronously NOW, before the opening panel paints.
        # MUST be before the _fade_in_flight early-return below — a deferred restyle can
        # be pending with NO fade in flight (e.g. rotation with panels closed, then a
        # panel opened), and every panel-open flow routes through here before show().
        self.flush_deferred_restyle()
        if not getattr(self, '_fade_in_flight', False):
            logger.warning("[BLEED-TRACE] complete_main_fade EARLY-RETURN (no fade in flight)")
            return
        self._fade_in_flight = False
        if hasattr(self, '_fade_anim') and self._fade_anim.state() == QPropertyAnimation.Running:
            self._fade_anim.stop()
        # Stop any slider color animations where they are — the repolish below
        # is what actually sets the final color, so their stopped value is moot.
        if hasattr(self, '_slider_anims'):
            for anims in self._slider_anims.values():
                for anim in anims.values():
                    if anim.state() == QPropertyAnimation.Running:
                        anim.stop()
        if hasattr(self, '_fade_overlay'):
            self._fade_overlay.hide()
        self._unfreeze_fade_labels()

        # Fix for a live-traced bug (2026-07-20 — "theme bleeds into the live
        # main window," reproduced independent of blur; NOT YET COMMITTED as of
        # this comment): QPropertyAnimation.stop()
        # (above) does NOT emit `finished`, so _on_fade_finished — the ONLY code
        # that resumes a theme-change call stashed in _pending_fade_call while a
        # fade was in flight (see the _fade_running branch in _on_theme_changed)
        # — never ran. Any hover-preview call queued right as a panel opened was
        # silently orphaned forever: this method's own fallback reapplication
        # below then re-applied self._active_display_theme_internal/_is_hover_active,
        # both STALE (still holding the last hover-preview theme name and
        # hover=True, since the one call that would have corrected them is the
        # one now stuck in _pending_fade_call). That stale reapplication runs
        # through the fast synchronous path (main_window/content_container/
        # sidebar/settings/speed/sleep) — never the deferred path
        # (library/stats/book_detail) — which is why the symptom looked like
        # "Stats/Tags/Library show the wrong theme, Speed/Sleep don't": every
        # panel-open flow calls this method, so every one of them re-triggered
        # the same stale reapplication, but it was only ever visibly wrong next
        # to a deferred-path panel still showing the correct theme.
        #
        # Fix: if a call is pending, hand off to it via a full _on_theme_changed
        # re-call — mirroring _on_fade_finished's own resume pattern exactly —
        # INSTEAD OF this method's own stale fallback reapplication below. The
        # pending call's args are always more authoritative than
        # _active_display_theme_internal/_is_hover_active at this point, for the same
        # reason _on_fade_finished already treats it that way.
        #
        # Safety (verified against the actual guard conditions in
        # _on_theme_changed, not assumed by analogy to _on_fade_finished): the
        # resumed call re-checks _any_animating/_fade_running fresh, and both
        # are guaranteed False here — _fade_in_flight was just cleared two lines
        # above (mirroring _on_fade_finished's own clear-before-resume order),
        # and _any_animating (a panel SLIDE animation) is guaranteed False
        # because every caller of complete_main_fade() is gated by
        # is_overlay_open_or_committed() (panels.py), which already blocks entry
        # if any panel animation is running — complete_main_fade() cannot be
        # reached mid-panel-slide. So the resumed call always falls through both
        # guard branches and applies directly; it cannot loop or re-stash here.
        if self._pending_fade_call is not None:
            pending = self._pending_fade_call
            self._pending_fade_call = None
            # Hover-preview confinement (2026-07-21, see CLAUDE.md "Hover-preview theme
            # application must never reach _schedule_deferred_restyle or any panel-level
            # stylesheet"): a stashed call whose hover flag is True is an abandoned
            # preview — discard rather than replay it. pending[3] is hover (the 6-tuple
            # is theme_name, save, fade_ms, hover, user_initiated, bypass_panel_open_guard
            # — widened 2026-07-22, see the matching comment in _on_fade_finished).
            if pending[3]:
                logger.warning(
                    f"[BLEED-TRACE] complete_main_fade DISCARDING hover-flagged "
                    f"pending call args={pending!r} (confinement — not replayed)"
                )
                return
            logger.warning(
                f"[BLEED-TRACE] complete_main_fade RESUMING pending call args={pending!r}"
            )
            self._on_theme_changed(*pending)
            logger.warning(
                f"[BLEED-TRACE] complete_main_fade RESUME RETURNED "
                f"_active_display_theme_internal={getattr(self, '_active_display_theme_internal', None)!r} "
                f"_is_hover_active={getattr(self, '_is_hover_active', None)!r} "
                f"_pending_fade_call={getattr(self, '_pending_fade_call', None)!r}"
            )
            return

        # Re-polish the slider qproperty colors to the new theme (overrides any
        # stranded intermediate value left by a stopped animation).
        logger.warning(
            f"[BLEED-TRACE] complete_main_fade FALLBACK reapplying "
            f"_active_display_theme_internal={getattr(self, '_active_display_theme_internal', None)!r} "
            f"_is_hover_active={getattr(self, '_is_hover_active', None)!r}"
        )
        self._apply_stylesheets(self._active_display_theme_internal, hover=self._is_hover_active)

    def _apply_stylesheets(self, theme_name, hover=False, force_all_panels=False):
        # TEMP VERIFICATION LOGGING (2026-07-20): marks theme_name as GENUINELY
        # applied — see the no-op guard's [GUARD-MASK-TRACE] logging in
        # _on_theme_changed, which compares against this to distinguish a real
        # duplicate-call no-op from the guard masking a stashed-but-never-applied
        # theme. Only meaningful for non-hover applies (a hover preview applying
        # doesn't mean the pool theme itself was ever painted) — only set when
        # hover is False, matching what the guard actually cares about (the stash
        # scenario under investigation is always hover=False, a snap-back/click).
        # Remove once confirmed/fixed.
        if not hover:
            self._theme_ever_applied = theme_name
        # Stamped at ENTRY, not just at exit (see the exit-side write below for
        # the original rationale) — found live 2026-07-19 that transport_bar_blur.py's
        # cooldown gate was missing every collision where refresh_dirty() landed
        # WHILE a restyle was still running: the exit-side stamp doesn't exist yet
        # at that point, so the gate was still comparing against the PREVIOUS
        # (already-stale, >cooldown-old) restyle's timestamp and passing through.
        # Stamping at entry closes that gap; the exit-side stamp still re-stamps a
        # fresh "just completed" time so the post-completion settle window is
        # still covered from the correct (later, more accurate) instant.
        self._last_apply_stylesheets_at = time.perf_counter()

        # DEBUG perf instrumentation: per-step wall-clock, only computed when the
        # fabulor logger is at DEBUG. `hover` skips the hidden stats/book-detail
        # panels — those are covered by the full hover=False restyle that fires on
        # every hover exit (unhover snapback, click-to-activate, tab-leave), so
        # they can never be opened stale (a panel open requires the sidebar, which
        # requires leaving the themes tab first → leaveEvent → unhover).
        _dbg = logger.isEnabledFor(logging.DEBUG)
        _steps = []
        _t = time.perf_counter()

        def _mark(label, skipped=False):
            nonlocal _t
            if _dbg:
                now = time.perf_counter()
                _steps.append((label, 0.0 if skipped else (now - _t) * 1000, skipped))
                _t = now

        mw = self.main_window
        mw.setStyleSheet(get_base_stylesheet(theme_name))
        _mark("mw.setStyleSheet(base)")
        if hasattr(mw, 'title_bar'):
            mw.title_bar.setStyleSheet(get_title_bar_stylesheet(theme_name))
        if hasattr(mw, 'content_container'):
            # Honor the no-book/empty-state bg-image suppression so a theme change
            # in those states doesn't re-introduce the stripped image.
            mw.content_container.setStyleSheet(
                get_player_stylesheet(theme_name, suppress_bg_image=getattr(mw, '_bg_suppressed', False))
            )
        _mark("title_bar + content_container")
        if hasattr(mw, '_reload_button_icons'):
            mw._reload_button_icons(theme_name)
        _mark("_reload_button_icons")
        # chapter_list_widget stays on the FAST path unconditionally: update_theme() is
        # ~0.1ms (delegate color set + update()) and it's a real overlay that CAN be open
        # during a theme change, so keeping it fast removes the "chapter list opened before
        # the deferred batch ran" staleness case for free. (Was previously not-hover-gated;
        # now runs on hover too — harmless at 0.1ms, and it can be visible under the fade.)
        if hasattr(mw, 'chapter_list_widget'):
            # theme_name (this call's own argument), NOT self.get_current_theme() —
            # get_current_theme() resolves _active_display_theme_internal, which
            # _mark_theme_applied only writes AFTER this method returns (see the
            # call sites), so it still holds the PREVIOUS apply's theme at this
            # point. Reading it here made dropdown_text/dropdown_time_text/
            # dropdown_curr_chap always lag one theme change behind. Fixed
            # 2026-07-21 — see NOTES.md.
            from ..themes import _resolve_theme
            theme_dict = _resolve_theme(theme_name)
            mw.chapter_list_widget.update_theme(theme_dict)
            _mark("chapter_list_widget")
        else:
            _mark("chapter_list_widget", skipped=True)
        if hasattr(mw, 'sidebar'):
            logger.debug(f"t={time.perf_counter():.6f} [apply_stylesheets sidebar BEFORE]")
            mw.sidebar.setStyleSheet(get_sidebar_stylesheet(theme_name))
            logger.debug(f"t={time.perf_counter():.6f} [apply_stylesheets sidebar AFTER]")
        _mark("sidebar")
        if hasattr(mw, '_set_chapter_ui_active'):
            mw._set_chapter_ui_active(mw._chapter_ui_active)
        _mark("_set_chapter_ui_active")
        # settings_panel stays on the FAST path unconditionally: the Themes tab IS
        # settings_panel, so a hover preview that skips it silently defeats the whole
        # point of hovering (the preview never shows on the very panel the user is
        # looking at). This must run on every hover, not just non-hover — do NOT move
        # it into _apply_stylesheets_deferred (which is not-hover-gated) again.
        #
        # REGRESSION (found 2026-07-18, live-reported): the RANK-1 deferred-restyle
        # narrowing moved this whole block into _apply_stylesheets_deferred alongside
        # library_panel/stats_panel/book_detail_panel, which WERE already correctly
        # hover-gated before the narrowing. settings_panel/speed_panel/sleep_panel had
        # NO hover gate before the narrowing (confirmed via `git show <narrowing
        # commit>^` — the old loop ran unconditionally) — moving it into the
        # always-not-hover deferred method silently added a hover-skip that never
        # existed, breaking the Themes tab's own hover preview. Moved back here to
        # restore the original, intentional behavior.
        #
        # HOVER EXCLUDES speed_panel/sleep_panel ENTIRELY (2026-08-04, write-path
        # confinement follow-up — see review/Design_260804_write_path_confinement.md
        # and NOTES.md 2026-08-04 "the actual root cause"). Settings' Themes tab is
        # the ONLY panel ever visible during a hover — confirmed live, repeatedly, no
        # exceptions (also now a standing CLAUDE.md rule). The live-paint loop below
        # already skipped a hidden panel's setStyleSheet() call, but until this fix
        # `self._pending_panel_sheet` (the stash consumed by `apply_pending_panel_
        # sheet()` the next time Speed/Sleep opens) was still built and overwritten
        # from `get_speed_stylesheet(theme_name)`/`get_sleep_stylesheet(theme_name)`
        # on EVERY hover tick, with no hover gate on the stash itself — so a
        # genuinely-suppressed unhover (e.g. a real leaveEvent misclassified as a
        # blur-grab synthetic by `_on_themes_tab_left`'s hidden-widget branch, logged
        # but not corrected by `[SWATCH-LEAVE-SUSPECT]`) left Speed/Sleep's NEXT
        # open painted with whatever theme was last hovered, sometimes for 90+
        # seconds until an unrelated event forced a fresh hover=False apply.
        # Confirmed live 2026-08-04: `_current_theme_name`/`_active_display_theme_
        # internal` mismatched for over a minute after exactly this leaveEvent
        # misclassification, and `[PANEL-SHEET-STASH]` kept re-writing `speed_panel`/
        # `sleep_panel`'s entries with the stuck hover theme the whole time. This is
        # not a timing bug or a stale-cache bug — Speed/Sleep simply had no reason to
        # be part of this call at all when hover=True, the same way Stats/Tags/Book
        # Detail already aren't (they're never called during a hover in the first
        # place, via the `theme_applied` signal path instead). Do NOT reintroduce a
        # visibility check or any other after-the-fact guard here — the fix is
        # omission, not correction: when hover=True, speed_panel/sleep_panel are not
        # in `panel_sheets` at all, so neither the live-paint loop nor the stash below
        # can ever touch them with a hover value, by construction.
        if hover:
            panel_sheets = {
                'settings_panel': get_settings_stylesheet(theme_name),
            }
        else:
            panel_sheets = {
                'settings_panel': get_settings_stylesheet(theme_name),
                'speed_panel': get_speed_stylesheet(theme_name),
                'sleep_panel': get_sleep_stylesheet(theme_name),
                'sprint_panel': get_sprint_stylesheet(theme_name),
            }
        # SPURIOUS-ENTEREVENT GUARD (2026-07-20 — the "heartbeat" bug; see
        # NOTES.md for the full confirmed mechanism). settings_panel
        # .setStyleSheet() below forces Qt to re-run its style/geometry cascade
        # through the whole settings_panel subtree — including every ThemeItem
        # theme-pool button — which re-evaluates hit-testing for whatever's
        # under the cursor and can fire a SPURIOUS, fully realistic-looking
        # leaveEvent+enterEvent pair on a widget the cursor never actually left.
        # Confirmed live: the spurious pair is indistinguishable from a real
        # quick leave-and-return by shape alone (both fire, same cursor
        # position) — leave-presence is NOT a reliable discriminator on its
        # own. _spurious_enter_guard_until (a perf_counter() deadline, mirroring
        # the feedback-loop guard's _grab_suppress_until pattern from earlier
        # tonight) is the load-bearing signal instead, since it's derived from
        # code we control precisely rather than from event shape. ThemeItem
        # checks this window AND compares cursor position against the position
        # its own leaveEvent reported moments earlier, so a genuine same-widget
        # re-hover that happens to land in this narrow (~15ms) window by pure
        # coincidence is not swallowed — only an enter at the SAME position as
        # the immediately-preceding leave, inside this window, is treated as
        # synthetic.
        #
        # try/finally guarantees the flag is always cleared, even if something
        # in this block raises — mirrors the feedback-loop guard fix earlier
        # tonight exactly, for the same reason: a stuck-True guard here would
        # silently and permanently swallow real enterEvents on every theme
        # button, which given how routinely _apply_stylesheets(hover=False)
        # fires in normal use would break hover-preview entirely, not just the
        # spurious case.
        try:
            self.main_window._spurious_enter_guard_until = time.perf_counter() + _SPURIOUS_ENTER_GUARD_S
            # Stash FIRST, unconditionally. ThemeManager is constructed (app.py:379)
            # long before these panels are built (app.py:682), so an early
            # _apply_stylesheets sees getattr(...) is None for all three. Recording the
            # sheet only inside the loop meant those calls stashed nothing, and the
            # panels were later built with no stylesheet at all — reported live as the
            # settings panel opening unstyled on some launches but not others (a race
            # against which apply landed first, hence intermittent).
            #
            # MERGE, not replace, when hover=True (2026-08-04, same fix as above):
            # panel_sheets only has 'settings_panel' during a hover, since speed_panel/
            # sleep_panel/sprint_panel are deliberately excluded from it entirely now. A
            # bare `dict(panel_sheets)` here would WIPE OUT those panels' existing,
            # correct (committed-theme) stash entries on every single hover
            # tick, leaving them with NOTHING to apply the next time any of them
            # opens — the exact "panel opens unstyled" regression the comment above
            # already documents, reintroduced via a different path. update() preserves
            # whatever was already stashed for the keys this call never touches.
            if self._pending_panel_sheet is None:
                self._pending_panel_sheet = {}
            self._pending_panel_sheet.update(panel_sheets)
            logger.warning(
                f"[PANEL-SHEET-STASH] wrote theme_name={theme_name!r} hover={hover} "
                f"_is_hover_active={getattr(self, '_is_hover_active', None)!r} "
                f"_current_theme_name={getattr(self, '_current_theme_name', None)!r}"
            )
            for attr, sheet in panel_sheets.items():
                w = getattr(mw, attr, None)
                if not w:
                    continue
                # HOVER: only restyle a panel that is actually on screen (2026-08-01).
                # This loop ran unconditionally, so every hover tick re-polished the
                # subtrees of all three — but the one-overlay gate
                # (is_any_full_panel_visible) guarantees only ONE of settings/speed/
                # sleep can be visible at a time, and a theme hover happens on the
                # Themes tab INSIDE settings_panel, so speed_panel and sleep_panel are
                # necessarily hidden. Restyling them cost ~2/3 of this step's ~215ms for
                # something nobody can see, and a hidden panel is restyled on its own
                # open path anyway.
                #
                # Applies to snapback too, not just hover (measured 2026-08-01): a
                # snapback is hover=False, so gating on hover alone left it restyling
                # all three every time — 230-252ms, and the user's report was that
                # SNAPBACK is the worst case. An invisible panel is equally invisible
                # whichever call is running.
                #
                # A skipped panel MUST be caught up before it is next shown. Do not
                # assume _flush_pending_restyle covers it — checked, and it does not:
                # _apply_stylesheets_deferred only restyles library_panel and the
                # stats/book_detail targets, never settings/speed/sleep. The catch-up
                # is this class's own _pending_panel_sheet, applied by
                # apply_pending_panel_sheet() from each _start_*_entry.
                if not force_all_panels and not w.isVisible():
                    continue  # already stashed above; caught up before it is shown
                w.setStyleSheet(sheet)
        finally:
            self.main_window._spurious_enter_guard_until = time.perf_counter() + _SPURIOUS_ENTER_GUARD_S
        _mark("settings/speed/sleep panels")
        section = getattr(mw, 'excluded_books_section', None)
        popup = getattr(mw, 'excluded_books_popup', None)
        if section or popup:
            from ..themes import _resolve_theme
            theme = _resolve_theme(theme_name)
            if section:
                section.set_theme(theme)
            if popup:
                popup.set_theme(theme)

        # Re-stamp at exit too (see the entry-side stamp above for why BOTH sites
        # are needed, added 2026-07-19). This second write moves the timestamp
        # forward to the actual completion instant, so the post-completion settle
        # window transport_bar_blur.py's cooldown gate gives Qt's repaint/repolish
        # backlog is measured from when the restyle really finished, not from when
        # it started.
        self._last_apply_stylesheets_at = time.perf_counter()

        if _dbg:
            total = sum(ms for _, ms, _ in _steps)
            parts = "  ".join(
                f"{lbl}={'SKIP' if sk else f'{ms:.1f}ms'}" for lbl, ms, sk in _steps
            )
            logger.debug(
                f"[_apply_stylesheets hover={hover}] total={total:.1f}ms  {parts}"
            )

    def _apply_stylesheets_deferred(self, theme_name):
        """The invisible-surface half of the theme apply, extracted from
        _apply_stylesheets so it can run in a deferred batch AFTER the flow animation
        (book-load) or on the next event-loop turn (rotation/T), instead of blocking
        the synchronous visible apply. Styles only currently-hidden, hover-agnostic
        surfaces: library, stats/book_detail. (settings/speed/sleep panels moved BACK
        to the fast path — see the REGRESSION comment there — because unlike these
        three, they must restyle on hover too.) Runs only for non-hover theme changes
        (hover keeps its own narrowing + _on_theme_unhovered restyle)."""
        _dbg = logger.isEnabledFor(logging.DEBUG)
        _steps = []
        _t = time.perf_counter()

        def _mark(label):
            nonlocal _t
            if _dbg:
                now = time.perf_counter()
                _steps.append((label, (now - _t) * 1000))
                _t = now

        mw = self.main_window
        if hasattr(mw, 'library_panel'):
            mw.library_panel.setStyleSheet(get_library_stylesheet(theme_name))
            mw.library_panel.update_progress_bar_theme()
        _mark("library_panel")
        ss_stats = get_stats_stylesheet(theme_name)
        for attr in ('stats_panel', 'book_detail_panel'):
            target = getattr(mw, attr, None)
            if target:
                target.setStyleSheet(ss_stats)
        # The "Recently finished" scroll rows' edge-scroll arrows use per-widget
        # instance stylesheets that the plain QSS repolish above does NOT reach —
        # they're refreshed by stats_panel.on_theme_changed, driven on every live
        # (non-hover) theme change by the theme_applied signal connection (see the
        # TAIL in _run_deferred_restyle). Do NOT re-add a direct call here — the
        # signal path is the single owner (see NOTES.md).
        _mark("stats + book_detail panels")

        if _dbg:
            total = sum(ms for _, ms in _steps)
            parts = "  ".join(f"{lbl}={ms:.1f}ms" for lbl, ms in _steps)
            logger.debug(f"[_apply_stylesheets_deferred] total={total:.1f}ms  {parts}")

    def _schedule_deferred_restyle(self, theme_name):
        """Arm the invisible-surface restyle batch to run once, off the synchronous
        visible apply path. Coalescing: multiple rapid triggers collapse to one batch
        with the last-requested theme (nothing invisible was shown in between). Uses a
        uniform singleShot(0); _run_deferred_restyle itself defers if a flow animation
        is still running (see there) so the ~355ms batch never lands mid-animation."""
        self._deferred_restyle_theme = theme_name  # last-write-wins
        if self._deferred_restyle_pending:
            return                                  # already queued — coalesce
        self._deferred_restyle_pending = True
        QTimer.singleShot(0, self._run_deferred_restyle)

    def _run_deferred_restyle(self):
        """Run the pending invisible-surface batch + the TAIL, once. No-op if nothing
        pending. CRITICAL: if a book-load flow animation is still running, do NOT run
        now — leave the flag armed and return; the progress-slider _flow_anim.finished
        connection (wired in MainWindow) re-invokes this after the animation completes,
        so the ~355ms batch lands AFTER the animation, never freezing it. rotation/T
        fire with no animation, so they run immediately on the singleShot(0) turn.

        ALSO defers while a theme FADE (_fade_in_flight, set by
        _do_fade_with_slider_animation) is running — found 2026-07-18: this guard used
        to check ONLY the flow animation, so a fade (750ms) that outlasted a book's own
        flow animation (as short as ~300ms — a plain MP3 with no cover reaches
        _on_file_ready fast enough to have already finished by the time this method's
        flow-animation wait clears) still got its flush landed mid-fade, producing a
        visible jump partway through the transition. _on_fade_finished re-invokes this
        method when the fade ends, mirroring the flow animation's own finished-signal
        wiring (app.py) — required so a restyle held back ONLY by the fade (no flow
        animation involved, e.g. a plain rotation from an idle screen) isn't stranded
        pending forever."""
        if not self._deferred_restyle_pending:
            return
        mw = self.main_window
        slider = getattr(mw, 'progress_slider', None)
        flow = getattr(slider, '_flow_anim', None)
        if flow is not None and flow.state() == QPropertyAnimation.Running:
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _run_deferred_restyle: "
                         f"DEFERRED (flow_anim still Running)")
            return  # animation still running — stay armed; _flow_anim.finished re-fires us
        if getattr(self, '_fade_in_flight', False):
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _run_deferred_restyle: "
                         f"DEFERRED (fade still in flight)")
            return  # fade still running — stay armed; _on_fade_finished re-fires us
        # And while a volume mute/unmute transition runs (2026-11-02, fabulor.log 09:50:27):
        # T then m, the fade finished mid-fill and this ~155ms flush froze the fill for
        # 173ms. No signal marks the end of a transition, so re-check every 50ms, same as
        # _rotate_theme's volume deferral. Coalesced: one retry timer at a time.
        volume_busy = getattr(mw, "_volume_mute_transition_running", None)
        if volume_busy is not None and volume_busy():
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _run_deferred_restyle: "
                         f"DEFERRED (volume transition)")
            if not getattr(self, "_restyle_waiting_for_volume", False):
                self._restyle_waiting_for_volume = True
                QTimer.singleShot(50, self._retry_restyle_after_volume)
            return
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} _run_deferred_restyle: "
                     f"proceeding via NATURAL path (flow_anim.finished or no-anim turn)")
        self._flush_deferred_restyle_now()

    def _retry_restyle_after_volume(self):
        self._restyle_waiting_for_volume = False
        self._run_deferred_restyle()

    def apply_pending_panel_sheet(self, panel):
        """Catch `panel` up on any settings/speed/sleep/sprint stylesheet it missed
        while hidden. Called from each _start_*_entry BEFORE show().

        _apply_stylesheets skips a hidden settings/speed/sleep/sprint panel (measured
        2026-08-01, pre-sprint: restyling settings/speed/sleep cost ~215-250ms per
        hover AND per snapback, for panels the one-overlay gate guarantees are
        invisible; sprint_panel added 2026-08-10 shares the same skip and the same
        need for this catch-up). That skip is only safe if the panel is caught up
        before it paints — this is that catch-up.

        Deliberately separate from flush_deferred_restyle: that drains the deferred
        INVISIBLE-SURFACE batch (library/stats/tags/book_detail) and does not touch
        these panels at all, so it cannot serve as the catch-up here. Checked,
        not assumed.

        _pending_panel_sheet is a dict keyed by objectName (2026-08-03, the
        settings/speed/sleep stylesheet split — each panel now gets its own
        function's output, not one shared string; sprint_panel joined the same
        split 2026-08-10). Keyed by `panel.objectName()` rather than by
        caller-supplied attribute name, since callers pass the widget itself, not
        its MainWindow attribute name — and objectName() is exactly
        'settings_panel'/'speed_panel'/'sleep_panel'/'sprint_panel', verified against
        main_window_builders.py/speed_controls.py/sleep_timer.py/sprint_panel.py's
        own setObjectName calls.
        """
        pending = getattr(self, '_pending_panel_sheet', None)
        if not pending or panel is None:
            return
        # Consuming pop, not a plain get: without this, the same entry was
        # reapplied on EVERY subsequent open of that panel type for the rest
        # of the session, not just the one open that genuinely needed to
        # catch up — confirmed live 2026-09-22, one real stash write followed
        # by 6+ redundant re-applications over the next ~40s of normal panel
        # use, each a real setStyleSheet() call (~60-90ms measured via
        # cProfile) on a panel nobody could see. The stash is a one-shot
        # catch-up per panel per theme change, not a cache to keep serving.
        sheet = pending.pop(panel.objectName(), None)
        if sheet:
            logger.warning(
                f"[PANEL-SHEET-CATCHUP] applying stash to panel={panel.objectName()!r} "
                f"_current_theme_name={getattr(self, '_current_theme_name', None)!r} "
                f"_is_hover_active={getattr(self, '_is_hover_active', None)!r}"
            )
            panel.setStyleSheet(sheet)

    def flush_deferred_restyle(self):
        """Force the pending batch to run synchronously NOW, bypassing the animation
        wait. This is the panel-open compensation: called before any panel's show()
        (from complete_main_fade and each _start_*_entry) so a panel opened before the
        deferred batch ran can never paint stale colors. Correctness wins over the rare
        mid-animation freeze here — it only fires when a panel-open genuinely races a
        still-pending batch, and only for that first open. No-op if nothing pending."""
        if not self._deferred_restyle_pending:
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} flush_deferred_restyle: "
                         f"NOOP (nothing pending)")
            return
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} flush_deferred_restyle: "
                     f"FORCING (was pending) — this is the panel-open compensation firing")
        self._flush_deferred_restyle_now()

    def _flush_deferred_restyle_now(self):
        """Run the batch + TAIL exactly once and clear the flag. Shared by the deferred
        path (_run_deferred_restyle) and the forced path (flush_deferred_restyle)."""
        _t0 = time.perf_counter()
        self._deferred_restyle_pending = False
        theme_name = self._deferred_restyle_theme
        self._deferred_restyle_theme = None
        if theme_name is None:
            logger.debug(f"[STUTTER-TRACE] t={_t0:.6f} _flush_deferred_restyle_now: NOOP (theme_name None)")
            return
        logger.debug(f"[STUTTER-TRACE] t={_t0:.6f} _flush_deferred_restyle_now: ENTRY theme={theme_name!r}")
        self._apply_stylesheets_deferred(theme_name)
        # TAIL (moved out of _on_theme_changed): hidden-panel visual sync.
        if hasattr(self.main_window, '_refresh_panel_visuals'):
            self.main_window._refresh_panel_visuals(theme_name)
        from ..themes import _resolve_theme
        self.theme_applied.emit(_resolve_theme(theme_name))
        self.update_theme_list_visuals()
        logger.debug(f"[_run_deferred_restyle] flushed batch for theme")
        _t1 = time.perf_counter()
        logger.debug(f"[STUTTER-TRACE] t={_t1:.6f} _flush_deferred_restyle_now: EXIT "
                     f"total={(_t1 - _t0) * 1000:.1f}ms")

    def toggle_theme_selection(self, theme_name):
        """Toggle a theme's presence in the rotation pool."""
        if theme_name in self.selected_themes:
            if len(self.selected_themes) > 1: # Ensure we don't make the list empty
                self.selected_themes.remove(theme_name)
                # If we removed the session theme, pick a new one from the remaining pool
                if self._current_theme_name == theme_name:
                    self._current_theme_name = random.choice(self.selected_themes)
                    self._on_theme_changed(self._current_theme_name, save=False,
                                            bypass_panel_open_guard=True)
            # If it's the last selected theme, we don't remove it (pool cannot be empty)
        else:
            # Add to pool, but do NOT change the session active theme on left-click
            self.selected_themes.append(theme_name) 

        # Save the pool as a comma-separated string
        self.config.set_theme(",".join(self.selected_themes))
        self.update_theme_list_visuals()

    def select_all_themes(self):
        self.selected_themes = list(THEMES.keys())
        self.config.set_theme(",".join(self.selected_themes))
        self.update_theme_list_visuals()

    def deselect_all_themes(self):
        # Fallback to the current theme or a default so the list is never empty
        self.selected_themes = [self._current_theme_name]
        self.config.set_theme(",".join(self.selected_themes))
        self.update_theme_list_visuals()

    def set_rotation_interval(self, minutes):
        """Update the rotation interval and restart the timer if necessary."""
        self.config.set_theme_rotation_interval(minutes)
        self.rotation_timer.stop()
        
        if minutes > 0:
            # Convert minutes to milliseconds
            self.rotation_timer.start(minutes * 60 * 1000)
        
        self.update_interval_visuals()
    def _on_theme_right_clicked(self, theme_name):
        """Selects a theme and immediately activates it."""
        # A hover preview may still be queued (debounce hasn't fired yet) or
        # in flight for this or another swatch the cursor swept over en route.
        # Cancel it so a stale delayed preview can't land after this commit and
        # win the last-write race on _active_display_theme_internal / the underline.
        self._hover_debounce_timer.stop()
        self._pending_hover_theme = None
        if theme_name not in self.selected_themes:
            self.selected_themes.append(theme_name)
            self.config.set_theme(",".join(self.selected_themes))
        self._current_theme_name = theme_name
        self._recent_themes.append(theme_name)
        self._cover_theme_active = False
        # Mark this as a deliberate selection so it INTERRUPTS any in-flight fade
        # rather than stashing behind it (see _selection_in_progress). try/finally so
        # an exception in the apply cannot strand the flag and turn every later
        # snapback into an interrupt.
        self._selection_in_progress = True
        try:
            self._on_theme_changed(theme_name, save=False, bypass_panel_open_guard=True)
        finally:
            self._selection_in_progress = False
        # REGRESSION DETECTOR (2026-07-28, kept at DEBUG). `applied` is the
        # authoritative "did this click's theme actually get painted" signal:
        # _theme_ever_applied is written only where _apply_stylesheets genuinely runs
        # for a non-hover call. `applied=False` here means the selection was stashed
        # behind an in-flight fade and will land late, against a theme the user has
        # already moved on from — which is exactly how the 2026-07-28 "my right-clicks
        # are missing" bug presented (ten consecutive clicks each applying the PREVIOUS
        # click's theme). If that ever recurs, this line is how it is spotted:
        #     grep 'OUTCOME' fabulor.log | grep 'applied=False'
        # should be empty for right-click selections.
        logger.debug(
            f"[CLICK-TRACE] _on_theme_right_clicked OUTCOME theme_name={theme_name!r} "
            f"applied={getattr(self, '_theme_ever_applied', None) == theme_name} "
            f"ever_applied={getattr(self, '_theme_ever_applied', None)!r} "
            f"t={time.perf_counter():.6f}"
        )
        self._restart_rotation_timer()
        self.update_theme_list_visuals()
        self.update_interval_visuals()

    def update_interval_visuals(self):
        current_interval = self.config.get_theme_rotation_interval()
        for mins, btn in self.interval_widgets.items():
            btn.setProperty("selected", mins == current_interval)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _set_kbdnav_swatch_hover(self, widget) -> None:
        """Give `widget` the same visual look a mouse hover would, and take it away from
        whichever swatch had it before — the visual half of keyboard navigation inside the
        swatch grid (see MainWindow._handle_themes_swatch_arrows). No traveling-marker
        involvement here at all (a live design call, 2026-09-06): the grid's own hover-style
        look is judged sufficient on its own as "where the keyboard cursor is."

        Drives a real QSS PROPERTY (`kbdnav_hover`), not `Qt.WA_UnderMouse` — that attribute
        was tried first, on the theory that it's what Qt's style engine consults for `:hover`
        matching and so could be set directly to fake one. Confirmed WRONG by direct offscreen
        pixel comparison (2026-09-06): setting it plus unpolish()/polish() — and separately,
        dispatching a real `QEnterEvent` via `sendEvent()` — both produced byte-identical
        output to the unhovered state; neither actually painted `:hover`'s background. A
        property is the mechanism already proven to work in this exact file for the same shape
        of "look hovered/selected without a real event," via `update_theme_list_visuals`'s
        `selected`/`active_display` properties — `unpolish`/`polish` reliably repaints THOSE,
        so `kbdnav_hover` reuses that same working path instead of the broken one."""
        prev = self._kbdnav_hovered_widget_ref
        if prev is not None and prev is not widget:
            prev.setProperty("kbdnav_hover", False)
            prev.style().unpolish(prev)
            prev.style().polish(prev)
        if widget is not None:
            widget.setProperty("kbdnav_hover", True)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self._kbdnav_hovered_widget_ref = widget

    def kbdnav_enter_swatch(self, widget) -> None:
        """Arrival at `widget` via keyboard navigation inside the swatch grid — applies the
        synthetic hover look (_set_kbdnav_swatch_hover) AND feeds the SAME debounced-preview
        pipeline a real mouse hover uses, so the two hover triggers stay a single mechanism
        rather than two independently-tuned ones. `widget` is either a real theme ThemeItem
        (routes to _on_theme_hovered, keyed by theme_name) or `cover_pool_btn` (routes to
        _on_cover_pool_btn_hovered, which no-ops the preview half when there's no cover theme
        to show but still cancels any stale queued hover — exactly what the mouse path does).

        Sets the synthetic hover look AFTER dispatching, not before: `_on_cover_pool_btn_
        hovered` applies its preview SYNCHRONOUSLY (no debounce, unlike a real theme swatch),
        and that apply's settings_panel.setStyleSheet() repolish would otherwise clobber an
        attribute set moments earlier in the same call stack — confirmed live 2026-09-06, the
        same underlying mechanism _fire_pending_hover's own re-assert exists for (see its
        comment). `_on_theme_hovered` only ever QUEUES a debounced preview here — it never
        applies synchronously — so setting the look before or after it makes no difference for
        a real theme swatch today, but ordering it after keeps both branches identical and
        correct regardless."""
        if widget is self.cover_pool_btn:
            self._on_cover_pool_btn_hovered()
        else:
            self._on_theme_hovered(widget.theme_name)
        self._set_kbdnav_swatch_hover(widget)

    def kbdnav_exit_swatch_grid(self) -> None:
        """Leaving the swatch grid entirely via keyboard (Up from row 0, Left from the
        cover-pool row, Tab/Down out the bottom) — reverts the preview, same as a real mouse
        leaveEvent does. Clears the synthetic hover look first so no swatch is left visually
        stuck hovered.

        Calls `_on_theme_unhovered()` DIRECTLY rather than going through
        `_on_themes_tab_left` (swatch_box's real leaveEvent handler) — that was the first
        version of this method and it was a real, live-reproduced bug (2026-09-06, "neither
        arrow nor tab exits work... the previewed theme not reverting"). `_on_themes_tab_left`
        exists to answer "was this REAL mouse leaveEvent genuine, or a blur-grab artifact /
        stationary-cursor jitter?" — its whole mechanism is built around comparing the actual
        mouse's CURRENT position against where it last genuinely entered the box
        (`_last_swatch_pos`). A keyboard-driven exit has nothing to do with where the mouse
        physically is: if the user hovered the box with the mouse at some point this session
        and then switched to arrow keys without moving it since, the real cursor sits well
        within `_MOUSE_JITTER_PX` of `_last_swatch_pos` forever, and every keyboard exit was
        silently swallowed by that guard as if it were a stationary-cursor artifact — the
        keyboard action was correct throughout, the reused mouse-leave heuristic was not.
        Unlike a real leaveEvent, a keyboard exit is unambiguous on its own (no jitter, no
        blur-grab race is possible for it), so it doesn't need — and must not go through —
        any of that disambiguation."""
        self._set_kbdnav_swatch_hover(None)
        self._on_theme_unhovered()

    def kbdnav_toggle_swatch(self, widget) -> None:
        """Space on a swatch — the keyboard equivalent of a LEFT click (toggle pool
        membership). Split from Enter (kbdnav_select_swatch, the right-click equivalent) per a
        live design correction 2026-09-06: both keys originally did this same action, which
        the user caught as a design gap after the rest of the tab's keyboard nav was already
        confirmed working — mouse left/right-click are two clearly different actions here, so
        the two keys should be too. Routes to the same slot the click signal already uses
        (`_on_cover_pool_btn_clicked`) rather than duplicating its logic."""
        if widget is self.cover_pool_btn:
            self._on_cover_pool_btn_clicked()
        else:
            self.toggle_theme_selection(widget.theme_name)

    def kbdnav_select_swatch(self, widget) -> None:
        """Enter on a swatch — the keyboard equivalent of a RIGHT click (select this theme AND
        activate it now), never Space's toggle-membership action. See kbdnav_toggle_swatch's
        docstring for why these were split. Routes to the same slots the right-click signals
        already use (`_on_cover_pool_btn_right_clicked`, `_on_theme_right_clicked`)."""
        if widget is self.cover_pool_btn:
            self._on_cover_pool_btn_right_clicked()
        else:
            self._on_theme_right_clicked(widget.theme_name)

    def _on_theme_hovered(self, theme_name):
        """Queue a debounced theme preview. Sweeping across several names only
        restyles for the one the cursor settles on (see _fire_pending_hover)."""
        self._pending_hover_theme = theme_name
        self._hover_seen_at = time.perf_counter()
        # Cursor position at the most recent genuine swatch enter — the reference point
        # _on_themes_tab_left uses to tell a real mouse-out from a blur-grab synthetic
        # leave. See that method for the full mechanism.
        self._last_swatch_pos = QCursor.pos()
        self._hover_debounce_timer.start()  # restart on each enter → coalesces the sweep

    def _hover_call_is_stale(self, theme_name, hover):
        """True for a hover call arriving once a Settings close has started. Previews only
        originate in the open Themes tab, so such a call is stale by construction. Records a
        tripwire: with _fire_pending_hover's guard in place nothing should get here, so a
        line means a path we don't know about. Non-hover calls are never stale."""
        if not hover:
            return False
        pm = getattr(self.main_window, "panel_manager", None)
        if pm is None or pm.settings_accepts_hover_preview():
            return False
        name = theme_name if isinstance(theme_name, str) else "<cover theme>"
        logger.warning(f"[HOVER-TRACE] hover call for {name!r} DROPPED: Settings is closing")
        record_tripwire("HOVER-REPLAY-DROPPED-SETTINGS-CLOSING",
                        f"queued hover call {name!r} dropped during a Settings close")
        return True

    def _fire_pending_hover(self):
        """Debounce timer elapsed without a newer hover — run the real preview."""
        theme_name = self._pending_hover_theme
        if theme_name is None:
            return
        self._pending_hover_theme = None
        if logger.isEnabledFor(logging.DEBUG) and self._hover_seen_at is not None:
            wait_ms = (time.perf_counter() - self._hover_seen_at) * 1000
            logger.debug(
                f"[hover debounce] firing preview for {theme_name!r} "
                f"{wait_ms:.1f}ms after last enterEvent"
            )
        # A preview must not land once a Settings close has started: it would stay on the
        # main window with Settings gone (live 2026-10-30: a swatch enter in the dismiss
        # settle gap re-armed this debounce, which fired mid-slide). Nothing was applied yet,
        # so dropping needs no undo; the close flow already snapped back to the active theme.
        pm = getattr(self.main_window, "panel_manager", None)
        if pm is not None and not pm.settings_accepts_hover_preview():
            logger.warning(f"[HOVER-TRACE] preview for {theme_name!r} DROPPED: Settings is closing")
            record_tripwire("HOVER-PREVIEW-DROPPED-SETTINGS-CLOSING",
                            f"hover preview {theme_name!r} dropped during a Settings close")
            return
        fade = int(self.config.get_theme_fade_duration() * 0.5)
        self._on_theme_changed(theme_name, save=False, fade_ms=fade, hover=True)
        # Re-assert the synthetic keyboard-hover look AFTER the real apply above, not before
        # — settings_panel.setStyleSheet() inside _apply_stylesheets repolishes the whole
        # subtree unconditionally on every hover preview (see that method's own "FAST PATH"
        # comment), and a full repolish makes Qt's style engine re-evaluate `:hover` against
        # its OWN internal mouse-tracking state, which has no idea a WA_UnderMouse was set
        # by hand — it silently clears back to "not hovered" the instant this fires. Reported
        # live 2026-09-06 ("sometimes it starts working... then it goes away") and confirmed
        # to land exactly on this debounce boundary — a synthetic hover applied only at
        # arrival time cannot survive the very next preview restyle, so it has to be
        # reasserted every time one lands, not just once per keyboard move.
        if self._kbdnav_swatch_pos is not None:
            self._set_kbdnav_swatch_hover(self._kbdnav_hovered_widget_ref)

    def _theme_genuinely_settled_on_committed(self):
        """True only when the last thing that actually painted was the COMMITTED
        theme (`get_committed_theme()`), applied as a non-hover call, with no fade
        currently running. This is deliberately NOT just `not _fade_in_flight` —
        see call_when_theme_settled's docstring for the live-reproduced bug this
        distinction fixes (2026-08-05, "hover arrives mid-dismiss-wait").

        `get_committed_theme()` returns `self._current_theme_name` directly (see
        its own docstring) — confirmed the same field, not a different
        similarly-named one, before building this predicate on top of it; this
        session's own history includes more than one bug caused by exactly that
        kind of naming mix-up, so the check was done explicitly rather than
        assumed.

        `_active_display_theme_internal`/`_is_hover_active` are written together,
        ONLY by `_mark_theme_applied`, immediately after a genuine `_apply_
        stylesheets` call for `(theme_name, hover)` — never before, never
        speculatively (see that method's own docstring). So this predicate is
        true exactly when: no animation is currently running, AND the most
        recent real paint was the committed theme, AND that paint was not itself
        a hover preview (ruling out the edge case where a hover happens to land
        on the same theme name as the committed one)."""
        return (
            not self._fade_in_flight
            and self._active_display_theme_internal == self.get_committed_theme()
            and not self._is_hover_active
        )

    def call_when_theme_settled(self, callback):
        """Invoke `callback` once the theme has genuinely settled back onto the
        COMMITTED theme (see `_theme_genuinely_settled_on_committed`) — NOT merely
        once no fade (`_fade_in_flight`) happens to be running. Synchronous and
        immediate when already settled. Mirrors PanelManager.
        call_when_panels_settled (2026-08-05, corrected snapback-timing spec v2 —
        see review/Design_260805_snapback_timing_v2.md) — see that method's own
        docstring for the full "predicate re-check, not a bare `finished`
        subscription" reasoning, which applies identically here: `_fade_anim.
        stop()` (called whenever a newer call interrupts an in-flight fade — see
        `_hover_may_interrupt` in `_on_theme_changed`) does not emit `finished`,
        so a signal-based resume would be silently dropped exactly when a fast
        dismiss-during-hover-out sequence stops one fade to start the snapback's
        own.

        Used by Esc/gutter-dismiss (`PanelManager._close_settings_flow`) to block
        its own action until a genuine hover-out's snapback has visibly finished,
        not just until `_on_theme_unhovered()` returns — returning only means the
        call was ISSUED (a new 200ms fade started), not that it has painted yet.

        CORRECTED (2026-08-05, live-reproduced by Pryme: "The Eyrie hovered,
        falls to main screen, corrects after"): the original v2 predicate here
        was bare `not self._fade_in_flight`, which cannot distinguish "the
        snapback I'm waiting for has settled" from "some UNRELATED later hover's
        own preview fade happened to finish while I was still waiting." Sequence
        that reproduced it: Esc pressed while hovering theme A -> the snapback to
        the committed theme starts a real fade -> BEFORE that fade settles, the
        cursor is still over the Themes tab (the panel hasn't started closing
        yet) and genuinely hovers theme B -> B's hover interrupts A's
        in-flight snapback fade (correct, per `_hover_may_interrupt` — a genuine
        hover always interrupts) and starts its OWN fade -> B's fade settles on
        its own 200-375ms schedule -> the bare `not _fade_in_flight` check reads
        this as "settled" and closes the panel, which is caught showing theme B
        for one frame before `_on_settings_hidden`'s `clear_stale_hover_state()`
        corrects it back to the committed theme a moment later — exactly the
        "falls to main screen, corrects after" symptom, live-confirmed via
        [CLOSE-SETTINGS-TRACE]/[BLEED-TRACE] logs (a genuine `_on_theme_changed`
        call for the hovered theme, `hover=True`, landing between the dismiss's
        own `_on_theme_unhovered()` call and its settle firing). Fixed by
        requiring the settled theme to actually BE the committed one — a hover on
        any OTHER theme leaves `_active_display_theme_internal` pointing at that
        hovered theme, so the tick correctly keeps waiting through it instead of
        firing early.

        TERMINATION GUARANTEE (2026-08-05, corrected v2 — the reverted 2026-08-04
        attempt had no bound here): if the theme has not genuinely settled on the
        committed value within `_THEME_SETTLE_TIMEOUT_MS`, force-settle via
        `snap_theme_forward()` rather than waiting indefinitely. This exists so a
        fade (or a sequence of them, e.g. repeated hovering during the wait) that
        genuinely never lets the committed theme settle cannot hang a dismiss
        forever — see `_THEME_SETTLE_TIMEOUT_MS`'s own declaration for how the
        2000ms figure was chosen. This is the ONLY job `snap_theme_forward()`
        still does for this call site; it must NOT be called unconditionally up
        front the way the reverted attempt's predecessor code did — that
        force-stops the very animation this method exists to wait for and watch,
        producing an unanimated ~700-810ms freeze followed by an instant color
        jump instead of a visible revert."""
        if self._theme_genuinely_settled_on_committed():
            callback()
            return
        self._theme_settled_deadline = time.perf_counter() + (_THEME_SETTLE_TIMEOUT_MS / 1000.0)
        self._theme_settled_waiters.append(callback)
        self._arm_theme_settled_watch()

    def _arm_theme_settled_watch(self):
        """Arm the settle tick if it is not already armed. Never restarts a running
        timer — see call_when_theme_settled's docstring / PanelManager.
        _arm_settled_watch's identical reasoning for why this matters."""
        if self._theme_settled_watch_armed:
            return
        self._theme_settled_watch_armed = True
        self._theme_settled_watch_timer.start()

    def _on_theme_settled_watch_tick(self):
        if not self._theme_genuinely_settled_on_committed():
            if (self._theme_settled_deadline is not None
                    and time.perf_counter() >= self._theme_settled_deadline):
                # TERMINATION GUARANTEE fired — see call_when_theme_settled's
                # docstring. The theme genuinely has not settled on the committed
                # value within the generous timeout; force it, same as the
                # pre-2026-08-04 dismiss flow always did, rather than leaving
                # waiters (a dismiss) hanging.
                logger.warning(
                    "[THEME-SETTLE-TIMEOUT] theme did not settle on the committed "
                    f"value within {_THEME_SETTLE_TIMEOUT_MS}ms — forcing via "
                    "snap_theme_forward()"
                )
                self.snap_theme_forward()
                # snap_theme_forward() clears _fade_in_flight and re-applies the
                # committed theme unconditionally, so falling through to the
                # settled branch below is correct here — re-check rather than
                # assume, in case a stash it drained somehow started a NEW fade
                # synchronously (it does not today, but this keeps the predicate
                # authoritative rather than hand-waved).
                if not self._theme_genuinely_settled_on_committed():
                    self._theme_settled_watch_armed = False
                    self._arm_theme_settled_watch()
                    return
            else:
                self._theme_settled_watch_armed = False
                self._arm_theme_settled_watch()
                return
        self._theme_settled_watch_armed = False
        self._theme_settled_deadline = None
        # Swap BEFORE invoking: a callback may synchronously trigger another theme
        # change that re-enters call_when_theme_settled, and that new waiter must
        # land in a fresh list rather than one being iterated (mirrors
        # PanelManager._on_settled_watch_tick's identical swap-before-invoke).
        waiters, self._theme_settled_waiters = self._theme_settled_waiters, []
        for cb in waiters:
            cb()

    def _on_theme_unhovered(self):
        # Cancel any hover preview still queued by the debounce so a stale name
        # can't fire its restyle after the cursor has already left the tab.
        #
        # NOTE (criterion: "snap back right away, no 80ms guard"): the debounce is an
        # ENTRY-side coalescer only — it lives in _on_theme_hovered and is stopped here,
        # so the snapback below is issued synchronously with no delay. Do not add a
        # debounce to this path.
        self._hover_debounce_timer.stop()
        self._pending_hover_theme = None
        # Mark this as a genuine snapback so it INTERRUPTS an in-flight preview fade
        # rather than stashing behind it (see _snapback_in_progress's declaration and
        # _hover_may_interrupt's computation in _on_theme_changed). try/finally so an
        # exception in the apply cannot strand the flag — mirrors _on_theme_right_
        # clicked's _selection_in_progress pattern exactly.
        self._snapback_in_progress = True
        try:
            if self._cover_theme_active and self._cover_theme:
                self._on_theme_changed(self._cover_theme, save=False, fade_ms=_SNAPBACK_FADE_MS,
                                        hover=False, bypass_panel_open_guard=True)
            else:
                self._on_theme_changed(self._current_theme_name, save=False, fade_ms=_SNAPBACK_FADE_MS,
                                        hover=False, bypass_panel_open_guard=True)
        finally:
            self._snapback_in_progress = False

    def _on_themes_tab_left(self, tab_widget):
        """`swatch_box`'s leaveEvent handler (wired in main_window_builders.py as a bare
        lambda) — the SOLE hover-active-region boundary as of 2026-07-22. `swatch_box` is a
        narrow container holding only the "Cover art based theme" entry and the theme swatch
        rows; the "Theme pool" header, the Add all/Remove all/Change now row, and the
        Interval Selection row all sit outside it (still inside the wider `pool_container`,
        which remains only the Exclusive-mode show/hide unit — see
        `update_cover_art_mode_visuals`). Moving onto any of those, or off the tab entirely,
        reverts the preview exactly like leaving used to at the old, wider boundary.

        Skips the unhover snapback when the leave fires while `tab_widget` itself is not
        visible — i.e. a synthetic leave caused by the transport-bar blur grab's
        `_active_panel.hide()` (transport_bar_blur.py's `_grab_and_blur`), NOT a real
        mouse-out. Mirrors `ThemeItem`'s own `_last_leave_was_synthetic` check
        (title_bar.py, the 2026-07-21 "heartbeat" fix) but simplified: unlike a single
        swatch, this widget has no `enterEvent` to pair against (hover is driven entirely by
        each `ThemeItem.hovered` signal), so there's no "same position" check to make — a
        real mouse-out of the box always happens while it is visible, and a leave that fires
        while it is NOT visible is never a genuine user action to react to.

        History: originally wired to `themes_tab` (the whole tab page) and, after that alone
        proved insufficient, ALSO to `pool_container` (the then-widest pool wrapper) —
        confirmed live 2026-07-22 via a caller-identifying trace, not assumed, that
        `pool_container`'s own `leaveEvent` (being the inner widget) fired first and was the
        source of 133/134 real calls in one session; wiring only the outer `themes_tab` had
        left the bug fully intact in practice. Both of those wirings were removed when
        `swatch_box` was introduced to narrow the boundary further (see CLAUDE.md) — do not
        re-add a second wired `leaveEvent` anywhere in this hierarchy; exactly one widget
        should ever call this method, or a duplicate/racing trigger reopens the exact class
        of bug this history describes.

        Without this guard, the blur grab's hide/show cycle (~200ms while a book plays) calls
        _on_theme_unhovered() -> _hover_debounce_timer.stop() every cycle; a cycle landing
        inside a swatch's 80ms hover-debounce window kills the timer before it can fire,
        silently dropping a genuinely-still-hovered theme's preview. Confirmed live
        2026-07-22 (see NOTES.md) — a genuine ThemeItem.enterEvent PASSED followed 7ms later
        by a synthetic-recorded leaveEvent, well inside the debounce window, with no
        `[hover debounce]` fire ever appearing for that hover.

        SUPERSEDED 2026-07-28 — the `isVisible()`-only test above was NOT sufficient, and
        the paragraph above overstates it. It reads visibility LIVE, at delivery time, so
        whether a genuine leave is honoured depends on where the blur grab happens to be in
        its hide/show cycle. `settings_panel` is an ANCESTOR of `swatch_box`
        (swatch_box -> pool_container -> themes_tab -> tabs -> settings_panel), and
        `_grab_and_blur` hides/shows it roughly every 65ms while a book plays — measured
        live at ~15 synthetic leave/enter pairs per second on a perfectly stationary cursor
        (2026-07-28, 00:28:13, cursor pinned at pos=(242,266) throughout). A real mouse-out
        landing inside one of those windows was silently dropped, which is why the snapback
        was intermittent when moving from a swatch to the dismiss sliver.

        FINAL FORM (2026-07-28, after two failed intermediate designs — read this before
        touching the condition, both failures are easy to reintroduce):

        **Visibility is the primary signal, and it is sufficient.** A real mouse-out of
        `swatch_box` always happens while the widget is VISIBLE; a blur-grab synthetic
        leave always fires while it is HIDDEN (the grab hides `settings_panel`, an
        ancestor, then re-shows it). Measured over a full live session: 6 real mouse-outs,
        all `visible=True`, all at the right-hand edge (x = 254, 254, 256, 254, 254, 238)
        exiting toward the dismiss sliver — and **zero** real mouse-outs while hidden.

        The two intermediate designs and why each failed:

        1. *Position vs. the last genuine ENTER, ignoring visibility.* Rejected the
           original `isVisible()` check on the theory that a real mouse-out could land
           inside a hide window. Live data says that never happens. Worse, this design
           CONSUMED the reference on a genuine leave, so every later synthetic leave hit
           the `None` fallback and fired a snapback — ~70 in 5 seconds with the cursor
           frozen (01:36:15-20).
        2. *Position vs. the last LEAVE (rolling reference), ignoring visibility.* Fixed
           the consume bug but broke the comparison: consecutive synthetic leaves are
           ~65ms apart, so a cursor merely MOVING ACROSS the swatch area travels 4-14px
           between them — well past `_MOUSE_JITTER_PX`. Each synthetic leave then read as
           genuine and called `_on_theme_unhovered`, whose `_hover_debounce_timer.stop()`
           killed the 80ms debounce ~15x/sec, so previews never fired while the cursor was
           in motion (02:25:47-54, three misses back to back). That is the 2026-07-22
           debounce-kill bug, reopened by a different route.

        Both failures share one root error: trying to infer "did the user leave?" from
        cursor deltas, when the widget's own visibility answers it directly.

        The position check is KEPT, but only as a secondary guard for the one case
        visibility cannot cover — a leave delivered while visible whose cursor has not
        actually moved (a stylesheet-cascade artifact of the kind `ThemeItem`'s
        `_spurious_enter_guard_until` handles). `_MOUSE_JITTER_PX` absorbs sub-pixel
        reporting noise there. It is compared against the last genuine ENTER, never
        against the last leave — see failure 2."""
        visible = tab_widget.isVisible()
        pos = QCursor.pos()
        if not visible:
            # Hidden ⇒ blur-grab synthetic. Never a real mouse-out (0 counterexamples in
            # a full live session). Do NOT fall through to a position test here: while
            # the cursor is in motion the grab's ~65ms cadence makes every synthetic
            # leave look like movement, which killed the hover debounce (failure 2).
            #
            # FALSIFICATION PROBE (premise since FALSIFIED — see CORRECTED below): this
            # branch's premise was "a real mouse-out never arrives while hidden". The
            # symptom of that being wrong is a suppressed leave whose cursor has left
            # swatch_box's bounds entirely — a real exit we ate. Flagged at WARNING so it
            # is greppable without DEBUG:
            #     grep -c "SWATCH-LEAVE-SUSPECT" fabulor.log
            # The original contract here was "must be 0". That premise WAS falsified live
            # on 2026-08-03, and this branch now corrects rather than only logging, so a
            # non-zero count is the EXPECTED, HANDLED case — it is no longer a signal to
            # revert anything. The lines still carry the cursor pos and widget rect to
            # diagnose with.
            try:
                local = tab_widget.mapFromGlobal(pos)
                outside = not tab_widget.rect().contains(local)
            except Exception:
                outside = False
            if outside:
                logger.warning(
                    f"[SWATCH-LEAVE-SUSPECT] suppressed a leave while hidden, but the "
                    f"cursor is OUTSIDE swatch_box — this may be a real mouse-out that "
                    f"was eaten. pos={(pos.x(), pos.y())} local={(local.x(), local.y())} "
                    f"rect={tab_widget.rect()}"
                )
                # CORRECTED (2026-08-05, see review/Design_260805_swatch_leave_suspect_
                # correction.md): this condition is not a heuristic inference — the
                # cursor's position relative to swatch_box's rect is a direct geometric
                # fact read live from QCursor.pos(), independent of why the widget is
                # hidden. If it's genuinely outside, there is no live hover to protect,
                # so correct immediately rather than only logging and leaving
                # _is_hover_active stuck (confirmed live, 2026-08-05: this produced
                # real multi-minute stuck windows — 62s-277s observed within single
                # running sessions — starving transport_bar_blur's hover_active_gate
                # for the whole window). _on_theme_unhovered() has no call-context
                # preconditions (already called from three other contexts: the
                # genuine-leave branch below, _check_swatch_still_hovered's periodic
                # backstop, and _close_settings_flow's unconditional dismiss call) —
                # this is a fourth caller of the same kind, not a new mechanism.
                self._on_theme_unhovered()
            else:
                logger.debug(
                    f"[SWATCH-LEAVE] suppressed synthetic leave (widget hidden by blur "
                    f"grab) at {(pos.x(), pos.y())}"
                )
            return
        seen = self._last_swatch_pos
        if seen is not None:
            moved = max(abs(pos.x() - seen.x()), abs(pos.y() - seen.y()))
            if moved <= _MOUSE_JITTER_PX:
                logger.debug(
                    f"[SWATCH-LEAVE] suppressed leave — visible but cursor unmoved "
                    f"({moved}px <= {_MOUSE_JITTER_PX}) at {(pos.x(), pos.y())}"
                )
                return
        logger.debug(
            f"[SWATCH-LEAVE] genuine leave at {(pos.x(), pos.y())} "
            f"(last enter {((seen.x(), seen.y()) if seen is not None else None)}) -> snapback"
        )
        self._on_theme_unhovered()

    def _check_swatch_still_hovered(self):
        """_swatch_leave_backstop_timer's tick — see review/Design_260803_swatch_leave_jitter_backstop.md.

        Backstop for the DWELL case of the 2026-08-02 jitter-suppression bug: a genuine
        leaveEvent whose reported position happened to land within _MOUSE_JITTER_PX of
        the recorded enter (a real boundary crossing, not a stationary cursor — see the
        design doc), silently suppressed by _on_themes_tab_left's secondary guard, with
        no further event to correct it. This timer only runs while _is_hover_active is
        True (armed/disarmed in _mark_theme_applied), so the common case — Settings
        closed, or open but nothing hovered — never reaches this method at all.

        Deliberately NOT a redesign of _on_themes_tab_left's jitter guard: this asks a
        different question by a different mechanism. It compares the CURRENT absolute
        cursor position against swatch_box's rect, once per tick — never a delta between
        two time-adjacent samples. That is what keeps it clear of both 2026-07-28
        regressions (consumed-reference and rolling-reference-vs-previous-leave): there is
        no reference to consume, and no pair of close-in-time samples to compare, because
        there is only ever one absolute containment check per tick.

        The same containment check as the hidden-widget branch's SWATCH-LEAVE-SUSPECT
        probe above (tab_widget.mapFromGlobal / rect().contains) — reused here instead of
        duplicated, since both ask the identical question.

        Skips entirely while keyboard navigation owns the grid (`_kbdnav_swatch_pos is not
        None`, 2026-09-06) — this backstop's whole premise is "the mouse is the thing that
        determines hover, so ask where it physically is," which stops being true the moment
        arrow keys are driving the preview instead. Without this guard, arrowing through
        swatches while the real mouse cursor happens to rest anywhere outside `swatch_box`
        (the ordinary case — the cursor has no reason to be inside it during keyboard nav)
        fired this exact tick's `_on_theme_unhovered()` within half a second of the preview
        landing, snapping straight back to the committed theme regardless of which swatch
        the keyboard cursor was actually on. Reported live 2026-09-06 ("If the mouse is
        outside the swatch, it triggers the snapback")."""
        _tick_t0 = time.perf_counter()
        if self._kbdnav_swatch_pos is not None:
            return
        swatch_box = getattr(self, 'swatch_box', None)
        if swatch_box is None:
            return
        try:
            visible = swatch_box.isVisible()
            if visible:
                local = swatch_box.mapFromGlobal(QCursor.pos())
                outside = not swatch_box.rect().contains(local)
            else:
                outside = False
        except Exception:
            outside = False
            visible = False
        # COST LOG (2026-08-03, permanent — not temporary verification logging like the
        # TRACE lines above). This timer is armed for the entire duration any single
        # swatch stays hovered, which given deliberate slow hovering/comparing can be
        # several seconds fairly often — so its own tick cost is logged unconditionally,
        # every tick, from the day this shipped, rather than added later if it's ever
        # found to not be negligible. Do NOT downgrade to DEBUG or remove.
        _tick_ms = (time.perf_counter() - _tick_t0) * 1000
        logger.warning(
            f"[SWATCH-BACKSTOP-COST] tick={_tick_ms:.3f}ms visible={visible} outside={outside}"
        )
        if visible and outside:
            logger.warning(
                "[SWATCH-BACKSTOP-FIRED] periodic check caught a leave the jitter guard "
                "missed — cursor outside swatch_box while a hover preview is still active"
            )
            self._on_theme_unhovered()

    def update_theme_list_visuals(self):
        """Dim unselected themes and highlight selected ones."""
        # NOT the cause of the "heartbeat" bug (an earlier theory, disproven
        # 2026-07-20 — see NOTES.md; the real cause was settings_panel
        # .setStyleSheet() in _apply_stylesheets, fixed there via
        # _spurious_enter_guard_until). This unpolish()/polish()-only-when-
        # changed guard is kept anyway as a harmless, legitimate minor
        # optimization (skips repolishing buttons whose visual state didn't
        # actually change) — read each button's CURRENT live property values
        # via btn.property(...) and compare against the freshly computed
        # target, never a separately-tracked "previous" value, so it can't
        # drift out of sync with whatever else might set these properties. A
        # brand-new/never-polished button reads back None for a property never
        # explicitly set, which never equals a real bool target, so first-time
        # polish always happens.
        for name, btn in self.theme_widgets.items():
            is_selected = name in self.selected_themes
            is_active_display = (name == self._current_theme_name) and not self._cover_theme_active

            changed = (
                btn.property("selected") != is_selected
                or btn.property("active_display") != is_active_display
            )

            btn.setProperty("selected", is_selected)
            btn.setProperty("active_display", is_active_display)
            if changed:
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        self._update_cover_pool_btn()
        self._update_theme_pool_buttons_enabled()

    # ── Cover-art theme ─────────────────────────────────────────────────────

    def apply_cover_theme(self, pixmap, user_initiated=False):
        """Build a theme dict from the cover pixmap and apply it if the mode calls for it."""
        import traceback
        _caller_frame = traceback.extract_stack()[-2]
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: ENTRY "
                     f"user_initiated={user_initiated} "
                     f"caller={_caller_frame.filename.split('/')[-1]}:{_caller_frame.lineno} "
                     f"in {_caller_frame.name}")
        from .cover_theme import build_cover_theme
        mode = self.config.get_cover_art_theme_mode()
        if mode == "off":
            # BUG FIX (2026-07-17): this used to bare-return here with no theme applied at all.
            # This is the ONLY code path that ever calls _on_theme_changed for a book WITH a
            # cover (ThemeManager.__init__ never applies a theme itself, and app.py's startup
            # has no other trigger) — so "Off" silently meant "no theme, ever" for any such
            # book: the whole app rendered as unstyled bare Qt chrome for the entire session,
            # until something unrelated (manual theme rotation, etc.) happened to call
            # _on_theme_changed for the first time. The no-cover case already gets this right
            # via clear_cover_theme() (_load_cover_art -> _show_no_cover_state). "Off" is
            # supposed to mean "plain pool theme, no cover-derived tinting" — not "no theme" —
            # so route through the same call the no-cover case already uses correctly.
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: "
                         f"mode=off, applying plain pool theme via clear_cover_theme")
            self.clear_cover_theme(bypass_panel_open_guard=user_initiated)
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: EXIT (mode=off)")
            return
        theme_dict = build_cover_theme(pixmap)
        if not theme_dict:
            logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: EXIT (no theme_dict)")
            return
        self._cover_theme = theme_dict
        self._cover_theme_active = True
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: "
                     f"calling _on_theme_changed")
        # user_initiated already correctly distinguishes a deliberate Themes-tab
        # action (set_cover_art_mode passes True) from a book-load-driven call
        # (app.py's default False) — reuse it directly rather than adding a
        # separate parameter with the same meaning.
        self._on_theme_changed(theme_dict, save=False, user_initiated=user_initiated,
                                bypass_panel_open_guard=user_initiated)
        self._update_cover_pool_btn()
        self._update_theme_pool_buttons_enabled()
        logger.debug(f"[STUTTER-TRACE] t={time.perf_counter():.6f} apply_cover_theme: EXIT (applied)")

    def clear_cover_theme(self, bypass_panel_open_guard=False):
        """Revert to the pool theme. _cover_theme stays None so cover_pool_btn greys out.

        bypass_panel_open_guard: forwarded to _on_theme_changed. Default False is
        correct for this method's GENERAL-trigger callers (_fire_pending_rotation's
        deferred timer, request_clear_cover_theme — both book-cover-removed paths
        with no relationship to any open panel). Pass True only from a
        Themes-tab-local caller (currently: _on_cover_pool_btn_clicked, and
        set_cover_art_mode's own internal call) — see _on_theme_changed's
        bypass_panel_open_guard docstring for the full category rule."""
        self._cover_theme = None
        self._cover_theme_active = False
        self._on_theme_changed(self._current_theme_name, save=False,
                                bypass_panel_open_guard=bypass_panel_open_guard)
        self._update_cover_pool_btn()
        self._update_theme_pool_buttons_enabled()

    def set_cover_art_mode(self, mode: str):
        """Switch cover art mode ('off', 'with_pool', 'exclusive') and reapply."""
        self.config.set_cover_art_theme_mode(mode)
        self.update_cover_art_mode_visuals()
        if mode == "off":
            if self._cover_theme_active:
                self.clear_cover_theme(bypass_panel_open_guard=True)
            else:
                self._on_theme_changed(self._current_theme_name, save=False,
                                        bypass_panel_open_guard=True)
        else:
            pixmap = getattr(self.main_window, 'current_cover_pixmap', None)
            if self._cover_theme is None and pixmap and not pixmap.isNull():
                self.apply_cover_theme(pixmap, user_initiated=True)
            elif self._cover_theme:
                self._cover_theme_active = True
                self._on_theme_changed(self._cover_theme, save=False, bypass_panel_open_guard=True)

    def update_cover_art_mode_visuals(self):
        current = self.config.get_cover_art_theme_mode()
        for mode, btn in self.cover_art_mode_widgets.items():
            btn.setProperty("selected", mode == current)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if self.pool_container is not None:
            self.pool_container.setVisible(current != "exclusive")
        self._update_cover_pool_btn()
        self._update_theme_pool_buttons_enabled()

    def _update_cover_pool_btn(self):
        # Same fix, same reasoning as update_theme_list_visuals() above (the
        # "heartbeat" bug) — only repolish when the button's live state is
        # actually changing, checked against btn's own current property/enabled
        # values, never a cached copy.
        btn = self.cover_pool_btn
        if btn is None:
            return
        mode = self.config.get_cover_art_theme_mode()
        has_cover = self._cover_theme is not None
        in_pool = (mode == "with_pool")
        should_be_enabled = mode == "off" or has_cover  # always clickable in Off; needs cover in With pool

        changed = (
            btn.isEnabled() != should_be_enabled
            or btn.property("selected") != in_pool
            or btn.property("active_display") != self._cover_theme_active
        )

        btn.setEnabled(should_be_enabled)
        btn.setProperty("selected", in_pool)
        btn.setProperty("active_display", self._cover_theme_active)
        if changed:
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_theme_pool_buttons_enabled(self):
        """Dim Add all/Remove all/Change now when they'd be a no-op — same idiom as
        MainWindow._update_remove_folder_btn_enabled (Library tab's Remove button, only
        clickable with a path selected). Reported live 2026-09-09: all three stayed clickable
        even when clicking them would do nothing (all themes already in the pool; only one
        theme left in the pool; rotating with only one candidate) — Pryme's call was to match
        the Library precedent's dim-when-no-op treatment rather than leave them always-enabled.

        Called from every site that already calls _update_cover_pool_btn() (pool mutation via
        update_theme_list_visuals, and every cover-art-mode/cover-theme state change) — those
        are exactly the state changes this method's own conditions depend on too, so no new
        call sites are needed.

        Change now's no-op condition mirrors _do_rotate's own `len(candidates) > 1` gate
        EXACTLY (candidates = selected_themes, plus a virtual entry when "with_pool" mode has
        an active cover theme) — see _do_rotate for why a single named theme is NOT a no-op
        when with_pool + a cover theme are both active (that combination gives _do_rotate two
        real candidates: the named theme and the cover-derived one)."""
        add_btn = getattr(self.main_window, 'add_all_btn', None)
        remove_btn = getattr(self.main_window, 'remove_all_btn', None)
        change_btn = getattr(self.main_window, 'change_now_btn', None)
        if add_btn is not None:
            add_btn.setEnabled(len(self.selected_themes) < len(THEMES))
        if remove_btn is not None:
            remove_btn.setEnabled(len(self.selected_themes) > 1)
        if change_btn is not None:
            mode = self.config.get_cover_art_theme_mode()
            candidates = len(self.selected_themes)
            if mode == "with_pool" and self._cover_theme:
                candidates += 1
            change_btn.setEnabled(candidates > 1)

    def _on_cover_pool_btn_clicked(self):
        mode = self.config.get_cover_art_theme_mode()
        if mode == "off":
            # Add to pool: switch to With pool mode
            self.set_cover_art_mode("with_pool")
        else:
            # Remove from pool: deactivate if active, switch back to Off. Route
            # through clear_cover_theme() (not a manual _cover_theme_active +
            # _on_theme_changed inline) so _cover_theme is actually reset to
            # None, not left stale — see clear_cover_theme's own docstring.
            if self._cover_theme_active:
                self.clear_cover_theme(bypass_panel_open_guard=True)
            self.set_cover_art_mode("off")

    def _on_cover_pool_btn_right_clicked(self):
        # Same race as _on_theme_right_clicked: cancel any queued/in-flight hover
        # preview so it can't fire after this click and clobber the committed state.
        self._hover_debounce_timer.stop()
        self._pending_hover_theme = None
        mode = self.config.get_cover_art_theme_mode()
        if not self._cover_theme:
            if mode != "off":
                # No cover theme built and mode isn't Off — nothing to activate
                # (e.g. no cover art for this book). Matches the pre-existing
                # early return.
                return
            # Mode is Off, so apply_cover_theme() has never built _cover_theme
            # for this book (it bare-returns via clear_cover_theme() while Off —
            # see apply_cover_theme's own comment). Right-click means "I want
            # this," so build it now via the same on-demand path
            # set_cover_art_mode("with_pool") already uses for a left-click out
            # of Off (apply_cover_theme(pixmap, user_initiated=True)) — this
            # also switches the mode and applies/activates the theme in one
            # call, so nothing further is needed on this path.
            self.set_cover_art_mode("with_pool")
            self._update_cover_pool_btn()
            self._update_theme_pool_buttons_enabled()
            return
        # Ensure it's in the pool
        if mode == "off":
            self.config.set_cover_art_theme_mode("with_pool")
            self.update_cover_art_mode_visuals()
        # Activate the cover theme
        self._cover_theme_active = True
        self._on_theme_changed(self._cover_theme, save=False, bypass_panel_open_guard=True)
        self._update_cover_pool_btn()
        self._update_theme_pool_buttons_enabled()

    def _on_cover_pool_btn_hovered(self):
        # Queue a debounced preview — same _HOVER_DEBOUNCE_MS/_hover_debounce_timer/
        # _pending_hover_theme pipeline _on_theme_hovered uses for a real swatch, so a
        # quick pass-over (no lingering) never fires a preview here either. Originally
        # applied SYNCHRONOUSLY (no debounce) — that was fine while this method only had
        # a no-op branch for "no cover theme to preview," but became a real bug once the
        # Off-mode preview branch below was added 2026-09-18: reported live the same day
        # as "I didn't even want to preview that and my mouse is not there, but it
        # previews" — a brief pass-over was enough to commit the preview instantly, unlike
        # every theme swatch's own 150ms guard. _fire_pending_hover applies whatever is
        # queued and re-asserts the keyboard synthetic-hover look afterward regardless of
        # whether that's a theme name or a dict (_on_theme_changed accepts both), so
        # routing through the same queue is a drop-in fix, not a new mechanism.
        theme_dict = self._cover_theme
        if theme_dict is None:
            # Mode is "off" (the ONLY case _cover_theme is ever None while a book with a
            # cover is loaded — clear_cover_theme() unconditionally nulls it on every switch
            # to Off, in every path: _on_cover_pool_btn_clicked, set_cover_art_mode, and
            # apply_cover_theme's own mode=="off" branch. Confirmed live 2026-09-18 — earlier
            # reports of it working after "With pool → Off" were a mix-up with a
            # similar-looking theme, not a real code path difference; it is unconditionally
            # a no-op today). Live design call, 2026-09-18: hovering from Off should preview
            # like any other swatch — transient, never committing the mode or activating the
            # cover theme, unlike a left/right-click on this same button. Build a theme dict
            # from the current cover on demand for the preview only; do NOT assign it to
            # self._cover_theme or touch self._cover_theme_active/config — those stay owned
            # exclusively by apply_cover_theme/clear_cover_theme/set_cover_art_mode.
            pixmap = getattr(self.main_window, 'current_cover_pixmap', None)
            if not pixmap or pixmap.isNull():
                # Nothing to preview — still drop any theme-swatch hover already queued,
                # same as the old synchronous version did unconditionally at its top.
                self._hover_debounce_timer.stop()
                self._pending_hover_theme = None
                return
            from .cover_theme import build_cover_theme
            theme_dict = build_cover_theme(pixmap)
            if not theme_dict:
                self._hover_debounce_timer.stop()
                self._pending_hover_theme = None
                return
        self._pending_hover_theme = theme_dict
        self._hover_seen_at = time.perf_counter()
        self._hover_debounce_timer.start()  # restart on each enter → coalesces the sweep