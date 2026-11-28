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

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar,
    QFileDialog, QSizePolicy, QSplitter, QMessageBox,
)

from slicer import job, model as model_mod, post as post_mod

from ui.scale import fs, px, autoscale
from ui.theme import (BORDER, ERR_C, LIGHT, PANEL, RUN_C, TXT, TXT2, TXT3,
                      WARN_C, WHITE)
from ui.widgets import btn, card, hline, lbl
from ui.slicer_form import SettingsForm


class _SliceTask(QThread):
    """Runs the engine and the post-processor off the main thread."""

    progress = Signal(int, int)
    done = Signal(object)          # slicer.post.PostResult
    failed = Signal(str)

    def __init__(self, model_path, out_path, settings, post, envelope=None):
        super().__init__()
        self._model_path = model_path
        self._out_path = out_path
        self._settings = settings
        self._post = post
        self._envelope = envelope
        self.summary = None

    def run(self):
        try:
            self.summary = job.slice_model(
                self._model_path, self._out_path,
                overrides=self._settings,
                on_progress=lambda i, n: self.progress.emit(i, n))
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
        self.setVisible(bool(notes))

    def clear(self):
        self.show_notes([])


class SlicerPanel(QWidget):
    """A whole slicer: model, settings, slice, and the two ways out."""

    #: ``(paths, destination)`` where destination is "machine". Matches the
    #: signal ``main_window`` already connects for CAM exports, so the upload
    #: queue needs no change.
    gcode_exported = Signal(list, str)

    def __init__(self, post, export_root, parent=None):
        super().__init__(parent)
        self._post = post
        self._export_root = export_root
        self._model = None
        self._task = None
        self._inspect = None
        self._result = None
        self._out_path = None

        root = QVBoxLayout(self)
        autoscale(self, lambda x: (
            x.layout().setContentsMargins(px(10), px(8), px(10), px(10)),
            x.layout().setSpacing(px(8))))

        root.addWidget(self._build_header())

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_model_side())
        self._form = SettingsForm()
        split.addWidget(self._form)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

        root.addWidget(self._build_footer())
        self._refresh_actions()

    # ── header ──────────────────────────────────────────────────────────────

    def _build_header(self):
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(10))))

        self._open_btn = btn("Open Model…", bold=True, min_w=120)
        self._open_btn.clicked.connect(self._choose_model)
        h.addWidget(self._open_btn)

        self._model_lbl = lbl("No model", sz=13, bold=True)
        h.addWidget(self._model_lbl)

        self._size_lbl = lbl("", sz=12, color=TXT2)
        h.addWidget(self._size_lbl)
        h.addStretch(1)

        self._route_lbl = lbl(self._post.description, sz=11, color=TXT3)
        self._route_lbl.setWordWrap(True)
        self._route_lbl.setMaximumWidth(px(340))
        h.addWidget(self._route_lbl)
        return bar

    def _build_model_side(self):
        side = QFrame()
        v = QVBoxLayout(side)
        autoscale(side, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(6))))

        # Imported here rather than at module scope: it brings up an offscreen
        # GL context, and a headless test of the form should not need one.
        from ui.pages.mesh_canvas import MeshCanvas
        self._canvas = MeshCanvas(diag=100.0)
        self._canvas.set_message("Open a model to see it")
        self._canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        v.addWidget(self._canvas, 1)

        self._notes = _NoteList()
        v.addWidget(self._notes)
        return side

    # ── footer ──────────────────────────────────────────────────────────────

    def _build_footer(self):
        bar = QFrame()
        h = QHBoxLayout(bar)
        autoscale(bar, lambda x: (
            x.layout().setContentsMargins(0, 0, 0, 0),
            x.layout().setSpacing(px(10))))

        self._slice_btn = btn("Slice", bold=True, min_w=110)
        self._slice_btn.clicked.connect(self._start_slice)
        h.addWidget(self._slice_btn)

        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setVisible(False)
        autoscale(self._bar, lambda x: (
            x.setFixedHeight(px(8)),
            x.setStyleSheet(
                f"QProgressBar {{ background: {LIGHT}; border: none;"
                f" border-radius: {px(4)}px; }}"
                f"QProgressBar::chunk {{ background: {RUN_C};"
                f" border-radius: {px(4)}px; }}")))
        h.addWidget(self._bar, 1)

        self._status = lbl("", sz=12, color=TXT2)
        h.addWidget(self._status)
        h.addStretch(1)

        # The shared btn() style has no :disabled rule, so a disabled button
        # looks exactly like a live one -- and these two spend most of their
        # life disabled, waiting for something to export. Adding the rule to
        # the shared helper would restyle every page at once; this restyles the
        # three buttons that need it.
        self._save_btn = btn("Save…", min_w=90)
        self._save_btn.clicked.connect(self._save_as)
        h.addWidget(self._save_btn)

        self._send_btn = btn("Send to Machine", bold=True, min_w=140)
        self._send_btn.clicked.connect(self._send)
        h.addWidget(self._send_btn)

        for b in (self._slice_btn, self._save_btn, self._send_btn):
            autoscale(b, self._style_disabled)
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

        self._model = m
        self._result = None
        self._out_path = None
        self._model_lbl.setText(m.name)
        lh = self._form.values().get("layer_height") or 0.05
        self._size_lbl.setText(
            f"{m.size.x:.1f} × {m.size.y:.1f} × {m.size.z:.1f} mm "
            f"· {m.triangle_count:,} triangles "
            f"· {m.layer_count(lh):,} layers at {lh:g} mm")

        verts, tris = m.display_mesh()
        if verts is not None:
            self._canvas.set_diagonal(m.diagonal)
            self._canvas.set_mesh(verts, tris, None)
        else:
            self._canvas.set_mesh(None, [], None)
            self._canvas.set_message(
                f"{m.name} has no preview\n"
                f"(measured by PrusaSlicer; only STL is drawn here)")

        notes = []
        for text in m.warnings():
            notes.append(post_mod.Note("warn", text))
        status, text = m.bed_fit(self._form.values().get("bed_width", 96))
        if status != "ok":
            notes.append(post_mod.Note("fail" if status == "fail" else "warn", text))
        self._base_notes = notes
        self._notes.show_notes(notes)
        self._status.setText("")
        self._refresh_actions()
        self._start_inspect(path)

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

        status, text = self._model.bed_fit(settings.get("bed_width", 96))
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
                                self._post)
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

    # ── out ─────────────────────────────────────────────────────────────────

    def _save_as(self):
        if not self._ready():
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
        """Both exports refuse a program the pre-flight check says will not run.

        Saving one is almost as bad as sending it: a file on disk gets uploaded
        later by whoever finds it, long after the warning has scrolled away.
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


def _safe_stem(name):
    stem = os.path.splitext(os.path.basename(name))[0]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    return stem or "model"
