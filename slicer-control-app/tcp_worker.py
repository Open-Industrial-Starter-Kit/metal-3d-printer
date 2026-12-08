"""
tcp_worker.py
TCP transport to CPU-B's network control API, with UDP broadcast discovery.

A drop-in peer of SerialWorker: same three signals, same public methods, same
newline-delimited JSON on the wire. CPU-B serves the identical protocol on USB
and on TCP and picks the transport per reply from its own currentInputSource, so
nothing above this class needs to know which one it is talking to.

On start_auto_connect() a background thread broadcasts a serialPing to
DISCOVERY_UDP_PORT, adopts the first reply stamped "from":"cpub", and opens a TCP
connection to the advertised address and port. A manual address (settings, or the
METALPRINTER_HOST environment variable) short-circuits discovery. If the
connection drops unexpectedly the discovery loop restarts, exactly as the serial
worker's does.

Thread safety: all public signals are delivered on the Qt event-loop thread via
Qt's queued connection mechanism.
"""

import json
import os
import socket
import threading
import time

from PySide6.QtCore import QObject, Signal

# Must match CPU-B's Config.h: NETWORK_API_TCP_PORT / NETWORK_DISCOVERY_UDP_PORT.
API_TCP_PORT = 8888
DISCOVERY_UDP_PORT = 8889

# The firmware only looks for "serialPing" anywhere in the datagram, and it is the
# same message the serial probe sends down every port — one discovery message
# covers both transports.
DISCOVERY_PROBE = b'{"type":"serialPing"}'

#: Override discovery with a fixed address, e.g. METALPRINTER_HOST=192.168.1.50
HOST_ENV_VAR = "METALPRINTER_HOST"


class TcpConfig:
    """Mirrors SerialConfig's role for the network transport."""

    def __init__(self, host: str | None = None, port: int = API_TCP_PORT,
                 discovery_port: int = DISCOVERY_UDP_PORT,
                 broadcast_address: str = "255.255.255.255",
                 discovery_timeout_s: float = 1.0,
                 connect_timeout_s: float = 2.0,
                 retry_interval_s: float = 1.0,
                 write_timeout_s: float = 2.0) -> None:
        self.host = host or os.environ.get(HOST_ENV_VAR) or None
        self.port = port
        self.discovery_port = discovery_port
        # Configurable because 255.255.255.255 is not always the right question:
        # some stacks drop it, and a machine on a known subnet can be probed with
        # that subnet's directed broadcast instead.
        self.broadcast_address = broadcast_address
        self.discovery_timeout_s = discovery_timeout_s
        self.connect_timeout_s = connect_timeout_s
        self.retry_interval_s = retry_interval_s
        self.write_timeout_s = write_timeout_s


