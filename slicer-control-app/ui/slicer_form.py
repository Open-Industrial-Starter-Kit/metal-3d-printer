"""
ui/slicer_form.py
The settings form, built from ``slicer/schema.py`` rather than written out.

220 controls, two slicers. Writing them by hand would mean writing them twice,
and the second copy would start drifting from the first the day someone changed
one. So the form walks the schema: each group becomes a collapsible section,
each field becomes a control chosen from its ``kind``, and the gantry and galvo
panels are this same widget constructed twice.

**Group bodies are built on first expand.** Constructing 220 spin boxes with
their stylesheets costs real time at startup, and an operator opens two or three
sections. ``ui/pages/cam.py`` in the Piccola app made the same call for its
webviews and recorded the same reason.
"""

from PySide6.QtCore import QLocale, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QScrollArea, QSpinBox, QDoubleSpinBox, QComboBox, QSizePolicy,
)
from PySide6.QtGui import QCursor

from slicer import schema
from slicer.params import (LAYER_HEIGHT_MM_RANGE as _LH_RANGE,
                           LAYER_HEIGHT_MM_TYPICAL as _LH_TYPICAL)

from ui.scale import fs, px, autoscale
from ui.theme import BORDER, LIGHT, PANEL, TXT, TXT2, TXT3, WHITE, combo_popup_ss
from ui.widgets import lbl, toggle_switch

#: See the note in ``_number_control``: millimetres are not a place for the
#: system's thousands separator.
_C_LOCALE = QLocale(QLocale.C)
_C_LOCALE.setNumberOptions(QLocale.OmitGroupSeparator)

#: Spin-box bounds where the schema declares none. Wide enough never to clip a
#: legitimate value, finite because Qt needs a number.
_WIDE = 1e6

#: Where upstream's own input metadata cannot express a value this machine
#: needs, and the control has to override it.
#:
#: ``layer_height`` is the whole reason this table exists. OLOS's input declares
#: ``step="0.1"``, which gives one decimal place -- so the control literally
#: cannot hold an LPBF layer height. 0.05 rounds to 0.1, and 0.075, the step in
#: this machine's proven job files, rounds to 0.1 as well. Inheriting that step
#: faithfully would make the field useless for the only thing it is for here.
#: The bounds come from ``params.LAYER_HEIGHT_MM_RANGE``, which exists for this.
#: The ``default`` override is the one place this form deliberately disagrees
#: with ``params.defaults()``, and it is deliberate rather than the artefact of
#: a clamp. Qt would clamp the inherited 1 mm to the range's top, 0.2 mm, which
#: is still four times a typical layer and would be an accident rather than a
#: choice. The form opens at ``LAYER_HEIGHT_MM_TYPICAL``. ``params.py`` keeps
#: OLOS's 1 mm, so the engine still reproduces OLOS exactly when asked to; this
#: is only what the interface starts at. ``test_slicer_form.py`` asserts that
#: this is the *only* key where the two differ.
_OVERRIDES = {
    "layer_height": {"step": 0.005, "decimals": 3,
                     "minimum": _LH_RANGE[0], "maximum": _LH_RANGE[1],
                     "default": _LH_TYPICAL},
}


def _decimals_of(value):
    """How many decimal places a number actually uses."""
    if value is None or float(value) == int(float(value)):
        return 0
    text = f"{float(value):.6f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


def _spin_decimals(field):
    """How many decimals a control needs.

    Upstream's ``step`` states its intent and is used where it exists. Where it
    does not, two is the floor and the default's own precision raises it --
    ``bed_offset_x`` is -238.5 with no declared step, and a control that cannot
    hold the half is a control that silently changes the bed reference.
    """
    override = _OVERRIDES.get(field.key, {})
    if "decimals" in override:
        return override["decimals"]
    if field.percent:
        return 1
    step = field.step
    if step is None:
        return max(2, _decimals_of(field.default))
    text = f"{step:f}".rstrip("0")
    return max(0, min(4, len(text.split(".")[1]))) if "." in text else 0


def form_defaults(route_defaults=None):
    """What the form opens at: the schema's defaults, this module's overrides,
    then the route's own.

    Without ``route_defaults`` this differs from ``schema.defaults()`` in
    exactly the keys listed in :data:`_OVERRIDES` that carry a ``default``.

    The route layer is last because it is the most specific: the schema states
    what OLOS does, ``_OVERRIDES`` what a control can physically express, and
    the route what this machine's hardware is. ``Post.default_overrides`` is
    where a route declares it; see ``slicer/post.py``.
    """
    values = schema.defaults()
    for key, over in _OVERRIDES.items():
        if "default" in over:
            values[key] = over["default"]
    values.update(route_defaults or {})
    return values


