"""
auto_transport.py
Picks the transport to CPU-B: USB serial if it is there, Ethernet if it is not.

Presents exactly the surface SerialWorker presents — the same three signals and
the same public methods — so ConnectionHub holds one object and never branches on
which link is live. CPU-B serves the identical newline-delimited JSON protocol on
both, so neither does anything above this class.

The policy
----------
Serial wins when present. Both workers are given their own discovery loop, but
the serial loop gets SERIAL_HEAD_START_S to itself first; only if it has not
adopted a port by then does the Ethernet attempt begin. That makes "serial if it
is connected, otherwise Ethernet" deterministic without the two racing.

Once a transport is adopted it is kept for the whole session. A link that comes up
later does NOT take over: switching transports under a running job would change
which socket the firmware is answering on mid-stream, and the gain — a slightly
preferable cable — is not worth that. The policy re-runs only when the active link
drops, which is also when the firmware's own client watchdog has already acted.
"""

import os
import threading

from PySide6.QtCore import QObject, Signal

from app_config import SerialConfig
from serial_worker import SerialWorker
from tcp_worker import TcpConfig, TcpWorker

#: How long serial discovery runs alone before Ethernet is attempted. One serial
#: probe pass over a couple of ports takes well under a second at the configured
#: 0.25 s probe timeout, so this is enough for a plugged-in board to win.
SERIAL_HEAD_START_S = 2.0

#: Transport preference. "auto" is the policy described above. "ethernet" and "usb"
#: pin the link to one transport and do not start the other hunting at all.
#:
#: Pinning exists because "serial wins when present" and "I want to test Ethernet" are
#: in direct conflict whenever a USB cable is plugged in for debugging. Without this the
#: only way to choose Ethernet is to unplug the cable, which also removes the USB console
#: that is how CPU-B is diagnosed when something goes wrong on the network.
PREFER_AUTO = "auto"
PREFER_USB = "usb"
PREFER_ETHERNET = "ethernet"
TRANSPORT_ENV_VAR = "METALPRINTER_TRANSPORT"


def _preference_from_env() -> str:
    """Read METALPRINTER_TRANSPORT; anything unrecognised means "auto"."""
    value = (os.environ.get(TRANSPORT_ENV_VAR) or "").strip().lower()
    return value if value in (PREFER_USB, PREFER_ETHERNET) else PREFER_AUTO


