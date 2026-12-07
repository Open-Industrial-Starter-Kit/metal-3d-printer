"""
ui/slicer_panel.py
One slicer: open a model, set it up, slice it, save it or send it.

Built twice -- once for the gantry and once for the galvo -- over the same
settings form and the same engine. The only thing that differs between the two
is the :class:`slicer.post.Post` handed in, which decides what the sliced
program becomes on its way out: left as a stage file for the gantry, or split
into ``M610``/``M611``/``M600`` blocks for the mirrors.

Slicing runs on a worker thread. It is about 20 ms a layer, so a 600-layer part
is twelve seconds -- not long enough to need cancelling for its own sake, but
far too long to spend with the window unresponsive, and PrusaSlicer's own
subprocess sits inside that time too.

Both exports the operator asked for are here: **Save** writes the program where
they choose, and **Send** hands it to ``main_window``'s existing upload queue
through ``gcode_exported``, which is the same path the Facing program already
takes to the machine.
"""

import os
import re
from datetime import datetime

from PySide6.QtCore import (Qt, QEvent, QRect, QStandardPaths, QThread,
                            QTimer, Signal)
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QProgressBar,
    QFileDialog, QSizePolicy, QSplitter, QMessageBox, QStackedWidget,
    QButtonGroup, QPushButton, QScrollArea, QComboBox, QInputDialog,
    QLineEdit, QDoubleSpinBox, QCheckBox,
)

from slicer import (job, model as model_mod, post as post_mod,
                    preview as preview_mod, profiles as profiles_mod,
                    transform as transform_mod)

from ui import icons
from ui.layer_range import LayerRange
from ui.scale import fs, px, autoscale
from ui.theme import (BORDER, ERR_C, LIGHT, PANEL, RUN_C, TXT, TXT2, TXT3,
                      WARN_C, WHITE, combo_popup_ss)
from ui.widgets import btn, card, hline, lbl, lbl_elided
from ui.slicer_form import SettingsForm


#: Text colour for the labels that sit directly on the near-black 3-D view.
#: The page's own TXT2 is for light panels and is unreadable there.
_ON_VIEW_TXT = "#C9CBD1"


class _SliceTask(QThread):
    """Runs the engine and the post-processor off the main thread."""

    progress = Signal(int, int)
    done = Signal(object)          # slicer.post.PostResult
    failed = Signal(str)

    def __init__(self, model_path, out_path, settings, post, envelope=None,
                 transform=None):
        super().__init__()
        self._model_path = model_path
        self._out_path = out_path
        self._settings = settings
        self._post = post
        self._envelope = envelope
        self._transform = transform
        self.summary = None

    def run(self):
        try:
            self.summary = job.slice_model(
                self._model_path, self._out_path,
                overrides=self._settings,
                on_progress=lambda i, n: self.progress.emit(i, n),
                transform=self._transform)
            with open(self._out_path) as f:
                raw = f.read()
            result = self._post.process(raw, self._settings, self._envelope)
            # The post-processor's output is what runs, so it is what gets
            # written. Overwriting in place keeps one file per slice rather than
            # leaving an unrouted twin next to it for someone to upload by
            # mistake.
            if result.text:
                with open(self._out_path, "w") as f:
                    f.write(result.text)
            self.done.emit(result)
        except Exception as exc:                      # noqa: BLE001
            self.failed.emit(str(exc))


class _InspectTask(QThread):
    """Asks PrusaSlicer to describe a model, off the main thread.

    ``--info`` reports whether the mesh is manifold and how many separate parts
    it holds, which is worth telling an operator before they print. It costs a
    subprocess launch -- about 120 ms for a 233 MB GUI binary, and more for a
    large mesh -- and doing that inside ``load_model`` froze the window for the
    duration every time a file was opened. The model itself is measured in a
    fraction of a millisecond from the STL, so the panel shows the part
    immediately and the extra checks arrive when they arrive.
    """

    ready = Signal(object)         # dict from slicer.model.prusa_info
    failed = Signal(str)

    def __init__(self, path):
        super().__init__()
        self._path = path

    def run(self):
        try:
            self.ready.emit(model_mod.prusa_info(self._path))
        except Exception as exc:                      # noqa: BLE001
            self.failed.emit(str(exc))


class _NoteList(QFrame):
    """The post-processor's notes, which are the reason it exists."""

    #: Emitted with whether there is anything to show, so the scroll area
    #: holding this can hide itself rather than leave an empty box.
    shown = Signal(bool)

    _COLOURS = {"fail": ERR_C, "warn": WARN_C, "info": TXT2}
    _MARKS = {"fail": "✖", "warn": "⚠", "info": "•"}

    def __init__(self):
        super().__init__()
        #: What is currently displayed. Kept because Qt's isVisible() reports
        #: the whole ancestor chain, so it is False for a panel whose window
        #: has not been shown -- which makes it useless for asking "did this
        #: say anything?", in a test or anywhere else.
        self.notes = []
        self._v = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(10), px(8), px(10), px(8)),
            x.layout().setSpacing(px(5))))
        self.setVisible(False)

    def show_notes(self, notes):
        self.notes = list(notes)
        while self._v.count():
            item = self._v.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for n in notes:
            row = lbl(f"{self._MARKS.get(n.severity, '')}  {n.text}",
                      sz=11, color=self._COLOURS.get(n.severity, TXT2))
            row.setWordWrap(True)
            self._v.addWidget(row)
        self._v.addStretch(1)
        self.setVisible(bool(notes))
        self.shown.emit(bool(notes))

    def clear(self):
        self.show_notes([])


