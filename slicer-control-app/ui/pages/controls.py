"""
ui/pages/controls.py
Controls / Home page: XY jog pad, the Z and A columns beside it, the horizontal
B row beneath it, step-size and speed selectors, the fiber-laser emission test,
and top action buttons (homing, unlock, soft reset, etc.).

Axis layout follows the machine, not the alphabet. A is the powder reservoir
piston, so it is a vertical column next to Z and shares the Z step/speed
selectors. B is the recoater blade, which travels across the bed, so it is a
horizontal row under the XY pad with a step row of its own.
"""

from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QButtonGroup, QLabel, QSizePolicy, QSpacerItem, QDialog,
    QToolButton, QSlider,
)
from PySide6.QtCore import Qt, QSize, QSettings, QTimer, QObject, Signal, QEvent
from PySide6.QtGui import QCursor, QGuiApplication, QRegion

from ui.theme import (BG, PANEL, WHITE, LIGHT, BORDER, TXT, TXT2, TXT3, IDLE_C,
                      WARN_C, ERR_C, WTXT)
from ui.widgets import lbl, btn, jog_btn, JogDirButton, hline, rounded_dialog_card
from ui.scale import fs, px, font, bind, autoscale
from ui import icons
from ui.tooltips import TRANSPARENT, TRANSPARENT_NO_BORDER


#: Width a multi-sentence tooltip wraps at (design px), as the CAM tooltip
#: panel does (ui/cam_group_tips.py).
TIP_WIDTH = 300


def _tip(*sentences: str) -> str:
    """A readable tooltip: one sentence per line, each a full sentence
    (capital, full stop), wrapped at TIP_WIDTH.

    A plain-text tooltip is drawn on one line however long it is -- "Go to
    X0"'s ran across most of the window. Rich text in a fixed-width table is
    what makes Qt wrap it."""
    import html
    body = "<br>".join(html.escape(s) for s in sentences)
    return (f'<table width="{px(TIP_WIDTH)}" cellspacing="0" cellpadding="0">'
            f"<tr><td>{body}</td></tr></table>")

# Step-size values (mm) indexed 0..3
_STEP_VALUES = [0.1, 1.0, 5.0, 10.0, 50.0, 100.0]   # X / Y step sizes (mm)
_Z_STEP_VALUES = [0.01, 0.05, 0.1, 1.0, 5.0, 10.0, 50.0]   # fine 0.01/0.05 up to 50 mm/step
# Feed rates (mm/min) for Slow / Normal / Fast — matches the Android app config.
_FEED_VALUES = [200, 750, 2000]
# Continuous-jog timing: a press released within the threshold is a discrete
# step move; holding longer streams jog keep-alives every 120 ms, comfortably
# below the firmware's 350 ms keep-alive watchdog.
#
# The threshold is deliberately NOT the mobile app's 200 ms. An ordinary tap —
# a stiff panel, a slow click — easily runs past 200 ms, and the two gestures
# then produce visibly different moves from what feels like the same press:
#
#   tap   -> _tap_fn(), a discrete move of exactly one step size
#   hold  -> conn.jog(), which runs while held and is cancelled on release
#
# so a tap misread as a hold moves the axis for the few tens of milliseconds it
# was held rather than by the step, and the axis lands *short* of where the step
# size said it would. That reads as the machine losing steps or the step setting
# being wrong, which is the worst way for a jog control to be wrong: it is the
# discrete step that is meant to be the precise, absolute one.
#
# 750 ms is long enough that a hold is unmistakably a decision, and it costs
# nothing the other way — a hold is still a hold, it just declares itself half a
# second later.
_JOG_HOLD_THRESHOLD_MS = 750
_JOG_KEEPALIVE_MS = 120


# Evident disabled look for the action / detect buttons (their icon + text live
# in child QLabels that don't dim on their own, so we dim them explicitly).
_DISABLED_BG = "#EDEDED"
_DISABLED_BORDER = "#E2E2E2"
_DISABLED_FG = "#B7BBC1"


class IconButton(QPushButton):
    """Card-style button with an SVG icon on top and (wrapping) text below.

    The width is *flexible*: the button prefers ``w`` px but may shrink down to
    ``min_w`` px when the panel is narrow, so a full row of these never forces a
    horizontal scrollbar on the page. Height is fixed."""

    def __init__(self, icon_name: str | None, text: str,
                 checkable: bool = False, w: int = 106, h: int = 66,
                 icon_size: int = 20, min_w: int = 72):
        super().__init__()
        self.setCheckable(checkable)
        self._pref_w, self._min_w, self._fixed_h = w, min_w, h
        self._icon_name, self._icon_size = icon_name, icon_size
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        # Stretch-based centering (not layout AlignCenter): a centered layout
        # sizes a word-wrapped label to a single line, so the wrapped second
        # line of a long caption ("Type coordinates") overflowed and clipped.
        # With stretches top/bottom the label gets its true height-for-width.
        self._lay = QVBoxLayout(self)
        self._lay.addStretch(1)

        self._il = None
        if icon_name:
            il = QLabel()
            il.setAlignment(Qt.AlignCenter)
            il.setStyleSheet(TRANSPARENT_NO_BORDER)
            il.setAttribute(Qt.WA_TransparentForMouseEvents)
            self._lay.addWidget(il, 0, Qt.AlignHCenter)
            self._il = il

        self._tl = QLabel(text)
        self._tl.setAlignment(Qt.AlignCenter)
        self._tl.setWordWrap(True)
        self._tl.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._lay.addWidget(self._tl)

        self._lay.addStretch(1)
        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self.setFixedHeight(px(self._fixed_h))
        self.setMinimumWidth(px(self._min_w))
        self.setMaximumWidth(px(self._pref_w))
        self.setStyleSheet(f"""
            QPushButton {{
                background: {WHITE}; border-radius: {px(10)}px;
                border: 1px solid {BORDER};
            }}
            QPushButton:hover   {{ background: #EFEFEF; }}
            QPushButton:pressed {{ background: #DCDCDC; }}
            QPushButton:checked {{ background: #E2EEF2; border: 1.5px solid {IDLE_C}; }}
            QPushButton:disabled {{ background: {_DISABLED_BG};
                                    border: 1px solid {_DISABLED_BORDER}; }}
        """)
        self._lay.setContentsMargins(px(4), px(5), px(4), px(5))
        self._lay.setSpacing(px(3))
        self._refresh_enabled_look()
        self.updateGeometry()

    def set_text(self, text: str) -> None:
        """Change the caption."""
        self._tl.setText(text)

    def set_icon(self, icon_name: str) -> None:
        """Change the icon."""
        if self._il is None or icon_name == self._icon_name:
            return
        self._icon_name = icon_name
        self._refresh_enabled_look()

    def _refresh_enabled_look(self) -> None:
        """Dim the icon + caption when disabled (child QLabels don't inherit
        the button's disabled state, so without this the button looks active)."""
        fg = TXT if self.isEnabled() else _DISABLED_FG
        if self._il is not None:
            self._il.setPixmap(icons.pixmap(self._icon_name, px(self._icon_size), fg))
        self._tl.setStyleSheet(
            f"background: transparent; border: none; font-size: {fs(11)}px; "
            f"color: {fg};")

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.EnabledChange:
            self._refresh_enabled_look()

    # Prefer the design width so a row of these grows to fill the panel, but
    # report the smaller minimum so the layout can compress them (instead of
    # forcing a page-level horizontal scrollbar) when the window is narrow.
    def sizeHint(self) -> QSize:
        return QSize(px(self._pref_w), px(self._fixed_h))

    def minimumSizeHint(self) -> QSize:
        return QSize(px(self._min_w), px(self._fixed_h))


class TopActionButton(QPushButton):
    """Top-row action button: icon on the left, text on the right. Gray by
    default; ``white=True`` gives a bordered white card (used for *unlock*)."""

    def __init__(self, icon_name: str, text: str,
                 checkable: bool = False, white: bool = False):
        super().__init__()
        self.setCheckable(checkable)
        self._white = white
        self._icon_name = icon_name
        self._fg = TXT2 if white else TXT
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(QCursor(Qt.PointingHandCursor))

        # Compact icon + text so the seven-button row still shows full labels
        # at the minimum window width (no clipping like "spindl"/"contro").
        self._lay = QHBoxLayout(self)
        self._lay.setAlignment(Qt.AlignCenter)

        self._il = QLabel()
        self._il.setStyleSheet(TRANSPARENT_NO_BORDER)
        self._il.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._lay.addWidget(self._il)

        self._tl = QLabel(text)
        self._tl.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._lay.addWidget(self._tl)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        # 84 px tall made these three cards eat an eighth of the page height for
        # three words, and pushed the rest of the Controls page below the fold on
        # a laptop screen -- the whole interface had to be scrolled to reach the
        # jog pad. They are ordinary buttons, not a dashboard; 40 is enough to
        # hit comfortably, including by touch, and gives the page back its room.
        # The radius comes down with the height, or a 40 px card with a 16 px
        # radius reads as a lozenge.
        self.setMinimumHeight(px(40))
        bg     = WHITE if self._white else PANEL
        border = f"1px solid {BORDER}" if self._white else "none"
        hover  = "#F4F4F4" if self._white else "#D2D2D2"
        press  = "#E8E8E8" if self._white else "#C8C8C8"
        self.setStyleSheet(f"""
            QPushButton {{
                background: {bg}; border-radius: {px(10)}px; border: {border};
            }}
            QPushButton:hover   {{ background: {hover}; }}
            QPushButton:pressed {{ background: {press}; }}
            QPushButton:checked {{ background: #E2EEF2; border: 1.5px solid {IDLE_C}; }}
            QPushButton:disabled {{ background: {_DISABLED_BG};
                                    border: 1px solid {_DISABLED_BORDER}; }}
        """)
        # Tighter padding to match the shorter card; without this the layout's
        # own 8 px top and bottom set a floor the height cannot come under.
        self._lay.setContentsMargins(px(8), px(3), px(8), px(3))
        self._lay.setSpacing(px(8))
        self._refresh_enabled_look()

    def _refresh_enabled_look(self) -> None:
        """Dim the icon + label when disabled (child QLabels don't follow the
        button's disabled state on their own)."""
        fg = self._fg if self.isEnabled() else _DISABLED_FG
        self._il.setPixmap(icons.pixmap(self._icon_name, px(20), fg))
        self._tl.setStyleSheet(
            f"background: transparent; border: none; font-size: {fs(15)}px; "
            f"color: {fg};")

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.EnabledChange:
            self._refresh_enabled_look()