class AutoTransport(QObject):
    line_received      = Signal(str)        # one stripped UTF-8 line from the device
    connection_changed = Signal(bool, str)  # (connected, status_message)
    probe_status       = Signal(str)        # informational messages during discovery

    def __init__(self, serial_config: SerialConfig | None = None,
                 tcp_config: TcpConfig | None = None,
                 prefer: str | None = None) -> None:
        super().__init__()

        self._prefer = prefer or _preference_from_env()

        self._serial = SerialWorker(serial_config or SerialConfig())
        self._tcp = TcpWorker(tcp_config or TcpConfig())

        self._active: QObject | None = None
        self._lock = threading.Lock()
        self._stopped = False
        self._ethernet_timer: threading.Timer | None = None

        for worker, label in ((self._serial, "USB"), (self._tcp, "Ethernet")):
            worker.line_received.connect(self._make_line_handler(worker))
            worker.connection_changed.connect(self._make_state_handler(worker, label))
            worker.probe_status.connect(self._make_probe_handler(label))

    # ── Public API: the SerialWorker surface ──────────────────────────────

    @property
    def is_connected(self) -> bool:
        active = self._active
        return bool(active is not None and active.is_connected)

    @property
    def port(self) -> str | None:
        """The serial device path, and ONLY that.

        release_serial() hands this to the 1200 baud UF2 reboot touch, which is a
        serial operation with no network equivalent. Returning the Ethernet peer
        here would hand the toucher a 'host:port' string to open as a device. So
        on Ethernet this is None, which that path already treats as "no port"."""
        if self._active is self._serial:
            return self._serial.port
        return None

    @property
    def peer(self) -> str | None:
        """Human-readable identity of the active link, whichever it is."""
        active = self._active
        return active.port if active is not None else None

    @property
    def is_serial(self) -> bool:
        return self._active is self._serial

    @property
    def is_ethernet(self) -> bool:
        return self._active is self._tcp

    def start_auto_connect(self) -> None:
        with self._lock:
            self._stopped = False
            self._cancel_ethernet_timer_locked()
        self._begin_hunt()

    @property
    def preference(self) -> str:
        """Which transport the next connect will use: auto, usb or ethernet."""
        return self._prefer

    def set_preference(self, prefer: str) -> None:
        """Pin the link to a transport (or back to "auto") and reconnect now.

        This drops the current link deliberately. There is no way to move a live
        session from one socket to another -- the firmware is answering on whichever
        one asked -- so switching means disconnect, re-hunt, reconnect. Not something
        to do mid-job, which is why it is an explicit action and never automatic.
        """
        prefer = (prefer or "").strip().lower()
        if prefer not in (PREFER_AUTO, PREFER_USB, PREFER_ETHERNET):
            return

        with self._lock:
            if prefer == self._prefer:
                return
            self._prefer = prefer
            self._stopped = True
            self._cancel_ethernet_timer_locked()

        # Stop both, whichever is live, so neither keeps the port or the socket.
        self._serial.disconnect()
        self._tcp.disconnect()

        with self._lock:
            self._active = None
            self._stopped = False

        self.probe_status.emit(f"Switching link to {prefer}…")
        self._begin_hunt()

    def _begin_hunt(self) -> None:
        """Start whichever discovery loops the preference allows."""
        prefer = self._prefer
        if prefer == PREFER_ETHERNET:
            # No serial loop at all: with a cable plugged in it would win the race.
            self._tcp.start_auto_connect()
            return
        self._serial.start_auto_connect()
        if prefer == PREFER_USB:
            return
        self._arm_ethernet_attempt()

    def disconnect(self) -> None:
        with self._lock:
            self._stopped = True
            self._active = None
            self._cancel_ethernet_timer_locked()
        self._serial.disconnect()
        self._tcp.disconnect()

    def send(self, data: str) -> None:
        active = self._active
        if active is not None:
            active.send(data)

    def send_priority(self, data: str) -> None:
        active = self._active
        if active is not None:
            active.send_priority(data)

    def send_bytes(self, data: bytes) -> None:
        active = self._active
        if active is not None:
            active.send_bytes(data)

    def send_bytes_priority(self, data: bytes) -> None:
        active = self._active
        if active is not None:
            active.send_bytes_priority(data)

    # ── Policy ────────────────────────────────────────────────────────────

    def _arm_ethernet_attempt(self) -> None:
        """Start Ethernet discovery once serial has had its head start."""
        with self._lock:
            if self._stopped or self._active is not None:
                return
            self._cancel_ethernet_timer_locked()
            timer = threading.Timer(SERIAL_HEAD_START_S, self._start_ethernet_if_idle)
            timer.daemon = True
            self._ethernet_timer = timer
        timer.start()

    def _cancel_ethernet_timer_locked(self) -> None:
        if self._ethernet_timer is not None:
            self._ethernet_timer.cancel()
            self._ethernet_timer = None

    def _start_ethernet_if_idle(self) -> None:
        with self._lock:
            if self._stopped or self._active is not None:
                return
            self._ethernet_timer = None
        self.probe_status.emit(
            "No USB serial device found — trying Ethernet.")
        self._tcp.start_auto_connect()

    # ── Fan-in from the two workers ───────────────────────────────────────

    def _make_line_handler(self, worker):
        def handler(line: str) -> None:
            # A line from the loser cannot be a reply to anything this app sent.
            if worker is self._active:
                self.line_received.emit(line)
        return handler

    def _make_probe_handler(self, label: str):
        def handler(msg: str) -> None:
            self.probe_status.emit(f"[{label}] {msg}")
        return handler

    def _make_state_handler(self, worker, label: str):
        def handler(connected: bool, msg: str) -> None:
            if connected:
                self._on_worker_connected(worker, label, msg)
            else:
                self._on_worker_disconnected(worker, msg)
        return handler

    def _on_worker_connected(self, worker, label: str, msg: str) -> None:
        with self._lock:
            if self._stopped:
                return
            if self._active is not None and self._active is not worker:
                # Adopted already. Park the latecomer rather than switching under
                # a possibly running job; see the module docstring.
                loser = worker
            else:
                self._active = worker
                self._cancel_ethernet_timer_locked()
                loser = self._serial if worker is self._tcp else self._tcp
        if loser is worker:
            self.probe_status.emit(
                f"[{label}] also available, keeping the current link")
            worker.disconnect()
            return
        # Stop the other one hunting so it cannot grab the port or the socket.
        loser.disconnect()
        self.connection_changed.emit(True, msg)

    def _on_worker_disconnected(self, worker, msg: str) -> None:
        with self._lock:
            if worker is not self._active:
                # A parked or never-adopted worker reporting its own shutdown.
                return
            self._active = None
            restart = not self._stopped
        self.connection_changed.emit(False, msg)
        if restart:
            # Same preference as the first connect -- otherwise a pinned Ethernet
            # session would quietly come back on USB after a blip, which is exactly
            # the silent fallback the pin exists to prevent.
            self._begin_hunt()