class ToolStrip(QFrame):
    """The vertical icon bar down the left of the 3-D view.

    Three tools and three actions. The tools -- scale, rotate, mirror -- are
    exclusive and choose which row of controls :class:`TransformBar` shows
    above the view; the actions are undo, redo and reset.

    It is deliberately not a copy of OLOS's strip. That one also carries move,
    lay flat, centre, duplicate and delete, which belong to a *scene*: several
    objects placed on a bed. This slicer bakes exactly one mesh and hands the
    engine a footprint alongside it (see ``slicer/transform.py``), so there is
    nowhere for a second object to go and no placement to adjust. Drawing those
    buttons greyed out would have advertised a mode of working this pipeline
    does not have.
    """

    tool_chosen = Signal(str)
    tool_closed = Signal()
    undo_asked = Signal()
    redo_asked = Signal()
    reset_asked = Signal()

    #: (key, icon, tooltip). Order is the order down the strip.
    TOOLS = (
        ("scale",  "xform-scale",  "Scale the model, per axis or all together"),
        ("rotate", "xform-rotate", "Rotate the model about X, Y or Z"),
        ("mirror", "xform-mirror", "Flip the model through an axis"),
    )

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(3), px(3), px(3), px(3)),
            x.layout().setSpacing(px(3))))
        self.setStyleSheet(
            f"ToolStrip {{ background: {LIGHT}; border: 1px solid {BORDER};"
            f" border-radius: {px(6)}px; }}")

        # Not an exclusive group, though only one may be on at a time. Qt's
        # exclusivity makes a checked button refuse to un-check, and these
        # open a panel: pressing the open one again has to shut it. The
        # one-at-a-time rule is kept by hand in _clicked() instead.
        #
        # None starts checked, so the view opens unobstructed and the panel
        # appears only when it is asked for.
        self._group = QButtonGroup(self)
        self._group.setExclusive(False)
        self._buttons = {}
        for i, (key, ico, tip) in enumerate(self.TOOLS):
            b = self._make(ico, tip, checkable=True)
            self._group.addButton(b, i)
            self._buttons[key] = b
            v.addWidget(b)
        self._group.idClicked.connect(self._clicked)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        autoscale(line, lambda x: x.setStyleSheet(f"color: {BORDER};"))
        v.addWidget(line)

        self._undo = self._make("undo", "Undo the last transform")
        self._undo.clicked.connect(self.undo_asked)
        v.addWidget(self._undo)

        self._redo = self._make("redo", "Redo the transform just undone")
        self._redo.clicked.connect(self.redo_asked)
        v.addWidget(self._redo)

        self._reset = self._make("reset", "Back to the model as the file holds it")
        self._reset.clicked.connect(self.reset_asked)
        v.addWidget(self._reset)

        v.addStretch(1)
        self.set_history(False, False)

    def _make(self, ico, tip, checkable=False):
        b = QPushButton()
        b.setCheckable(checkable)
        b.setCursor(QCursor(Qt.PointingHandCursor))
        b.setToolTip(tip)
        autoscale(b, lambda x, n=ico: self._style(x, n))
        return b

    @staticmethod
    def _style(x, name):
        side = px(30)
        x.setFixedSize(side, side)
        x.setIcon(icons.icon(name, size=int(px(17)), color=TXT))
        x.setIconSize(icons.icon_size(int(px(17))))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {WHITE}; border: 1px solid {BORDER};
                border-radius: {px(5)}px;
            }}
            QPushButton:hover {{ border-color: {TXT3}; }}
            QPushButton:checked {{ background: {RUN_C}; border-color: {RUN_C}; }}
            QPushButton:disabled {{ background: {LIGHT}; }}
        """)

    def set_history(self, can_undo, can_redo):
        self._undo.setEnabled(can_undo)
        self._redo.setEnabled(can_redo)

    def _clicked(self, i):
        self.set_tool(self.TOOLS[i][0] if self._buttons[
            self.TOOLS[i][0]].isChecked() else None)

    def set_tool(self, key):
        """Open *key*'s panel, or close them all when *key* is None."""
        for other, b in self._buttons.items():
            b.setChecked(other == key)
        if key is None:
            self.tool_closed.emit()
        else:
            self.tool_chosen.emit(key)

    def active_tool(self):
        """The open tool's key, or None when the panel is shut."""
        for key, b in self._buttons.items():
            if b.isChecked():
                return key
        return None

    def active_top(self):
        """Top of the open button within the strip; 0 when none is open."""
        for b in self._buttons.values():
            if b.isChecked():
                return b.y()
        return 0


