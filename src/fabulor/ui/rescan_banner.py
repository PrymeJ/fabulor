"""The Rescan banner's text (review/Plan_261223_change_aware_rescan.md section 2, Pryme's
design): the result, then " · Full scan". It must fit one row of the 300 px banner at the
banner's own 15 px font, so it is built by trying shorter forms until one fits:

1. every non-zero count on its own: "2 new · 1 changed";
2. the counts combined: "7 changes";
3. an unreachable location's name shortened in its middle.

An unreachable location is never dropped, and a Rescan that couldn't reach one never says
"No changes found". Pure: the caller passes ``width_of(text)`` (pixels) and
``elide_middle(text, px)``, so tests can measure with the real font."""
import os

from PySide6.QtCore import QEvent, QObject

SEP = " · "
LINK = "Full scan"
NO_CHANGES = "No changes found"
# (count key, label), in the banner's order.
ORDER = (("new", "new"), ("changed", "changed"), ("missing", "missing"), ("moved", "moved"),
         ("back", "back"), ("copying", "still copying"))


def _location_name(loc):
    return os.path.basename(os.path.normpath(loc)) or loc


def rescan_banner_text(counts, unreachable, avail, width_of, elide_middle):
    """(text before the link, how it was shortened: None, "combined" or "elided")."""
    parts = [f"{counts[k]} {label}" for k, label in ORDER if counts.get(k)]
    total = sum(counts.get(k, 0) for k, _ in ORDER)
    name = None
    if len(unreachable) == 1:
        name = _location_name(unreachable[0])
        tail = [f"{name} not reachable"]
    elif unreachable:
        tail = [f"{len(unreachable)} locations not reachable"]
    else:
        tail = []
    if not parts and not tail:
        return NO_CHANGES, None

    def fits(text):
        return width_of(text + SEP + LINK) <= avail

    text = SEP.join(parts + tail)
    if fits(text):
        return text, None
    if len(parts) > 1:
        parts = [f"{total} change{'s' if total != 1 else ''}"]
        text = SEP.join(parts + tail)
        if fits(text):
            return text, "combined"
    if name is None:
        return text, "combined" if total else None       # nothing left to shorten
    # Shorten the location's name in its middle to the width left for it.
    fixed = SEP.join(parts + [" not reachable"]) + SEP + LINK
    room = max(avail - width_of(fixed), width_of("…"))
    return SEP.join(parts + [f"{elide_middle(name, room)} not reachable"]), "elided"


def rescan_counts(result, changed_read, still_copying):
    """The banner's counts from a Rescan's small-scan result and the batch re-reads that
    followed it: ``changed_read`` (re-read), ``still_copying`` (sent to the watcher)."""
    return {"new": len(result.get("inserted", [])),
            "changed": len(changed_read),
            "missing": len(result.get("flagged", [])),
            "moved": len(result.get("relinked", [])),
            "back": len(result.get("unflagged", [])),
            "copying": (len(still_copying) + len(result.get("unsettled", []))
                        + len(result.get("pending", [])))}


class BannerHoverWatch(QObject):
    """Tells whether the pointer is on the status banner (Enter/Leave, which Qt sends for
    the banner and its children alike), so the Rescan result holds while it is."""

    def __init__(self, callback):
        super().__init__()
        self.inside = False
        self._callback = callback

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.Type.Enter:
            self.inside = True
            self._callback(True)
        elif t == QEvent.Type.Leave:
            self.inside = False
            self._callback(False)
        elif t == QEvent.Type.Hide:
            self.inside = False
        return False