class _GroupHeader(QPushButton):
    """A section's title, which is also its expand/collapse control."""

    def __init__(self, title, count):
        super().__init__()
        self._title = title
        self._count = count
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self._refresh()
        autoscale(self, self._style)
        self.toggled.connect(lambda *_: self._refresh())

    def set_count(self, n):
        if n != self._count:
            self._count = n
            self._refresh()

    def _refresh(self):
        arrow = "▾" if self.isChecked() else "▸"
        self.setText(f"  {arrow}  {self._title}    ({self._count})")

    def _style(self, x):
        x.setMinimumHeight(px(34))
        x.setStyleSheet(f"""
            QPushButton {{
                background: {LIGHT}; border: 1px solid {BORDER};
                border-radius: {px(6)}px; text-align: left;
                font-size: {fs(14)}px; font-weight: bold; color: {TXT};
                padding: 0 {px(8)}px;
            }}
            QPushButton:checked {{ background: {WHITE}; }}
            QPushButton:hover   {{ background: #E8E8E8; }}
        """)


class _Group(QWidget):
    """One collapsible section, whose contents appear on first expand."""

    def __init__(self, title, note, fields, on_change, initial=None):
        super().__init__()
        self._fields = fields
        self._on_change = on_change
        self._built = False
        self._controls = {}
        # What this group's controls open at, where the route disagrees with
        # the schema. Resolved per control rather than applied afterwards,
        # because apply() builds a group to reach it and that would expand
        # every section holding a route default at startup.
        self._initial = dict(initial or {})

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        autoscale(self, lambda x: x.layout().setSpacing(px(4)))

        self._rows = {}          # key -> (label widget, control widget)
        self._header = _GroupHeader(title, len(fields))
        v.addWidget(self._header)

        self._body = QFrame()
        self._body.setObjectName("groupbody")
        autoscale(self._body, lambda x: x.setStyleSheet(
            f"#groupbody {{ background: {WHITE}; border: 1px solid {BORDER};"
            f" border-radius: {px(6)}px; }}"))
        self._grid = QGridLayout(self._body)
        autoscale(self._body, lambda x: (
            self._grid.setContentsMargins(px(10), px(8), px(10), px(8)),
            self._grid.setHorizontalSpacing(px(10)),
            self._grid.setVerticalSpacing(px(6))))
        self._body.setVisible(False)
        v.addWidget(self._body)

        self._note = note
        self._header.toggled.connect(self._toggled)

    # ── building ────────────────────────────────────────────────────────────

    def _toggled(self, on):
        if on and not self._built:
            self._build()
        self._body.setVisible(on)

    def _build(self):
        self._built = True
        row = 0
        if self._note:
            note = lbl(self._note, sz=11, color=TXT2)
            note.setWordWrap(True)
            self._grid.addWidget(note, row, 0, 1, 2)
            row += 1
        for f in self._fields:
            name = lbl(f.label, sz=12)
            name.setWordWrap(True)
            if f.tooltip:
                name.setToolTip(f.tooltip)
            control = self._control_for(f)
            if f.tooltip:
                control.setToolTip(f.tooltip)
            self._grid.addWidget(name, row, 0)
            self._grid.addWidget(control, row, 1, alignment=Qt.AlignRight)
            self._rows[f.key] = (name, control)
            row += 1
        self._grid.setColumnStretch(0, 1)

    def _opens_at(self, f):
        """What one control opens at: the route's value if it has one, then
        this module's override, then the schema's default."""
        if f.key in self._initial:
            return self._initial[f.key]
        return _OVERRIDES.get(f.key, {}).get("default", f.default)

    def _control_for(self, f):
        if f.kind == "bool":
            w = toggle_switch(bool(self._opens_at(f)))
            w.toggled.connect(lambda *_: self._on_change())
            self._controls[f.key] = (w, lambda: w.isChecked(),
                                     lambda v: w.setChecked(bool(v)))
            return w

        if f.kind == "choice":
            w = QComboBox()
            for value, label in f.choices:
                w.addItem(str(label), value)
            w.setCurrentIndex(max(0, w.findData(self._opens_at(f))))
            autoscale(w, self._style_box)
            w.currentIndexChanged.connect(lambda *_: self._on_change())
            self._controls[f.key] = (w, lambda: w.currentData(),
                                     lambda v: w.setCurrentIndex(
                                         max(0, w.findData(v))))
            return w

        if f.kind == "tuple":
            return self._tuple_control(f)

        return self._number_control(f)

    def _number_control(self, f):
        integral = f.kind == "int" and not f.percent
        w = QSpinBox() if integral else QDoubleSpinBox()
        # Qt formats numbers in the system locale, so on a machine set to one
        # that uses a comma for the decimal point a 96 mm bed renders as
        # "96,000 mm" -- which reads as ninety-six thousand. These are machine
        # coordinates in millimetres; they get a C locale and no group
        # separator, everywhere, regardless of where the machine is.
        w.setLocale(_C_LOCALE)
        if not integral:
            w.setDecimals(_spin_decimals(f))

        over = _OVERRIDES.get(f.key, {})
        lo = over.get("minimum", f.minimum if f.minimum is not None else -_WIDE)
        hi = over.get("maximum", f.maximum if f.maximum is not None else _WIDE)
        if f.percent:
            lo, hi = (lo * 100 if f.minimum is not None else 0.0,
                      hi * 100 if f.maximum is not None else 1000.0)
        if integral:
            lo, hi = int(max(lo, -2_000_000_000)), int(min(hi, 2_000_000_000))
        w.setRange(lo, hi)

        step = over.get("step", f.step)
        if step:
            w.setSingleStep(step * (100 if f.percent else 1))
        if f.unit and f.unit != "%":
            w.setSuffix(f" {f.unit}")
        elif f.percent or f.unit == "%":
            w.setSuffix(" %")

        # A None default means "let the engine decide" -- bed_height falls back
        # to bed_width, slice_padding_mm is computed from the model. Qt has no
        # empty state for a spin box, so the minimum doubles as it, labelled.
        optional = f.default is None
        if optional:
            w.setSpecialValueText("auto")
            w.setMinimum(0 if integral else 0.0)
            w.setValue(w.minimum())
        else:
            w.setValue(schema.to_display(f, self._opens_at(f)))

        autoscale(w, self._style_box)
        w.valueChanged.connect(lambda *_: self._on_change())

        def get():
            if optional and w.value() == w.minimum():
                return None
            return schema.from_display(f, w.value())

        def set_(v):
            if v is None and optional:
                w.setValue(w.minimum())
            elif v is not None:
                w.setValue(schema.to_display(f, v))

        self._controls[f.key] = (w, get, set_)
        return w

    def _tuple_control(self, f):
        """Two spin boxes for the two pair-valued settings.

        Both are the image-infill size, which only matters when
        ``use_image_size`` is on, so this is deliberately the plainest thing
        that round-trips rather than a bespoke widget.
        """
        host = QWidget()
        h = QHBoxLayout(host)
        h.setContentsMargins(0, 0, 0, 0)
        autoscale(host, lambda x: x.layout().setSpacing(px(4)))
        boxes = []
        for initial in (self._opens_at(f) or (0, 0)):
            b = QDoubleSpinBox()
            b.setLocale(_C_LOCALE)
            b.setDecimals(3)
            b.setRange(0.0, _WIDE)
            b.setValue(float(initial))
            autoscale(b, self._style_box)
            b.valueChanged.connect(lambda *_: self._on_change())
            boxes.append(b)
            h.addWidget(b)
        self._controls[f.key] = (
            host, lambda: tuple(b.value() for b in boxes),
            lambda v: [b.setValue(float(x)) for b, x in zip(boxes, v or (0, 0))])
        return host

    def _style_box(self, x):
        x.setMinimumHeight(px(26))
        x.setMinimumWidth(px(104))
        x.setStyleSheet(f"""
            QSpinBox, QDoubleSpinBox, QComboBox {{
                background: {WHITE}; border: 1px solid {BORDER};
                border-radius: {px(4)}px; padding: {px(1)}px {px(4)}px;
                font-size: {fs(12)}px; color: {TXT};
            }}
            QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
                background: {LIGHT}; color: {TXT3};
            }}
            QComboBox::drop-down {{ border: none; width: {px(16)}px; }}
        """ + combo_popup_ss())

    # ── values ──────────────────────────────────────────────────────────────

    def values(self):
        """Only the controls that exist. An unopened group has none, and its
        defaults come from the schema instead -- see :meth:`SettingsForm.values`."""
        return {k: get() for k, (_, get, _s) in self._controls.items()}

    def apply(self, values):
        """Set what this group holds. Building first if needed, because a saved
        profile has to land even in sections the operator never opened."""
        touched = [f.key for f in self._fields if f.key in values]
        if touched and not self._built:
            self._build()
        for key in touched:
            self._controls[key][2](values[key])

    def expand(self, on=True):
        self._header.setChecked(on)

    # ── relevance and search ────────────────────────────────────────────────

    def _show_only(self, keep):
        if self._built:
            live = {f.key for f in keep}
            for key, (label, control) in self._rows.items():
                on = key in live
                label.setVisible(on)
                control.setVisible(on)
        self._header.set_count(len(keep))
        return len(keep)

    def apply_relevance(self, values):
        """Show only the settings that apply. Returns how many that is.

        A group with none is hidden whole by the caller: most are, at any one
        time, because solid mode and contour-plus-infill are alternatives and
        the engraving settings mean nothing while vectoring.
        """
        return self._show_only([f for f in self._fields
                                if schema.is_relevant(f, values)])

    def apply_filter(self, needle):
        """Show only rows matching a search string, relevant or not.

        Builds the body if it matches, so a search finds settings in sections
        that have never been opened -- which is most of them.
        """
        keep = [f for f in self._fields
                if needle in f.label.lower() or needle in f.key.lower()]
        if keep and not self._built:
            self._build()
            self._body.setVisible(True)
            self._header.setChecked(True)
        return self._show_only(keep)