class TransformBar(QFrame):
    """Scale, mirror and rotate, beside the 3D view.

    Emits :attr:`changed` with a :class:`slicer.transform.Transform` whenever
    anything moves. The panel owns no model: it reports what the operator asked
    for and lets :class:`SlicerPanel` decide what that means, which keeps the
    preview and the slice reading one value.

    Two rows, deliberately. This sits above a 3D view on a page that already
    had to be fought for vertical space, and the full PrusaSlicer object
    manipulator -- position, three scale modes, size in millimetres -- would
    cost four or five. Scale as a percentage, mirror as three toggles and
    rotation in degrees is the part that changes what gets built.

    Laid out as a grid rather than two independent rows, so that Scale and
    Rotate share their X, Y and Z columns: the two controls an operator reads
    together are the two that are hardest to compare when their boxes are
    different widths and start at different offsets. Mirror and Reset take the
    right of the second row rather than being pushed to the far edge by a
    stretch, which left Reset marooned a hand's width from anything it acts
    on.

    Scale is a percentage rather than a target size in millimetres because the
    engine is told a footprint it must not disagree with (see
    ``slicer/transform.py``): a percentage composes with whatever the file
    measures, while a millimetre target invites an operator to type a number
    the mesh cannot have and wonder why the part is wrong.
    """

    changed = Signal(object)
    history_changed = Signal(bool, bool)

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(6), px(4), px(6), px(4)),
            x.layout().setSpacing(px(3))))
        self.setStyleSheet(
            f"TransformBar {{ background: {LIGHT}; border: 1px solid {BORDER};"
            f" border-radius: {px(6)}px; }}")

        self._emitting = True
        self._restoring = False

        # One tool at a time, chosen by the ToolStrip beside the view. The
        # three rows are near-identical in width, so a stack keeps the bar one
        # row tall whichever is showing and nothing below it moves when the
        # tool changes -- the 3-D view does not jump under the cursor.
        self._stack = QStackedWidget()
        self._pages = {}

        # ── scale ───────────────────────────────────────────────────────────
        page, row = self._page()
        row.addWidget(self._tag("Scale"))
        self._scale = []
        for axis in transform_mod.AXES:
            row.addWidget(self._tag(axis, dim=True))
            b = QDoubleSpinBox()
            # 1..2000 %, not an open range. Twenty times is already far past
            # anything a 96 mm bed will take -- the bed check refuses it long
            # before the engine sees it -- and the cap keeps the widest value
            # ("2000.0%") inside its box, which an unbounded one did not.
            b.setRange(1.0, 2000.0)
            b.setDecimals(1)
            b.setValue(100.0)
            b.setSuffix("%")
            b.setKeyboardTracking(False)
            autoscale(b, self._style_box)
            b.valueChanged.connect(self._on_scale_changed)
            self._scale.append(b)
            row.addWidget(b)

        # Uniform is ON by default, and named rather than drawn as a chain
        # link: a chain says "these are joined" but not which way the joining
        # runs, and getting it wrong on a 3D model does not look like a
        # mistake -- it looks like a badly made part.
        self._uniform = QCheckBox("uniform")
        self._uniform.setChecked(True)
        self._uniform.setToolTip(
            "Scale all three axes together. Off, each axis scales on its own, "
            "which distorts the part.")
        autoscale(self._uniform, lambda x: x.setStyleSheet(
            f"QCheckBox {{ font-size: {fs(11)}px; color: {TXT2}; }}"))
        self._uniform.toggled.connect(self._on_uniform_toggled)
        row.addWidget(self._uniform)
        self._add_page("scale", page)

        # ── rotate ──────────────────────────────────────────────────────────
        page, row = self._page()
        row.addWidget(self._tag("Rotate"))
        self._rotate = []
        for axis in transform_mod.AXES:
            row.addWidget(self._tag(axis, dim=True))
            b = QDoubleSpinBox()
            # Wrapping, so dragging past 360 comes back to 0 instead of
            # stopping: an operator turning a part does not want a wall.
            b.setRange(-360.0, 360.0)
            b.setWrapping(True)
            b.setDecimals(0)
            b.setSingleStep(90.0)
            b.setValue(0.0)
            b.setSuffix("\u00b0")
            b.setKeyboardTracking(False)
            autoscale(b, self._style_box)
            b.valueChanged.connect(self._emit)
            self._rotate.append(b)
            row.addWidget(b)
        self._add_page("rotate", page)

        # ── mirror ──────────────────────────────────────────────────────────
        page, row = self._page()
        row.addWidget(self._tag("Mirror"))
        self._mirror = []
        for axis in transform_mod.AXES:
            b = QPushButton(axis)
            b.setCheckable(True)
            b.setCursor(QCursor(Qt.PointingHandCursor))
            b.setToolTip(f"Flip the model through its {axis} centre")
            autoscale(b, self._style_toggle)
            b.toggled.connect(self._emit)
            self._mirror.append(b)
            row.addWidget(b)
        self._add_page("mirror", page)

        v.addWidget(self._stack)

        # Undo history. Entry 0 is the identity the bar starts at, so the
        # first undo always has somewhere to land.
        self._hist = [self.value()]
        self._hi = 0

        self._note = lbl("", sz=11, color=TXT3)
        self._note.setVisible(False)
        v.addWidget(self._note)

    # ── styling ─────────────────────────────────────────────────────────────

    @staticmethod
    def _tag(text, dim=False):
        return lbl(text, sz=11, color=(TXT3 if dim else TXT2),
                   bold=not dim)

    @staticmethod
    def _style_box(x):
        # One width for scale and rotation alike, because they share the grid's
        # X/Y/Z columns now and a column is only as useful as its alignment.
        # 96 is set by the widest scale value: four digits and a decimal with a
        # suffix ("2000.0%"). At the old rotation width of 74 the percent sign
        # was cut off, and a clipped suffix on a number that resizes the part is
        # not a cosmetic defect.
        x.setMinimumHeight(px(24))
        x.setFixedWidth(px(96))
        x.setStyleSheet(f"""
            QDoubleSpinBox {{
                background: {WHITE}; border: 1px solid {BORDER};
                border-radius: {px(4)}px; padding: {px(1)}px {px(3)}px;
                font-size: {fs(11)}px; color: {TXT};
            }}
            QDoubleSpinBox:disabled {{ background: {LIGHT}; color: {TXT3}; }}
        """)

    @staticmethod
    def _style_toggle(x):
        x.setFixedHeight(px(24))
        x.setMinimumWidth(px(30))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {WHITE}; border: 1px solid {BORDER};
                border-radius: {px(4)}px; font-size: {fs(11)}px; color: {TXT};
                padding: 0 {px(6)}px;
            }}
            QPushButton:checked {{
                background: {RUN_C}; border-color: {RUN_C}; color: {WHITE};
                font-weight: 600;
            }}
            QPushButton:disabled {{ background: {LIGHT}; color: {TXT3}; }}
        """)

    # ── behaviour ───────────────────────────────────────────────────────────

    def _on_uniform_toggled(self, on):
        if self._restoring:
            return
        if on:
            # Adopt X for all three, so ticking the box cannot silently leave
            # a distortion in place that the single visible number denies.
            self._set_all_scales(self._scale[0].value())
        self._emit()

    def _on_scale_changed(self, value):
        # Silent during a restore: the uniform coupling below would spread the
        # first axis written across the other two and then the second write
        # would drag all three back, so an uneven scale could never be undone
        # back onto the controls.
        if self._restoring:
            return
        if self._uniform.isChecked():
            self._set_all_scales(value)
        self._emit()

    def _set_all_scales(self, value):
        was, self._emitting = self._emitting, False
        try:
            for b in self._scale:
                b.setValue(value)
        finally:
            self._emitting = was

    def value(self):
        """The transform the controls currently describe."""
        return transform_mod.Transform(
            scale=tuple(b.value() / 100.0 for b in self._scale),
            mirror=tuple(b.isChecked() for b in self._mirror),
            rotate=tuple(b.value() for b in self._rotate))

    def _emit(self, *_):
        if self._emitting:
            t = self.value()
            self._record(t)
            self.changed.emit(t)

    def reset(self):
        """Back to identity, emitting once rather than per control."""
        was, self._emitting = self._emitting, False
        try:
            for b in self._scale:
                b.setValue(100.0)
            for b in self._mirror:
                b.setChecked(False)
            for b in self._rotate:
                b.setValue(0.0)
            self._uniform.setChecked(True)
        finally:
            self._emitting = was
        self._emit()

    def set_available(self, ok, reason=""):
        """Enable or disable the whole bar, saying why when disabled.

        Called with False for a model this cannot transform -- anything but an
        STL -- because a control that cannot reach the slicer should not look
        as though it can.
        """
        for b in (*self._scale, *self._mirror, *self._rotate, self._uniform):
            b.setEnabled(ok)
        self._note.setText(reason)
        self._note.setVisible(bool(reason))

    # ── tool and history ────────────────────────────────────────────────────

    def _page(self):
        """An empty stack page and the row layout to fill it."""
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(px(4))
        return page, row

    def _add_page(self, key, page):
        page.layout().addStretch(1)
        self._pages[key] = self._stack.count()
        self._stack.addWidget(page)

    def set_tool(self, key):
        """Show the controls for *key*: scale, rotate or mirror."""
        if key not in self._pages:
            return
        self._stack.setCurrentIndex(self._pages[key])

        # A QStackedWidget hints the largest of all its pages, so the popup
        # came out as wide as Scale even when Mirror -- three small buttons --
        # was the one showing. Letting only the current page carry a size
        # makes the panel hug whichever tool is open.
        cur = self._stack.currentWidget()
        for i in range(self._stack.count()):
            w = self._stack.widget(i)
            w.setSizePolicy(
                QSizePolicy.Preferred if w is cur else QSizePolicy.Ignored,
                QSizePolicy.Preferred if w is cur else QSizePolicy.Ignored)
        cur.adjustSize()
        self._stack.adjustSize()
        self.adjustSize()

    def can_undo(self):
        return self._hi > 0

    def can_redo(self):
        return self._hi < len(self._hist) - 1

    def undo(self):
        if self.can_undo():
            self._hi -= 1
            self._restore(self._hist[self._hi])

    def redo(self):
        if self.can_redo():
            self._hi += 1
            self._restore(self._hist[self._hi])

    def _restore(self, t):
        """Put *t* back on the controls and tell the panel, without recording.

        Writing to the widgets with ``_emitting`` off keeps the six
        ``valueChanged`` signals from each pushing their own history entry --
        one undo would otherwise take six presses to walk back.
        """
        was, self._emitting = self._emitting, False
        self._restoring = True
        try:
            for b, s in zip(self._scale, t.scale):
                b.setValue(s * 100.0)
            for b, m in zip(self._mirror, t.mirror):
                b.setChecked(bool(m))
            for b, r in zip(self._rotate, t.rotate):
                b.setValue(r)
            # Only tick uniform if the three really do agree. Ticking it over
            # an uneven scale would redefine the transform being restored.
            self._uniform.setChecked(len(set(t.scale)) == 1)
        finally:
            self._restoring = False
            self._emitting = was
        self.changed.emit(self.value())
        self.history_changed.emit(self.can_undo(), self.can_redo())

    def _record(self, t):
        if self._hist[self._hi] == t:
            return
        del self._hist[self._hi + 1:]        # a new branch drops the redos
        self._hist.append(t)
        self._hi = len(self._hist) - 1
        self.history_changed.emit(self.can_undo(), self.can_redo())


class _ViewOverlay(QWidget):
    """The 3-D views, with the transform controls floating on top of them.

    OLOS puts its tool strip inside the viewport, and the reason is space: the
    model view is the one thing on this page that wants every pixel it can get,
    and a strip plus a row of controls stacked above it took a fifth of the
    height to show nine widgets. Floating them costs the view nothing and puts
    the controls next to the thing they act on.

    Absolute geometry rather than a layout, because that is what an overlay is:
    the stack underneath fills the whole rect and the two floaters are placed
    over it in :meth:`resizeEvent`. They are ordinary child widgets, so they
    take their own clicks and everything else falls through to the canvas and
    orbits it -- no event filter, no hit testing.

    This works only because neither canvas is a ``QOpenGLWidget``: both render
    offscreen and blit with QPainter (see ``mesh_canvas.py``), so a child
    widget composites over them normally. A native GL child would punch a hole
    through anything drawn on top of it.
    """

    def __init__(self, views, strip, bar, action):
        super().__init__()
        self._views = views
        self._strip = strip
        self._bar = bar
        self._action = action
        for w in (views, strip, bar, action):
            w.setParent(self)
        # Shut to begin with: the panel is a popup now, and the view should
        # open with nothing but the strip over it.
        bar.hide()
        for w in (strip, bar, action):
            w.raise_()
            # Absolute geometry means Qt will not re-fit these when their own
            # contents change size -- nothing manages them. LayoutRequest is
            # the signal that a child's size hint moved: the Slice card grows
            # when a status line appears, the transform bar when its note
            # does, and without this they would keep the geometry they were
            # last given and clip or hang off the anchor.
            w.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.LayoutRequest and obj in (
                self._strip, self._bar, self._action):
            self._place()
        return super().eventFilter(obj, ev)

    def set_controls_visible(self, on):
        """Show or hide the whole transform apparatus with the model view.

        The panel only comes back if a tool is actually open; leaving the
        view and returning should not re-open something the operator shut.
        """
        self._strip.setVisible(on)
        self._bar.setVisible(on and self._strip.active_tool() is not None)

    def show_panel(self, on):
        self._bar.setVisible(on)
        if on:
            self._bar.raise_()
        self._place()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place()

    def _place(self):
        self._views.setGeometry(self.rect())

        m, gap = px(10), px(8)
        s = self._strip.sizeHint()
        self._strip.setGeometry(m, m, s.width(), s.height())

        # The panel opens beside the button that opened it, so the two read as
        # one control rather than as a row that happens to be nearby. Top is
        # the button's own top, clamped so a panel hung off the lowest button
        # cannot run out of the bottom of the view.
        b = self._bar.sizeHint()
        left = m + s.width() + gap
        top = min(m + self._strip.active_top(),
                  max(m, self.height() - m - b.height()))
        self._bar.setGeometry(left, top,
                              max(0, min(b.width(), self.width() - left - m)),
                              b.height())

        # Slice goes bottom-LEFT, under the tool strip that shares that edge.
        # The axis gizmo moved to the bottom-right to make room: the two cannot
        # share a corner, because a button over the gizmo would cover the one
        # thing in the view that says which way up the part is.
        a = self._action.sizeHint()
        aw = min(a.width(), max(0, self.width() - 2 * m))
        want = QRect(m, self.height() - m - a.height(), aw, a.height())
        # Guarded: setGeometry inside a LayoutRequest can post another one, and
        # an unconditional set would bounce between the two forever.
        if self._action.geometry() != want:
            self._action.setGeometry(want)


class SlicerPanel(QWidget):
    """A whole slicer: model, settings, slice, and the two ways out."""

    #: ``(paths, destination)`` where destination is "machine". Matches the
    #: signal ``main_window`` already connects for CAM exports, so the upload
    #: queue needs no change.
    gcode_exported = Signal(list, str)

    def __init__(self, post, export_root, profile_root=None, routes=(),
                 on_route=None, parent=None):
        super().__init__(parent)
        self._post = post
        #: ``[(key, label)]`` for the route switch this panel draws at the left
        #: of its header, and the callback that changes route. The page owns
        #: the decision; each panel draws its own copy of the control so the
        #: switch can share the header's row instead of needing one above it.
        self._routes = tuple(routes)
        self._on_route = on_route
        self._export_root = export_root
        self._profiles = profiles_mod.ProfileStore(
            profile_root or default_profile_root(), post.suffix)
        self._model = None
        #: The model as the transform bar leaves it: what the view
        #: draws, what the bed check measures, what the size line
        #: reports. ``_model`` stays the file as opened, because its
        #: ``.path`` is what gets sliced and what the inspector keys on.
        self._shown = None
        self._xform = transform_mod.IDENTITY
        #: Warnings that belong to the model itself, kept apart from the ones
        #: the transform produces so a scale can be re-checked without losing
        #: them. Initialised here because the transform bar emits on reset,
        #: which can happen before the first model has finished loading.
        self._base_notes = []
        self._task = None
        self._inspect = None
        self._result = None
        self._out_path = None
        self._all_segs = []
        self._all_bounds = (0, 0, 0, 0, 0, 0)
        self._all_stats = {}
        self._layer_step = None

        root = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(10), px(6), px(10), px(8)),
            x.layout().setSpacing(px(6))))

        root.addWidget(self._build_header())

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_model_side())
        self._form = SettingsForm(
            fixed={"stage_moves_xy": getattr(post, "stage_moves_xy", True)},
            route_defaults=getattr(post, "default_overrides", None))
        # The header reports the layer count, which is a function of a setting.
        # Left unconnected it kept saying "120 layers at 0.05 mm" after the
        # layer height had been changed to 0.2 -- a number that was true once.
        self._form.changed.connect(self._refresh_model_line)
        self._form.visible_count_changed.connect(self._on_visible_count)

        right = QFrame()
        rv = QVBoxLayout(right)
        autoscale(right, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(4))))
        rv.addWidget(self._build_settings_bar())
        rv.addWidget(self._form, 1)
        rv.addWidget(self._build_export_row())
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)
        self._refresh_actions()

    # ── header ──────────────────────────────────────────────────────────────

    def _build_header(self):
        """The model on the left, profiles on the right, in one row.

        These were two rows, with the route's description filling the space to
        the right of the model. Three rows of chrome stood between the top of
        the page and the part, and the description only restated the Gantry and
        Galvo buttons directly above it -- it is a tooltip on those buttons now,
        where it costs no height.
        """
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(8))))

        self._build_route_switch(h)

        self._open_btn = btn("Open Model…", bold=True, min_w=116, h=28)
        self._open_btn.clicked.connect(self._choose_model)
        h.addWidget(self._open_btn)

        self._model_lbl = lbl("No model", sz=13, bold=True)
        h.addWidget(self._model_lbl)

        # Elided, and it takes the stretch itself rather than sitting next to
        # a spacer. A plain QLabel makes its full text its minimum width, so
        # this line -- file name, size, counts, transform summary -- widened
        # the header every time a transform was applied, raising the panel's
        # minimum width until the splitter took the difference out of the 3-D
        # view. Rotating the part slid the whole interface sideways.
        self._size_lbl = lbl_elided("", sz=12, color=TXT2)
        h.addWidget(self._size_lbl, 1)

        # A hard gap as well, so the line never butts straight up against
        # "Profile" at full length.
        h.addSpacing(px(20))
        self._build_profile_widgets(h)
        return bar

    def _build_route_switch(self, h):
        """Gantry or Galvo, at the head of the row.

        Each panel draws its own, rather than the page keeping one above them.
        Two buttons do not deserve a row of their own, and the page sets the
        mode on every panel, so the copies cannot disagree.
        """
        if not self._routes:
            return
        self._route_group = QButtonGroup(self)
        self._route_group.setExclusive(True)
        for i, (key, label, description) in enumerate(self._routes):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(key == self._post.suffix)
            b.setCursor(QCursor(Qt.PointingHandCursor))
            b.setToolTip(description)
            autoscale(b, self._style_route_btn)
            self._route_group.addButton(b, i)
            h.addWidget(b)
        if self._on_route:
            self._route_group.idClicked.connect(
                lambda i: self._on_route(self._routes[i][0]))
        h.addSpacing(px(8))

    @staticmethod
    def _style_route_btn(x):
        x.setFixedHeight(px(28))
        x.setMinimumWidth(px(78))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {LIGHT}; border: 1px solid {BORDER};
                border-radius: {px(7)}px; font-size: {fs(13)}px; color: {TXT};
                padding: 0 {px(10)}px;
            }}
            QPushButton:checked {{
                background: {WHITE}; border: 1.5px solid #999; font-weight: bold;
            }}
            QPushButton:hover {{ background: #E8E8E8; }}
        """)

    def _build_profile_widgets(self, h):
        """Saved settings. 220 of them is more than anyone retypes.

        Added to the header's row rather than owning one of its own.
        """
        h.addWidget(lbl("Profile", sz=12, color=TXT2))

        self._profile_box = QComboBox()
        autoscale(self._profile_box, lambda x: (
            x.setMinimumWidth(px(170)),
            x.setMinimumHeight(px(28)),
            x.setStyleSheet(
                f"QComboBox {{ background: {WHITE}; border: 1px solid {BORDER};"
                f" border-radius: {px(4)}px; padding: {px(1)}px {px(6)}px;"
                f" font-size: {fs(12)}px; }}"
                f"QComboBox::drop-down {{ border: none; width: {px(16)}px; }}"
                + combo_popup_ss())))
        self._profile_box.activated.connect(self._on_profile_chosen)
        h.addWidget(self._profile_box)

        self._save_profile_btn = btn("Save As…", min_w=80, h=28)
        self._save_profile_btn.clicked.connect(self._save_profile)
        h.addWidget(self._save_profile_btn)

        self._delete_profile_btn = btn("Delete", min_w=64, h=28)
        self._delete_profile_btn.clicked.connect(self._delete_profile)
        h.addWidget(self._delete_profile_btn)

        self._reset_btn = btn("Reset", min_w=64, h=28)
        self._reset_btn.clicked.connect(self._reset_settings)
        h.addWidget(self._reset_btn)

        for b in (self._save_profile_btn, self._delete_profile_btn,
                  self._reset_btn):
            autoscale(b, self._style_disabled)
        self._refresh_profiles()

        # What a profile load could not apply goes beside the view switch,
        # which already has room for a line of status.
        self._profile_note = lbl("", sz=11, color=TXT2)

    # ── profiles ────────────────────────────────────────────────────────────

    #: The first entry is not a profile, it is the absence of one.
    _NO_PROFILE = "— defaults —"

    def _refresh_profiles(self, select=None):
        self._profile_box.blockSignals(True)
        self._profile_box.clear()
        self._profile_box.addItem(self._NO_PROFILE)
        for name in self._profiles.names():
            self._profile_box.addItem(name)
        if select:
            index = self._profile_box.findText(select)
            if index >= 0:
                self._profile_box.setCurrentIndex(index)
        self._profile_box.blockSignals(False)
        self._delete_profile_btn.setEnabled(
            self._profile_box.currentIndex() > 0)

    def _on_profile_chosen(self, index):
        if index <= 0:
            self._profile_note.setText("")
            self._delete_profile_btn.setEnabled(False)
            return
        name = self._profile_box.itemText(index)
        try:
            report = self._profiles.load(name)
        except profiles_mod.ProfileError as exc:
            self._profile_note.setText(str(exc))
            return
        self._form.apply(report.values)
        self._refresh_model_line()
        # What it could not apply, said out loud. A profile that silently
        # loaded half of itself is worse than one that failed.
        notes = report.notes()
        self._profile_note.setText(
            f"Loaded {name}." if report.ok
            else f"Loaded {name}. " + "  ".join(notes))
        self._delete_profile_btn.setEnabled(True)

    def _save_profile(self):
        current = self._profile_box.currentText()
        suggested = "" if current == self._NO_PROFILE else current
        name, ok = QInputDialog.getText(self, "Save profile",
                                        "Name this profile:", text=suggested)
        if not ok or not name.strip():
            return
        name = name.strip()
        if self._profiles.exists(name):
            answer = QMessageBox.question(
                self, "Replace profile?",
                f"A profile named {name!r} already exists. Replace it?",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Yes:
                return
        try:
            self._profiles.save(name, self._form.values())
        except profiles_mod.ProfileError as exc:
            self._profile_note.setText(str(exc))
            return
        self._refresh_profiles(select=name)
        self._profile_note.setText(f"Saved {name}.")

    def _delete_profile(self):
        index = self._profile_box.currentIndex()
        if index <= 0:
            return
        name = self._profile_box.itemText(index)
        answer = QMessageBox.question(
            self, "Delete profile?", f"Delete the profile {name!r}?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return
        try:
            self._profiles.delete(name)
        except profiles_mod.ProfileError as exc:
            self._profile_note.setText(str(exc))
            return
        self._refresh_profiles()
        self._profile_note.setText(f"Deleted {name}.")

    def _reset_settings(self):
        self._form.reset()
        self._refresh_model_line()
        self._refresh_profiles()
        self._profile_note.setText("Settings reset to defaults.")

    def _build_settings_bar(self):
        """Search and a count, above the settings.

        The count is there because the number of settings on screen changes
        with the settings themselves -- 68 at the defaults, 35 in solid mode --
        and without it that looks like the form losing things.
        """
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(6))))

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search settings\u2026")
        self._search.setClearButtonEnabled(True)
        autoscale(self._search, lambda x: (
            x.setMinimumHeight(px(26)),
            x.setStyleSheet(
                f"QLineEdit {{ background: {WHITE}; border: 1px solid {BORDER};"
                f" border-radius: {px(6)}px; padding: {px(2)}px {px(8)}px;"
                f" font-size: {fs(12)}px; }}")))
        self._search.textChanged.connect(self._form.set_filter)
        h.addWidget(self._search, 1)

        self._count_lbl = lbl("", sz=11, color=TXT2)
        h.addWidget(self._count_lbl)
        return bar

    def _on_visible_count(self, n):
        total = sum(1 for f in __import__("slicer.schema", fromlist=["x"]).FIELDS
                    if f.editable)
        if self._search.text().strip():
            self._count_lbl.setText(f"{n} matching")
        else:
            self._count_lbl.setText(f"{n} of {total} apply")

    def _build_model_side(self):
        side = QFrame()
        v = QVBoxLayout(side)
        autoscale(side, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(4))))

        # Imported here rather than at module scope: both bring up an
        # offscreen GL context, and a headless test of the form should not
        # need one.
        from ui.pages.mesh_canvas import MeshCanvas
        from ui.pages.live_preview import Gcode3DCanvas

        v.addWidget(self._build_view_switch())

        # Above the view, not below it: it acts on what is drawn, and the notes
        # box below already moves as warnings come and go.
        self._xform_bar = TransformBar()
        self._xform_bar.changed.connect(self._on_transform_changed)

        # Built here, next to the bar it drives, but added to the row below so
        # it runs down the side of the 3-D view rather than above it.
        self._tools = ToolStrip()
        self._tools.tool_chosen.connect(self._open_transform_panel)
        self._tools.tool_closed.connect(
            lambda: self._view_host.show_panel(False))
        self._tools.undo_asked.connect(self._xform_bar.undo)
        self._tools.redo_asked.connect(self._xform_bar.redo)
        self._tools.reset_asked.connect(self._xform_bar.reset)
        self._xform_bar.history_changed.connect(self._tools.set_history)

        self._set_transform_available(
            False, "Open an STL to scale, mirror or rotate it")

        self._views = QStackedWidget()
        self._canvas = MeshCanvas(diag=100.0)
        self._canvas.set_message("Open a model to see it")
        self._canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._views.addWidget(self._canvas)

        self._paths = Gcode3DCanvas()
        self._paths.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._views.addWidget(self._paths)

        # The layer range sits beside the view rather than under it, because it
        # is read against the part: its top is the top of the build.
        self._layers = LayerRange()
        self._layers.hide()
        self._layers.changed.connect(self._layers_changed)

        # Scrubbing re-packs the vertex buffer, which for a tall job is a few
        # hundred thousand segments. Doing that on every drag step is what
        # makes a slider feel like treacle, so the redraw is coalesced: the
        # numbers move with the hand, the geometry catches up a frame later.
        self._layer_timer = QTimer(self)
        self._layer_timer.setSingleShot(True)
        self._layer_timer.setInterval(40)
        self._layer_timer.timeout.connect(self._redraw_layers)

        view_row = QFrame()
        row = QHBoxLayout(view_row)
        autoscale(view_row, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(2))))
        self._view_host = _ViewOverlay(self._views, self._tools,
                                       self._xform_bar,
                                       self._build_slice_overlay())
        self._view_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        row.addWidget(self._view_host, 1)
        row.addWidget(self._layers)
        v.addWidget(view_row, 1)

        # Capped and scrollable. The envelope check can produce five or six
        # paragraphs, and unbounded they pushed the view they were about off
        # the bottom of the panel.
        self._notes = _NoteList()
        notes_box = QScrollArea()
        notes_box.setWidgetResizable(True)
        notes_box.setFrameShape(QFrame.NoFrame)
        notes_box.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        notes_box.setWidget(self._notes)
        notes_box.setVisible(False)
        autoscale(notes_box, lambda x: x.setMaximumHeight(px(132)))
        self._notes_box = notes_box
        self._notes.shown.connect(notes_box.setVisible)
        v.addWidget(notes_box)
        return side

    def _open_transform_panel(self, key):
        self._xform_bar.set_tool(key)
        self._view_host.show_panel(True)

    def _set_transform_available(self, ok, reason=""):
        """Enable or disable the transform controls and their icon strip.

        One call for both, because they are one control split across two
        places on the page: a live strip beside a dead bar would invite a
        click that silently does nothing.
        """
        self._xform_bar.set_available(ok, reason)
        self._tools.setEnabled(ok)

    def _build_view_switch(self):
        """Model or toolpath. Two buttons rather than a tab bar, to match the
        route switch above them."""
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(6))))
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        for i, text in enumerate(("Model", "Toolpath")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(QCursor(Qt.PointingHandCursor))
            autoscale(b, self._style_view_btn)
            self._view_group.addButton(b, i)
            h.addWidget(b)
        self._view_group.idClicked.connect(self._show_view)
        h.addStretch(1)
        h.addWidget(self._profile_note)
        self._path_stats = lbl("", sz=11, color=TXT2)
        h.addWidget(self._path_stats)
        return bar

    @staticmethod
    def _style_view_btn(x):
        x.setFixedHeight(px(24))
        x.setMinimumWidth(px(74))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {LIGHT}; border: 1px solid {BORDER};
                border-radius: {px(6)}px; font-size: {fs(12)}px; color: {TXT};
            }}
            QPushButton:checked {{
                background: {WHITE}; border: 1.5px solid #999; font-weight: bold;
            }}
            QPushButton:hover {{ background: #E8E8E8; }}
            QPushButton:disabled {{ color: {TXT3}; background: {LIGHT}; }}
        """)

    def _show_view(self, index):
        self._views.setCurrentIndex(index)
        self._view_group.button(index).setChecked(True)
        self._layers.setVisible(index == 1 and self._layers.span() > 0)
        # Scale, rotate and mirror act on the model, not on the sliced
        # toolpath, so they go away with it rather than hovering over a
        # picture they cannot change.
        self._view_host.set_controls_visible(index == 0)

    # ── footer ──────────────────────────────────────────────────────────────

    def _build_slice_overlay(self):
        """Slice, its progress bar and its status line, floating in the view.

        In the view rather than in a footer across the page, so the 3-D view
        can run to the bottom of the window. It stays on the toolpath view too:
        re-slicing after changing a setting is the common case, and that is
        done while looking at the paths the last slice produced.
        """
        bar = QFrame()
        bar.setObjectName("SliceOverlay")
        h = QHBoxLayout(bar)
        # No card behind it: the button is a card already, and a second panel
        # around it just drew a white box on the viewport. Transparent means
        # the status text sits straight on the near-black view, so it is given
        # a light colour here rather than the page's dark TXT2.
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(8)),
            x.setStyleSheet("#SliceOverlay { background: transparent;"
                            " border: none; }")))

        self._status = lbl("", sz=12, color=_ON_VIEW_TXT)
        h.addWidget(self._status)

        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setVisible(False)
        autoscale(self._bar, lambda x: (
            x.setFixedHeight(px(8)),
            x.setFixedWidth(px(140)),
            x.setStyleSheet(
                f"QProgressBar {{ background: #3A3A3F; border: none;"
                f" border-radius: {px(4)}px; }}"
                f"QProgressBar::chunk {{ background: {RUN_C};"
                f" border-radius: {px(4)}px; }}")))
        h.addWidget(self._bar)

        self._slice_btn = btn("Slice", bold=True, min_w=110)
        self._slice_btn.clicked.connect(self._start_slice)
        autoscale(self._slice_btn, self._style_disabled)
        h.addWidget(self._slice_btn)
        return bar

    def _build_export_row(self):
        """Save and Send, under the settings column.

        They belong to the settings side rather than to the page: what they
        export is the program the form just described, and across the full
        width they sat under the 3-D view as well, which they have nothing to
        do with.
        """
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(8))))
        # The shared btn() style has no :disabled rule, so a disabled button
        # looks exactly like a live one -- and these two spend most of their
        # life disabled, waiting for something to export. Adding the rule to
        # the shared helper would restyle every page at once; this restyles the
        # buttons that need it.
        self._save_btn = btn("Save…", min_w=90)
        self._save_btn.clicked.connect(self._save_as)
        autoscale(self._save_btn, self._style_disabled)

        self._send_btn = btn("Send to Machine", bold=True, min_w=140)
        self._send_btn.clicked.connect(self._send)
        autoscale(self._send_btn, self._style_disabled)

        # Both stretch to fill the column instead of huddling at the right
        # edge: the width is the settings column's, these two are the only
        # things in the row, and the empty half was not doing anything.
        for b in (self._save_btn, self._send_btn):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            h.addWidget(b, 1)
        return bar

    @staticmethod
    def _style_disabled(x):
        x.setStyleSheet(x.styleSheet() + f"""
            QPushButton:disabled {{
                background: {LIGHT}; color: {TXT3}; border: 1px solid {BORDER};
            }}
        """)

    # ── model ───────────────────────────────────────────────────────────────

    def _choose_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open model", "", model_mod.FILE_FILTER)
        if path:
            self.load_model(path)

    def load_model(self, path):
        try:
            # Not inspect=True: that launches PrusaSlicer, and on the main
            # thread it freezes the window for as long as the launch takes.
            # The inspection follows on a worker; see _InspectTask.
            m = model_mod.load(path)
        except model_mod.ModelError as exc:
            self._fail(str(exc))
            return
        except Exception as exc:                      # noqa: BLE001
            self._fail(f"Could not read {os.path.basename(path)}: {exc}")
            return

        # A new file starts untransformed. Carrying the previous model's scale
        # over would be a trap: the number would still be showing, but against
        # a part it was never chosen for.
        #
        # Cleared BEFORE the reset, and the new model adopted after it, so that
        # reset()'s signal lands while there is no model to act on. Otherwise
        # it redraws and re-checks the outgoing part, which is about to be
        # replaced -- and on the very first load it ran before there was
        # anything to redraw at all.
        self._model = None
        self._xform_bar.reset()

        self._model = m
        self._result = None
        self._out_path = None
        self._model_lbl.setText(m.name)
        can = transform_mod.can_transform(path) and m.has_mesh
        self._set_transform_available(
            can, "" if can else
            f"{os.path.splitext(path)[1].lower() or 'This format'} cannot be "
            f"transformed here: scale, mirror and rotate need an STL's "
            f"triangles, and this one is measured by PrusaSlicer instead.")

        self._shown = m
        self._refresh_model_line()
        self._draw_model()

        notes = []
        for text in m.warnings():
            notes.append(post_mod.Note("warn", text))
        status, text = m.bed_fit(self._form.values().get("bed_width", 96))
        if status != "ok":
            notes.append(post_mod.Note("fail" if status == "fail" else "warn", text))
        self._paths.set_parsed([], (0, 0, 0, 0, 0, 0))
        self._all_segs = []
        self._all_stats = {}
        self._layers.set_layer_count(1)
        self._layers.hide()
        self._path_stats.setText("")
        self._show_view(0)
        self._base_notes = notes
        self._notes.show_notes(notes)
        self._status.setText("")
        self._refresh_actions()
        self._start_inspect(path)

    def _draw_model(self, keep_view=False):
        """Put the currently shown model into the 3D view.

        *keep_view* is for a re-draw of the same part under a changed
        transform, where the camera must stay where the operator left it. A
        newly opened model passes False, because its size and shape have
        nothing to do with how the last one was framed.
        """
        m = self._shown
        verts, tris = (m.display_mesh() if m is not None else (None, None))
        if verts is not None:
            self._canvas.set_diagonal(m.diagonal, keep_view=keep_view)
            self._canvas.set_mesh(verts, tris, None)
        else:
            self._canvas.set_mesh(None, [], None)
            if m is not None:
                self._canvas.set_message(
                    f"{m.name} has no preview\n"
                    f"(measured by PrusaSlicer; only STL is drawn here)")

    def _on_transform_changed(self, xform):
        """Re-derive everything the transform touches.

        The transform is applied here and *again*, independently, inside
        ``job.slice_model`` -- once to these triangles for the view, once to a
        baked STL for the engine. They are the same ``Transform`` run through
        the same ``apply()``, which is what lets the preview be trusted as a
        preview rather than an illustration.

        A transform that would collapse the part raises from ``transformed()``;
        that is reported in the notes and the view is left on the last good
        geometry rather than blanking, so the operator can see what they are
        backing out of.
        """
        self._xform = xform
        if self._model is None:
            return
        try:
            self._shown = self._model.transformed(xform)
        except model_mod.ModelError as exc:
            self._notes.show_notes(self._base_notes
                                   + [post_mod.Note("fail", str(exc))])
            self._refresh_actions()
            return

        self._refresh_model_line()
        self._draw_model(keep_view=True)

        # The bed check has to follow the transform, not the file: scaling a
        # part up is the single most likely way to push it off the bed, and
        # being told at the slice instead of at the scale wastes the slice.
        notes = list(self._base_notes)
        status, text = self._shown.bed_fit(
            self._form.values().get("bed_width", 96))
        if status != "ok":
            notes.append(post_mod.Note(
                "fail" if status == "fail" else "warn", text))
        self._notes.show_notes(notes)
        self._refresh_actions()

    def _refresh_model_line(self):
        """The size line, which depends on the model, the transform and a setting."""
        m = self._shown or self._model
        if m is None:
            self._size_lbl.setText("")
            return
        lh = self._form.values().get("layer_height") or 0.05
        extra = self._xform.summary() if self._xform is not None else ""
        self._size_lbl.setText(
            f"{m.size.x:.1f} × {m.size.y:.1f} × {m.size.z:.1f} mm "
            f"· {m.triangle_count:,} triangles "
            f"· {m.layer_count(lh):,} layers at {lh:g} mm"
            + (f"  ·  {extra}" if extra else ""))

    def _start_inspect(self, path):
        """Fetch PrusaSlicer's own report in the background."""
        if self._inspect and self._inspect.isRunning():
            self._inspect.wait(2000)
        self._inspect = _InspectTask(path)
        self._inspect.ready.connect(lambda info: self._on_inspected(path, info))
        self._inspect.start()

    def _on_inspected(self, path, info):
        # The operator may have opened another file while this ran.
        if not self._model or self._model.path != path:
            return
        self._model.info = info
        extra = [post_mod.Note("warn", t) for t in self._model.warnings()]
        if extra:
            self._notes.show_notes(self._base_notes + extra)

    # ── slicing ─────────────────────────────────────────────────────────────

    def _start_slice(self):
        if not self._model or self._task:
            return
        settings = self._form.values()

        # The transformed model, not the file: a scale that pushes the part
        # off the bed must stop the slice, and self._model knows nothing about
        # the scale.
        status, text = (self._shown or self._model).bed_fit(
            settings.get("bed_width", 96))
        if status == "fail":
            self._fail(text)
            return

        # One folder per slice, inside the shared export root. That is the
        # shape main_window._on_cam_uploaded expects: it removes the uploaded
        # file and then rmdirs its parent, which is right for a per-export
        # folder and would otherwise be deleting a route's permanent one.
        stem = _safe_stem(self._model.name)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = os.path.join(self._export_root, f"{self._post.suffix}-{stamp}")
        os.makedirs(folder, exist_ok=True)
        self._out_path = os.path.join(folder, f"{stem}.nc")

        self._notes.clear()
        self._bar.setVisible(True)
        self._bar.setRange(0, 0)               # indeterminate until layer one
        self._status.setText("Preparing…")
        self._task = _SliceTask(self._model.path, self._out_path, settings,
                                self._post, transform=self._xform)
        self._task.progress.connect(self._on_progress)
        self._task.done.connect(self._on_done)
        self._task.failed.connect(self._on_failed)
        self._task.finished.connect(self._on_finished)
        self._task.start()
        self._refresh_actions()

    def _on_progress(self, index, total):
        if total and self._bar.maximum() != total:
            self._bar.setRange(0, total)
        self._bar.setValue(min(index, total))
        self._status.setText(f"Layer {min(index, total):,} of {total:,}")

    def _on_done(self, result):
        self._result = result
        self._notes.show_notes(result.notes)
        self._draw_toolpath(result.text)
        if not result.ok:
            self._status.setText("Sliced, but it will not run")
        else:
            summary = (self._task.summary or {}) if self._task else {}
            moves = summary.get("motion_moves", 0)
            self._status.setText(
                f"Done · {moves:,} moves · {os.path.basename(self._out_path)}")

    def _on_failed(self, text):
        self._result = None
        self._bar.setVisible(False)
        self._status.setText("Slicing failed")
        self._notes.show_notes([post_mod.Note("fail", text)])

    def _on_finished(self):
        self._task = None
        self._bar.setVisible(False)
        self._refresh_actions()

    def _draw_toolpath(self, text):
        """Show what was actually produced, in bed coordinates.

        Only the scan paths. The parking and recoat moves are real motion but
        they are not the shape of the part, and a routed program puts them at
        machine -405..0 while the scan sits at field 77..173 -- drawn together,
        the part is a speck beside the recoater's throw.
        """
        if not text:
            return
        settings = self._form.values()
        try:
            segs, bounds, stats = preview_mod.scan_segments(
                text,
                field_mm=settings.get("galvo_field_mm",
                                      preview_mod.retarget.DEFAULT_FIELD_MM),
                bed_mm=settings.get("bed_width",
                                    preview_mod.retarget.DEFAULT_BED_MM),
                layer_height=settings.get("layer_height"))
        except Exception as exc:                      # noqa: BLE001
            self._path_stats.setText(f"preview failed: {exc}")
            return
        # Kept whole so the slider can re-cut it without re-parsing, and so
        # the camera keeps framing the entire job rather than whatever slice
        # happens to be on screen.
        self._all_segs = segs
        self._all_bounds = bounds
        self._all_stats = stats
        self._layer_step = float(settings.get("layer_height") or 0.0) or None

        count = max(1, int(stats.get("layers", 0) or 1))
        self._layers.set_layer_count(count)

        self._paths.set_parsed(segs, bounds)
        self._update_path_stats()
        self._show_view(1)

    # ── the layer range ─────────────────────────────────────────────────────

    def _layer_of(self, seg):
        """Which layer a segment belongs to, counting from 1.

        scan_segments puts each segment at ``z = layer * layer_height``, so the
        index comes back out by division. Without a layer height -- a program
        sliced before one was set -- every segment lands on layer 1, which is
        the honest answer for a view that cannot tell them apart.
        """
        if not self._layer_step:
            return 1
        return int(round(seg[2] / self._layer_step)) + 1

    def _layers_changed(self, _lo, _hi):
        self._update_path_stats()
        self._layer_timer.start()

    def _redraw_layers(self):
        if not self._all_segs:
            return
        lo, hi = self._layers.values()
        if (lo, hi) == (1, self._layers.span() + 1):
            shown = self._all_segs
        else:
            shown = [s for s in self._all_segs if lo <= self._layer_of(s) <= hi]
        # The whole job's bounds, not the slice's: the part must not resize
        # under the hand that is scrubbing.
        self._paths.set_parsed(shown, self._all_bounds, keep_view=True)

    def _update_path_stats(self):
        stats = getattr(self, "_all_stats", None) or {}
        total = stats.get("layers", 0)
        note = (f"{total:,} layers \u00b7 "
                f"{stats.get('marks', 0):,} marks \u00b7 "
                f"{stats.get('jumps', 0):,} jumps")
        lo, hi = self._layers.values()
        if total and (lo, hi) != (1, total):
            note += f" \u00b7 showing {lo:,}\u2013{hi:,}"
        if stats.get("truncated"):
            note += " \u00b7 truncated for display"
        self._path_stats.setText(note)

    # ── out ─────────────────────────────────────────────────────────────────

    def _save_as(self):
        # Saving a program that will not run is allowed, after a warning.
        # Refusing outright would be the wrong call: inspecting the G-code, or
        # handing it to someone else, is exactly what an operator does when a
        # check fails. Sending it to the machine is the one that is refused.
        if not self._confirm("Save anyway", QMessageBox.Save):
            return
        target, _ = QFileDialog.getSaveFileName(
            self, "Save program", os.path.basename(self._out_path),
            "G-code (*.nc);;All files (*)")
        if not target:
            return
        try:
            with open(self._out_path) as src, open(target, "w") as dst:
                dst.write(src.read())
        except OSError as exc:
            self._fail(f"Could not save: {exc}")
            return
        self._status.setText(f"Saved to {os.path.basename(target)}")

    def _send(self):
        if not self._ready():
            return
        self.gcode_exported.emit([self._out_path], "machine")
        self._status.setText("Sent to the upload queue")

    def set_route(self, key):
        """Follow the page's choice of route on this panel's own switch."""
        if not self._routes:
            return
        for i, (k, _label, _d) in enumerate(self._routes):
            if k == key:
                self._route_group.button(i).setChecked(True)

    def blocking_failures(self):
        """Why this program may not leave the panel, or an empty list.

        Deliberately a predicate with no side effects, separate from the dialog
        that reports it. The two were one method at first, and that made the
        rule -- which is a safety rule -- impossible to check without a window
        to click: asking "would this be refused?" put up a modal dialog and
        waited for someone.
        """
        if not self._result or not self._out_path:
            return [post_mod.Note("fail", "Nothing has been sliced yet.")]
        return list(self._result.failures)

    def _ready(self):
        """Whether this program may be sent to the machine. Never, if a check
        says it stops rather than prints."""
        return self._confirm(None, None)

    def _confirm(self, proceed_text, proceed_button):
        """Report the blocking failures, and say whether to go ahead.

        With ``proceed_text`` the operator is offered the choice; without it
        the answer is no. That is the difference between saving a program that
        will not run -- their business -- and sending it to the machine.
        """
        failures = self.blocking_failures()
        if not failures:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("This program will not run")
        box.setIcon(QMessageBox.Warning)
        box.setText("The checks below say this program stops on the machine "
                    "rather than printing.")
        box.setInformativeText("\n\n".join(n.text for n in failures))
        if proceed_text:
            box.setStandardButtons(proceed_button | QMessageBox.Cancel)
            box.button(proceed_button).setText(proceed_text)
            box.setDefaultButton(QMessageBox.Cancel)
            return box.exec() == proceed_button
        box.setStandardButtons(QMessageBox.Cancel)
        box.exec()
        return False

    def _fail(self, text):
        self._notes.show_notes([post_mod.Note("fail", text)])

    def _refresh_actions(self):
        busy = self._task is not None
        self._open_btn.setEnabled(not busy)
        self._slice_btn.setEnabled(bool(self._model) and not busy)
        out = bool(self._result) and not busy
        self._save_btn.setEnabled(out)
        self._send_btn.setEnabled(out)

    # ── lifecycle ───────────────────────────────────────────────────────────

    def shutdown(self):
        """Let a running slice finish rather than killing its subprocess.

        A terminated PrusaSlicer leaves its SL1 archive half-written, and the
        temp-file cleanup registered at exit would then race it.
        """
        if self._task and self._task.isRunning():
            self._task.wait(15000)
        if self._inspect and self._inspect.isRunning():
            self._inspect.wait(5000)


def default_profile_root():
    """Where profiles live. Beside the app's other settings, not in the export
    folder -- that one is cleaned out as uploads complete."""
    base = QStandardPaths.writableLocation(
        QStandardPaths.AppConfigLocation) or os.path.expanduser(
            "~/.oisk-metal-printer")
    return os.path.join(base, "slicer-profiles")


def _safe_stem(name):
    stem = os.path.splitext(os.path.basename(name))[0]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    return stem or "model"
