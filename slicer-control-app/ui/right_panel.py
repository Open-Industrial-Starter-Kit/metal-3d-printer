"""
ui/right_panel.py
Right-hand status and coordinate panel showing machine state (IDLE / RUNNING /
PAUSED / ERROR) and XYZAB axis positions with zero buttons (A is the powder
reservoir, B the blade recoater).
"""

from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
)
from PySide6.QtCore import Qt, Signal

from ui.theme import (
    BG, PANEL, BORDER, WHITE, TXT, TXT2, TXT3,
    IDLE_C, RUN_C, WARN_C, ERR_C,
)
from ui.widgets import lbl
from ui.scale import fs, px, font, bind
from ui import icons
from ui.tooltips import TRANSPARENT_NO_BORDER


class RightPanel(QFrame):
    #: Emitted when the Link line is clicked: the transport to switch to,
    #: "usb" or "ethernet" (whichever is not current).
    link_switch_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self._connected = False
        self._last_status = "Idle"
        self._status_key = "disconnected"
        self._job_running = False
        self._job_paused = False
        self.setObjectName("rightPanel")

        self._lay = QVBoxLayout(self)

        # ── Status box ──────────────────────────────────────────────────────
        self.status_frame = QFrame()
        self._status_lay = QVBoxLayout(self.status_frame)
        self._status_lay.setAlignment(Qt.AlignCenter)

        self.status_title = QLabel("IDLE")
        self.status_title.setAlignment(Qt.AlignCenter)
        self._status_lay.addWidget(self.status_title)

        # Secondary mode chips (muted, under the state badge). Nothing uses
        # them now that dry run is gone; the row is kept because the status
        # column's spacing is laid out around it.
        self._chips_lay = QHBoxLayout()
        self._chips_lay.setAlignment(Qt.AlignCenter)
        self._status_lay.addLayout(self._chips_lay)

        self._lay.addWidget(self.status_frame)

        # Galvo power (CPU-C's K6/K7 relays), directly BELOW the state badge
        # rather than inside it. It is not a machine state: the badge is what
        # GRBL reports, and this is a relay on another processor.
        self._galvo_lbl = QLabel("Galvo —")
        self._galvo_lbl.setAlignment(Qt.AlignCenter)
        self._lay.addWidget(self._galvo_lbl)

        # Fiber laser, same reasoning as the galvo line above: relays on CPU-C,
        # not a GRBL state. It names the step while the sequence runs, because
        # the relays close seconds apart and a label that only said OFF until
        # the last one shut would look like the button had done nothing.
        self._fiber_lbl = QLabel("Fiber —")
        self._fiber_lbl.setAlignment(Qt.AlignCenter)
        self._lay.addWidget(self._fiber_lbl)

        # Which wire the machine is on, in the same column as the two relay
        # lines above and for the same reason: it is not a GRBL state, and it
        # is something you have to be able to see rather than infer.
        #
        # It matters because USB wins over Ethernet whenever the link is
        # re-established. If the network drops for a moment while a USB cable
        # happens to be plugged in, the app comes back on USB -- which looks
        # identical to a working Ethernet session unless something says so.
        self._link_lbl = QLabel("Link —")
        self._link_lbl.setAlignment(Qt.AlignCenter)
        self._link_lbl.setCursor(Qt.PointingHandCursor)
        # Clicking it switches transport. Done here rather than with a separate
        # button because the thing you want to change is the thing you just read.
        self._link_lbl.mousePressEvent = self._on_link_clicked
        self._lay.addWidget(self._link_lbl)

        # ── Coordinates ─────────────────────────────────────────────────────
        coords = QFrame()
        coords.setStyleSheet(TRANSPARENT_NO_BORDER)
        self._coords_lay = QVBoxLayout(coords)

        self._axis_vals: dict[str, QLabel] = {}     # job (work) position
        self._axis_mvals: dict[str, QLabel] = {}    # machine position
        self._zero_btns: dict[str, QPushButton] = {}
        self._axis_letters: list[QLabel] = []
        self._axis_rows: list[QHBoxLayout] = []
        self._axis_row_frames: dict[str, QFrame] = {}
        for axis in ["X", "Y", "Z", "A", "B"]:
            frame = QFrame()
            frame.setStyleSheet(TRANSPARENT_NO_BORDER)
            self._axis_row_frames[axis] = frame
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 0, 0, 0)
            self._axis_rows.append(row)

            al = lbl(axis, sz=22, bold=True)
            self._axis_letters.append(al)
            row.addWidget(al)

            vcol = QVBoxLayout()
            vcol.setSpacing(0)
            pos = lbl("00.00", sz=19, bold=True)
            self._axis_vals[axis] = pos
            vcol.addWidget(pos)
            mpos = lbl("00.00", sz=10, color=TXT3)
            self._axis_mvals[axis] = mpos
            vcol.addWidget(mpos)
            row.addLayout(vcol)

            row.addStretch()

            zb = QPushButton(f"{axis}₀")
            self._zero_btns[axis] = zb
            row.addWidget(zb)
            self._coords_lay.addWidget(frame)

        # The A axis (powder reservoir) stays visible: this machine has one.

        # ── Galvo field position ────────────────────────────────────────────
        # No heading: the G prefix already does that work. These are mm of scan
        # field, have no work zero and no zero button, and come from CPU-C
        # rather than GRBL -- which is why they are not two more axis rows and
        # why a bare "X" here would wrongly read as a sixth stage axis.
        self._galvo_vals: dict[str, QLabel] = {}
        for axis in ["X", "Y"]:
            frame = QFrame()
            frame.setStyleSheet(TRANSPARENT_NO_BORDER)
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 0, 0, 0)
            self._axis_rows.append(row)

            al = lbl(f"G{axis}", sz=16, bold=True, color=TXT2)
            self._axis_letters.append(al)
            row.addWidget(al)

            v = lbl("00.000", sz=15, bold=True)
            self._galvo_vals[axis] = v
            row.addWidget(v)
            row.addStretch()
            self._coords_lay.addWidget(frame)

        # ── Chamber oxygen ──────────────────────────────────────────────────
        # Sits with the coordinates rather than with the metric cards below
        # because it is read the same way they are not: it is a single number
        # from a sensor on CPU-B's own I2C1 header, not something derived from
        # a motion report. The unit is the sensor's own -- percent by volume --
        # so nothing is converted on the way here.
        #
        # Dashes, not 0.00, until a reading arrives. Zero percent oxygen is a
        # meaningful and alarming value on this machine, so it must never be
        # what "no sensor yet" looks like.
        o2_frame = QFrame()
        o2_frame.setStyleSheet(TRANSPARENT_NO_BORDER)
        o2_row = QHBoxLayout(o2_frame)
        o2_row.setContentsMargins(0, 0, 0, 0)
        self._axis_rows.append(o2_row)

        self._o2_lbl = lbl("O\u2082", sz=16, bold=True, color=TXT2)
        self._axis_letters.append(self._o2_lbl)
        o2_row.addWidget(self._o2_lbl)

        self._o2_val = lbl("--.--", sz=15, bold=True)
        o2_row.addWidget(self._o2_val)
        self._o2_unit = lbl("%", sz=10, color=TXT3)
        o2_row.addWidget(self._o2_unit)
        o2_row.addStretch()
        o2_frame.setToolTip(
            "Chamber oxygen, percent by volume.\n"
            "DFRobot SEN0465 on CPU-B's I2C1 header (GP34/GP35).\n"
            "Dashes mean no reading yet -- not zero percent.")
        self._coords_lay.addWidget(o2_frame)

        self._lay.addWidget(coords)

        self._metric_cards: list[tuple] = []

        self._sep = QFrame()
        self._sep.setFixedHeight(1)
        self._sep.setStyleSheet(f"background: {BORDER}; border: none;")
        self._lay.addWidget(self._sep)

        # ── Feed rate and the two laser powers ──────────────────────────────
        #
        # Three read-outs from three different places, which is why each says
        # where it comes from. The feed rate is the gantry's alone: it is
        # grbl's number, reported by CPU-A through CPU-B, and it says nothing
        # about how fast the mirrors are sweeping (CPU-C has its own speed, set
        # per block and not polled). The diode runs off the same grbl spindle
        # output, so its power arrives by the same route. The fiber is CPU-C's
        # own PWM and arrives on the CPU-C link.
        #
        # Both powers are percentages because S is a percentage on both lasers
        # now ($30=100 on grbl, GCODE_S_MAX 100 on CPU-C), so there is nothing
        # to convert and no scale for the two to disagree about.
        self._feed_lbl = self._metric_row(self._lay, "feed-rate", "Feed\nRate", "mm/min")
        self._feed_lbl.parent().setToolTip(
            "Gantry feed rate, from grbl on CPU-A.\n"
            "The galvo's scan speed is set per block on CPU-C and is not "
            "reported here.")

        self._diode_lbl = self._metric_row(
            self._lay, "laser", "Diode\nLaser", "%")
        self._diode_lbl.parent().setToolTip(
            "Diode laser power, from grbl's spindle report on CPU-A.\n"
            "Already scaled by the spindle override.")

        self._fiber_pwr_lbl = self._metric_row(
            self._lay, "laser", "Fiber\nLaser", "%")
        self._fiber_pwr_lbl.parent().setToolTip(
            "Fiber laser setpoint, read back from CPU-C.\n"
            "Dimmed when the beam gate is shut, which it is between marks.")
        #: Held, not just displayed: a rescale re-runs the label's own style
        #: hook and would wipe the dim, so _apply_scale re-applies it.
        self._fiber_pct: float = 0.0
        self._fiber_gate_open: bool = False

        self._lay.addStretch()

        bind(self, self._apply_scale)
        self.set_status("disconnected")

    def _apply_scale(self, *_):
        self.setFixedWidth(px(210))
        # No left border — it read as a stray vertical line in the gray gap next
        # to the content card; the white-card/gray-panel colour change is enough.
        self.setStyleSheet(f"#rightPanel {{ background: {PANEL}; }}")
        # No top margin: the status tile's top lines up with the top edge of the
        # white content card to the left (which sits flush at the row top).
        self._lay.setContentsMargins(px(12), 0, px(12), px(12))
        self._lay.setSpacing(px(12))

        self.status_frame.setFixedHeight(px(110))
        self._galvo_lbl.setFont(font(11, bold=True))
        self._fiber_lbl.setFont(font(11, bold=True))
        self._link_lbl.setFont(font(11, bold=True))
        self._refresh_galvo()
        self._refresh_fiber_power()
        self._refresh_link()
        self._status_lay.setSpacing(px(4))
        self._status_lay.setContentsMargins(px(8), px(8), px(8), px(8))
        self.status_title.setFont(font(18, bold=True))
        self._chips_lay.setSpacing(px(4))
        for chip in ():
            chip.setFont(font(9, bold=True))
            chip.setStyleSheet(
                f"background: rgba(255, 255, 255, 0.55); color: {TXT2}; "
                f"border-radius: {px(6)}px; border: none; "
                f"padding: {px(2)}px {px(6)}px;"
            )

        self._coords_lay.setSpacing(px(10))
        self._coords_lay.setContentsMargins(0, px(4), 0, px(4))
        for row in self._axis_rows:
            row.setSpacing(px(6))
            row.setContentsMargins(0, 0, 0, 0)
        for al in self._axis_letters:
            al.setFixedWidth(px(22))
        for zb in self._zero_btns.values():
            zb.setFixedSize(px(36), px(36))
            zb.setStyleSheet(f"""
                QPushButton {{
                    background: {WHITE}; border-radius: {px(6)}px;
                    border: 1px solid {BORDER}; font-size: {fs(12)}px;
                }}
                QPushButton:hover {{ background: #E8E8E8; }}
                QPushButton:disabled {{ background: {PANEL}; color: {TXT3}; }}
            """)
        for card, row, icon_lbl, icon_name in self._metric_cards:
            card.setStyleSheet(
                f"#metricCard {{ background: {WHITE}; border-radius: {px(8)}px; "
                f"border: 1px solid {BORDER}; }}"
            )
            row.setContentsMargins(px(10), px(8), px(10), px(8))
            row.setSpacing(px(6))
            if icon_lbl is not None:
                icon_lbl.setPixmap(icons.pixmap(icon_name, px(24), TXT2))

        # Restore the status badge visuals (colours/text) at
        # the new scale — all set colours that lbl()/set_status re-apply on
        # rescale.
        self.set_status(self._status_key)
        self._refresh_fiber()

    def set_galvo_position(self, x: float, y: float) -> None:
        """CPU-C's commanded mirror position, in mm of scan field."""
        self._galvo_vals["X"].setText(f"{x:.3f}")
        self._galvo_vals["Y"].setText(f"{y:.3f}")

    def set_oxygen(self, percent) -> None:
        """Chamber oxygen in percent by volume, or None when unknown.

        None is the sensor not answering -- unplugged, in UART mode, or not yet
        polled -- and shows as dashes. It is deliberately NOT shown as 0.00,
        because on a machine whose whole point is an inert chamber a reading of
        zero oxygen is a real state and must not be ambiguous with no reading.
        """
        if percent is None:
            self._o2_val.setText("--.--")
            return
        self._o2_val.setText(f"{float(percent):.2f}")

    def set_galvo_power(self, state) -> None:
        """Show CPU-C's galvo power: True, False, or None for not yet known."""
        self._galvo_power = state
        self._refresh_galvo()

    def set_laser_power(self, powered, step=0) -> None:
        """Show the fiber laser's power state and, mid-sequence, which step.

        ``powered`` is True with all three relays closed, False with all three
        open, and None part-way -- which a hand-driven relay can also produce,
        not just a running sequence.
        """
        self._laser_power, self._laser_step = powered, int(step or 0)
        self._refresh_fiber()

    #: What each step of the power-up sequence has just done. Named rather than
    #: numbered because "step 2 of 3" tells an operator nothing about what to
    #: listen for, and these relays are audible -- SRD/HK4100 class, one click
    #: each. Power-down runs the same steps in reverse.
    _FIBER_STEPS = {1: "interlock", 2: "main power", 3: "remote on"}

    def _refresh_fiber(self) -> None:
        powered = getattr(self, "_laser_power", None)
        step = getattr(self, "_laser_step", 0)
        if step:
            what = self._FIBER_STEPS.get(step, "")
            self._fiber_lbl.setText(f"Fiber  {what} …")
            colour = "#B26A00"                 # in motion, neither on nor off
        elif powered is None:
            self._fiber_lbl.setText("Fiber  —")
            colour = TXT3
        elif powered:
            self._fiber_lbl.setText("Fiber  ON")
            colour = "#2E7D32"
        else:
            self._fiber_lbl.setText("Fiber  OFF")
            colour = TXT
        self._fiber_lbl.setStyleSheet(f"color: {colour}; background: transparent;")

    def _refresh_galvo(self) -> None:
        state = getattr(self, "_galvo_power", None)
        if state is None:
            self._galvo_lbl.setText("Galvo  —")
            colour = TXT3
        elif state:
            self._galvo_lbl.setText("Galvo  ON")
            colour = "#2E7D32"
        else:
            self._galvo_lbl.setText("Galvo  OFF")
            colour = TXT
        self._galvo_lbl.setStyleSheet(f"color: {colour}; background: transparent;")

    def set_link(self, kind: str | None, peer: str | None = None) -> None:
        """Show the active transport: "Ethernet", "USB", or None for not connected."""
        self._link_kind = kind
        self._link_peer = peer
        self._refresh_link()

    def _on_link_clicked(self, event) -> None:
        """Ask to switch to the other transport."""
        kind = (getattr(self, "_link_kind", None) or "").lower()
        # From Ethernet (or unknown) the useful move is USB and vice versa. With no
        # link at all, pin Ethernet: that is the one a plugged-in cable would override.
        target = "usb" if kind == "ethernet" else "ethernet"
        self.link_switch_requested.emit(target)

    def _refresh_link(self) -> None:
        kind = getattr(self, "_link_kind", None)
        peer = getattr(self, "_link_peer", None)
        if not kind:
            self._link_lbl.setText("Link  —")
            self._link_lbl.setToolTip("Click to pin the link to Ethernet")
            colour = TXT3
        else:
            self._link_lbl.setText(f"Link  {kind.upper()}")
            # The address goes in the tooltip rather than the label: the column is
            # narrow and "192.168.178.85:8888" would either wrap or elide, and the
            # thing read at a glance is which transport, not which port.
            other = "USB" if kind.lower() == "ethernet" else "Ethernet"
            self._link_lbl.setToolTip(
                f"{peer or ''}\nClick to switch to {other}".strip())
            colour = "#2E7D32" if kind.lower() == "ethernet" else TXT
        self._link_lbl.setStyleSheet(f"color: {colour}; background: transparent;")

    def set_diode_power(self, pct: float) -> None:
        """Show the diode's commanded power."""
        self._diode_lbl.setText(f"{pct:.0f}")

    def set_fiber_power(self, pct: float, gate_open: bool = False) -> None:
        """Show the fiber's setpoint, dimmed while the beam gate is shut.

        The setpoint holds across a rapid, so a bare number would read as a
        live beam in the gaps between marks. Dimming is the honest display:
        the figure is still what the next mark will fire at, it just is not
        firing now.
        """
        self._fiber_pct, self._fiber_gate_open = pct, gate_open
        self._refresh_fiber_power()

    def _refresh_fiber_power(self) -> None:
        self._fiber_pwr_lbl.setText(f"{self._fiber_pct:.0f}")
        self._fiber_pwr_lbl.setStyleSheet(
            f"color: {TXT if self._fiber_gate_open else TXT3}; "
            f"background: transparent;")

    def _metric_row(self, parent_lay, icon_name: str | None, title: str,
                    unit: str | None) -> QLabel:
        """Build a small card showing 'icon  title    <value> unit'. Returns the
        value label. *icon_name* and *unit* may each be None for a read-out
        that has neither."""
        card = QFrame()
        card.setObjectName("metricCard")
        row = QHBoxLayout(card)
        icon_lbl = None
        if icon_name is not None:
            icon_lbl = QLabel()
            icon_lbl.setStyleSheet(TRANSPARENT_NO_BORDER)
            row.addWidget(icon_lbl)
        row.addWidget(lbl(title, sz=10, color=TXT2))
        row.addStretch()
        vcol = QVBoxLayout()
        vcol.setSpacing(0)
        val = lbl("0", sz=14, bold=True, align=Qt.AlignRight | Qt.AlignVCenter)
        vcol.addWidget(val)
        if unit is not None:
            vcol.addWidget(lbl(unit, sz=9, color=TXT3,
                               align=Qt.AlignRight | Qt.AlignVCenter))
        row.addLayout(vcol)
        parent_lay.addWidget(card)
        self._metric_cards.append((card, row, icon_lbl, icon_name))
        return val

    # ── Real-machine wiring ───────────────────────────────────────────────

    # Mobile-app StatusCard colours (App.tsx ~806): the badge shows the raw GRBL
    # status uppercased, coloured green for run / jog / home, amber for hold,
    # red for alarm, grey when offline, and teal for idle / anything else. The
    # label text is always the same dark blue.
    _STATUS_BG = {
        "run": "#6EC98A", "jog": "#6EC98A", "home": "#6EC98A",
        "hold": "#E2C46E",
        "alarm": "#E27E6E",
        "disconnected": "#A0A0A0",
    }
    _STATUS_TEAL = "#6EC9E2"
    _STATUS_TXT = "#3E5E82"

    def wire(self, conn) -> None:
        """Bind to live connection signals."""
        self._conn = conn
        conn.machine_status_changed.connect(self._on_machine_status)
        conn.position_changed.connect(self._update_position)
        conn.feed_rate_changed.connect(lambda v: self._feed_lbl.setText(str(v)))
        conn.diode_power_changed.connect(self.set_diode_power)
        self.set_diode_power(conn.diode_power)
        conn.fiber_power_changed.connect(self.set_fiber_power)
        self.set_fiber_power(*conn.fiber_power)
        conn.galvo_power_changed.connect(self.set_galvo_power)
        self.set_galvo_power(conn.galvo_power)
        conn.laser_power_changed.connect(self.set_laser_power)
        self.set_laser_power(conn.laser_power, conn.laser_sequence)
        conn.galvo_position_changed.connect(self.set_galvo_position)
        self.set_galvo_position(*conn.galvo_position)
        conn.oxygen_changed.connect(self.set_oxygen)
        self.set_oxygen(conn.oxygen_percent)
        # Work-zero an axis (set the job/work coordinate origin) — these are
        # 'set' messages, not commands.
        self._zero_btns["X"].clicked.connect(lambda: conn.set("setJobX", jobX=0.0))
        self._zero_btns["Y"].clicked.connect(lambda: conn.set("setJobY", jobY=0.0))
        self._zero_btns["Z"].clicked.connect(lambda: conn.set("setJobZ", jobZ=0.0))
        self._zero_btns["A"].clicked.connect(lambda: conn.set("setJobA", jobA=0.0))
        self._zero_btns["B"].clicked.connect(lambda: conn.set("setJobB", jobB=0.0))
        # A-axis row and mode chips follow the live machine flags. The signal
        # only carries the flags that changed, so re-read the full accumulated
        # state instead of acting on the delta.
        conn.machine_flags_changed.connect(
            lambda _changed: self._on_flags(conn.flags()))
        conn.transfer_started.connect(self._sync_zero_gates)
        conn.transfer_done.connect(self._sync_zero_gates)
        self._on_flags(conn.flags() or {})

    def set_connected(self, connected: bool) -> None:
        """Show a clear OFFLINE state when no transport is connected."""
        self._connected = connected
        if not connected:
            self.set_status("disconnected")
            self.set_link(None)
        else:
            self._refresh_status_from_state()
        self._sync_zero_gates()

    def _on_machine_status(self, status: str) -> None:
        self._last_status = status
        if self._connected:
            self._refresh_status_from_state()
        self._sync_zero_gates()

    def _refresh_status_from_state(self) -> None:
        # Show the raw machine status verbatim (mobile parity — the badge is the
        # GRBL state itself, not a job-flag-derived label).
        base = str(self._last_status).split(":")[0].strip().lower()
        self.set_status(base or "idle")

    def _on_flags(self, flags: dict) -> None:
        """Follow the job flags."""
        self._job_running = bool(flags.get("jobRunning", self._job_running))
        self._job_paused = bool(flags.get("jobPaused", self._job_paused))
        if self._connected:
            self._refresh_status_from_state()
        self._sync_zero_gates()

    def _sync_zero_gates(self) -> None:
        """Work-zeroing is blocked while a job runs / holds, during homing
        and while a procedure is busy (Android parity, App.tsx ~10438), and
        during a file upload, which takes most of the link."""
        conn = getattr(self, "_conn", None)
        if conn is None:
            return
        base = str(self._last_status).split(":")[0].strip().lower()
        uploading = conn.is_transfer_active
        allowed = (self._connected
                   and not uploading
                   and not conn.flags().get("procedureBusy", False)
                   and base not in ("run", "hold", "home"))
        tip = "Unavailable while a file is uploading" if uploading else ""
        for zb in self._zero_btns.values():
            zb.setEnabled(allowed)
            zb.setToolTip(tip)

    def _update_position(self, pos: dict) -> None:
        # Primary = job (work) position; secondary = machine position.
        self._axis_vals["X"].setText(f"{pos.get('jx', 0.0):.3f}")
        self._axis_vals["Y"].setText(f"{pos.get('jy', 0.0):.3f}")
        self._axis_vals["Z"].setText(f"{pos.get('jz', 0.0):.3f}")
        self._axis_vals["A"].setText(f"{pos.get('ja', 0.0):.3f}")
        self._axis_vals["B"].setText(f"{pos.get('jb', 0.0):.3f}")
        self._axis_mvals["X"].setText(f"{pos.get('mx', 0.0):.3f}")
        self._axis_mvals["Y"].setText(f"{pos.get('my', 0.0):.3f}")
        self._axis_mvals["Z"].setText(f"{pos.get('mz', 0.0):.3f}")
        self._axis_mvals["A"].setText(f"{pos.get('ma', 0.0):.3f}")
        self._axis_mvals["B"].setText(f"{pos.get('mb', 0.0):.3f}")

    def set_status(self, status: str):
        """Show the raw machine status, coloured like the mobile app: green for
        run / jog / home, amber for hold, red for alarm, grey when offline, and
        teal for idle / anything else. The label is the status uppercased."""
        base = str(status).split(":")[0].strip().lower() or "idle"
        self._status_key = base
        bg = self._STATUS_BG.get(base, self._STATUS_TEAL)
        # "home" (GRBL Home state / homing in progress) reads clearer as HOMING.
        label = {"disconnected": "DISCONNECTED",
                 "home": "HOMING"}.get(base, base.upper())
        self.status_frame.setStyleSheet(
            f"background: {bg}; border-radius: {px(10)}px; border: none;")
        self.status_title.setText(label)
        self.status_title.setStyleSheet(
            f"color: {self._STATUS_TXT}; background: transparent;")
