"""
ui/pages/cam.py
The Slicer page: two slicers behind a mode switch.

    Gantry  ->  the optics ride the gantry to every scan path, which is how
                OLOS does it. No field limit, so a part can be as large as the
                bed.
    Galvo   ->  the gantry holds still and the mirrors scan, which is what this
                machine is built to do. The part must fit the galvo field.

Both are the same widget. ``ui/slicer_panel.SlicerPanel`` holds the model view,
the settings form and the export actions; the only thing that differs is the
``slicer.post.Post`` it is given, which decides what the sliced program becomes
on the way out -- left as a stage file for the gantry, or split into
``M610``/``M611``/``M600`` blocks for the mirrors. The settings form itself is
generated from ``slicer/schema.py``, so neither panel's 220 controls are written
out anywhere.

The two keep **separate settings**. They are not two views of one
configuration: the galvo marks a fixed field with no gantry inertia, and the
gantry drags the optical head along every path, so their exposure and speed have
no reason to agree. Switching between them must not quietly carry one's numbers
into the other.

Panels are built on first visit, for the same reason the Piccola CAM page built
its webviews lazily: the form is 220 controls, and an operator uses one route.

What came before this: the Piccola CNC app had a browser-based CAM subsystem
here -- Kiri:Moto for milling, EasyTrace5000 for PCB isolation, each in a
``QWebEngineView`` off a loopback server, driven by some fifty modules of
injected JavaScript. None of it transferred, because those engines generate
milling toolpaths and LPBF needs layer-wise laser scan paths. The export
hand-off is the one piece that did: ``gcode_exported`` still feeds
``main_window``'s upload queue, and ``export_root`` is still where a program is
staged before the machine takes it.
"""

import os

from PySide6.QtCore import Qt, QStandardPaths, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QButtonGroup, QPushButton,
    QStackedWidget,
)
from PySide6.QtGui import QCursor

from slicer import post as post_mod

from ui.scale import fs, px, autoscale
from ui.theme import BG, BORDER, LIGHT, TXT2, WHITE
from ui.widgets import lbl

#: ``(key, button label, Post class)``. The keys are internal and deliberately
#: stable: they name the export folders (``cam-exports/<key>/``), so relabelling
#: a button stays a label change.
MODES = (
    ("gantry", "Gantry", post_mod.GantryPost),
    ("galvo", "Galvo", post_mod.GalvoPost),
)


def _mode_btn(text, active=False):
    """Segmented-control button, matching the step and speed toggles elsewhere
    in the app and the mode switch on the Piccola CAM page."""
    b = QPushButton(text)
    b.setCheckable(True)
    b.setChecked(active)
    b.setCursor(QCursor(Qt.PointingHandCursor))

    def style(x):
        x.setMinimumWidth(px(96))
        x.setFixedHeight(px(34))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {LIGHT}; border-radius: {px(8)}px;
                border: 1px solid {BORDER}; font-size: {fs(14)}px;
                padding: 0 {px(14)}px;
            }}
            QPushButton:checked {{
                background: {WHITE}; border: 1.5px solid #999;
                font-weight: bold;
            }}
            QPushButton:hover {{ background: #E8E8E8; }}
        """)

    return autoscale(b, style)


class CamPage(QWidget):
    """The Slicer page, holding one panel per route."""

    #: Emitted once a program is ready to go: ``(absolute paths, destination)``.
    #: Destination is "machine" -- the operator asked for it to be sent. Saving
    #: to disk the page handles itself and never emits.
    gcode_exported = Signal(list, str)

    def __init__(self, server=None):
        super().__init__()
        self._server = server
        self._conn = None
        self._panels = {}
        self._index = {}
        self._current = MODES[0][0]

        self.setStyleSheet(f"background: {BG};")

        root = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(10), px(8), px(10), px(10)),
            x.layout().setSpacing(px(8))))

        root.addWidget(self._build_header())
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

    def _build_header(self):
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(6))))

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for i, (key, label, _post) in enumerate(MODES):
            b = _mode_btn(label, active=(i == 0))
            self._group.addButton(b, i)
            h.addWidget(b)
        self._group.idClicked.connect(
            lambda i: self.set_mode(MODES[i][0]))

        h.addSpacing(px(12))
        self._hint = lbl("", sz=11, color=TXT2)
        self._hint.setWordWrap(True)
        h.addWidget(self._hint, 1)
        return bar

    # ── modes ───────────────────────────────────────────────────────────────

    def _ensure_panel(self, key):
        """Build a route's panel on first visit. 220 controls is not something
        to construct twice at startup for a page nobody has opened."""
        if key in self._panels:
            return
        from ui.slicer_panel import SlicerPanel

        post_cls = dict((k, p) for k, _l, p in MODES)[key]
        panel = SlicerPanel(post_cls(), self.export_root())
        panel.gcode_exported.connect(self.gcode_exported.emit)
        self._panels[key] = panel
        self._index[key] = self._stack.addWidget(panel)

    def set_mode(self, key):
        self._ensure_panel(key)
        self._current = key
        self._stack.setCurrentIndex(self._index[key])
        for i, (k, _l, _p) in enumerate(MODES):
            if k == key:
                self._group.button(i).setChecked(True)

    def current_mode(self):
        return self._current

    def showEvent(self, e):
        super().showEvent(e)
        self._ensure_panel(self._current)
        self.set_mode(self._current)

    # ── interface main_window.py drives ─────────────────────────────────────

    def wire(self, conn) -> None:
        """Hold the connection the way the previous page did, so the call site
        and its ordering in main_window stay unchanged."""
        self._conn = conn

    def set_server(self, server) -> None:
        self._server = server

    def export_root(self) -> str:
        """Where programs are staged. Public so ``main_window`` can check that a
        path lies inside it before deleting, which it does before unlinking an
        uploaded export.

        Unchanged location, and still shared by both routes: each slice gets its
        own ``<route>-<timestamp>/`` folder underneath, which is the shape the
        upload cleanup in ``main_window`` expects.
        """
        base = QStandardPaths.writableLocation(
            QStandardPaths.AppLocalDataLocation) or os.path.expanduser(
                "~/.oisk-metal-printer")
        path = os.path.join(base, "cam-exports")
        os.makedirs(path, exist_ok=True)
        return path

    def shutdown(self) -> None:
        for panel in self._panels.values():
            panel.shutdown()