# ── Sub-widgets ───────────────────────────────────────────────────────────────

class _CapsuleFrame(QFrame):
    """A capsule/pill frame that *clips its children* to its rounded outline.

    Needed because the Fusion style ignores a large ``border-radius`` on a
    QPushButton, so a selected segment's fill renders near-square and would poke
    past the capsule ends. A rounded mask clips everything to the capsule."""

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        r = h // 2                                   # capsule: radius = half height
        reg = QRegion(r, 0, w - 2 * r, h)            # central rectangle
        reg = reg.united(QRegion(0, 0, 2 * r, h, QRegion.Ellipse))          # left cap
        reg = reg.united(QRegion(w - 2 * r, 0, 2 * r, h, QRegion.Ellipse))  # right cap
        self.setMask(reg)


def _seg_radius(shape: str) -> str:
    """Scaled CSS corner-radius for a segmented-cell shape."""
    r = px(15)
    if shape == "all":
        return f"{r}px"
    if shape == "left":
        return f"{r}px 0 0 {r}px"
    if shape == "right":
        return f"0 {r}px {r}px 0"
    return "0"


def _make_seg_styler(shape: str, fill_bg: str, min_seg_w: int):
    """A scale-aware styler for one segment button (radius depends on position)."""
    def _style(b):
        radius = _seg_radius(shape)
        b.setFixedHeight(px(30))
        b.setMinimumWidth(px(min_seg_w))
        b.setStyleSheet(f"""
            QPushButton {{
                background: transparent; border: none;
                font-size: {fs(12)}px; color: {TXT};
            }}
            QPushButton:hover   {{ background: rgba(0,0,0,0.04);
                                   border-radius: {radius}; }}
            QPushButton:checked {{ background: {fill_bg};
                                   border-radius: {radius}; font-weight: bold; }}
            QPushButton:disabled {{ color: {_DISABLED_FG}; }}
        """)
    return _style


def _segmented_pill(labels, default, track_bg, fill_bg, min_seg_w=36):
    """Build one rounded 'segmented control': a *track_bg* capsule with fully
    rounded ends, thin 1px dividers between cells, and the active cell filled
    solid *fill_bg* edge-to-edge — rounded only at the capsule's outer ends, so
    the selection reads as a full-cell fill and never as a smaller pill floating
    inside. Returns ``(pill QFrame, QButtonGroup)``."""
    pill = _CapsuleFrame()
    pill.setObjectName("segPill")

    def _style_pill(p):
        p.setFixedHeight(px(34))
        p.setStyleSheet(
            f"#segPill {{ background: {track_bg}; border: 1px solid {BORDER}; "
            f"border-radius: {px(17)}px; }}"
        )
    autoscale(pill, _style_pill)

    pl = QHBoxLayout(pill)
    # Left/right inset clears the 1px border so the end-cell fills nest; no
    # top/bottom inset so the dividers run edge-to-edge (top to bottom).
    pl.setContentsMargins(px(2), 0, px(2), 0)
    pl.setSpacing(0)

    n = len(labels)
    group = QButtonGroup(pill)
    for i, text in enumerate(labels):
        if i > 0:
            div = QFrame()

            def _style_div(d):
                d.setFixedWidth(1)                   # 1px width stays literal
                d.setStyleSheet(f"background: {BORDER}; border: none;")
            autoscale(div, _style_div)
            # Fill the full pill height so the separators go bottom-to-top.
            div.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            pl.addWidget(div)
        if n == 1:
            shape = "all"
        elif i == 0:
            shape = "left"
        elif i == n - 1:
            shape = "right"
        else:
            shape = "none"
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(i == default)
        b.setCursor(QCursor(Qt.PointingHandCursor))
        autoscale(b, _make_seg_styler(shape, fill_bg, min_seg_w))
        group.addButton(b, i)
        pl.addWidget(b, 1)
    return pill, group


class StepSizeRow(QWidget):
    """Labeled row of step-size values shown as one segmented pill plus a
    custom-step pill: ``X  [ 0.1 | 1 | 10 | 100 ]  …``. The active value fills
    its cell solid grey edge-to-edge (rounded only at the pill ends). Clicking
    the trailing "…" pill asks for a custom step (0.01–500 mm) which then shows
    on the pill and becomes the selected step."""

    value_changed = Signal()   # effective step size changed (segment or custom)

    def __init__(self, axis_label: str, default: int = 2,
                 values: list[float] | None = None,
                 cmin: float = 0.1, cmax: float = 100.0,
                 min_seg_w: int = 36):
        super().__init__()
        self._values = list(values) if values is not None else list(_STEP_VALUES)
        self._cmin, self._cmax = cmin, cmax
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)

        self._ax = lbl(axis_label, sz=12, bold=True)
        self._row.addWidget(self._ax)

        # White capsule with a solid grey fill on the selected step.
        pill, self._group = _segmented_pill(
            [f"{v:g}" for v in self._values], default,
            track_bg=WHITE, fill_bg=LIGHT, min_seg_w=min_seg_w)
        self._row.addWidget(pill, 1)
        self._group.idClicked.connect(self._on_segment_clicked)

        # "…" — custom step-size entry, sits outside the pill.
        self._custom_value: float | None = None
        self._custom_active = False
        self._extra = QPushButton("…")
        self._extra.setCursor(QCursor(Qt.PointingHandCursor))
        self._extra.setToolTip("Custom step size")
        self._extra.clicked.connect(self._on_custom_clicked)
        self._row.addWidget(self._extra)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._row.setSpacing(px(8))
        self._ax.setFixedWidth(px(14))
        self._extra.setFixedHeight(px(30))
        self._extra.setMinimumWidth(px(42))
        self._style_extra()

    def _style_extra(self) -> None:
        """Restyle the custom pill: filled grey + bold while it is the selected
        step (mirroring a checked segment), plain white otherwise."""
        bg = LIGHT if self._custom_active else WHITE
        fg = TXT if self._custom_active else TXT2
        weight = "font-weight: bold;" if self._custom_active else ""
        self._extra.setStyleSheet(
            f"QPushButton {{ background: {bg}; border: 1px solid {BORDER}; "
            f"border-radius: {px(15)}px; color: {fg}; font-size: {fs(12)}px; "
            f"{weight} }}"
            f"QPushButton:hover {{ background: rgba(0,0,0,0.04); }}"
        )

    def _on_segment_clicked(self, _i: int) -> None:
        if self._custom_active:
            self._custom_active = False
            self._style_extra()
        self.value_changed.emit()

    def _on_custom_clicked(self) -> None:
        from ui.pages.dialogs import TextInputDialog
        initial = f"{self._custom_value:g}" if self._custom_value is not None else ""
        dlg = TextInputDialog("Custom step", "Step size must be a number "
                              f"between {self._cmin:g} and {self._cmax:g}.",
                              initial=initial,
                              suffix="mm", parent=self.window())
        if not dlg.exec():
            return
        try:
            v = float(dlg.text().replace(",", "."))
        except ValueError:
            return
        if not (self._cmin <= v <= self._cmax):
            return
        self._custom_value = v
        self._extra.setText(f"{v:g}")
        if not self._custom_active:
            # De-select the segmented pill so the custom pill reads as active.
            self._group.setExclusive(False)
            checked = self._group.checkedButton()
            if checked is not None:
                checked.setChecked(False)
            self._group.setExclusive(True)
            self._custom_active = True
        self._style_extra()
        self.value_changed.emit()

    def value(self) -> float:
        """Return the currently selected step size in mm."""
        if self._custom_active and self._custom_value is not None:
            return self._custom_value
        idx = self._group.checkedId()
        return self._values[idx] if 0 <= idx < len(self._values) else 10.0