class TcpWorker(QObject):
    line_received      = Signal(str)        # one stripped UTF-8 line from the device
    connection_changed = Signal(bool, str)  # (connected, status_message)
    probe_status       = Signal(str)        # informational messages during discovery

    def __init__(self, config: TcpConfig | None = None) -> None:
        super().__init__()
        self._config = config or TcpConfig()
        self._sock: socket.socket | None = None
        self._rx = b""                        # partial line carried between reads
        self._running = False
        self._stop_evt = threading.Event()    # set only on explicit disconnect()
        self._write_lock = threading.Lock()
        self._peer: str | None = None

    # ── Public API ────────────────────────────────────────────────────────

    @property
    def is_connected(self) -> bool:
        return self._sock is not None

    @property
    def port(self) -> str | None:
        """'host:port' of the adopted machine, or None when not connected.

        Deliberately NOT a serial device path. The one caller that needs a real
        device — the 1200 baud UF2 reboot touch — cannot work over TCP at all, so
        the transport facade returns None for it rather than something that looks
        like a port and is not."""
        return self._peer

    def start_auto_connect(self) -> None:
        """Begin continuous discovery + connection in a daemon thread."""
        self._stop_evt.clear()
        threading.Thread(target=self._auto_connect_loop, daemon=True).start()

    def disconnect(self) -> None:
        """User-initiated disconnect; suppresses automatic reconnection."""
        self._stop_evt.set()
        self._running = False
        self._close_socket()
        self.connection_changed.emit(False, "Disconnected")

    def send(self, data: str) -> None:
        """Send a raw string; CRLF is appended automatically."""
        if self.is_connected:
            self._write((data + "\r\n").encode("utf-8"))

    def send_priority(self, data: str) -> None:
        """Same as send() over TCP.

        The serial worker discards buffered output first, because a stalled UART
        can hold a queue of stale polls ahead of a motion command. TCP has no
        host-side queue to flush — TCP_NODELAY is set on both ends, so a small
        write goes out on the next segment — and discarding would mean breaking
        the stream mid-object, which the firmware's line parser cannot recover
        from. So priority is a no-op distinction here, by design."""
        if self.is_connected:
            self._write((data + "\r\n").encode("utf-8"))

    def send_bytes(self, data: bytes) -> None:
        """Send raw bytes as-is (no framing added)."""
        if self.is_connected:
            self._write(data)

    def send_bytes_priority(self, data: bytes) -> None:
        """Send raw bytes as-is; see send_priority() on why this is not special."""
        if self.is_connected:
            self._write(data)

    # ── Internals ─────────────────────────────────────────────────────────

    def _write(self, data: bytes) -> None:
        with self._write_lock:
            sock = self._sock
            if sock is None:
                return
            try:
                sock.sendall(data)
            except OSError as exc:
                self.connection_changed.emit(False, f"Write error: {exc}")
                self._drop_connection()

    def _close_socket(self) -> None:
        sock, self._sock = self._sock, None
        self._rx = b""
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _drop_connection(self) -> None:
        """Close a wedged socket. The read loop exits on its own and, since this
        is not a user disconnect, the auto-connect loop restarts."""
        self._close_socket()

    def _discover(self) -> tuple[str, int] | None:
        """Broadcast a serialPing and return the first CPU-B that answers.

        The reply is accepted on the same discriminator the serial probe uses —
        a 'result' key and "from" in (None, "cpub") — so CPU-C, which stamps all
        of its replies "from":"cpuc", can never be adopted by mistake."""
        try:
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        except OSError as exc:
            self.probe_status.emit(f"  cannot open UDP socket – {exc}")
            return None
        with udp:
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            udp.settimeout(self._config.discovery_timeout_s)
            try:
                udp.sendto(DISCOVERY_PROBE,
                           (self._config.broadcast_address,
                            self._config.discovery_port))
            except OSError as exc:
                self.probe_status.emit(f"  broadcast failed – {exc}")
                return None

            deadline = time.monotonic() + self._config.discovery_timeout_s
            while time.monotonic() < deadline:
                try:
                    payload, addr = udp.recvfrom(512)
                except socket.timeout:
                    break
                except OSError:
                    break
                try:
                    parsed = json.loads(payload.decode(errors="replace").strip())
                except (json.JSONDecodeError, ValueError):
                    continue
                if "result" not in parsed:
                    continue
                if parsed.get("from") not in (None, "cpub"):
                    continue
                # Trust the sender's address over the one it reports: behind a
                # second interface the advertised address can be the one we
                # cannot reach, while the datagram demonstrably arrived from
                # somewhere routable.
                host = addr[0]
                tcp_port = int(parsed.get("tcpPort") or self._config.port)
                self.probe_status.emit(f"  found CPU-B at {host}:{tcp_port}")
                return host, tcp_port
        return None

    def _connect(self, host: str, tcp_port: int) -> bool:
        try:
            sock = socket.create_connection((host, tcp_port),
                                            timeout=self._config.connect_timeout_s)
        except OSError as exc:
            self.probe_status.emit(f"  {host}:{tcp_port}: cannot connect – {exc}")
            return False

        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # Keepalive is a backstop only. The real dead-peer guard is CPU-B's own
        # client watchdog: any byte from any transport refreshes it, and 10 s of
        # silence pauses a running job through grblHAL's safety door. The app's
        # status poll is what keeps it fed.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        sock.settimeout(None)

        # The firmware refuses a second client with an explicit error rather than
        # closing silently, so a refusal is a readable line, not a dead socket.
        sock.settimeout(self._config.discovery_timeout_s)
        try:
            peeked = sock.recv(256)
        except (socket.timeout, OSError):
            peeked = b""
        sock.settimeout(None)

        if peeked and b"networkClientAlreadyConnected" in peeked:
            self.probe_status.emit(
                f"  {host}:{tcp_port}: refused, another client already connected")
            try:
                sock.close()
            except OSError:
                pass
            return False

        self._sock = sock
        self._peer = f"{host}:{tcp_port}"
        self._rx = peeked
        self._running = True
        threading.Thread(target=self._read_loop, daemon=True).start()
        self.connection_changed.emit(True, f"Connected to {self._peer} over Ethernet")
        # Anything that arrived with the handshake is still a protocol line.
        self._drain_rx()
        return True

    def _auto_connect_loop(self) -> None:
        while not self._stop_evt.is_set():
            if self._config.host:
                self.probe_status.emit(
                    f"Connecting to {self._config.host}:{self._config.port}…")
                if self._connect(self._config.host, self._config.port):
                    return
            else:
                self.probe_status.emit(
                    f"Broadcasting for the machine on "
                    f"{self._config.broadcast_address}:{self._config.discovery_port}…")
                found = self._discover()
                if found and self._connect(*found):
                    return
                if not found:
                    self.probe_status.emit("No machine answered the broadcast.")
            self._stop_evt.wait(self._config.retry_interval_s)

    def _drain_rx(self) -> None:
        while b"\n" in self._rx:
            raw, self._rx = self._rx.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if line:
                self.line_received.emit(line)

    def _read_loop(self) -> None:
        while self._running and self._sock is not None:
            try:
                chunk = self._sock.recv(4096)
            except OSError:
                break
            if not chunk:
                break          # orderly close by the firmware
            self._rx += chunk
            self._drain_rx()
        if self._running:
            # Unexpected loss – restart discovery
            self._running = False
            self._close_socket()
            self.connection_changed.emit(False, "Connection lost – reconnecting…")
            if not self._stop_evt.is_set():
                threading.Thread(target=self._auto_connect_loop, daemon=True).start()