class SettingsForm(QScrollArea):
    """Every group, scrollable. The whole settings half of a slicer panel."""

    changed = Signal()

    #: How many settings are currently on screen, for the header.
    visible_count_changed = Signal(int)

    def __init__(self, expanded=(), fixed=None, route_defaults=None):
        """``expanded`` names sections to open at startup. Empty by default:
        every section starts collapsed, so the page opens as a list of headings
        with their counts rather than a wall of controls. A search still reaches
        into collapsed sections and opens the ones that match.

        ``fixed`` is settings the route decides rather than the operator, such
        as whether its stage blocks may command X and Y. They are merged into
        :meth:`values` last, so they reach the engine and the relevance
        predicates by the same path everything else does -- which is what lets
        a setting be hidden *because of the route* without a second mechanism
        for it. Nothing renders them, and no control can contradict them.

        ``route_defaults`` is the opposite: values the route only *starts* the
        operator at, which every control then shows and can change. The galvo
        route needs it because its scan speeds have nothing to do with the
        gantry's -- mirrors mark in the hundreds of mm/s where the gantry marks
        in the tens -- and OLOS's inherited defaults are the gantry's.
        """
        super().__init__()
        self._fixed = dict(fixed or {})
        self._route_defaults = dict(route_defaults or {})
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(f"background: {PANEL};")

        host = QWidget()
        host.setStyleSheet("background: transparent;")
        v = QVBoxLayout(host)
        autoscale(host, lambda x: (
            x.layout().setContentsMargins(px(8), px(8), px(8), px(8)),
            x.layout().setSpacing(px(6))))

        self._groups = {}
        for name, note, fields in schema.groups_with_fields():
            g = _Group(name, note, fields, self._on_edit,
                       initial=self._route_defaults)
            self._groups[name] = g
            v.addWidget(g)
        v.addStretch(1)
        self.setWidget(host)

        for name in expanded:
            if name in self._groups:
                self._groups[name].expand(True)

        # Re-evaluating relevance on every keystroke in a spin box would rebuild
        # the form mid-type, so edits are coalesced.
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(120)
        self._settle.timeout.connect(self._refresh_relevance)
        self._filter = ""
        self._refresh_relevance()

    # ── relevance ───────────────────────────────────────────────────────────

    def _on_edit(self):
        self._settle.start()
        self.changed.emit()

    def set_filter(self, text):
        """Show only settings whose label or key matches. Empty shows all."""
        self._filter = (text or "").strip().lower()
        self._refresh_relevance()

    def _refresh_relevance(self):
        """Hide the settings that do not apply, and the groups left empty.

        OLOS never shows all 185 of its controls at once -- solid mode and
        contour-plus-infill are alternatives, the engraving settings mean
        nothing while vectoring, the second variable-grid band only exists once
        the first is on. Showing everything regardless is what made this feel
        like too many parameters.
        """
        values = self.values()
        shown = 0
        for name, g in self._groups.items():
            n = g.apply_relevance(values)
            if self._filter:
                n = g.apply_filter(self._filter)
            g.setVisible(n > 0)
            shown += n
        self.visible_count_changed.emit(shown)

    def values(self):
        """Every setting: the schema's defaults, overlaid with what the
        operator has actually touched.

        Reading only the built controls would silently drop the defaults of
        every unopened group, which is most of them.

        It starts from ``form_defaults()`` and not ``schema.defaults()``, which
        matters now that every section opens collapsed: with no control built,
        the two differ by exactly the ``_OVERRIDES`` -- so the engine would have
        been handed OLOS's inherited 1 mm layer height instead of the 0.05 mm
        the form reports, for any part sliced without opening Layer Settings.
        """
        out = form_defaults(self._route_defaults)
        for g in self._groups.values():
            out.update(g.values())
        out.update(self._fixed)
        return out

    def apply(self, values):
        for g in self._groups.values():
            g.apply(values)
        self._refresh_relevance()

    def reset(self):
        """Back to how the form opened.

        Not ``schema.defaults()``: that carries OLOS's 1 mm layer height, which
        is outside the range the control allows and so arrives clamped to
        0.2 mm -- making Reset land somewhere the form never started. See
        ``_OVERRIDES``.

        Reset means "back to how THIS route opened", so the route's own
        defaults are included -- otherwise Reset on the galvo panel would hand
        it the gantry's marking speeds.
        """
        self.apply(form_defaults(self._route_defaults))
