"""
ui/pages/orbit_camera.py
The mouse camera shared by every 3-D view: orbit, pan and zoom.

There are three of these views -- the toolpath preview, the slicer's model view
and the scan viewer -- and each had its own copy of the same forty lines. They
drifted, which is the only reason this file exists: the model view zoomed about
the centre of the widget while the preview tab zoomed toward the cursor, it
orbited a quarter faster, and it could not pan with the middle button or with
shift held. Nothing chose any of that; it is just what happens to three copies.

So the gestures live here once:

- **left drag** orbits, unless shift is held
- **right, middle, or shift+left** pans
- **wheel** zooms toward the pointer, so the thing under the cursor stays under
  the cursor -- the behaviour people expect from a map, and the one that makes
  a large part inspectable without panning after every scroll

The host supplies the camera state (``_yaw``, ``_pitch``, ``_dist``, ``_pan``,
``_last``, ``_mode``) and its own projection; this only moves the numbers.
``reset_view`` stays with each view, because what counts as "home" depends on
what it is framing.

Level-of-detail is optional. A view that redraws cheaply ignores the hooks; one
that does not overrides them. The split between ``_begin_lod`` and ``_on_pan``
is deliberate rather than tidy: the toolpath view reuses its cached projection
for a pan and translates it, so a pan must NOT drop it to a coarser level the
way an orbit does.
"""

import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QCursor


# The pan cursor. Deliberately a *native* macOS cursor shape and not
# Qt.SizeAllCursor, which is the obvious choice and crashes the process.
#
# libqcocoa maps a Qt cursor shape to an NSCursor class method where one
# exists -- closedHandCursor, openHandCursor, resizeLeftRightCursor and so on
# are all compiled in. There is no sizeAll selector, because macOS has no such
# system cursor, so Qt synthesises the bitmap itself and registers the image
# with the window server. On this machine that registration segfaults inside
# CoreGraphics:
#
#   mousePressEvent -> QWidget::setCursor -> -[NSCursor set] -> _reallySet
#     -> SLSRegisterCursorWithImages -> CGContextDrawImage -> SIGSEGV
#
# Right-dragging any of the three 3-D views took the whole app down with it,
# while left-dragging was fine -- the orbit branch asks for ClosedHandCursor,
# which is native and never reaches the image path. It only fires when the real
# pointer is over the widget, so synthetic QMouseEvents do not reproduce it.
#
# Both gestures therefore show a closed hand. The lost orbit/pan distinction is
# a smaller loss than the crash, and any shape that would restore it
# (SizeAllCursor, the diagonal resize shapes) goes down the same bitmap path.
PAN_CURSOR = Qt.ClosedHandCursor


class OrbitCamera:
    """Mouse handling for an orbiting 3-D view. Mix in before the QWidget base.

    Listed first so these handlers win over ``QWidget``'s, and so a view can
    still override one of them by defining it on itself.
    """

    #: Radians of rotation per pixel dragged.
    ORBIT_RATE = 0.008
    #: How far the camera may tip, in radians. Just under pi/2, because exactly
    #: pi/2 puts the eye on the up vector and the look-at matrix degenerates.
    PITCH_LIMIT = 1.55
    #: Distance multiplier per wheel notch.
    ZOOM_STEP = 0.88

    # ── what the host provides ──────────────────────────────────────────────

    def _zoom_limits(self):
        """``(nearest, furthest)`` the camera may sit from its focus.

        Taken from the view when it keeps its own, derived from the scene size
        when it does not. The two formulas were already identical in every
        copy; this just stops them being written down more than once.
        """
        lo = getattr(self, "_min_dist", None)
        hi = getattr(self, "_max_dist", None)
        if lo is None or hi is None:
            diag = getattr(self, "_diag", 1.0) or 1.0
            lo, hi = max(diag * 0.08, 0.5), diag * 8
        return lo, hi

    # ── optional level-of-detail hooks, no-ops unless a view defines them ───

    def _begin_lod(self):
        """An orbit started or continued: the projection is now invalid."""

    def _end_lod(self):
        """The drag finished: go back to full quality."""

    def _begin_zoom(self):
        """The wheel moved."""

    def _on_pan(self):
        """A pan step. Separate from :meth:`_begin_lod` so a view that can
        translate its cached projection is not forced to rebuild it."""

    # ── gestures ────────────────────────────────────────────────────────────

    def wheelEvent(self, e):
        e.accept()
        factor = self.ZOOM_STEP if e.angleDelta().y() > 0 else 1 / self.ZOOM_STEP
        lo, hi = self._zoom_limits()
        d0 = self._dist
        d1 = max(lo, min(hi, d0 * factor))
        if d1 != d0:
            # Zoom toward the cursor: keep the point under the mouse fixed.
            # Zoom scales the view about its centre (pc); shift the pan so the
            # cursor's world point lands back under the cursor afterwards.
            # _pan is in screen pixels scaled by distance in every view here,
            # so this arithmetic is the same for all of them.
            s = d0 / d1
            pc = QPointF(self.width() / 2, self.height() / 2)
            cur = e.position()
            self._pan = cur - pc - (cur - self._pan - pc) * s
            self._dist = d1
        self._begin_zoom()
        self.update()

    def mousePressEvent(self, e):
        e.accept()
        self._last = e.position()
        if e.button() == Qt.LeftButton and not (e.modifiers() & Qt.ShiftModifier):
            self._mode = "orbit"
            self.setCursor(QCursor(Qt.ClosedHandCursor))
        elif e.button() in (Qt.RightButton, Qt.MiddleButton, Qt.LeftButton):
            self._mode = "pan"
            self.setCursor(QCursor(PAN_CURSOR))

    def mouseMoveEvent(self, e):
        e.accept()
        if self._mode is None:
            return
        d = e.position() - self._last
        self._last = e.position()
        if self._mode == "orbit":
            self._yaw -= d.x() * self.ORBIT_RATE
            self._pitch = max(-self.PITCH_LIMIT,
                              min(self.PITCH_LIMIT,
                                  self._pitch + d.y() * self.ORBIT_RATE))
            self._begin_lod()
        else:
            self._pan += d
            self._on_pan()
        self.update()

    def mouseReleaseEvent(self, e):
        e.accept()
        self._mode = None
        self.setCursor(QCursor(Qt.OpenHandCursor))
        self._end_lod()
