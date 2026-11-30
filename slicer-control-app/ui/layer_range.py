"""
ui/layer_range.py
A vertical two-handle layer range slider for the toolpath preview.

Qt ships no two-handle slider, and the thing being chosen here is a *range* --
"show me layers 40 to 60" -- not a value. Two separate QSliders can express the
same pair but not the relationship: nothing stops the lower one passing the
upper, the fill between them is what the eye actually reads, and at 400 layers
the useful gesture is grabbing one end and dragging.

Vertical and reversed, so layer 1 sits at the bottom. That matches the part on
screen: the slider's top is the top of the build, and dragging the upper handle
down peels the job back the way layers were added. This mirrors the slice
preview in OLOS, which is the reference the operator already knows.

Both values are always labelled. A slider whose numbers appear only while
dragging makes "which layers am I looking at?" unanswerable the moment the
mouse is released, which is exactly when the question gets asked.
"""

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget, QSizePolicy

from ui.scale import fs, px
from ui.theme import BORDER, TXT, TXT2


_TRACK_C = QColor(BORDER)
_FILL_C = QColor("#4C8BF5")
_HANDLE_C = QColor("#FFFFFF")
_HANDLE_EDGE = QColor("#5A5A5A")


class LayerRange(QWidget):
    """Pick a contiguous span of layers. Emits ``changed(lo, hi)``, inclusive."""

    changed = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._min = 1
        self._max = 1
        self._lo = 1
        self._hi = 1
        self._drag = None               # "lo", "hi" or None
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    # ── state ───────────────────────────────────────────────────────────────

    def set_layer_count(self, count):
        """Set the number of layers and select all of them.

        Selecting everything is the only honest default: the view before the
        slider existed showed every layer, so arriving at a partial one would
        look like geometry had gone missing.
        """
        count = max(1, int(count))
        self._min, self._max = 1, count
        self._lo, self._hi = 1, count
        self.update()

    def values(self):
        return self._lo, self._hi

    def set_values(self, lo, hi):
        lo = max(self._min, min(self._max, int(lo)))
        hi = max(self._min, min(self._max, int(hi)))
        if lo > hi:
            lo, hi = hi, lo
        if (lo, hi) != (self._lo, self._hi):
            self._lo, self._hi = lo, hi
            self.update()
            self.changed.emit(lo, hi)

    def span(self):
        return self._max - self._min

    # ── geometry ────────────────────────────────────────────────────────────

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(px(62), px(200))

    def _pad(self):
        return px(14)

    def _y_for(self, value):
        """Reversed: the minimum sits at the bottom."""
        pad = self._pad()
        top, bottom = pad, max(pad + 1, self.height() - pad)
        if self._max == self._min:
            return bottom
        frac = (value - self._min) / (self._max - self._min)
        return bottom - frac * (bottom - top)

    def _value_for(self, y):
        pad = self._pad()
        top, bottom = pad, max(pad + 1, self.height() - pad)
        if bottom == top:
            return self._min
        frac = (bottom - y) / (bottom - top)
        frac = max(0.0, min(1.0, frac))
        return int(round(self._min + frac * (self._max - self._min)))

    def _track_x(self):
        return px(13)

    # ── interaction ─────────────────────────────────────────────────────────

    def mousePressEvent(self, e):
        if self._max == self._min:
            return
        y = e.position().y()
        # Grab whichever handle is nearer. On a tie -- which happens whenever
        # the two sit on the same layer -- take the one that can still move,
        # otherwise the slider locks up once the range is closed.
        d_lo, d_hi = abs(y - self._y_for(self._lo)), abs(y - self._y_for(self._hi))
        if d_lo == d_hi:
            self._drag = "lo" if self._value_for(y) < self._lo else "hi"
        else:
            self._drag = "lo" if d_lo < d_hi else "hi"
        self._apply(y)

    def mouseMoveEvent(self, e):
        if self._drag:
            self._apply(e.position().y())

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def _apply(self, y):
        v = self._value_for(y)
        if self._drag == "lo":
            self.set_values(min(v, self._hi), self._hi)
        elif self._drag == "hi":
            self.set_values(self._lo, max(v, self._lo))

    def wheelEvent(self, e):
        """Scroll moves the top of the range, which is the common adjustment."""
        step = 1 if e.angleDelta().y() > 0 else -1
        self.set_values(self._lo, self._hi + step)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Right):
            self.set_values(self._lo, self._hi + 1)
        elif e.key() in (Qt.Key_Down, Qt.Key_Left):
            self.set_values(self._lo, self._hi - 1)
        elif e.key() == Qt.Key_Home:
            self.set_values(self._min, self._min)
        elif e.key() == Qt.Key_End:
            self.set_values(self._min, self._max)
        else:
            super().keyPressEvent(e)

    # ── painting ────────────────────────────────────────────────────────────

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        x = self._track_x()
        y_lo, y_hi = self._y_for(self._lo), self._y_for(self._hi)
        pad = self._pad()

        p.setPen(QPen(_TRACK_C, px(3), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(x, pad, x, max(pad + 1, self.height() - pad))

        if self._max > self._min:
            p.setPen(QPen(_FILL_C, px(3), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(x, y_hi, x, y_lo)

        f = QFont(self.font())
        f.setPixelSize(fs(11))
        p.setFont(f)

        for value, y in ((self._hi, y_hi), (self._lo, y_lo)):
            r = px(6)
            p.setPen(QPen(_HANDLE_EDGE, px(1)))
            p.setBrush(_HANDLE_C)
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))

        # Labels last, so a handle never paints over a number. The two are
        # nudged apart when they collide, because a closed range would
        # otherwise print both values on top of each other.
        gap = fs(12)
        ly_hi, ly_lo = y_hi, y_lo
        if abs(ly_lo - ly_hi) < gap:
            mid = (ly_lo + ly_hi) / 2
            ly_hi, ly_lo = mid - gap / 2, mid + gap / 2

        p.setPen(QPen(QColor(TXT)))
        tx = x + px(11)
        p.drawText(QRectF(tx, ly_hi - fs(8), px(46), fs(16)),
                   Qt.AlignLeft | Qt.AlignVCenter, str(self._hi))
        p.setPen(QPen(QColor(TXT2 if self._lo != self._hi else TXT)))
        p.drawText(QRectF(tx, ly_lo - fs(8), px(46), fs(16)),
                   Qt.AlignLeft | Qt.AlignVCenter, str(self._lo))
        p.end()
