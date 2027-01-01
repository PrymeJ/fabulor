from PySide6.QtWidgets import QWidget, QLabel, QPushButton
from PySide6.QtCore import Qt, Signal, Property, QTimer, QPropertyAnimation, QEasingCurve, QPointF, QRect
from PySide6.QtGui import QColor, QPainter, QLinearGradient, QPainterPath, QPolygonF, QPixmap, QCursor
import os, time, logging  # [STUTTER-PROBE] temporary — remove when the narrowing change is verified
_stutter_log = logging.getLogger("fabulor.ui.controls")  # [STUTTER-PROBE]

# [CHAPTER-LABEL-PAINT] gate — same FABULOR_GRAB_TRACE env var as
# transport_bar_blur.py's [DIRTY-TRACE]/[GRAB-ENTRY] probes, so one switch
# turns on the whole grab-loop investigation. One bool comparison per paint
# when disabled.
_PAINT_TRACE_ENABLED = os.environ.get("FABULOR_GRAB_TRACE") == "1"

# Tunable center->edge gradient stops for ClickSlider.gradient_style. Each stop is
# (direction, factor): direction is "lighter" or "darker", factor is the
# QColor.lighter()/.darker() argument (100 = unchanged, higher = stronger).
#
# "balance" is SYMMETRIC (same treatment regardless of which side is deflected — L/R
# balance has no inherent "good" direction) — keyed by "near" (center end of the
# gradient) / "far" (the slider's physical edge).
#
# "eq" is DIRECTIONAL: right = boosting the frequency (brighter), left = cutting it
# (darker) — these are NOT mirror images of each other, so it's keyed by "right"/"left"
# instead of near/far, each with its own independent near/far pair. Keep the left side's
# "far" (leftmost/most-cut) from going so dark it becomes invisible against the panel —
# see gradient_style's own comment in __init__.
_GRADIENT_STOPS = {
    "balance": {"near": ("darker", 200), "far": ("lighter", 120)},
    "eq": {
        "right": {"near": ("lighter", 100), "far": ("lighter", 150)},
        "left": {"near": ("lighter", 100), "far": ("darker", 160)},
    },
}

_NOTCH_EDGE_PX = 3   # a chapter start this close to the bar's end gets no notch