class SpeedRow(QWidget):
    """Slow | Normal | Fast selector — one rounded white pill with the active
    segment filled solid grey (rounded ends, matching the step-size pills)."""

    def __init__(self, default: int = 0):
        super().__init__()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)

        # Indent/right-reserve to line the pill up with the step-size pills above
        # (their X/Y axis-label column on the left and "45" column on the right).
        self._lead = QSpacerItem(px(14), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._row.addItem(self._lead)
        pill, self._group = _segmented_pill(
            ["Slow", "Normal", "Fast"], default,
            track_bg=WHITE, fill_bg=LIGHT, min_seg_w=54)
        self._row.addWidget(pill, 1)
        self._trail = QSpacerItem(px(42), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._row.addItem(self._trail)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._row.setSpacing(px(8))
        # Keep the pill aligned with the step-size pills above as the scale changes.
        self._lead.changeSize(px(14), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._trail.changeSize(px(42), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._row.invalidate()

    def feed_mmmin(self) -> int:
        """Return the selected feed rate in mm/min."""
        idx = self._group.checkedId()
        return _FEED_VALUES[idx] if 0 <= idx < len(_FEED_VALUES) else 800


class _InfoBox(QFrame):
    """Centre read-out box: ↔ header, coordinate line(s), divider, speed label."""

    def __init__(self, lines: list[str], w: int = 104, h: int = 104):
        super().__init__()
        self._w, self._h = w, h
        # Scope the border/radius to this frame via an id selector. A bare
        # (selector-less) stylesheet cascades `border` onto every child label,
        # which drew an unwanted rectangle around each readout line.
        self.setObjectName("infoBox")
        self._lay = QVBoxLayout(self)
        self._lay.setAlignment(Qt.AlignCenter)

        self._lay.addWidget(lbl("↔", sz=14, bold=True, color=TXT, align=Qt.AlignCenter))
        self._line_lbls = []
        for text in lines:
            l = lbl(text, sz=11, color=TXT2, align=Qt.AlignCenter)
            self._line_lbls.append(l)
            self._lay.addWidget(l)

        self._divider = hline()
        self._lay.addWidget(self._divider, alignment=Qt.AlignHCenter)

        self._speed_lbl = lbl("Slow", sz=10, color=TXT3, align=Qt.AlignCenter)
        self._lay.addWidget(self._speed_lbl)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self.setFixedSize(px(self._w), px(self._h))
        self.setStyleSheet(
            f"#infoBox {{ background: transparent; border-radius: {px(22)}px; "
            f"border: 1px solid {BORDER}; }}"
        )
        self._lay.setContentsMargins(px(8), px(8), px(8), px(8))
        self._lay.setSpacing(px(2))
        self._divider.setFixedWidth(px(self._w - 28))

    def set_lines(self, lines: list[str], speed: str) -> None:
        for l, text in zip(self._line_lbls, lines):
            l.setText(text)
        self._speed_lbl.setText(speed)


class JogPad(QWidget):
    """XY directional jog pad — cardinal buttons rectangular, diagonals circular."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet(f"background: {BG}; border: none;")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        grid = QGridLayout(self)
        self._grid = grid

        # Cardinal buttons: rectangular, 72 × 72 px. Triangle points outward,
        # axis label sits on the inner (centre-facing) edge.
        self._btn_n = JogDirButton("up",    "Y", size=72)                       # ▲ / Y
        self._btn_s = JogDirButton("down",  "Y", size=72, label_first=True)     # Y / ▼
        self._btn_w = JogDirButton("left",  "X", size=72, horizontal=True)      # ◀ X
        self._btn_e = JogDirButton("right", "X", size=72, horizontal=True,
                                   label_first=True)                            # X ▶

        # Diagonal buttons: circular, 62 × 62 px. Arrow glyphs are the exact
        # design paths (NW → right, NE → left, SW → right-up, SE → left-up).
        self._btn_nw = JogDirButton(svg="nw", size=62, circular=True)
        self._btn_ne = JogDirButton(svg="ne", size=62, circular=True)
        self._btn_sw = JogDirButton(svg="sw", size=62, circular=True)
        self._btn_se = JogDirButton(svg="se", size=62, circular=True)

        self._info = _InfoBox(["X 100", "Y 100"], w=104, h=104)

        #       col0     col1     col2
        # row0:  nw       n        ne
        # row1:  w      center      e
        # row2:  sw       s        se
        C = Qt.AlignCenter
        grid.addWidget(self._btn_nw, 0, 0, C)
        grid.addWidget(self._btn_n,  0, 1, C)
        grid.addWidget(self._btn_ne, 0, 2, C)
        grid.addWidget(self._btn_w,  1, 0, C)
        grid.addWidget(self._info,   1, 1, C)
        grid.addWidget(self._btn_e,  1, 2, C)
        grid.addWidget(self._btn_sw, 2, 0, C)
        grid.addWidget(self._btn_s,  2, 1, C)
        grid.addWidget(self._btn_se, 2, 2, C)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._grid.setSpacing(px(6))
        self._grid.setContentsMargins(px(2), px(2), px(2), px(2))

    def set_info(self, step_x: str, step_y: str, speed: str) -> None:
        self._info.set_lines([f"X {step_x}", f"Y {step_y}"], speed)


class ZPad(QWidget):
    """Z-axis jog column (up / info / down)."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        grid = QGridLayout(self)
        self._grid = grid

        self._btn_up = JogDirButton("up", "Z", size=72)                     # ▲ / Z
        self._btn_down = JogDirButton("down", "Z", size=72, label_first=True)  # Z / ▼

        self._info = _InfoBox(["Z 10"], w=96, h=88)

        grid.addWidget(self._btn_up,   0, 0, Qt.AlignCenter)
        grid.addWidget(self._info,     1, 0, Qt.AlignCenter)
        grid.addWidget(self._btn_down, 2, 0, Qt.AlignCenter)
        grid.setRowStretch(3, 1)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._grid.setSpacing(px(6))
        self._grid.setContentsMargins(px(2), px(2), px(2), px(2))

    def set_info(self, step_z: str, speed: str) -> None:
        self._info.set_lines([f"Z {step_z}"], speed)


class APad(QWidget):
    """A-axis jog column (up / info / down), mirroring ZPad.

    A is the powder reservoir piston on this machine, so it belongs beside Z:
    both are vertical, both take the Z step and speed selectors. No top-limit
    button -- that one is Z homing and the reservoir has no equivalent.

    Tap-only: the firmware has no continuous jog for this axis, so the buttons
    pass a hold_enabled_fn returning False and stay discrete steps.
    """

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        grid = QGridLayout(self)
        self._grid = grid

        self._btn_up = JogDirButton("up", "A", size=72)
        self._btn_down = JogDirButton("down", "A", size=72, label_first=True)

        self._info = _InfoBox(["A 10"], w=96, h=88)

        grid.addWidget(self._btn_up,   0, 0, Qt.AlignCenter)
        grid.addWidget(self._info,     1, 0, Qt.AlignCenter)
        grid.addWidget(self._btn_down, 2, 0, Qt.AlignCenter)
        grid.setRowStretch(3, 1)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._grid.setSpacing(px(6))
        self._grid.setContentsMargins(px(2), px(2), px(2), px(2))

    def set_info(self, step_a: str, speed: str) -> None:
        self._info.set_lines([f"A {step_a}"], speed)


class BPad(QWidget):
    """B-axis jog row (left / info / right), laid out horizontally.

    B is the recoater blade, and it travels across the bed rather than up and
    down, so it reads as a horizontal control and sits under the XY jog pad
    where that travel is. The arrows use JogDirButton's horizontal mode, the
    same one the pad's own X buttons use, so they match.

    Tap-only, like APad: there is no continuous jog for this axis.
    """

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        row = QHBoxLayout(self)
        self._row = row

        self._btn_left  = JogDirButton("left", "B", size=72, horizontal=True)
        self._btn_right = JogDirButton("right", "B", size=72, horizontal=True,
                                       label_first=True)

        self._info = _InfoBox(["B 10"], w=96, h=88)

        row.addWidget(self._btn_left,  0, Qt.AlignVCenter)
        row.addWidget(self._info,      0, Qt.AlignVCenter)
        row.addWidget(self._btn_right, 0, Qt.AlignVCenter)
        row.addStretch(1)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._row.setSpacing(px(6))
        self._row.setContentsMargins(px(2), px(2), px(2), px(2))

    def set_info(self, step_b: str, speed: str) -> None:
        self._info.set_lines([f"B {step_b}"], speed)


class _HoldJog(QObject):
    """Tap-vs-hold dispatcher for one jog button (firmware README 5.31.1/5.31.2).

    A press released within _JOG_HOLD_THRESHOLD_MS is a *tap* and runs
    ``tap_fn`` — the existing discrete step move, precise and absolute. Holding
    longer starts a continuous jog: ``conn.jog(feed, **signs)`` fires
    immediately and then repeats every _JOG_KEEPALIVE_MS as a keep-alive (the
    firmware watchdog cancels 350 ms after the last one); releasing stops the
    timer and sends ``conn.jog_cancel()`` for an instant stop.

    Press and release come from the button's own **mouse events**, not from its
    ``pressed`` / ``released`` signals, because those do not mean what a held
    jog needs them to mean (both measured against PySide6 6.11):

    * ``released`` fires when the pointer merely *drifts off* a button that is
      still physically held — QAbstractButton un-presses itself on the way out.
      A finger sliding a few pixels on a touch panel therefore cancelled the jog
      mid-hold, which is what "continuous jogging does not work" looks like.
    * ``released`` does **not** fire when the button is finally let go outside
      its own rect; only the raw ``MouseButtonRelease`` is delivered. So that
      jog was never cancelled — it ran on until the firmware's 350 ms keep-alive
      watchdog stopped it — and the keep-alive timer was left running, so the
      next tap on that arrow fired a stray ``jog`` and started an uncommanded
      continuous move.

    The mouse events have neither problem: pressing grabs the mouse implicitly,
    so the matching release is delivered here wherever the pointer has wandered
    to, and nothing in between is mistaken for a release. ``clicked`` stays
    connected for keyboard activation (space / enter) only — the swallow flag
    below drops the one Qt emits after a mouse release we have already handled.
    """

    def __init__(self, button: QPushButton, conn, signs: dict, feed_fn, tap_fn,
                 hold_enabled_fn=None):
        super().__init__(button)
        self._btn = button
        self._conn = conn
        self._signs = signs          # e.g. {"x": +1, "y": -1} — sign only
        self._feed_fn = feed_fn      # () -> feed rate (mm/min)
        self._tap_fn = tap_fn        # discrete step move
        # () -> bool gating continuous hold. A button whose axis has no firmware
        # jog passes a fn returning False and stays discrete-tap only. Nothing
        # does now; the hook is kept because the A and B axes will need it.
        self._hold_enabled_fn = hold_enabled_fn
        self._pressed = False
        self._continuous = False
        self._swallow_click = False
        self._feed = 0

        self._hold_timer = QTimer(button)
        self._hold_timer.setSingleShot(True)
        # Precise, not Qt's default coarse timer, which is documented as free
        # to fire up to 5% early -- 37 ms on 750, so a press of a little over
        # 710 ms could start a continuous jog. The whole point of the threshold
        # is that a press under it is a step of exactly the step size, and
        # "under it" has to mean the number on the tin. Measured: a 700 ms
        # press was starting continuous jogs about one run in six.
        self._hold_timer.setTimerType(Qt.PreciseTimer)
        self._hold_timer.setInterval(_JOG_HOLD_THRESHOLD_MS)
        self._hold_timer.timeout.connect(self._start_continuous)

        self._keepalive = QTimer(button)
        self._keepalive.setInterval(_JOG_KEEPALIVE_MS)
        self._keepalive.timeout.connect(self._send_jog)

        button.installEventFilter(self)
        button.clicked.connect(self._on_clicked)

    def eventFilter(self, obj, ev) -> bool:
        et = ev.type()
        if (et in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                and ev.button() == Qt.LeftButton):
            # DblClick, because that is what the second press of a fast repeat
            # arrives as — Qt sends it *instead of* MouseButtonPress, and only
            # QWidget's own handler forwards it on to mousePressEvent, which is
            # after this filter. Without it every other tap of someone stepping
            # the axis quickly would be dropped.
            self._on_pressed()
        elif et == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
            inside = self._btn.rect().contains(ev.position().toPoint())
            # Qt only emits clicked() for a release inside the button, so that
            # is the only case whose clicked() has to be swallowed.
            self._swallow_click = inside
            self._release(tap=inside)
        elif et == QEvent.Hide or (et == QEvent.EnabledChange
                                   and not self._btn.isEnabled()):
            # The page was switched, or the gate disabled the pad mid-hold (a
            # job started, the link dropped). Both take the
            # press away: a hidden or disabled widget loses the implicit mouse
            # grab, so the release goes somewhere else and never reaches us.
            # Stop and cancel here rather than leaving the machine to the
            # firmware's 350 ms watchdog.
            self._release(tap=False)
        return False                 # never consume: the button still paints

    def _on_pressed(self) -> None:
        self._pressed = True
        self._continuous = False
        if self._hold_enabled_fn is not None and not self._hold_enabled_fn():
            return                   # tap-only mode: never arm continuous jog
        self._hold_timer.start()

    def _start_continuous(self) -> None:
        self._continuous = True
        self._feed = self._feed_fn()
        self._send_jog()
        self._keepalive.start()

    def _send_jog(self) -> None:
        # Safety net for a release we never saw: a modal dialog stealing the
        # mouse grab, the window deactivating mid-hold. It asks the platform
        # whether the button is still physically down rather than whether the
        # widget still considers itself pressed — the pointer drifting off the
        # arrow clears the latter while the user is still holding it.
        if not (QGuiApplication.mouseButtons() & Qt.LeftButton):
            self._release(tap=False)
            return
        self._conn.jog(self._feed, **self._signs)

    def _release(self, tap: bool) -> None:
        """End the press. *tap* is True only for a release inside the button
        that never became a hold — that alone runs the discrete step move."""
        was_press = self._pressed
        self._pressed = False
        self._hold_timer.stop()
        self._keepalive.stop()
        if self._continuous:
            self._continuous = False
            self._conn.jog_cancel()
        elif was_press and tap:
            self._tap_fn()

    def _on_clicked(self) -> None:
        # Keyboard activation only. A mouse click has already been handled by
        # the release above, and this is the clicked() that follows it.
        if self._swallow_click:
            self._swallow_click = False
            return
        self._tap_fn()


_LASER_REFRESH_MS = 100     # must stay well under CPU-C's LASER_TEST_WATCHDOG_MS (400)
LASER_WATCHDOG_NOTE = 400   # CPU-C's LASER_TEST_WATCHDOG_MS, for the tooltip only


class _HoldFire(QObject):
    """Hold-to-fire dispatcher for the laser test button. THIS ONE EMITS.

    Same machinery as _HoldJog, and for the same reasons -- read the comment on
    that class before changing anything here, because every trap it documents is
    a stuck jog there and a beam that will not switch off here:

    * ``released`` fires when the pointer merely *drifts off* a button that is
      still physically held. Harmless-looking, and here it would stop a beam the
      operator is still holding -- the safe direction, but it also means
      ``released`` cannot be trusted as the thing that stops it.
    * ``released`` does **not** fire at all when the button is let go outside its
      own rect. That is the one that matters: on ``released`` alone, sliding off
      the button and letting go would leave the beam on with nothing left to stop
      it but the firmware watchdog.

    So the release comes from the raw ``MouseButtonRelease``, which is delivered
    here wherever the pointer has wandered to, and on top of that every refresh
    asks the *platform* whether the mouse button is still physically down. The
    widget's own idea of being pressed is never consulted.

    None of this is the actual safety mechanism. The safety mechanism is that
    CPU-C drops the beam if these refreshes stop arriving, and every failure in
    this class -- and every failure of the process it runs in -- shows up there
    as silence. This class only makes the normal case feel instant.
    """

    def __init__(self, button: QPushButton, conn_fn, power_fn, allowed_fn):
        super().__init__(button)
        self._btn = button
        self._conn_fn = conn_fn        # () -> Connection | None
        self._power_fn = power_fn      # () -> power percent
        self._allowed_fn = allowed_fn  # () -> bool, laser powered and idle
        self._firing = False
        self._btn_ss = button.styleSheet()   # btn()'s themed sheet, to restore

        self._refresh = QTimer(button)
        self._refresh.setTimerType(Qt.PreciseTimer)
        self._refresh.setInterval(_LASER_REFRESH_MS)
        self._refresh.timeout.connect(self._tick)

        button.installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:
        et = ev.type()
        if (et in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                and ev.button() == Qt.LeftButton):
            self._start()
        elif et == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
            self._stop()
        elif et in (QEvent.Hide, QEvent.FocusOut, QEvent.Leave) or (
                et == QEvent.EnabledChange and not self._btn.isEnabled()):
            # The page was switched, the window lost focus, the gate disabled the
            # button mid-burst. Each takes the press away -- a hidden or disabled
            # widget loses the implicit mouse grab, so the release is delivered
            # somewhere else and never reaches us. Stop here rather than leaving
            # a 200 W beam to the firmware watchdog.
            self._stop()
        return False                   # never consume: the button still paints

    def _start(self) -> None:
        if self._firing or not self._allowed_fn():
            return
        self._firing = True
        self._paint(True)
        self._tick()                   # fire immediately, do not wait a tick
        self._refresh.start()

    def _paint(self, hot: bool) -> None:
        """Make the beam's state unmistakable on the button itself. The label
        changes as well as the colour: colour alone is the one cue somebody can
        be unable to see, and this is the control that says whether 200 W of
        invisible light is leaving the head."""
        self._btn.setText("EMITTING" if hot else "Laser test")
        if hot:
            self._btn.setStyleSheet(
                f"QPushButton {{ background: {ERR_C}; color: {WTXT}; "
                f"border: 1px solid {ERR_C}; border-radius: {px(8)}px; "
                f"font-weight: bold; padding: {px(2)}px {px(10)}px; }}")
        else:
            # Put back the exact sheet btn() installed. Not setStyleSheet(""),
            # which would drop the button to the global theme and leave it
            # visibly different from the one beside it.
            self._btn.setStyleSheet(self._btn_ss)

    def _tick(self) -> None:
        conn = self._conn_fn()
        # Ask the platform, not the widget. The pointer drifting off the button
        # clears the widget's pressed state while the operator is still holding
        # it, and a modal dialog or a deactivated window can swallow the release
        # entirely. This is the only question whose answer is "is a finger still
        # on the button".
        if conn is None or not (QGuiApplication.mouseButtons() & Qt.LeftButton):
            self._stop()
            return
        conn.laser_test(True, self._power_fn())

    def _stop(self) -> None:
        if not self._firing:
            return
        self._firing = False
        self._paint(False)
        self._refresh.stop()
        conn = self._conn_fn()
        if conn is not None:
            conn.laser_test(False)     # fast path; the watchdog is the guarantee


def _section_header(text: str) -> QWidget:
    """A small section label followed by a horizontal rule filling the row,
    used to separate 'Step Size' from 'Speed' (and the XY / Z blocks)."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(px(8))
    h.addWidget(lbl(text, sz=11, color=TXT2))
    h.addWidget(hline(), 1, Qt.AlignVCenter)
    return w


# ── Page ──────────────────────────────────────────────────────────────────────

class ControlsPage(QWidget):

    #: Axes with a homing button on the top row, in the order shown. Every
    #: motion axis on this machine: X, Y, Z, the A powder reservoir and the B
    #: recoater blade. The galvo is absent on purpose -- it is a pair of
    #: mirrors with no reference switch, so there is nothing to home.
    HOMING_AXES = ("X", "Y", "Z", "A", "B")

    def __init__(self):
        super().__init__()
        self._conn = None
        self._machine_status = ""       # base status, lowercase (gating)
        self._current_ja = 0.0          # latest A job position, mm (reservoir)
        self._pos_known = False         # a position report has arrived
        self._current_my: float | None = None
        self._prefs = QSettings("InMachines", "MiniCNC2")
        self._hold_jogs: list[_HoldJog] = []
        self.setStyleSheet(TRANSPARENT)
        root = QVBoxLayout(self)
        self._root = root

        # Top action buttons ──────────────────────────────────────────────────
        # Icon-left / text-right cards that stretch to fill the full content
        # width (jog area + step-size area). Stretch factors set the relative
        # widths; the tool-length card is the widest.
        top_row = QHBoxLayout()
        self._top_row = top_row

        # Homing is per axis, straight on the row. It used to be one "Homing"
        # card opening a chooser; the chooser offered exactly these, so the
        # click in between bought nothing.
        #
        # X, Y and Z only. The galvo has no axis to home -- it is a pair of
        # mirrors with no reference switch -- and A (powder reservoir) and B
        # (recoater blade) have no homing command in CPU-B to send, though
        # grblHAL itself would answer $HA/$HB.
        #
        # The house icon carries the verb so the label can be the bare axis
        # letter: five cards share this row and a spelled-out "Home X" clips
        # at the minimum window width.
        self._action_btns: dict[str, QPushButton] = {}
        for axis in self.HOMING_AXES:
            b = TopActionButton("home", axis)
            b.setToolTip(f"Home the {axis} axis (grblHoming{axis}, GRBL $H{axis})")
            self._action_btns["home" + axis] = b
        self._action_btns["unlock"]   = TopActionButton("unlock", "Unlock")
        self._action_btns["softreset"] = TopActionButton("reset", "Reset")

        for axis in self.HOMING_AXES:
            top_row.addWidget(self._action_btns["home" + axis], 1)
        top_row.addWidget(self._action_btns["unlock"],    2)
        top_row.addWidget(self._action_btns["softreset"], 2)
        root.addLayout(top_row)

        # Main content row ────────────────────────────────────────────────────
        main_row = QHBoxLayout()
        self._main_row = main_row

        # Left: jog panel
        self._jog_panel = QFrame()
        self._jog_panel.setObjectName("jogPanel")
        jog_lay = QVBoxLayout(self._jog_panel)
        self._jog_lay = jog_lay

        jog_inner = QHBoxLayout()
        self._jog_inner = jog_inner
        self._jog_pad = JogPad()
        self._z_pad   = ZPad()
        self._a_pad   = APad()
        self._b_pad   = BPad()
        self._jog_indent = QSpacerItem(px(56), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        jog_inner.addItem(self._jog_indent)   # indent the jog block to the right
        jog_inner.addWidget(self._jog_pad, 0, Qt.AlignTop)
        jog_inner.addWidget(self._z_pad,   0, Qt.AlignTop)
        jog_inner.addWidget(self._a_pad,   0, Qt.AlignTop)
        jog_inner.addStretch()
        jog_lay.addLayout(jog_inner)

        # B sits under the XY pad, not beside Z: it is the recoater blade and it
        # travels across the bed, so it reads as a horizontal control in the same
        # column as the horizontal travel it belongs to.
        b_row = QHBoxLayout()
        self._b_row = b_row
        self._b_indent = QSpacerItem(px(56), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        b_row.addItem(self._b_indent)
        b_row.addWidget(self._b_pad, 0, Qt.AlignLeft)
        b_row.addStretch(1)
        jog_lay.addLayout(b_row)

        jog_lay.addStretch(1)          # push bottom rows to foot of panel

        # ── Move-to / sensor-detection area ────────────────────────────────
        # Mirrors the design: each section header sits ABOVE its button group
        # ("move to" over go-to-XY₀; "sensor detection" over detect-center),
        # the two groups share one button row, and dry-run / height-map stack
        # at the right edge (dry-run level with the headers, height-map level
        # with the buttons). Previously the labels were inline to the left of
        # each row, which read as the label sitting on top of the first button.
        self._bottom_btns: dict[str, IconButton] = {}
        self._head_icons: list[tuple] = []

        def _head(label_icon: str, label_text: str) -> QHBoxLayout:
            h = QHBoxLayout()
            h.setContentsMargins(px(2), 0, 0, 0)
            h.setSpacing(px(4))
            il = QLabel()
            il.setStyleSheet(TRANSPARENT)
            self._head_icons.append((il, label_icon))
            h.addWidget(il)
            h.addWidget(lbl(label_text, sz=17, bold=True, color=TXT))
            h.addStretch()
            return h

        def _btn(key: str, icon_name, text: str, checkable: bool = False,
                 w: int = 106, min_w: int = 72) -> IconButton:
            b = IconButton(icon_name, text, checkable=checkable,
                           w=w, min_w=min_w)
            self._bottom_btns[key] = b
            return b

        move_grid = QGridLayout()
        self._move_grid = move_grid
        move_grid.setContentsMargins(0, 0, 0, 0)

        # Row 0: section headers, bottom-aligned so they hug the buttons below.
        move_grid.addLayout(_head("move-to", "Move to"),
                            0, 0, 1, 3, Qt.AlignLeft | Qt.AlignBottom)

        move_grid.addWidget(_btn("type_coord", None, "Type coordinates"), 1, 0)
        # Galvo power (CPU-C's K6/K7 relays, +/-15 V to the scan head). It is a
        # toggle rather than a momentary action: the head stays powered across
        # a whole build, and the state is shown in the right panel.
        move_grid.addWidget(_btn("galvo", None, "Galvo power on/off",
                                 checkable=True, w=132, min_w=96), 1, 1)
        # Fiber-laser power. Runs CPU-C's power-up/down SEQUENCE rather than a
        # relay: the RFL-C200A wants interlock, then main power, then remote
        # on, with settling between, and the reverse coming down. CPU-C owns
        # the ordering so a host that goes away mid-way cannot leave the laser
        # half-powered.
        #
        # This energises the laser's supply. It cannot make it emit: every step
        # of the sequence forces the PWM setpoint to zero and the MOD+ gate
        # low, and it never touches Laser_EN -- arming is the Arm laser button
        # in the laser row, and CPU-C refuses to run this sequence under an arm.
        move_grid.addWidget(_btn("fiber", None, "Fiber laser power on/off",
                                 checkable=True, w=150, min_w=110), 1, 2)
        # The 24 V diode laser, which hangs off CPU-A's spindle output -- X and
        # Y carry it, and grblHAL modulates it, so it is the one laser on this
        # machine that is driven with plain G-code rather than through CPU-C.
        #
        # Bare M3 and M5, by request, with no S word. Worth knowing why that
        # may not emit: CPU-A runs $32=1, and in laser mode grblHAL gates the
        # PWM on the modal motion mode -- an M3 outside a G1/G2/G3 mode has its
        # S forced to zero (grbl gcode.c, laser_disable) -- while CPU-B turns an
        # M3 that has never seen an S into M3 S0 regardless. So if the beam does
        # not come on, the button is reaching CPU-A and the power word is the
        # thing that is missing, not the command.
        #
        # Nothing reports this state back, unlike the galvo and fiber buttons,
        # so the button's own tick is the only record of it. _sync_gates clears
        # it when the link goes, because a reset or a reconnect leaves grblHAL
        # with the spindle off and a ticked button would then be a lie.
        move_grid.addWidget(_btn("diode", None, "Diode laser on/off",
                                 checkable=True, w=132, min_w=96), 1, 3)
        move_grid.setColumnStretch(7, 1)

        jog_lay.addLayout(move_grid)

        main_row.addWidget(self._jog_panel, stretch=3)

        # Right: step/speed settings panel
        self._settings = QFrame()
        self._settings.setObjectName("settingsPanel")
        sl = QVBoxLayout(self._settings)
        self._sl = sl

        # No "XY" header row here. It carried a bold label and the X/Y step-link
        # button, and cost a full row of height to say what the X and Y labels on
        # the step rows immediately below already say. The link button went with
        # it: linking the two step sizes was a convenience, and paying a
        # permanent row of vertical space on a page that did not fit the screen
        # was the wrong trade. Set X and Y separately.
        sl.addWidget(_section_header("Step Size (mm)"))
        self._step_x = StepSizeRow("X", default=3, cmin=0.1, cmax=100.0)   # "10" stays preselected
        self._step_y = StepSizeRow("Y", default=3, cmin=0.1, cmax=100.0)
        sl.addWidget(self._step_x)
        sl.addWidget(self._step_y)
        sl.addWidget(_section_header("Speed (mm/s)"))
        self._speed_xy = SpeedRow(default=1)
        sl.addWidget(self._speed_xy)
        sl.addWidget(hline())
        sl.addWidget(lbl("Z", sz=14, bold=True))
        sl.addWidget(_section_header("Step Size (mm)"))
        # 7 segments (0.01 … 50): a smaller per-segment minimum keeps this pill's
        # footprint within the X/Y 6-segment rows so the panel width is unchanged.
        # default=3 → 1 mm preselected (index into _Z_STEP_VALUES, not a size).
        # Z, A and B all start at 1 mm: these three carry the powder bed, the
        # reservoir piston and the recoater, where a mistaken tap at the old
        # 10 mm is a layer height out rather than a nudge.
        self._step_z = StepSizeRow("Z", default=3, values=_Z_STEP_VALUES,
                                   cmin=0.01, cmax=50.0, min_seg_w=30)
        sl.addWidget(self._step_z)
        # A is the powder reservoir piston: vertical, same step ladder and the
        # same speed pill as Z, so it lives in this section with it.
        self._step_a = StepSizeRow("A", default=3, values=_Z_STEP_VALUES,
                                   cmin=0.01, cmax=100.0)
        sl.addWidget(self._step_a)
        sl.addWidget(_section_header("Speed (mm/s)"))
        self._speed_z = SpeedRow(default=1)
        sl.addWidget(self._speed_z)

        sl.addWidget(hline())
        sl.addWidget(lbl("B", sz=14, bold=True))
        sl.addWidget(_section_header("Step Size (mm)"))
        self._step_b = StepSizeRow("B", default=3, values=_Z_STEP_VALUES,
                                   cmin=0.01, cmax=100.0)
        sl.addWidget(self._step_b)

        self._build_laser_row(sl)
        sl.addStretch()

        main_row.addWidget(self._settings, stretch=2)
        root.addLayout(main_row)

        bind(self, self._apply_scale)

    def _apply_scale(self, *_):
        self._root.setContentsMargins(px(12), px(12), px(12), px(12))
        self._root.setSpacing(px(10))
        self._top_row.setSpacing(px(10))
        self._main_row.setSpacing(px(10))

        self._jog_panel.setStyleSheet(
            f"#jogPanel {{ background: {PANEL}; border-radius: {px(12)}px; "
            f"border: 1px solid {BORDER}; }}"
        )
        self._jog_lay.setContentsMargins(px(16), px(16), px(16), px(16))
        self._jog_lay.setSpacing(px(12))
        self._jog_inner.setSpacing(px(28))
        self._jog_indent.changeSize(px(56), 0, QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._jog_inner.invalidate()

        self._move_grid.setHorizontalSpacing(px(6))
        self._move_grid.setVerticalSpacing(px(6))
        self._move_grid.setColumnMinimumWidth(2, px(16))   # gap between the two groups
        for il, name in self._head_icons:
            il.setPixmap(icons.pixmap(name, px(22), TXT))

        # Gray panel (matching the jog panel beside it) so the white step /
        # speed pills read as distinct capsules, as in the design. On a white
        # card the white pills blended in, separated only by their thin borders.
        self._settings.setStyleSheet(
            f"#settingsPanel {{ background: {PANEL}; border-radius: {px(12)}px; "
            f"border: 1px solid {BORDER}; }}"
        )
        self._sl.setContentsMargins(px(16), px(16), px(16), px(16))
        self._sl.setSpacing(px(10))

    # ── Real-machine wiring ───────────────────────────────────────────────────

    def wire(self, conn) -> None:
        """Connect buttons to real machine commands via *conn*."""
        self._conn = conn
        for axis in self.HOMING_AXES:
            self._action_btns["home" + axis].clicked.connect(
                lambda _c=False, a=axis: conn.cmd("grblHoming" + a))
        self._action_btns["unlock"].clicked.connect(lambda: conn.cmd("grblUnlock"))
        self._action_btns["softreset"].clicked.connect(lambda: conn.cmd("grblSoftReset"))

        # A quick tap jogs one step; press-and-hold switches to the firmware's
        # continuous jog / jogCancel commands (README 5.31.1 / 5.31.2) — see
        # _HoldJog below. The hold path is untouched by any of this.
        #
        # The step is sent as a DELTA (`relative: true`, README 5.23–5.26 and
        # 5.31), not as "the position we last heard + one step", which is what
        # it used to be and why a step sometimes arrived short, at an odd size.
        #
        # The position it added to is whatever the status poll last reported,
        # and the poll is behind the machine — the app asks every 500 ms and
        # the firmware's own reading can be 200 ms old again. Tap a second step
        # before that catches up and the target is worked out from where the
        # head WAS, so the move is short by exactly what the first step had
        # left to travel: a 1 mm step arriving as 0.37 mm. Nothing in the app
        # can close that window, because only the machine knows where it is.
        #
        # A delta has no window to be stale in. The firmware hands GRBL a G91
        # move, GRBL adds it to where the machine actually is, and successive
        # taps queue in the planner — three taps of 1 mm are 3 mm, whatever the
        # poll happened to be reporting. It also fixes a quieter one: the
        # diagonal used to send the cached Z as an ABSOLUTE Z target, so a
        # stale reading moved Z on an XY tap. Its Z delta is now zero.
        def _move(command: str, **delta) -> None:
            feed = delta.pop("feed")
            conn.cmd(command, feedRate=feed, relative=True, **delta)

        def _jog_x(sign: int) -> None:
            _move("moveX", x=round(self._step_x.value() * sign, 4),
                  feed=self._speed_xy.feed_mmmin())

        def _jog_y(sign: int) -> None:
            _move("moveY", y=round(self._step_y.value() * sign, 4),
                  feed=self._speed_xy.feed_mmmin())

        def _jog_z(sign: int) -> None:
            _move("moveZ", z=round(self._step_z.value() * sign, 4),
                  feed=self._speed_z.feed_mmmin())

        def _jog_a(sign: int) -> None:
            _move("moveA", a=round(self._step_a.value() * sign, 4),
                  feed=self._speed_z.feed_mmmin())

        def _jog_b(sign: int) -> None:
            _move("moveB", b=round(self._step_b.value() * sign, 4),
                  feed=self._speed_z.feed_mmmin())

        def _jog_diag(sx: int, sy: int) -> None:
            _move("moveXYZ", x=round(self._step_x.value() * sx, 4),
                  y=round(self._step_y.value() * sy, 4), z=0.0,
                  feed=self._speed_xy.feed_mmmin())

        # Each pad button dispatches tap vs. hold: taps keep the discrete step
        # moves above, holds stream conn.jog() keep-alives until release.
        #
        # One sign per axis, and every jog reads it: tap steps, held
        # keep-alives and the diagonals alike. -1 means the arrow that reads as
        # "up" (or "right" for B) sends the NEGATIVE machine direction, which
        # is what the operator asked for on each axis as they drove it.
        #
        # Y is the one at +1, and that is a correction rather than an
        # exception. It was inverted here while CPU-A ran `$3=2`, which
        # inverted Y at the driver; the settings write of 2026-12-11 set
        # `$3=0`. The driver's inversion going away reversed the pad, so this
        # sign had to go back with it.
        #
        # This is a button-to-sign mapping only. It does not change the axis
        # direction the machine runs in -- that is grbl's `$3` invert mask on
        # CPU-A -- so a program's own moves are unaffected, and the position
        # read-out still counts in machine direction. If an axis runs the wrong
        # way during a JOB, this is not the knob that fixes it.
        _X = -1
        _Y = +1
        _Z = -1
        _A = -1
        _B = -1
        xy_feed = self._speed_xy.feed_mmmin
        z_feed = self._speed_z.feed_mmmin
        jp = self._jog_pad
        zp = self._z_pad
        ap = self._a_pad
        bp = self._b_pad

        self._hold_jogs = [
            _HoldJog(jp._btn_n, conn, {"y": +_Y}, xy_feed, lambda: _jog_y(+_Y)),
            _HoldJog(jp._btn_s, conn, {"y": -_Y}, xy_feed, lambda: _jog_y(-_Y)),
            _HoldJog(jp._btn_e,  conn, {"x": +_X}, xy_feed, lambda: _jog_x(+_X)),
            _HoldJog(jp._btn_w,  conn, {"x": -_X}, xy_feed, lambda: _jog_x(-_X)),
            # Each diagonal sends exactly what its two cardinals send: the
            # upper 45° arrows carry the up (N) arrow's Y, the lower ones the
            # down (S) arrow's, and left/right carry the W/E arrow's X. Spelling
            # the signs out instead would let a diagonal disagree with the
            # cardinal beside it the next time one axis is flipped.
            _HoldJog(jp._btn_ne, conn, {"x": +_X, "y": +_Y}, xy_feed,
                     lambda: _jog_diag(+_X, +_Y)),
            _HoldJog(jp._btn_nw, conn, {"x": -_X, "y": +_Y}, xy_feed,
                     lambda: _jog_diag(-_X, +_Y)),
            _HoldJog(jp._btn_se, conn, {"x": +_X, "y": -_Y}, xy_feed,
                     lambda: _jog_diag(+_X, -_Y)),
            _HoldJog(jp._btn_sw, conn, {"x": -_X, "y": -_Y}, xy_feed,
                     lambda: _jog_diag(-_X, -_Y)),
            _HoldJog(zp._btn_up,   conn, {"z": +_Z}, z_feed, lambda: _jog_z(+_Z)),
            _HoldJog(zp._btn_down, conn, {"z": -_Z}, z_feed, lambda: _jog_z(-_Z)),
            # A and B are both tap-only: the firmware has no continuous jog for
            # either, so a hold must not start one. Hence hold_enabled_fn=False
            # and the empty sign dict -- conn.jog() is never reached for these.
            _HoldJog(ap._btn_up,   conn, {}, z_feed, lambda: _jog_a(+_A),
                     hold_enabled_fn=lambda: False),
            _HoldJog(ap._btn_down, conn, {}, z_feed, lambda: _jog_a(-_A),
                     hold_enabled_fn=lambda: False),
            _HoldJog(bp._btn_right, conn, {}, z_feed, lambda: _jog_b(+_B),
                     hold_enabled_fn=lambda: False),
            _HoldJog(bp._btn_left,  conn, {}, z_feed, lambda: _jog_b(-_B),
                     hold_enabled_fn=lambda: False),
        ]

        conn.position_changed.connect(self._on_position_changed)

        # ── Move-to / sensor-detection buttons ─────────────────────────────
        b = self._bottom_btns
        b["type_coord"].clicked.connect(self._on_type_coordinates)
        b["galvo"].clicked.connect(self._on_galvo)
        conn.galvo_power_changed.connect(self._on_galvo_power)
        b["fiber"].clicked.connect(self._on_fiber)
        b["diode"].clicked.connect(self._on_diode)
        conn.laser_power_changed.connect(self._on_laser_power)
        conn.laser_red_light_changed.connect(self._on_red_light_state)
        conn.laser_armed_changed.connect(self._on_armed_state)
        conn.request_galvo_status(silent=True)

        # Reflect machine flags back into the toggles (dry run)
        conn.machine_flags_changed.connect(self._on_machine_flags)

        # Info boxes follow the selected step sizes / speed. Step rows notify
        # through value_changed so a custom "…" step refreshes them too.
        for row in (self._step_x, self._step_y, self._step_z,
                    self._step_a, self._step_b):
            row.value_changed.connect(self._refresh_info_boxes)
        for grp in (self._speed_xy._group, self._speed_z._group):
            grp.idClicked.connect(lambda _i: self._refresh_info_boxes())
        self._refresh_info_boxes()

        # ── Run-state gating (Android button-mask parity, App.tsx ~2799) ──
        conn.machine_status_changed.connect(self._on_status_for_gates)
        conn.serial_state_changed.connect(lambda *_: self._sync_gates())
        conn.link_changed.connect(lambda *_: self._sync_gates())
        conn.opened_file_changed.connect(lambda *_: self._sync_gates())
        self._sync_gates()

    # ── State feedback ────────────────────────────────────────────────────────

    def _on_galvo(self) -> None:
        """Toggle CPU-C's galvo power.

        The button shows the commanded state at once (set_galvo_power emits it)
        and CPU-C's next status reply reconciles it, so a refused or lost
        command still cannot leave the button claiming a powered head for long.
        Syncing from the cached value here instead showed the inverse of the
        click until the reply arrived.
        """
        conn = self._conn
        if conn is None:
            return
        conn.set_galvo_power(not bool(conn.galvo_power))
        self._sync_galvo_btn()

    def _on_galvo_power(self, _state) -> None:
        self._sync_galvo_btn()

    def _sync_galvo_btn(self) -> None:
        b = self._bottom_btns.get("galvo")
        if b is None or self._conn is None:
            return
        b.blockSignals(True)
        b.setChecked(bool(self._conn.galvo_power))
        b.blockSignals(False)

    def _on_fiber(self) -> None:
        """Run the fiber laser's power sequence, in whichever direction is left.

        From a part-way state -- None, which a hand-driven relay can produce --
        the safe direction is down, so that is what it asks for. Powering up
        from an unknown relay state would start the sequence somewhere other
        than its beginning.
        """
        conn = self._conn
        if conn is None:
            return
        conn.set_laser_power(conn.laser_power is False)

        # Disable now, not when the first status comes back. CPU-C does not
        # report a step until it has one, so between the click and that reply
        # laser_sequence is still 0 and the gate below would leave the button
        # live -- long enough to press again and be refused as "busy". Cleared
        # by the next status, whatever it says, so a refused command re-enables
        # it too.
        self._fiber_pending = True
        # ...unless no status ever arrives. A latched-off button would be worse
        # than a brief extra press, so it un-sticks itself.
        QTimer.singleShot(3000, self._clear_fiber_pending)
        self._sync_fiber_btn()
        self._sync_gates()

    def _clear_fiber_pending(self) -> None:
        if getattr(self, "_fiber_pending", False):
            self._fiber_pending = False
            self._sync_gates()

    def _on_laser_power(self, _powered, _step) -> None:
        # The status is authoritative now, so the optimistic flag has done its
        # job whether the sequence started or was refused.
        self._fiber_pending = False
        self._sync_fiber_btn()
        self._sync_gates()

    def _on_diode(self) -> None:
        """Switch the 24 V diode laser with a bare M3 / M5 to CPU-A.

        The button is checkable, so by the time ``clicked`` arrives the tick
        already shows the state being asked for -- and since no firmware reply
        carries this back, that tick is the state. send_raw goes out through
        send_priority, so an M5 jumps whatever is queued ahead of it.
        """
        conn = self._conn
        if conn is None:
            return
        conn.send_raw("M3" if self._bottom_btns["diode"].isChecked() else "M5")

    def _build_laser_row(self, sl: QVBoxLayout) -> None:
        """Fiber-laser emission test: power slider, red-beam toggle, hold-to-fire.

        Lives at the foot of the step/speed panel, under the Z and B speed pill,
        because it is the same kind of control -- a setting you choose before
        you move something -- and because it must be gated by the same link and
        job state as everything above it.
        """
        sl.addWidget(hline())
        sl.addWidget(lbl("Fiber laser", sz=14, bold=True))
        sl.addWidget(_section_header("Emission test power (W)"))

        # ── slider + read-out ───────────────────────────────────────────────
        row = QHBoxLayout()
        row.setContentsMargins(px(14), 0, px(4), 0)   # line up with the pills above
        row.setSpacing(px(10))

        # 10% is the bottom of the travel, not 0, because the RFL-C200A's own
        # range is 20-200 W (Table 3). Below that the laser is out of spec and
        # what it does with the setpoint is undefined, so a slider reaching zero
        # would be offering settings that do not exist. CPU-C refuses them too.
        self._laser_slider = QSlider(Qt.Horizontal)
        self._laser_slider.setRange(10, 100)
        self._laser_slider.setValue(10)
        self._laser_slider.setSingleStep(5)
        self._laser_slider.setPageStep(10)
        self._laser_slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._laser_slider.valueChanged.connect(self._sync_laser_row)

        # Explicitly styled, every sub-control of it. An unstyled QSlider inherits
        # the global "*" rule in theme.global_ss(), which sets a border and radius
        # on everything -- on a slider that lands on the groove AND the handle AND
        # the sub-page, so the handle draws as a bordered block that clips at the
        # ends of a grooveless track. Styling one sub-control is not enough either:
        # Qt drops to unstyled defaults for any it is not told about, which is the
        # half-themed look. So: groove, handle, both pages, and the disabled state.
        def _slider_style(x):
            x.setFixedHeight(px(26))
            x.setStyleSheet(f"""
                QSlider {{ border: none; background: transparent; }}
                QSlider::groove:horizontal {{
                    height: {px(6)}px; border-radius: {px(3)}px;
                    margin: 0 {px(9)}px;               /* room for the handle */
                    background: {LIGHT}; border: 1px solid {BORDER};
                }}
                QSlider::sub-page:horizontal {{
                    height: {px(6)}px; border-radius: {px(3)}px;
                    margin: 0 {px(9)}px;
                    border: 1px solid {BORDER};
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                                stop:0 {WARN_C}, stop:1 {ERR_C});
                }}
                QSlider::add-page:horizontal {{
                    height: {px(6)}px; border-radius: {px(3)}px;
                    margin: 0 {px(9)}px;
                    background: {LIGHT}; border: 1px solid {BORDER};
                }}
                /* The groove's 9 px side margins are what keep the handle from
                   being clipped at the two ends -- Qt travels the handle inside
                   the groove rect, so without them it is cut in half against the
                   widget edge at 10% and at 100%, which is exactly where this
                   control gets left sitting. The handle's own horizontal margin
                   must stay 0: making it negative to "give it room" pushes it
                   back outside the widget and clips it again. Measured, both
                   ends, before and after. */
                QSlider::handle:horizontal {{
                    width: {px(16)}px; height: {px(16)}px;
                    margin: -{px(6)}px 0;
                    border-radius: {px(9)}px;
                    background: {WHITE}; border: 2px solid {ERR_C};
                }}
                QSlider::handle:horizontal:hover {{ background: {LIGHT}; }}
                QSlider::handle:horizontal:disabled {{
                    border: 2px solid {BORDER}; background: {LIGHT};
                }}
                QSlider::sub-page:horizontal:disabled {{
                    background: {BORDER}; border: 1px solid {BORDER};
                }}
            """)
        autoscale(self._laser_slider, _slider_style)

        self._laser_watts = lbl("20 W", sz=14, bold=True, color=TXT,
                                align=Qt.AlignRight | Qt.AlignVCenter)
        self._laser_watts.setFixedWidth(px(56))

        row.addWidget(self._laser_slider, 1)
        row.addWidget(self._laser_watts)
        sl.addLayout(row)

        # ── the arm ─────────────────────────────────────────────────────────
        #
        # Its own row, above the other two, because it is not their sibling: red
        # beam and laser test are things you do, and this is the condition under
        # which the machine can do anything at all. Nothing comes out of the head
        # while this is off -- not from a job, not from a file, not from a bug --
        # and everything can while it is on.
        arow = QHBoxLayout()
        arow.setContentsMargins(px(14), px(6), px(4), 0)

        self._btn_arm = QPushButton("Arm laser")
        self._btn_arm.setCheckable(True)
        self._btn_arm.setCursor(QCursor(Qt.PointingHandCursor))

        def _arm_style(x):
            x.setMinimumHeight(px(34))
            x.setStyleSheet(f"""
                QPushButton {{
                    background: {WHITE}; color: {TXT};
                    border: 1px solid {BORDER}; border-radius: {px(8)}px;
                    padding: {px(2)}px {px(10)}px;
                }}
                QPushButton:hover    {{ background: #E0E0E0; }}
                QPushButton:pressed  {{ background: #D0D0D0; }}
                QPushButton:checked  {{
                    background: {ERR_C}; color: {WTXT};
                    border: 1px solid {ERR_C}; font-weight: bold;
                }}
                QPushButton:disabled {{ color: {TXT3}; background: {LIGHT}; }}
            """)
        autoscale(self._btn_arm, _arm_style)
        self._btn_arm.toggled.connect(self._on_arm_toggled)

        arow.addWidget(self._btn_arm, 1)
        sl.addLayout(arow)

        # ── the two buttons ─────────────────────────────────────────────────
        brow = QHBoxLayout()
        brow.setContentsMargins(px(14), px(6), px(4), 0)
        brow.setSpacing(px(8))

        # Checkable AND visibly so. btn() styles :hover and :pressed but not
        # :checked, so this button was toggling with nothing on screen changing
        # -- it latched, the beam came on, and it still looked exactly like the
        # off state. Give it its own sheet with a :checked rule.
        self._btn_red = QPushButton("Red beam")
        self._btn_red.setCheckable(True)
        self._btn_red.setCursor(QCursor(Qt.PointingHandCursor))

        def _red_style(x):
            x.setMinimumHeight(px(34))
            x.setStyleSheet(f"""
                QPushButton {{
                    background: {WHITE}; color: {TXT};
                    border: 1px solid {BORDER}; border-radius: {px(8)}px;
                    padding: {px(2)}px {px(10)}px;
                }}
                QPushButton:hover    {{ background: #E0E0E0; }}
                QPushButton:pressed  {{ background: #D0D0D0; }}
                QPushButton:checked  {{
                    background: {ERR_C}; color: {WTXT};
                    border: 1px solid {ERR_C}; font-weight: bold;
                }}
                QPushButton:disabled {{ color: {TXT3}; background: {LIGHT}; }}
            """)
        autoscale(self._btn_red, _red_style)
        self._btn_red.toggled.connect(self._on_red_beam)

        # Not checkable: there is no "on" state to latch. It emits while held and
        # stops when let go, and a button that could be left looking on would be
        # lying about a 200 W beam.
        self._btn_fire = btn("Laser test", h=34, bold=True)
        self._btn_fire.setCursor(QCursor(Qt.PointingHandCursor))
        self._hold_fire = _HoldFire(
            self._btn_fire,
            lambda: self._conn,
            lambda: int(self._laser_slider.value()),
            self._laser_test_allowed,
        )

        brow.addWidget(self._btn_red, 1)
        brow.addWidget(self._btn_fire, 1)
        sl.addLayout(brow)

        # Start disabled. Both callers of _sync_laser_row bail out when there is
        # no Connection yet, so without this the page would come up offering a
        # fire button before it knows anything about the machine -- and the laser
        # row is the one place where "enabled by default" is the wrong default.
        self._sync_laser_row()

    def _laser_test_allowed(self) -> bool:
        """Emission is offered only with the supply fully up and nothing else
        using it. CPU-C refuses in all the same cases; this just stops the
        button offering something that would be refused."""
        c = self._conn
        return (c is not None
                and c.laser_power is True
                and c.laser_sequence == 0
                and "run" not in (self._machine_status or ""))

    def _laser_arm_allowed(self) -> bool:
        """Arming needs the supply fully up, the sequencer idle and no scan in
        progress — CPU-C refuses all three cases, and arming mid-scan would put
        the first light out at whatever point in the hatch the packet landed on.

        Disarming is not gated by this. See _sync_laser_row: the button stays live
        whenever the machine reports it armed, so there is always a way back off.
        """
        c = self._conn
        return (c is not None
                and c.laser_power is True
                and c.laser_sequence == 0
                and "run" not in (self._machine_status or ""))

    def _sync_laser_row(self, *_) -> None:
        # Guarded on the LAST widget of the row, not the first. The slider connects
        # its valueChanged part-way through building the row, so a slider that
        # exists proves nothing about the buttons this touches further down.
        sl = getattr(self, "_laser_slider", None)
        if sl is None or getattr(self, "_btn_fire", None) is None:
            return
        pct = int(sl.value())
        self._laser_watts.setText(f"{pct * 2} W")       # 200 W full scale

        # The arm first: the fire button below is gated on the supply, but this one
        # is gated on the supply OR on already being armed, which is the difference
        # between a control you can get out of and one that can strand you.
        armed = bool(self._conn.laser_armed) if self._conn is not None else False
        self._btn_arm.setEnabled(armed or self._laser_arm_allowed())
        if armed:
            self._btn_arm.setToolTip(
                "ARMED — Laser_EN asserted. A running job will fire. Press to disarm.")
        elif self._laser_arm_allowed():
            self._btn_arm.setToolTip(
                "Arm the fiber (Laser_EN, DB25 18) so a job can fire. Emits nothing by "
                "itself: the file still decides where the light goes. Arm before pressing "
                "Start — CPU-C refuses an arm once a scan is running.")
        else:
            self._btn_arm.setToolTip(
                "Arm laser: needs the fiber laser powered (run Fiber laser first) and "
                "no scan running")

        ok = self._laser_test_allowed()
        self._btn_fire.setEnabled(ok)
        self._btn_red.setEnabled(ok)
        if not ok:
            self._btn_red.blockSignals(True)
            self._btn_red.setChecked(False)
            self._btn_red.blockSignals(False)
            self._btn_red.setText("Red beam")
            self._btn_fire.setToolTip(
                "Laser test: needs the fiber laser powered (run Fiber laser first)")
        else:
            self._btn_fire.setToolTip(
                f"Hold to emit at {pct * 2} W. Releasing stops it; so does letting the "
                f"app go quiet for {LASER_WATCHDOG_NOTE} ms.")

    def _on_arm_toggled(self, on: bool) -> None:
        # Label as well as colour, for the same reason the red button carries one:
        # colour alone is the cue somebody can be unable to see, and this one says
        # whether the machine is in a state where light can leave the head.
        self._btn_arm.setText("ARMED" if on else "Arm laser")
        if self._conn is not None:
            self._conn.set_laser_armed(bool(on))
        self._sync_laser_row()

    def _on_armed_state(self, armed: bool) -> None:
        """CPU-C's own view of Laser_EN, from getStatus.

        The machine wins, always. It clears the arm by itself on more paths than
        the button can know about — the supply dropping, a program finishing, a
        scan refused on a bad line, an aborted layer — and it refuses an arm the
        button has already latched if a sequence or a scan is in the way. Reflect,
        never re-command: this handler must not be able to arm anything.
        """
        if self._btn_arm.isChecked() != armed:
            self._btn_arm.blockSignals(True)
            self._btn_arm.setChecked(armed)
            self._btn_arm.blockSignals(False)
        self._btn_arm.setText("ARMED" if armed else "Arm laser")
        self._sync_laser_row()

    def _on_red_beam(self, on: bool) -> None:
        # Label as well as colour. Same reason as the fire button: colour alone
        # is the one cue somebody can be unable to see, and this one says
        # whether a beam is leaving the head.
        self._btn_red.setText("Red beam ON" if on else "Red beam")
        if self._conn is not None:
            self._conn.set_laser_red_light(bool(on))

    def _on_red_light_state(self, on: bool) -> None:
        """CPU-C's own view of the guide beam, from getStatus.

        The button and the machine can disagree -- a command can be refused,
        and powering the laser down clears the flag in the firmware without the
        button hearing about it. The machine wins: this is the only one of the
        two that knows whether light is actually coming out.
        """
        if self._btn_red.isChecked() == on:
            return
        self._btn_red.blockSignals(True)      # reflect, do not re-command
        self._btn_red.setChecked(on)
        self._btn_red.blockSignals(False)
        self._btn_red.setText("Red beam ON" if on else "Red beam")

    def _sync_fiber_btn(self) -> None:
        # The laser row is gated on exactly this state, so it re-reads here too.
        self._sync_laser_row()
        b = self._bottom_btns.get("fiber")
        if b is None or self._conn is None:
            return
        powered, step = self._conn.laser_power, self._conn.laser_sequence
        b.blockSignals(True)
        b.setChecked(powered is True)
        b.blockSignals(False)
        # The sequence takes seconds, and a button that looks idle through it
        # invites a second press -- which CPU-C answers with "busy".
        if step:
            b.setToolTip(f"Fiber laser: power sequence running (step {step} of 3)")
        elif powered is None:
            b.setToolTip("Fiber laser: relays part-way — press to power down")
        else:
            b.setToolTip("Fiber laser: powered" if powered
                         else "Fiber laser: off")

    def _on_machine_flags(self, flags: dict) -> None:
        self._sync_gates()
    def _on_status_for_gates(self, status: str) -> None:
        self._machine_status = str(status).split(":")[0].strip().lower()
        self._sync_gates()

    def _sync_gates(self) -> None:
        """Enable/disable the page according to the machine state (Android
        button-mask parity): motion and procedures are blocked while a job
        runs (Run/Hold), during homing and while a guided procedure is busy;
        unlock is only offered in Alarm."""
        conn = self._conn
        if conn is None:
            return
        self._sync_laser_row()
        connected = conn.is_serial_connected or conn.is_offline_link
        flags = conn.flags()
        st = self._machine_status
        busy = bool(flags.get("procedureBusy", False))
        job_running = bool(flags.get("jobRunning", False))
        job_paused = bool(flags.get("jobPaused", False))
        # Running state = a motion this page must not interrupt, or an active /
        # paused job. Using both status and flags avoids brief stale windows
        # where status has not updated yet but the firmware already reports
        # jobRunning/Paused.
        #
        # "jog" is deliberately NOT in that list, and this is the whole of
        # press-and-hold jogging working. `Jog` is the state the pad's own
        # continuous jog puts the machine in (firmware README 5.31.1 — "during
        # continuous jogging machineStatus is Jog"), and it arrives ~one status
        # poll after the hold starts. Disabling the pad on it takes the mouse
        # press out from under the button the user is still holding: the press
        # is cancelled, no release is ever delivered, and the jog ends about a
        # keep-alive later. A held arrow gave a twitch instead of continuous
        # motion. A jog is ended by releasing the button — never by greying out
        # the control that is driving it.
        #
        # This is also what the mobile app does; the divergence was ours. Its
        # mask is `run` / `hold` / `home` only (App.tsx `motionEnabled`), with
        # no `jog`. Discrete taps are unaffected either way: those go out as
        # move* commands and report `Run`.
        machine_running = (st in ("run", "home", "hold")
                   or job_running or job_paused)
        motion = connected and not busy and not machine_running
        acting = motion

        # Jog pads, step/speed pills
        for w in (self._jog_pad, self._z_pad, self._a_pad, self._b_pad,
                  self._step_x, self._step_y, self._step_z,
                  self._step_a, self._step_b,
                  self._speed_xy, self._speed_z):
            w.setEnabled(motion)

        # Move-to / detection buttons
        b = self._bottom_btns
        b["type_coord"].setEnabled(acting)
        # Galvo power only needs the link: it drives relays on CPU-C and does
        # not move the gantry, so a running job is no reason to refuse it.
        b["galvo"].setEnabled(connected)
        # Disabled while a sequence steps, so the second press that CPU-C would
        # refuse as "busy" cannot be made in the first place -- and from the
        # click itself, since the first step is not reported instantly.
        b["fiber"].setEnabled(
            bool(self._conn) and connected
            and not self._conn.laser_sequence
            and not getattr(self, "_fiber_pending", False))
        # The diode needs only the link: it is one G-code line to CPU-A. A
        # running job commands the diode from the file, and leaving the button
        # live there is deliberate -- an M5 is the fastest way to stop the beam
        # without stopping the machine.
        b["diode"].setEnabled(connected)
        if not connected and b["diode"].isChecked():
            # grblHAL comes back from a reset or a reconnect with the spindle
            # off, so the tick has to go with the link rather than outlive it.
            b["diode"].blockSignals(True)
            b["diode"].setChecked(False)
            b["diode"].blockSignals(False)

        # Toolbar actions.
        a = self._action_btns
        for axis in self.HOMING_AXES:
            a["home" + axis].setEnabled(acting)
        a["unlock"].setEnabled(connected and st == "alarm")
        a["softreset"].setEnabled(motion)

    def _on_position_changed(self, pos: dict) -> None:
        self._current_ja = float(pos.get("ja", self._current_ja))
        if "my" in pos:
            self._pos_known = True
            self._current_my = float(pos["my"])

    def _refresh_info_boxes(self) -> None:
        """Mirror selected step sizes + speed into the jog info boxes."""
        def _fmt(v: float) -> str:
            return f"{v:g}"
        speed_names = {200: "Slow", 750: "Normal", 2000: "Fast"}
        sp = speed_names.get(self._speed_xy.feed_mmmin(), "Normal")
        spz = speed_names.get(self._speed_z.feed_mmmin(), "Normal")
        self._jog_pad.set_info(_fmt(self._step_x.value()),
                               _fmt(self._step_y.value()), sp)
        self._z_pad.set_info(_fmt(self._step_z.value()), spz)
        self._a_pad.set_info(_fmt(self._step_a.value()), spz)
        self._b_pad.set_info(_fmt(self._step_b.value()), spz)

    def _on_type_coordinates(self) -> None:
        """Open the move-to dialog (machine/job coordinate entry). The dialog
        reads the live position and issues the move commands itself."""
        from ui.pages.dialogs import TypeCoordinatesDialog
        if not self._conn:
            return
        TypeCoordinatesDialog(self._conn, parent=self,
                              feed_provider=self._speed_xy.feed_mmmin).exec()