class ClickSlider(QWidget):
    valueChanged = Signal(int)
    sliderPressed = Signal()
    sliderReleased = Signal()
    rightClicked = Signal(float)

    def __init__(self, orientation=Qt.Horizontal, parent=None):
        super().__init__(parent)
        self._value = 0
        self._minimum = 0
        self._maximum = 1000
        self._dragging = False
        # Optional callable: while it returns True, mouse presses are swallowed (the volume
        # slider uses it to ignore clicks during its mute/unmute transitions).
        self.input_gate = None
        self.center_mark = False
        self._markers = []
        self.snap_to_center = False
        # When True (balance/EQ-style sliders), the fill bar grows from the CENTER toward
        # whichever side the value has moved to, instead of always from the left edge — a
        # bidirectional slider reading as "half full" at its own rest/center value looks
        # wrong; this makes rest read as EMPTY and a deflection read as a bar in that
        # direction. Opt-in, same shape as center_mark/snap_to_center (plain instance
        # attribute, not a Property) — every other ClickSlider (progress/chapter/volume)
        # is a genuinely left-to-right quantity and must keep the left-anchored fill.
        self.fill_from_center = False
        # Paint the fill as a gradient instead of a flat color. None = flat (every slider
        # except balance/EQ). "balance" = brighter at the deflected edge, darker toward
        # center — a deflection should read as "lighting up". "eq" = the opposite: darker
        # toward the deflected edge, brighter toward center — pushing a band away from flat
        # should read as "pulled toward shadow", not lit up (Pryme's own distinction, live
        # feedback 2026-09-19 — the two slider families are visually similar but meant to
        # read oppositely).
        self.gradient_style = None
        # Step size for wheelEvent's own value adjustment. None = wheel support OFF (the
        # default) — the three transport sliders (progress/chapter/volume) are also
        # ClickSlider instances, but MainWindow.wheelEvent already gives each of them its
        # own carefully-tuned, semantically-specific wheel behavior (chapter nav, an
        # undo-gated scrub, a volume nudge) via underMouse() checks; a blanket wheelEvent
        # on this base class would silently steal those events out from under that
        # handling. Opt-in per instance, same shape as fill_from_center/gradient_style —
        # set only on balance_slider/eq_slider_* (audio_controls.py), where nothing else
        # already owns the wheel.
        self.wheel_step = None
        # Whether to paint bg_color slightly brightened, signaling "this slider is the
        # keyboard-focused control" under the "fill highlight" keyboard-nav style — set
        # directly by MainWindow._update_focus_marker (app.py) when a ClickSlider is
        # focused under that style, since ClickSlider paints itself manually (bg_color/
        # fill_color via a custom paintEvent, not a QSS `background`) and can never match
        # the [kbdnav_fill_active="true"] QPushButton:focus rule every other control uses.
        # A first version instead fell through to the traveling border marker for
        # sliders under fill_highlight; live feedback (2026-09-19) preferred a barely-
        # brighter background, matching every other control's own flat-fill treatment
        # under this style, over the marker. Use set_kbd_fill_active() to change this,
        # not a bare assignment — a plain attribute wouldn't trigger a repaint.
        self.kbd_fill_active = False
        # Default colors (will be overridden by QSS)
        self._bg_color = QColor("#4B0082")
        self._fill_color = QColor("#C8A2C8")
        self._notch_color = QColor("#FFFFFF")
        self._notch_opacity = 100
        self._animations_enabled = True
        self._suppress_fill = False  # When True, paint the bg groove but not the fill

        # Reveal animation state
        self._revealed_count = 0.0
        self._reveal_from_left = True
        self._reveal_anim = QPropertyAnimation(self, b"revealedCount")
        self._reveal_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._notch_easing = QEasingCurve(QEasingCurve.Type.OutCubic)

        self._flow_anim = QPropertyAnimation(self, b"animatedValue")
        self._flow_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._flow_anim.finished.connect(self._start_reveal, Qt.UniqueConnection)
        self._when_done_pending = False

    @Property(QColor)
    def bg_color(self): return self._bg_color
    @bg_color.setter
    def bg_color(self, color): self._bg_color = color; self.update()

    @Property(QColor)
    def fill_color(self): return self._fill_color
    @fill_color.setter
    def fill_color(self, color): self._fill_color = color; self.update()

    @Property(QColor)
    def notch_color(self): return self._notch_color
    @notch_color.setter
    def notch_color(self, color): self._notch_color = color; self.update()

    @Property(int)
    def notch_opacity(self): return self._notch_opacity
    @notch_opacity.setter
    def notch_opacity(self, val): self._notch_opacity = val; self.update()

    @Property(bool)
    def animationsEnabled(self): return self._animations_enabled
    @animationsEnabled.setter
    def animationsEnabled(self, val):
        self._animations_enabled = val

    @Property(float)
    def revealedCount(self):
        return self._revealed_count

    @revealedCount.setter
    def revealedCount(self, v):
        self._revealed_count = float(v)
        self.update()

    def minimum(self): return self._minimum
    def maximum(self): return self._maximum

    def setRange(self, min_, max_):
        self._minimum = min_
        self._maximum = max_

    def value(self): return self._value
    def markers(self): return self._markers

    def set_markers(self, ratios, skip_animation=False):
        if not ratios:
            self._markers = []
            self._revealed_count = 0.0
            self._reveal_anim.stop()
            self.update()
            return

        self._markers = ratios

        # If the flow animation is currently running, hide notches and wait.
        # Otherwise, reveal them immediately.
        is_animating = self._flow_anim.state() == QPropertyAnimation.State.Running

        if is_animating:
            self._revealed_count = 0.0
        else:
            self._start_reveal(skip_animation=skip_animation)

    def _notches(self):
        """(chapter index, x) of every notch to draw. Each marker is a chapter's START, so the
        last one is a real boundary too; only the book's own start is none. A start closer than
        _NOTCH_EDGE_PX to either end (a short intro, the end credits) gets no notch: it would
        stick to the bar's edge. Right-click snapping uses all markers."""
        w = self.width()
        xs = ((i, int(ratio * w)) for i, ratio in enumerate(self._markers) if i > 0)
        return [(i, x) for i, x in xs if _NOTCH_EDGE_PX <= x < w - _NOTCH_EDGE_PX]

    def _start_reveal(self, skip_animation=False):
        num_notches = len(self._notches())
        if num_notches == 0:
            self._revealed_count = 0.0
            self.update()
            return

        if not self._animations_enabled or skip_animation:
            self._revealed_count = float(num_notches)
            self.update()
            return

        self._reveal_anim.stop()
        self._reveal_anim.setStartValue(0.0)
        self._reveal_anim.setEndValue(float(num_notches))
        
        # 40ms per notch provides a smooth, visible fade-in sequence
        dur = max(300, min(1200, num_notches * 40))
        self._reveal_anim.setDuration(dur)
        self._reveal_anim.start()

    def setValue(self, val):
        val = max(self._minimum, min(self._maximum, val))
        if val != self._value:
            self._value = val
            self.valueChanged.emit(val)
            self.update()

    # --- animated value property for QPropertyAnimation ---
    def _get_animated_value(self):
        return self._value

    def _set_animated_value(self, val):
        # [STUTTER-PROBE] per-frame gap (large = main thread blocked mid-animation).
        if _stutter_log.isEnabledFor(logging.DEBUG) and getattr(self, '_probe_active', False):
            now = time.perf_counter()
            last = getattr(self, '_probe_last_frame', None)
            gap = (now - last) * 1000 if last is not None else 0.0
            self._probe_last_frame = now
            self._probe_frame_gaps.append(gap)
            if gap > 40.0:
                _stutter_log.debug(f"[STUTTER-PROBE] {self._probe_tag} FRAME GAP={gap:.1f}ms val={val}")
        self.setValue(val)

    animatedValue = Property(int, _get_animated_value, _set_animated_value)

    def when_animations_done(self, callback):
        """Call callback once both _flow_anim and _reveal_anim have finished."""
        if self._when_done_pending:
            return
        self._when_done_pending = True

        def _after_flow():
            self._flow_anim.finished.disconnect(_after_flow)
            # Reset the pending flag before re-entering so the guard doesn't
            # immediately return and drop the callback.
            self._when_done_pending = False
            self.when_animations_done(callback)

        def _after_reveal():
            self._reveal_anim.finished.disconnect(_after_reveal)
            self._when_done_pending = False
            callback()

        if self._flow_anim.state() == QPropertyAnimation.State.Running:
            self._flow_anim.finished.connect(_after_flow)
        elif self._reveal_anim.state() == QPropertyAnimation.State.Running:
            self._reveal_anim.finished.connect(_after_reveal)
        else:
            self._when_done_pending = False
            callback()

    def is_flowing(self):
        """True while an animate_to() flow is running."""
        return self._flow_anim.state() == QPropertyAnimation.State.Running

    def flow_target(self):
        """End value of the running animate_to() flow, or None when no flow runs."""
        return self._flow_anim.endValue() if self.is_flowing() else None

    def stop_flow(self):
        """Stops an animate_to() flow where it is; the value stays at the last frame."""
        self._flow_anim.stop()

    def animate_to(self, target, old_value=None):
        """Animate the slider from old_value (or current) to target.

        Duration scales with distance so large jumps feel fast and small ones feel slow.
        Range: 200ms (tiny move) to 600ms (full-range jump).
        """
        start = old_value if old_value is not None else self._value
        span = self._maximum - self._minimum
        distance = abs(target - start) / max(1, span)
        duration = int(200 + distance * 400)

        # Direction detection: If target is smaller than start, flow is Left.
        # Request says: Flow Left -> Appear from Left. Flow Right -> Appear from Right.
        self._reveal_from_left = (target < start)

        if self._flow_anim.state() == QPropertyAnimation.State.Running:
            self._flow_anim.stop()

        self._value = start
        self._flow_anim.setStartValue(start)
        self._flow_anim.setEndValue(target)
        self._flow_anim.setDuration(duration)
        # [STUTTER-PROBE] arm per-frame tracking + summary on finish.
        if _stutter_log.isEnabledFor(logging.DEBUG):
            self._probe_active = True
            self._probe_tag = self.objectName() or f"slider@{id(self):x}"
            self._probe_last_frame = None
            self._probe_frame_gaps = []
            self._probe_nominal_ms = duration
            self._probe_wall_t0 = time.perf_counter()
            _stutter_log.debug(f"[STUTTER-PROBE] {self._probe_tag} animate_to START {start}->{target} nominal={duration}ms")
            def _probe_finish():
                self._flow_anim.finished.disconnect(_probe_finish)
                if not getattr(self, '_probe_active', False):
                    return
                self._probe_active = False
                wall = (time.perf_counter() - self._probe_wall_t0) * 1000
                gaps = self._probe_frame_gaps
                worst = max(gaps) if gaps else 0.0
                _stutter_log.debug(
                    f"[STUTTER-PROBE] {self._probe_tag} animate_to END nominal={self._probe_nominal_ms}ms "
                    f"wall={wall:.1f}ms overrun={wall-self._probe_nominal_ms:+.1f}ms frames={len(gaps)} worst_gap={worst:.1f}ms")
            self._flow_anim.finished.connect(_probe_finish)
        self._flow_anim.start()

    def _val_from_x(self, x):
        if self.snap_to_center:
            mid_x = self.width() / 2
            # Snap if within 5 pixels of the physical center
            if abs(x - mid_x) < 5:
                return (self._minimum + self._maximum) // 2
                
        return self._minimum + int((self._maximum - self._minimum) * x / self.width())

    def mousePressEvent(self, event):
        if self.input_gate is not None and self.input_gate():
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self.sliderPressed.emit()
            self.setValue(self._val_from_x(event.position().x()))
        elif event.button() == Qt.RightButton:
            click_ratio = event.position().x() / max(1, self.width())
            # Always seek. Snap to closest marker if available, otherwise use click position.
            if self._markers:
                target_ratio = min(self._markers, key=lambda x: abs(x - click_ratio))
            else:
                target_ratio = click_ratio
            self.rightClicked.emit(target_ratio)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.setValue(self._val_from_x(event.position().x()))

    def _center_fill_brush(self, mid, filled, deflected_right):
        """Return the brush for a fill_from_center segment: a flat color, or (when
        gradient_style is set) a linear gradient. "balance" is symmetric (same treatment
        on either side — L/R balance has no inherent "good" direction). "eq" is
        DIRECTIONAL: right = boosting the frequency (brighter), left = cutting it
        (darker) — not mirror images, see _GRADIENT_STOPS's own comment.

        The gradient's color stops are anchored to the slider's PHYSICAL edges (x=0 and
        x=width()), not to the current fill boundary — only the *revealed span* changes as
        the value moves, never the brightness ramp itself. A small deflection therefore
        reveals a dim sliver near center; full brightness only appears once the value
        reaches the true edge. Anchoring to `filled` instead (the fill boundary) would
        compress the whole dark-to-bright range into whatever short strip is currently
        drawn, so even a tiny deflection would flash full brightness at its own edge —
        the "single fill color that changes with the level" effect Pryme explicitly said
        this should NOT look like (2026-09-19 live feedback)."""
        stops = _GRADIENT_STOPS.get(self.gradient_style)
        if stops is None:
            return self._fill_color
        if "right" in stops:
            stops = stops["right"] if deflected_right else stops["left"]

        def _apply(direction, factor):
            c = QColor(self._fill_color)
            return c.lighter(factor) if direction == "lighter" else c.darker(factor)

        near = _apply(*stops["near"])
        far = _apply(*stops["far"])

        edge = self.width() if deflected_right else 0
        grad = QLinearGradient(mid, 0, edge, 0)
        grad.setColorAt(0.0, near)
        grad.setColorAt(1.0, far)
        return grad

    def mouseReleaseEvent(self, event):
        # Only a release that ends a real press: a press swallowed by input_gate never
        # set _dragging, so its release must not set a value either.
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self.setValue(self._val_from_x(event.position().x()))
            self.sliderReleased.emit()

    def set_kbd_fill_active(self, active: bool) -> None:
        """See kbd_fill_active's own comment in __init__. No-op (and no repaint) if the
        value is already correct — same guard shape as app.py's _set_kbdnav_property."""
        if active == self.kbd_fill_active:
            return
        self.kbd_fill_active = active
        self.update()

    def step_by(self, delta: int) -> None:
        """Move the value by `delta`, but land exactly on the midpoint first if the step
        would otherwise cross or skip over it — the midpoint is a real, meaningful rest
        state for a bidirectional slider (center_mark/snap_to_center already treat it
        that way for a mouse click/drag), so a stepped input (wheel, arrow keys) landing
        near it without ever visiting it exactly is a real gap, not just a rounding
        nicety. Only engages when the CURRENT value is closer to the midpoint than one
        step (matching Pryme's own spec: "whenever we are closer there than the step
        value") — from any value already a full step or more away, a normal step is
        indistinguishable from this and the plain += is used. Once at the midpoint, the
        next step-shaped input moves a full step away from it as usual — this is a
        one-time waypoint, not a magnet that keeps pulling back. Shared by wheelEvent
        below and app.py's _handle_settings_arrows so the two input methods can't drift
        out of sync on this (2026-09-19 live report: "if I click with mouse, then use
        keyboard or the wheel, I can't get back to midpoint")."""
        if delta == 0:
            return
        mid = (self._minimum + self._maximum) // 2
        dist_to_mid = mid - self._value
        # Crossing means moving strictly closer to mid than a full step would leave us,
        # i.e. the target overshoots mid on the near side — checked by sign/magnitude
        # rather than a plain range test, since delta and dist_to_mid must agree in
        # direction (moving further away from mid never visits it).
        if self._value != mid and abs(dist_to_mid) < abs(delta) and (dist_to_mid > 0) == (delta > 0):
            target = mid
        else:
            target = self._value + delta
        self.setValue(max(self._minimum, min(self._maximum, target)))

    def jump_shift_right(self) -> None:
        """Shift+Right on a bidirectional slider (EQ band, L/R balance): jump straight to
        the maximum when the current value is not on the negative side (i.e. >= midpoint —
        this INCLUDES the midpoint itself, matching Pryme's own spec), or reset to the
        midpoint when on the negative side. Pryme's own spec (2026-09-22), restated: "from
        anywhere falling to the right side of the middle, Shift+left first takes it to the
        mid-point, then all the way to the left" — jump_shift_left below is this method's
        mirror image, and together they make a value on the "wrong" side of center always
        stop at the midpoint on its way past, never jump straight over it to the opposite
        extreme in one press."""
        mid = (self._minimum + self._maximum) // 2
        self.setValue(self._maximum if self._value >= mid else mid)

    def jump_shift_left(self) -> None:
        """Mirror image of jump_shift_right — see its docstring for the full spec."""
        mid = (self._minimum + self._maximum) // 2
        self.setValue(self._minimum if self._value <= mid else mid)

    def wheelEvent(self, event):
        # See wheel_step's own comment in __init__ — off by default, opt-in per instance,
        # so this never competes with MainWindow.wheelEvent's own handling of the three
        # transport sliders.
        if self.wheel_step is None:
            event.ignore()
            return
        step = self.wheel_step if event.angleDelta().y() > 0 else -self.wheel_step
        self.step_by(step)
        event.accept()

    def paintEvent(self, event):
        p = QPainter(self)
        ratio = (self._value - self._minimum) / max(1, self._maximum - self._minimum)
        filled = int(ratio * self.width())
        # Barely lighter than the resting bg_color — see kbd_fill_active's own comment in
        # __init__. A small, fixed factor (not themed/tunable) since this is meant to read
        # as a subtle "this is active" signal, not a second visual style.
        bg = self._bg_color.lighter(120) if self.kbd_fill_active else self._bg_color
        p.fillRect(0, 0, self.width(), self.height(), bg)
        if not self._suppress_fill:
            if self.fill_from_center:
                mid = self.width() // 2
                if filled > mid:
                    p.fillRect(mid, 0, filled - mid, self.height(), self._center_fill_brush(mid, filled, deflected_right=True))
                elif filled < mid:
                    p.fillRect(filled, 0, mid - filled, self.height(), self._center_fill_brush(mid, filled, deflected_right=False))
            else:
                p.fillRect(0, 0, filled, self.height(), self._fill_color)

        if self.center_mark:
            # Draw a subtle notch in the dead center
            p.setPen(QColor(255, 255, 255, 60))
            mid = self.width() // 2
            p.drawLine(mid, 0, mid, self.height())

        notches = self._notches()
        mid_y = self.height() // 2
        for n, (i, x) in enumerate(notches):
            # Determine the reveal sequence order based on flow direction
            order = n if self._reveal_from_left else len(notches) - 1 - n

            # Organic individual notch fade-in using easing curve
            progress = max(0.0, min(1.0, self._revealed_count - order))
            if progress <= 0:
                continue
            opacity_ratio = self._notch_easing.valueForProgress(progress)

            c = QColor(self._notch_color)
            c.setAlpha(int(self._notch_opacity * opacity_ratio))
            p.setPen(c)
            # By chapter, not by notch: one left out at the edge doesn't flip the others
            if i % 2 == 1:
                p.drawLine(x, mid_y, x, self.height()) # Center to Bottom
            else:
                p.drawLine(x, mid_y, x, 0)             # Center to Top
        p.end()

class FreezableLabel(QLabel):
    """A QLabel whose text can be temporarily pinned. While frozen, setText is a no-op,
    so the displayed value cannot change. Used to hold the time/chapter labels steady
    during a theme fade so their moving text does not ghost under the fade overlay."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._frozen = False

    def freeze(self):
        self._frozen = True

    def unfreeze(self):
        self._frozen = False

    def setText(self, text):
        if self._frozen:
            return
        super().setText(text)


class TimeToggleLabel(FreezableLabel):
    """A right-aligned time whose text can be clicked. Its box is sized for hour counts the
    text rarely reaches: only the text itself takes a click and shows the hand, the rest is
    blank space. The cursor is re-checked in setText too, since the text can change under a
    still pointer (see ScrollingLabel._resync_cursor)."""
    clicked = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setMouseTracking(True)

    def _text_rect(self):
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self.text())
        return QRect(self.width() - w, (self.height() - fm.height()) // 2, w, fm.height())

    def setText(self, text):
        super().setText(text)
        self.resync_cursor()

    def resync_cursor(self, pos=None):
        """Hand over the text, at `pos` or where the pointer is now."""
        if pos is None:
            pos = self.mapFromGlobal(QCursor.pos())
        if (self._text_rect().contains(pos)
                and not self.testAttribute(Qt.WA_TransparentForMouseEvents)):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, event):
        if not self._text_rect().contains(event.position().toPoint()):
            event.ignore()          # looks blank there: a press on blank space
        elif event.button() == Qt.LeftButton:
            self.clicked.emit()

    def mouseMoveEvent(self, event):
        self.resync_cursor(event.position().toPoint())


class ScrollingLabel(FreezableLabel):
    """A label that scrolls its text horizontally if it's too long to fit."""
    clicked = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._scroll_pos = 0
        self._scroll_mode = "Slow"
        self._direction = -1  # -1 for left, 1 for right
        self._pause_ticks = 0
        self._timer = QTimer(self)
        self._text_color = QColor()
        self._timer.timeout.connect(self._update_scroll)
        self._timer.setInterval(120)
        # Whether this instance's click/hover-cursor behavior is currently meaningful at
        # all (e.g. the chapter label: only when 2+ chapters exist — see
        # MainWindow._update_chapter_label_clickability). True by default so a bare
        # ScrollingLabel with no external gating keeps its original always-clickable
        # behavior. The cursor is NOT set statically here anymore — see mouseMoveEvent;
        # a static cursor would cover the whole widget, but the actual click zone is
        # narrowed to the rendered text (_text_rect), which is very often much smaller
        # than the widget (e.g. the chapter label sits in a stretch=1 layout cell).
        self._clickable = True
        self.setMouseTracking(True)
        self.setWordWrap(False)

    def set_clickable(self, clickable: bool):
        """Gates BOTH whether a click can fire and whether the hand cursor ever shows —
        set False for e.g. fewer than 2 chapters, where hovering/clicking the label
        should do nothing at all, not just narrow the zone."""
        self._clickable = clickable
        if not clickable:
            self.unsetCursor()

    def set_scroll_mode(self, mode):
        self._scroll_mode = mode
        intervals = {"Slow": 120, "Normal": 60}
        if mode in intervals:
            self._timer.setInterval(intervals[mode])
        self._update_scrolling_state()
        self.update()

    @Property(QColor)
    def text_color(self):
        return self._text_color

    @text_color.setter
    def text_color(self, color: QColor):
        self._text_color = color
        palette = self.palette()
        palette.setColor(self.foregroundRole(), color)
        self.setPalette(palette)
        self.update()

    def setText(self, text):
        if self._frozen:
            return
        QLabel.setText(self, text)
        self._update_scrolling_state()
        self._resync_cursor()

    def _resync_cursor(self):
        """Re-evaluates the hand cursor against the CURRENT real cursor position
        (QCursor.pos(), mapped to local coordinates), not just on the next
        mouseMoveEvent. New text can change _text_rect()'s shape/position under a
        perfectly STATIONARY mouse — e.g. hovering near the edge of a scrolling chapter
        title, then advancing to a chapter short enough not to scroll: the mouse never
        moves, but the text (and its rect) does, and mouseMoveEvent alone would never
        fire to catch that. Reported live 2026-09-17. Same pattern as
        MainWindow._resync_muted_icon_cursor / _resync_indicator_label_cursor — this one
        lives inside the class itself (not the caller) since setText is the one choke
        point every text change already routes through, so it can't be forgotten by a
        future call site the way an external caller-side resync could be."""
        if self._clickable and self._text_rect().contains(self.mapFromGlobal(QCursor.pos())):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scrolling_state()

    def _update_scrolling_state(self):
        if self._scroll_mode == "Off":
            self._timer.stop()
            self._scroll_pos = 0
            self.update()
            return

        text_width = self.fontMetrics().horizontalAdvance(self.text())
        if text_width > self.width() and self.width() > 0:
            if not self._timer.isActive():
                self._scroll_pos = 0
                self._direction = -1
                self._pause_ticks = 40  # Initial pause at the start
                self._timer.start()
        else:
            self._timer.stop()
            self._scroll_pos = 0
            self.update()

    def _update_scroll(self):
        if self._pause_ticks > 0:
            self._pause_ticks -= 1
            return

        text_width = self.fontMetrics().horizontalAdvance(self.text())
        max_scroll = text_width - self.width() + 2

        if self._direction == -1:  # Scrolling towards the end
            self._scroll_pos -= 1
            if abs(self._scroll_pos) >= max_scroll:
                self._direction = 1
                self._pause_ticks = 40  # Pause at the end
        else:  # Scrolling back to the beginning
            self._scroll_pos += 1
            if self._scroll_pos >= 0:
                self._scroll_pos = 0
                self._direction = -1
                self._pause_ticks = 40  # Pause at the beginning

        self.update()

    def paintEvent(self, event):
        # [CHAPTER-LABEL-PAINT] probe (2026-08-15) — env-gated, off by default.
        # Answers "what repaints current_chapter_label every ~200ms with the
        # book paused", after _sync_chapter_ui was wrongly blamed (it writes
        # chap_elapsed/chap_duration, never this label). Scoped to the chapter
        # label by object name: this class is shared with the title/author
        # marquees, which would otherwise flood the log.
        if _PAINT_TRACE_ENABLED and self.objectName() == "chapter_selector":
            import traceback
            _stutter_log.debug(
                "[CHAPTER-LABEL-PAINT] rect=%s timer_active=%s text=%r\n%s",
                event.rect(), self._timer.isActive(), self.text(),
                "".join(traceback.format_stack(limit=8)),
            )
        p = QPainter(self)
        text = self.text()
        metrics = self.fontMetrics()
        text_width = metrics.horizontalAdvance(text)
        y = (self.height() + metrics.ascent() - metrics.descent()) // 2

        if self._timer.isActive():
            p.drawText(self._scroll_pos + 2, y, text)
        else:
            # Center the text within the available width
            if self._scroll_mode == "Off":
                # Draw elided text when scrolling is disabled
                elided = metrics.elidedText(text, Qt.ElideRight, self.width())
                elided_width = metrics.horizontalAdvance(elided)
                x = max(0, (self.width() - elided_width) // 2)
                p.drawText(x, y, elided)
            else:
                x = max(0, (self.width() - text_width) // 2)
                p.drawText(x, y, text)
        p.end()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._update_scrolling_state()

    def _text_rect(self):
        """The actual rendered text's rect, in the same three cases paintEvent draws —
        this label is often given far more width than its text needs (e.g. the chapter
        label sits in a stretch=1 layout cell between two fixed-width time labels), so a
        click/hand-cursor gated on the widget's own full bounds reaches well past what's
        visually there. Reported live 2026-09-16 on the chapter label specifically, but
        this fix lives here since every ScrollingLabel instance shares the same gap."""
        text = self.text()
        metrics = self.fontMetrics()
        text_height = metrics.height()
        y = (self.height() - text_height) // 2
        if self._timer.isActive():
            # Scrolling: text starts at _scroll_pos + 2 (often negative — most of it is
            # off-widget) and spans its own full width; clip to the widget's own bounds,
            # same as what actually paints.
            text_width = metrics.horizontalAdvance(text)
            x = self._scroll_pos + 2
            return QRect(x, y, text_width, text_height).intersected(self.rect())
        if self._scroll_mode == "Off":
            elided = metrics.elidedText(text, Qt.ElideRight, self.width())
            elided_width = metrics.horizontalAdvance(elided)
            x = max(0, (self.width() - elided_width) // 2)
            return QRect(x, y, elided_width, text_height)
        text_width = metrics.horizontalAdvance(text)
        x = max(0, (self.width() - text_width) // 2)
        return QRect(x, y, text_width, text_height)

    def mousePressEvent(self, event):
        if not self._text_rect().contains(event.position().toPoint()):
            event.ignore()          # looks blank there: a press on blank space
        elif self._clickable and event.button() == Qt.LeftButton:
            self.clicked.emit()

    def mouseMoveEvent(self, event):
        """Hand cursor only while hovering the actual rendered text, and only when
        set_clickable(True) — mirrors the muted-icon/sleep-label fixes' pattern."""
        if self._clickable and self._text_rect().contains(event.position().toPoint()):
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.unsetCursor()

class HoverButton(QPushButton):
    """A button that emits signals on mouse enter/leave for hover effects."""
    hovered = Signal()
    unhovered = Signal()
    rightClicked = Signal()

    def enterEvent(self, event):
        self.hovered.emit()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.unhovered.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.rightClicked.emit()
        else:
            super().mousePressEvent(event)


class ShimmerButton(QPushButton):
    """QPushButton that can play a single diagonal shimmer sweep (bottom-left → top-right)
    via play_shimmer(). The glint is painted on top of the normal button in paintEvent;
    no stylesheet or geometry is modified."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._shimmer_pos = -1.0   # normalised: -1 = off-screen left, 2 = off-screen right
        self.shimmer_opacity = 0.55  # peak alpha (0.0–1.0); override from theme before play_shimmer()
        self._shimmer_anim = QPropertyAnimation(self, b"shimmer_pos", self)
        self._shimmer_anim.setDuration(800)
        self._shimmer_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._shimmer_anim.setStartValue(-1.0)
        self._shimmer_anim.setEndValue(2.0)
        self._shimmer_anim.finished.connect(self._on_shimmer_done)

    def play_shimmer(self, reverse=False):
        """`reverse=True` sweeps top-right -> bottom-left instead of the normal
        bottom-left -> top-right — used to visually distinguish "no change was made"
        from "a change was made" at the same call site (see _on_speed_right_clicked).
        A forward call always restarts the sweep (existing behavior, unchanged); a
        reverse call while a shimmer is already running is a no-op rather than a
        restart, so a repeated right-click on an already-default speed doesn't retrigger
        the animation — the forward direction doesn't need this because it signals a
        real state change per click, so restarting it is the correct feedback."""
        if reverse and self._shimmer_anim.state() == QPropertyAnimation.State.Running:
            return
        if self._shimmer_anim.state() == QPropertyAnimation.State.Running:
            self._shimmer_anim.stop()
        if reverse:
            self._shimmer_anim.setStartValue(2.0)
            self._shimmer_anim.setEndValue(-1.0)
        else:
            self._shimmer_anim.setStartValue(-1.0)
            self._shimmer_anim.setEndValue(2.0)
        self._shimmer_anim.start()

    def _on_shimmer_done(self):
        self._shimmer_pos = -1.0
        self.update()

    def _get_shimmer_pos(self):
        return self._shimmer_pos

    def _set_shimmer_pos(self, val):
        self._shimmer_pos = val
        self.update()

    shimmer_pos = Property(float, _get_shimmer_pos, _set_shimmer_pos)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._shimmer_pos < -0.5 or self._shimmer_pos > 1.5:
            return

        w, h = self.width(), self.height()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # The glint strip travels along a 45° diagonal (bottom-left → top-right).
        # We parameterise it as a horizontal centre position that sweeps from -w to 2w,
        # then tilt the gradient by mapping to diagonal coordinates.
        cx = self._shimmer_pos * w          # centre x of the glint strip
        half = w * 0.35                     # half-width of the glint band

        # Gradient runs along the 45° axis: start at (cx-half, h), end at (cx+half, 0)
        grad = QLinearGradient(QPointF(cx - half, h), QPointF(cx + half, 0))
        grad.setColorAt(0.0,  QColor(255, 255, 255, 0))
        grad.setColorAt(0.4,  QColor(255, 255, 255, 0))
        grad.setColorAt(0.5,  QColor(255, 255, 255, int(self.shimmer_opacity * 255)))
        grad.setColorAt(0.6,  QColor(255, 255, 255, 0))
        grad.setColorAt(1.0,  QColor(255, 255, 255, 0))

        painter.setClipRect(self.rect())
        painter.fillRect(self.rect(), grad)
        painter.end()


class RevertButton(QPushButton):
    """Finished-banner revert icon button. Paints a base ("arrow-only") pixmap plus
    a "checkmark" pixmap that is wiped away by a diagonal mask sweeping from the
    icon's top-left corner to its bottom-right corner, driven by the animatable
    wipe_progress property (0.0 = checkmark fully visible, 1.0 = fully masked).
    Caller drives the sweep via play_wipe() / reset_wipe() and supplies the two
    pixmaps via set_icons(); the normal QPushButton icon is intentionally unused
    so the checkmark can be clipped independently of the arrow underneath."""

    # Checkmark glyph bounding box within revert_check.svg's 16x16 viewBox
    # (computed from its path data), used to scale the wipe sweep to the
    # glyph's actual extent instead of the full icon canvas — otherwise most
    # of the 0->1 progress range crosses empty space around the checkmark
    # and the visible part of the sweep collapses into the last ~20%.
    _CHECK_BBOX = (3.856, 4.916, 12.269, 12.0)  # x0, y0, x1, y1 in a 16x16 viewBox
    _CHECK_MARGIN = 1.5  # viewBox units of slack on each side of the glyph

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._icon_base = QPixmap()
        self._icon_check = QPixmap()
        self._wipe_progress = 0.0
        self._wipe_anim = QPropertyAnimation(self, b"wipe_progress", self)
        self._wipe_anim.setDuration(550)
        self._wipe_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._wipe_anim.setStartValue(0.0)
        self._wipe_anim.setEndValue(1.0)

    def set_icons(self, base_pixmap, check_pixmap):
        self._icon_base = base_pixmap
        self._icon_check = check_pixmap
        self.update()

    def reset_wipe(self):
        self._wipe_anim.stop()
        self._wipe_progress = 0.0
        self.update()

    def play_wipe(self, on_finished=None):
        self._wipe_anim.stop()
        if on_finished is not None:
            try:
                self._wipe_anim.finished.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._wipe_anim.finished.connect(on_finished)
        self._wipe_progress = 0.0
        self._wipe_anim.start()

    def _get_wipe_progress(self):
        return self._wipe_progress

    def _set_wipe_progress(self, val):
        self._wipe_progress = val
        self.update()

    wipe_progress = Property(float, _get_wipe_progress, _set_wipe_progress)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._icon_base.isNull():
            return

        rect = self.rect()
        x = (rect.width() - self._icon_base.width()) // 2
        y = (rect.height() - self._icon_base.height()) // 2

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(x, y, self._icon_base)

        if not self._icon_check.isNull() and self._wipe_progress < 1.0:
            w, h = self._icon_check.width(), self._icon_check.height()
            # Right-to-left wipe: a vertical cut line sweeps across the checkmark's
            # own bounding box (not the full icon canvas) as wipe_progress goes
            # 0->1, erasing it starting from its right edge — reading as the
            # checkmark being crossed out / undone, rather than drawn-on. Scoping
            # the sweep to the glyph's extent (plus a small margin) keeps the whole
            # 0->1 range visually active — sweeping across the full 16x16 canvas
            # would spend most of the animation crossing empty space around the
            # glyph, collapsing it abruptly near the end instead of smoothly.
            vb0_x, vb0_y, vb1_x, vb1_y = self._CHECK_BBOX
            margin = self._CHECK_MARGIN
            scale = w / 16.0  # revert_check.svg's viewBox is 16x16
            x0 = (vb0_x - margin) * scale
            x1 = (vb1_x + margin) * scale

            # Cut line x=s sweeps from the bbox's right edge (x1) to its left edge
            # (x0) as wipe_progress goes 0->1. Unwiped (still visible) region is
            # everything left of the cut line, built against the full canvas height.
            s = x1 - self._wipe_progress * (x1 - x0)
            cut_x = min(max(s, 0.0), w)
            poly = QPolygonF([
                QPointF(0, 0), QPointF(cut_x, 0), QPointF(cut_x, h), QPointF(0, h),
            ])
            path = QPainterPath()
            path.addPolygon(poly)
            painter.save()
            painter.translate(x, y)
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, self._icon_check)
            painter.restore()
        painter.end()