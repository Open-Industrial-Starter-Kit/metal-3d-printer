"""
connection.py
Central communication hub for the Piccola CNC desktop app.

Owns AutoTransport — which is USB serial when a board is plugged in and
Ethernet when one is not — and translates raw JSON lines from either transport
into typed Qt signals that individual UI panels can connect to. CPU-B serves the
same newline-delimited JSON protocol on both, so nothing below this line cares
which is live. Background polling (status, positions, file list) is also managed
here.

All signals are delivered on the Qt main thread (auto-queued).
"""

import hashlib
import json
import os
import re
import shutil
import socket
import threading
import datetime
import time
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from app_config import SerialConfig
from auto_transport import AutoTransport

# After the last upload chunk the firmware copies the temporary file to its
# final name and hashes it (finalizeTransferredFile) in one blocking loop, and
# only then acks the chunk. It reads nothing from USB meanwhile — a
# 9 MB file takes long enough that resuming the poll after the usual 5 s chunk
# wait filled the serial buffer and the write timeouts dropped the link. So the
# last chunk gets this much longer wait, with the link kept quiet throughout.
TRANSFER_FINALIZE_TIMEOUT_S = 300.0

# A bare {"result":"failure","error":"fileNotFound"/"noFileOpened"} is the
# firmware's normal answer to the openedGcodeFileName / jobProgress polls while
# no file is open (firmware README §7.12 / §7.13) — an expected polling miss,
# not an error. It is kept out of the raw log unless a user-initiated request
# (send()/send_raw()) is still awaiting its reply, in which case the miss is
# genuinely that request's answer and is shown. 1:1 with the Android app's
# pendingConsoleRequests / isExpectedPollingMiss gate (App.tsx ~9775). Pending
# requests older than this window stop shielding misses — their reply was
# consumed by a typed handler (or never came).
USER_REQ_REPLY_WINDOW_S = 3.0

# Firmware error → (title, message) popup shown to the user when a move/jog is
# refused (mobile-app parity, App.tsx ~9491). Throttled per-error in _route.
_MOTION_ERROR_NOTICES = {
    # Not a motion rejection, but it belongs in the same throttled-popup
    # channel: the job is over and the operator has to be told, because the
    # bed now holds a part that is missing some of a layer.
    #
    # CPU-C refuses a G-code line and ends the scan with scanError; CPU-B stops
    # the job and pushes jobAborted. The cause is almost always an S word on the
    # old 0-1000 scale in a file that predates the change to 0-100, which is why
    # the message says so -- without that hint the only clue is a byteOffset in
    # a CPU-C line scrolling past in the log.
    "scanError": (
        "Scan Refused - Job Stopped",
        "CPU-C refused a line in the galvo program, so the job was stopped "
        "and the laser gated off. The usual cause is a laser power (S) word "
        "outside 0-100: files written before the S scale changed use 0-1000, "
        "so their S values need dividing by ten. The CPU-C log line gives the "
        "byte offset of the line that was refused."),
    "softLimitExceeded": (
        "Soft Limit Triggered",
        "Soft limit has been triggered, the move has not been sent."),
    # The same soft limit, reported the GRBL way rather than as a JSON refusal:
    # keys of our own, set by _note_grbl_limit from the raw line. ALARM:2 is
    # GRBL/grblHAL's soft-limit alarm -- the motion was cut short and the
    # machine is now locked in Alarm. error:15 is the jog form: the target was
    # past travel, so nothing moved.
    "grblSoftLimitAlarm": (
        "Soft Limit Triggered",
        "The machine stopped because a move would have gone past its travel "
        "limits (soft limit). It is now in alarm. Check the work zero and that "
        "the job fits inside the machine, then unlock it before continuing."),
    "grblJogTravelExceeded": (
        "Soft Limit Triggered",
        "That move would have gone past the machine's travel limits (soft "
        "limit), so it was not run. Check the work zero and that the job fits "
        "inside the machine."),
    # A macro (Frame, Go to XY0, …) whose move the firmware's own soft-limit
    # check blocked. Reported only as raw "CPUB: Soft-limit blocked command:
    # …" / "Macro aborted by soft limits …" lines, with the machine left Idle --
    # no alarm, no JSON error. _note_grbl_limit builds the message with the
    # blocked position; this is its wording when the line carries none.
    "macroSoftLimitBlocked": (
        "Outside Machine Travel",
        "The move was not run: it would have gone past the machine's travel "
        "limits (soft limits). When framing, this means the job does not fit "
        "where the work zero is set — move the work zero, or the part, so the "
        "whole job lies inside the machine's travel."),
    "notHomed": (
        "Homing Required",
        "Please home the machine before jogging."),
    # The four ways startJob can be refused. Without these the firmware says no
    # and the app says nothing at all, so Start looks like a dead button.
    #
    # macroRunning is the awkward one: it does not mean a macro in any sense the
    # operator would recognise. Any command sent while CPU-B is still waiting for
    # GRBL's "ok" is queued and sets that flag until it drains, so a Start landing
    # just after something else loses the race for well under a second.
    "macroRunning": (
        "Machine Busy",
        "The machine is still finishing the last command, so the job was not "
        "started. Try Start again in a moment."),
    "jobAlreadyRunning": (
        "Job Already Running",
        "A job is already running or paused. Stop it before starting another."),
    "noFileOpened": (
        "No File Open",
        "No file is open on the machine. Open one from the Files page first — "
        "selecting a row is what opens it."),
    "fileTransferInProgress": (
        "Upload In Progress",
        "A file is still being uploaded to the machine. Wait for it to finish "
        "before starting a job."),
}

# Firmware upload rejection → (title, message) popup. The firmware names the
# cause on every failed upload (README 5.12 for the start, section 8 for the
# chunk stream), and the causes are not interchangeable: a job that does not
# fit the work area is the operator's problem, an SD write failure is the
# machine's. Without this the app showed neither — see _fail_transfer.
#
# Every one of these leaves nothing saved on the machine (the firmware removes
# the temporary file), which _transfer_error_notice appends to each message.
_TRANSFER_ERROR_NOTICES = {
    # fileDimensionsExceeded is built per-axis below, from the measurements the
    # firmware sends with it; this is its fallback wording.
    "fileDimensionsExceeded": (
        "Job Too Large",
        "The toolpath does not fit the machine's work area."),
    "fileWriteFailed": (
        "Storage Write Failed",
        "The machine could not write the file to its SD card. That usually "
        "means the card is full or failing."),
    "fileReadFailed": (
        "Upload Failed",
        "The machine could not read back the uploaded data while saving it."),
    "fileCreationFailed": (
        "Upload Failed",
        "The machine could not create the file on its SD card."),
    "fileHashFailed": (
        "Upload Failed",
        "The machine could not compute the file's checksum."),
    "fileFinalizeFailed": (
        "Upload Failed",
        "The machine could not finish saving the file."),
    "fileTransferNotStarted": (
        "Upload Failed",
        "The machine was not expecting file data — the upload had already "
        "been cancelled or had timed out."),
    "fileTransferTimeout": (
        "Upload Timed Out",
        "The machine stopped receiving data and cancelled the upload."),
    "fileAlreadyExists": (
        "File Already Exists",
        "A file with this name is already on the machine. Delete it there "
        "first, or upload this one under a different name."),
    "jobAlreadyRunning": (
        "Job Running",
        "A job is running or paused on the machine. Stop it before uploading."),
    "missingJsonKey": (
        "Upload Refused",
        "The machine refused the upload request. Another transfer may still "
        "be finishing — wait a moment and try again."),
}

#: Axis label → (measured key, limit key) in a fileDimensionsExceeded payload.
#: The firmware maps SIZEX/SIZEY/SIZEZ onto width/depth/height and sends the XY
#: limit twice, once per axis, so each can be compared field by field.
_FILE_DIM_AXES = (("X", "fileWidth", "maxFileWidth"),
                  ("Y", "fileDepth", "maxFileDepth"),
                  ("Z", "fileHeight", "maxFileHeight"))


def _transfer_error_notice(err: str, payload: dict) -> tuple[str, str]:
    """(title, message) for a firmware upload rejection.

    fileDimensionsExceeded carries the measured job size and the per-axis
    limit, so it is worth spelling out which axis overruns and by how much —
    "Job Too Large" on its own leaves the operator to guess whether to rotate
    the part, re-origin it, or give up on it."""
    title, message = _TRANSFER_ERROR_NOTICES.get(
        err, ("Upload Failed", f"The machine rejected the upload ({err})."))

    if err == "fileDimensionsExceeded":
        over = []
        for axis, got_key, max_key in _FILE_DIM_AXES:
            got, lim = payload.get(got_key), payload.get(max_key)
            if (isinstance(got, (int, float)) and isinstance(lim, (int, float))
                    and got > lim):
                over.append(f"{axis} is {got:g} mm, the machine allows {lim:g} mm")
        if over:
            # One line per offending axis, no bullet glyph: InfoDialog centres
            # its message label, and centred bullets read as debris.
            message = ("The toolpath does not fit the machine's work area:\n"
                       + "\n".join(over))
    elif err == "fileTransferTimeout":
        left = payload.get("linesRemaining")
        if isinstance(left, int) and left > 0:
            message += f" It was still waiting for {left} more lines."

    return title, message + "\n\nNothing was saved on the machine."


#: Which way an axis moving in + goes, in the operator's words, for the
#: end-of-travel notice: (towards +, towards -).
_AXIS_WAYS = {"X": ("right", "left"), "Y": ("back", "forward"),
              "Z": ("higher", "lower"), "A": ("further forward", "further back")}


def _macro_soft_limit_notice(command: str,
                             current: dict | None = None,
                             job_running: bool = False) -> tuple[str, str]:
    """(title, message) for a macro move the firmware's soft-limit check blocked.

    *command* is the G-code line the firmware quoted (``G1 F1200 X-69.569
    Y-61.715``). Its axis words are the position the move was heading for, in
    work coordinates, and naming it tells the operator which corner of the job
    is outside -- the reason the notice exists. Without axis words the generic
    wording is used.
    """
    title, message = _MOTION_ERROR_NOTICES["macroSoftLimitBlocked"]
    axes = re.findall(r"\b([XYZA])\s*(-?\d+(?:\.\d+)?)", command.upper())
    if not axes:
        return title, message
    where = ", ".join(f"{a} {float(v):g}" for a, v in axes)

    # One axis means a manual move -- a jog step, the Z buttons, a
    # single-axis macro -- that ran into the end of that axis's travel. That
    # is the machine protecting itself, not a job that does not fit, so it
    # says which way the axis is stuck instead of talking about framing.
    # (Seen: Z up from the top of travel, blocked "at Z 0.1", and the popup
    # told the operator to move the work zero.)
    if len(axes) == 1:
        axis, target = axes[0][0], float(axes[0][1])
        now = (current or {}).get("j" + axis.lower())
        up_way, down_way = _AXIS_WAYS.get(axis, ("further", "further"))
        if now is None or abs(target - now) < 1e-9:
            way, other = "further", "the other way"
        elif target > now:
            way, other = up_way, down_way
        else:
            way, other = down_way, up_way
        end = ("top of its travel" if axis == "Z" and way == "higher"
               else "end of its travel")
        if job_running:
            # Mid-job it is not "nothing wrong": the program asked for a move
            # the zero it was started from cannot reach, and the job stopped.
            fix = ("set the Z zero lower so the job's highest move fits"
                   if axis == "Z" and way == "higher" else
                   f"move the {axis} zero so the whole job fits")
            return "Job Outside Travel", (
                f"The job needed {axis} at {target:g}, but {axis} cannot go "
                f"{way} from the current zero — it is at the {end}. The move "
                f"was not run.\n\n"
                f"Before running it again, {fix}.")
        return "End of Travel", (
            f"{axis} cannot go {way}: it is already at the {end}, so the move "
            f"to {axis} {target:g} was not run.\n\n"
            f"Nothing is wrong — the machine stops itself here. "
            f"Move {axis} {other} instead.")

    return title, (
        "The move was not run: it would have gone past the machine's travel "
        f"limits (soft limits) at {where} (work coordinates). The machine "
        "stopped before that move.\n\nWhen framing, this means the job does "
        "not fit where the work zero is set — move the work zero, or the "
        "part, so the whole job lies inside the machine's travel.")


def _is_unsolicited_grbl_push(line: str) -> bool:
    """True for raw GRBL/grblHAL lines the controller emits on its own — not as a
    reply to a request the app sent: alarms (``ALARM:1``), status reports
    (``<Idle|...>``), bracketed feedback (``[MSG:...]``, ``[GC:...]``) and the
    startup/reset banner (``GrblHAL ...``). These must NOT be paired with the
    oldest pending user request in the console, otherwise an async event looks
    like the reply to whatever the user last clicked (e.g. an ALARM appearing to
    answer a feed-override click). ``ok`` / ``error:N`` are genuine replies to a
    sent G-code line and are intentionally excluded here so they still pair."""
    if not line:
        return False
    up = line.upper()
    return (up.startswith("ALARM:")
            or (line.startswith("<") and line.endswith(">"))    # status report
            or (line.startswith("[") and line.endswith("]"))    # [MSG:..]/[GC:..]
            or up.startswith("GRBL"))                            # reset banner


#: A stock GRBL setting line, as printed by `$$` (``$100=800.000``).
_GRBL_SETTING_RE = re.compile(r"^\$(\d+)=(-?\d+(?:\.\d*)?)$")


# The firmware sends at most 8192 bytes per reply and cuts off whatever is
# left, so once the SD card holds about 47 files the `fileList` reply arrives
# truncated mid-entry and is not valid JSON. Dropping it left the file
# manager empty -- all files "gone", new uploads never listed. Instead the
# complete entries are kept, plus the name (and any whole fields) of the entry
# that was cut, and the list is flagged as truncated so the page can say so.
_FILE_LIST_PREFIX_RE = re.compile(
    r'^\s*\{\s*"result"\s*:\s*"success"\s*,\s*"(?:gcodeF|f)ileList"\s*:\s*\[')
_PARTIAL_FIELD_RE = re.compile(
    r'"(\w+)"\s*:\s*("(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?)(?=\s*[,}])')


def _salvage_file_list(line: str) -> dict | None:
    """Recover a truncated ``fileList`` reply, or None if *line* is not one."""
    m = _FILE_LIST_PREFIX_RE.match(line)
    if not m:
        return None
    dec = json.JSONDecoder()
    files: list = []
    pos = m.end()
    while True:
        while pos < len(line) and line[pos] in " \t,":
            pos += 1
        if pos >= len(line) or line[pos] != "{":
            break
        try:
            entry, end = dec.raw_decode(line, pos)
        except json.JSONDecodeError:
            # The entry the firmware cut off: keep the fields that arrived whole.
            entry = {}
            for k, v in _PARTIAL_FIELD_RE.findall(line[pos:]):
                try:
                    entry[k] = json.loads(v)
                except json.JSONDecodeError:
                    pass
            if isinstance(entry.get("fileName"), str) and entry["fileName"]:
                files.append(entry)
            break
        if isinstance(entry, dict):
            files.append(entry)
        pos = end
    return {"result": "success", "fileList": files, "_truncated": True}


# Local cache of G-code files (uploaded or downloaded) used by Live Preview.
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".piccola-cnc", "gcode-cache")


#: Extensions treated as machine-bound G-code text for line-ending repair.
#: Mirrors ui/pages/cam.py's _GCODE_EXT; anything else (a Kiri .zip export, an
#: SVG preview, a .ply cloud) is left byte-for-byte alone.
_TEXT_GCODE_EXT = {".nc", ".gcode", ".ngc", ".tap", ".cnc", ".txt"}


def normalize_crlf(path: str) -> bool:
    """Rewrite *path* with CRLF line endings. True if it changed.

    Controllers are not all equal about this: some senders and controllers
    refuse a program whose lines end in a bare LF and want CRLF, which is what
    the G-code convention has always been. The tools disagree with each other —
    Kiri:Moto already joins its output with `\r\n` (measured: its exports are
    100% CRLF), EasyTrace writes bare LF (measured: 889 LF, 0 CRLF in a PCB
    isolation export) — so this normalises whatever leaves the app rather than
    trusting the tool that produced it.

    Only files whose extension is in _TEXT_GCODE_EXT and whose bytes decode as
    UTF-8 are touched, so a binary download can never be corrupted by it. The
    file is rewritten only when it actually differs, which keeps it a no-op
    (and leaves the mtime alone) for a tool that was already correct.

    The two-step replace normalises mixed input as well, and is idempotent:
    CRLF is collapsed to LF first, so an already-converted line cannot become
    CR CR LF on a second pass.
    """
    if os.path.splitext(path)[1].lower() not in _TEXT_GCODE_EXT:
        return False
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False                      # not text — leave it alone
    fixed = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if fixed == data:
        return False
    try:
        with open(path, "wb") as fh:
            fh.write(fixed)
    except OSError:
        return False
    return True


def _local_ip() -> str:
    """Best-effort probe to find this host's LAN IPv4 address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""

# ── Keys served silently (not forwarded to the raw log) ──────────────────────
_SILENT_KEYS = frozenset({
    "machineStatus",
    "machinePositionX", "machinePositionY", "machinePositionZ",
    "jobPositionX",     "jobPositionY",     "jobPositionZ",
    "currentFeedRate",  "feedRateOverride", "currentSpindleRPM",
    "gcodeFileList", "fileList",
    "openedFileName", "openedGcodeFileName",
    "cpuaPassthroughStatus",
    "esp32PassthroughStatus",
    "currentFileLine", "totalFileLines", "jobProgress",
    "estimatedRemainingSeconds",
    "dryRunEnabled", "procedureBusy",
    "machineName", "firmwareVersion", "deviceId",
    "powerOnHours", "runHours", "jobCount",
    "openedGcodeFileTotalLines", "fcl", "eof", "probeHeight",
    "jobHistory",
})

# ── Which reply answers which request ────────────────────────────────────────
#
# _SILENT_KEYS keeps the 500 ms poll out of the raw log. It did so by KEY, which
# also hid the answer to the same getter typed by hand in the console: ask for
# a settings getter and the reply arrives, updates the machine info,
# and is dropped without a line — indistinguishable from the machine never
# answering at all.
#
# A user-typed request is already tracked (see USER_REQ_REPLY_WINDOW_S), so the
# reply to one can be shown. What stops that being enough on its own is the
# poll: it sends half a dozen gets per cycle, and any of their replies would
# otherwise arrive while the typed request is pending and claim it — the typed
# request's own answer would then find nothing pending and be dropped again,
# some of the time, which is the worst of both.
#
# So a reply has to be recognised before it may claim a request: these are the
# keys that identify each answer. Only getters whose replies carry silent keys
# need an entry — everything else is logged anyway.
_REPLY_KEYS = {
    # polled constantly (see _poll) — these are the ones that must never steal
    "status": {"machineStatus"},
    "positions": {"machinePositionX", "machinePositionY", "machinePositionZ",
                  "jobPositionX", "jobPositionY", "jobPositionZ"},
    "currentFeedRate": {"currentFeedRate"},
    # grbl's spindle report, which on this machine is the DIODE laser's
    # power. $30=100 makes the S word a percentage, so the number needs no
    # rescaling here -- see the dispatch below.
    "currentSpindleRPM": {"currentSpindleRPM"},
    "getFeedRateOverride": {"feedRateOverride"},
    "jobProgress": {"jobProgress", "currentFileLine", "totalFileLines",
                    "estimatedRemainingSeconds"},
    "fileList": {"fileList", "gcodeFileList"},
    "gcodeFileList": {"fileList", "gcodeFileList"},
    "openedGcodeFileName": {"openedFileName", "openedGcodeFileName"},
    "machineName": {"machineName"},
    "deviceId": {"deviceId"},
    "firmwareVersion": {"firmwareVersion"},
    "getProbeHeight": {"probeHeight"},
    "getJobHistory": {"jobHistory"},
    "getOpenedFileBounds": {"fileMinXmm", "fileMaxXmm", "fileMinYmm",
                            "fileMaxYmm"},
    "getDebuggingSettings": {"debuggingBase"},
    # CPU-C's own status getter. Polled every couple of seconds, so it belongs
    # in _POLLED_GETS below as well -- its reply must never claim a pending
    # request that it cannot be the answer to.
    "getStatus": {"galvoStreaming", "uptimeMs"},
}

#: What marks a CPU-C reply as the background status poll rather than something
#: worth reading. getStatus is the only CPU-C reply carrying both of these;
#: layerComplete and programComplete are tagged with "event" and carry the
#: speeds instead, and command acks carry neither. Requiring both keys, and no
#: "event", keeps every CPU-C line that says something out of the filter.
_CPUC_STATUS_KEYS = frozenset({"galvoStreaming", "uptimeMs"})

#: The getters the app polls in the background. Their replies are the only ones
#: that turn up unasked-for, so they are also the only ones that must be
#: RECOGNISED when the pending request is a getter this table does not list —
#: an unknown request is shown (better a mislabelled line than a missing one),
#: unless what arrived is visibly one of these.
_POLLED_GETS = ("status", "positions", "currentFeedRate",
                "currentSpindleRPM", "getFeedRateOverride",
                "jobProgress", "fileList", "openedGcodeFileName",
                "getStatus")
_POLLED_REPLY_KEYS = tuple(_REPLY_KEYS[g] for g in _POLLED_GETS)


def _reply_answers(req_text: str, payload: dict) -> bool:
    """Could *payload* be the answer to the request *req_text*?

    Fails OPEN: a request this table does not know about gets its reply shown,
    because a console that hides answers is the bug being fixed here. The one
    exception is a reply that is recognisably a background poll's — that one is
    never attributed to a request it cannot belong to.
    """
    try:
        req = json.loads(req_text)
    except (TypeError, ValueError):
        return True                       # raw G-code etc. — not ours to judge
    if not isinstance(req, dict):
        return True
    rtype = (req.get("getType") or req.get("setType")
             or req.get("commandType"))
    keys = _REPLY_KEYS.get(rtype)
    if keys is not None:
        return bool(keys & payload.keys())
    return not any(k & payload.keys() for k in _POLLED_REPLY_KEYS)


# Boolean machine-state flags surfaced via machine_flags_changed
_FLAG_KEYS = (
    "dryRunEnabled", "dryRunActive", "procedureBusy",
    "jobRunning", "jobPaused", "jobResuming",
    "homedSincePowerOn",
)

# Firmware debug-print switches (getDebuggingSettings; each one is set with
# its own setDebugging<Name> and saved in the machine's EEPROM).
DEBUGGING_KEYS = ("debuggingBase", "debuggingStatus",
                  "debuggingMacroBuffer", "debuggingSDCard", "debuggingJson",
                  "debuggingEEPROM", "debuggingJob")

# ── Machine geometry ─────────────────────────────────────────────────────────
#: Usable bed, mm (firmware Config.h MAX_WORK_DIMENSION_XY_MM, grbl $130/$131).
WORK_AREA_MM = (150.0, 150.0)

#: Galvo scan field, mm (CPU-C X_MAX_POS_MM / Y_MAX_POS_MM). CPU-C REFUSES
#: a setGalvoPosition outside this rather than clamping it.
GALVO_FIELD_MM = 250.0

#: Galvo travel this app will COMMAND, mm: (min, max), the same on both axes.
#:
#: Deliberately far narrower than GALVO_FIELD_MM, and the two mean different
#: things. 250 mm is the field the mirrors CAN reach -- it is also the constant
#: CPU-C scales mm onto the 16-bit XY2-100 word with, so it cannot be reduced
#: without rescaling every coordinate. This pair is the part of that field the
#: app is willing to point at.
#:
#: Why these numbers: the bed lies INSIDE this window. 90..170 brackets it
#: with slack to spare, so every point on the bed is reachable and the margin
#: is travel that is off the powder but still well inside the field. It also
#: keeps a typed coordinate away from the edge of the field, where a square
#: 250 mm corner asks the mirrors for more deflection than a circular lens
#: field can pass.
#:
#: UNRECONCILED: slicer/retarget.py maps a 96 mm bed onto field 77..173, a
#: WIDER span than this one. Both claim to describe the same bed, so one of
#: them is wrong -- most likely the slicer's assumed bed size or its centring
#: offset, neither of which has been checked against the fitted bed.
#:
#: This is a GUI guard only. CPU-C still accepts anything in 0..250, so it
#: constrains what the operator can type, NOT what a sliced job can scan.
GALVO_LIMIT_MM = (90.0, 170.0)

# Procedure-completion message types (msg["type"]) forwarded as signals
_COMPLETION_TYPES = frozenset({
    "homingCompleted", "resumeCompleted",
})

# Commands that end a job early. A job that stops after one of these was
# stopped, not finished, so it gets no "job done" notice.
_JOB_STOP_COMMANDS = frozenset({"stopJobReset", "closeGcodeFile"})

#: How long jobRunning has to stay false (and jobPaused with it) before a job
#: counts as over. A pause can surface as jobRunning=false a poll before
#: jobPaused=true arrives; four 500 ms polls is plenty to see it.
JOB_END_SETTLE_MS = 2000

#: The highest progress a job has to have reported for its end to count as
#: finished. A job that stopped by itself at 40% (an SD read error, say) is not
#: done. Ignored when the firmware reported no progress at all.
JOB_DONE_MIN_PERCENT = 90

# Homing commands that put the machine into a (blocking) homing move. During
# it the firmware's JSON status replies are queued, so the real "Home" state
# doesn't arrive until it finishes — the UI shows HOMING locally instead
# (mobile parity: App.tsx homingInProgress / effectiveMachineStatus).
_HOMING_COMMANDS = frozenset({
    "grblHoming", "grblHomingX", "grblHomingY", "grblHomingZ",
})
# Safety cap so a missing homingCompleted can't leave the badge stuck on HOMING.
HOMING_MAX_MS = 180_000

# Canonical machine-status labels (Android parity): UI logic compares lowercase
# tokens like 'idle'/'run'/'hold' after trim+lower. We normalize incoming
# firmware values once here so every desktop panel receives consistent labels.
_CANONICAL_MACHINE_STATUS = {
    "idle": "Idle",
    "run": "Run",
    "jog": "Jog",
    "hold": "Hold",
    "home": "Home",
    "alarm": "Alarm",
    "door": "Door",
    "check": "Check",
    "sleep": "Sleep",
}


def _normalize_machine_status(raw: object) -> str:
    s = str(raw).strip()
    if not s:
        return ""
    # Firmware/GRBL variants sometimes include details after a colon
    # (for example 'Hold:0'); Android logic uses the primary state token.
    base = s.split(":", 1)[0].strip().lower()
    return _CANONICAL_MACHINE_STATUS.get(base, s)


class Connection(QObject):
    """
    Signals
    -------
    machine_status_changed(str)       'Idle' | 'Run' | 'Hold' | 'Alarm' | …
    position_changed(dict)            keys: mx, my, mz, ma, jx, jy, jz, ja
    file_list_changed(list)           list of {'fileName', 'fileSize', 'fileDate'}
    opened_file_changed(str | None)
    feed_rate_changed(int)            mm/min, the gantry only (CPU-A/grbl)
    diode_power_changed(float)        %, the gantry diode (CPU-A/grbl S word)
    fiber_power_changed(float, bool)  %, and whether the gate is open (CPU-C)
    feed_override_changed(int)        %
    serial_state_changed(bool, str)   (connected, message)
    log_received(str, str)            (text, css-color)
    transfer_started()
    transfer_progress(int)            lines sent so far
    transfer_finalizing()             last chunk sent, waiting for the machine
    transfer_done()
    """

    machine_status_changed   = Signal(str)
    position_changed         = Signal(dict)
    file_list_changed        = Signal(list)
    opened_file_changed      = Signal(object)   # str | None
    feed_rate_changed        = Signal(int)
    diode_power_changed      = Signal(float)
    fiber_power_changed      = Signal(float, bool)
    feed_override_changed    = Signal(int)
    serial_state_changed     = Signal(bool, str)
    log_received             = Signal(str, str)
    transfer_started         = Signal()            # upload thread launched
    transfer_finalizing      = Signal()            # all sent, machine processing
    transfer_progress        = Signal(int)
    transfer_done            = Signal()
    # Extended telemetry (mobile-app parity)
    job_progress_changed     = Signal(dict)        # {percent, currentLine, totalLines, etaSeconds}
    machine_flags_changed    = Signal(dict)        # changed boolean flags (see _FLAG_KEYS)
    machine_info_changed     = Signal(dict)        # machineName / firmwareVersion / …
    grbl_setting_received    = Signal(int, float)  # ($N, value) from a `$$` listing
    procedure_completed      = Signal(str, str, dict)  # (type, result, full payload)
    download_progress        = Signal(str, int)    # (fileName, percent)
    download_done            = Signal(str, str)    # (fileName, local path | "" on failure)
    debugging_settings_received = Signal(dict)   # debugging* → bool, every getDebuggingSettings reply
    job_history_received     = Signal(dict)        # raw getJobHistory payload
    #: raw getOpenedFileBounds payload — where the toolpath sits in job
    #: coordinates, which `fileList` cannot say (it carries sizes only).
    opened_file_bounds_received = Signal(dict)
    file_hash_received       = Signal(str, str)    # (fileName, sha256 lowercase hex)
    motion_error             = Signal(str, str)    # (title, message) — user-facing notice
    transfer_error           = Signal(str, str)    # (title, message) — upload was rejected
    #: The simulated developer-offline link came up or went down. Serial
    #: reports itself through serial_state_changed; this is the other way the
    #: UI learns a "link" exists, and the gates watch both.
    link_changed              = Signal(bool)
    #: CPU-C's galvo power relays (K6/K7, the +/-15 V to the scan head) came up
    #: or went down. True/False, or None while CPU-C has not answered yet.
    galvo_power_changed       = Signal(object)
    #: CPU-C's fiber-laser power state, as (powered, sequence_step). ``powered``
    #: is True once all three relays are closed, False once all three are open,
    #: and None in between -- which is also while a sequence is stepping.
    laser_power_changed       = Signal(object, int)

    #: CPU-C's red guide beam (RED_Ctrl, DB25 17), as the machine reports it
    #: rather than as the button last left itself. The two can differ: a
    #: command can be refused, and powering the laser down clears the flag in
    #: the firmware without the button hearing about it.
    laser_red_light_changed   = Signal(bool)
    #: CPU-C's Laser_EN arm (DB25 18), as the machine reports it. True while the
    #: fiber is armed and a job's gate would actually produce light. Emitted on a
    #: delta, including when CPU-C drops the arm by itself -- which it does when
    #: the supply goes down and when a program finishes, aborts or is refused.
    laser_armed_changed       = Signal(bool)
    #: CPU-C's commanded mirror position, in mm of scan field: (x, y).
    galvo_position_changed    = Signal(float, float)
    #: Chamber oxygen, percent by volume -- or None when the sensor does not
    #: answer. `object`, not `float`, precisely so None can be carried: the
    #: difference between "no sensor" and "no oxygen" matters here.
    oxygen_changed            = Signal(object)
    # A job ran to its end: (fileName, run seconds). Not emitted for a job the
    # app stopped, an alarm, or a dropped connection — see _watch_job.
    job_finished              = Signal(str, float)

    # ── Colors (mirrored from the test-app palette) ───────────────────────
    C_TX   = "#4ec9b0"
    C_RX   = "#ce9178"
    C_INFO = "#888888"
    C_WARN = "#dcdcaa"
    C_ERR  = "#f44747"

    def __init__(self, parent=None):
        super().__init__(parent)

        # USB serial if present, Ethernet otherwise. Same surface either way.
        self._serial = AutoTransport(SerialConfig())
        self._serial.line_received.connect(self._on_serial_line)
        self._serial.connection_changed.connect(self._on_serial_state)
        self._serial.probe_status.connect(self._on_probe_status)

        self._serial_connected: bool = False

        # Developer offline mode (no hardware): when True the real transports
        # are torn down and a canned idle-machine status drives the UI. send()
        # and the poll are gated on a real transport, so nothing transmits.
        self._offline: bool = False

        # Local "homing in progress" flag: while set, the status is reported as
        # "home" regardless of what the (queued) firmware replies say.
        self._homing: bool = False
        #: Last galvoPower CPU-C reported; None until it answers.
        self._galvo_power: bool | None = None
        self._laser_power: bool | None = None
        self._laser_red: bool = False
        self._laser_armed: bool = False
        self._laser_seq: int = 0
        #: CPU-C's last reported mirror position (mm of field).
        self._galvo_pos: tuple[float, float] = (0.0, 0.0)
        #: None, not 0.0: nothing has been read yet, and on this machine
        #: zero percent oxygen is a real reading rather than a missing one.
        self._oxygen_percent = None
        #: Laser setpoints, as percentages. Two separate lasers: the diode
        #: on the gantry runs off grbl's spindle output via CPU-A, the
        #: fiber off CPU-C's own PWM. Neither is a measurement -- both are
        #: read-backs of what was commanded.
        self._diode_power: float = 0.0
        self._fiber_power: float = 0.0
        self._fiber_gate: bool = False

        # Snapshot for duplicate suppression
        self._last_status: str | None = None
        self._last_pos: dict = {
            "mx": 0.0, "my": 0.0, "mz": 0.0, "ma": 0.0, "mb": 0.0,
            "jx": 0.0, "jy": 0.0, "jz": 0.0, "ja": 0.0, "jb": 0.0,
        }
        self._file_list_snapshot: tuple = ()
        # Last fileList reply was cut off by the firmware (see _salvage_file_list)
        self._file_list_truncated: bool = False
        self._opened_file: str | None = None
        self._file_meta: dict[str, dict] = {}     # fileName → full metadata dict
        self._flags: dict = {}                    # latest boolean machine flags
        self._machine_info: dict = {}             # machineName / firmwareVersion / …
        self._grbl_settings: dict[int, float] = {} # $N → value, from `$$`
        self._job_progress: dict = {"percent": 0, "currentLine": 0,
                                    "totalLines": 0, "etaSeconds": 0}
        # Last file the overrides were reset for (Android parity: overrides
        # return to 100% on connect and whenever a new file is opened).
        self._last_override_reset_file: str | None = None
        # fileName → local sha256 awaiting the firmware's gcodeFileHash reply
        # (post-download integrity check; one download at a time).
        self._pending_hash_check: dict[str, str] = {}
        # Filenames whose gcodeFileHash request is in flight (FIFO). Lets a
        # bare fileHashNotFound miss be attributed to its request so callers
        # get file_hash_received(name, "") instead of a silent timeout.
        self._hash_req_names: deque = deque()
        # Last time each motion-error popup was shown (monotonic), for throttle.
        self._motion_error_at: dict[str, float] = {}
        # (code, monotonic time) of the last raw ALARM:N line, or None
        self._last_alarm: tuple[int, float] | None = None

        # User-initiated requests (send()/send_raw()) awaiting a reply, as
        # (monotonic timestamp, payload) pairs. See USER_REQ_REPLY_WINDOW_S.
        self._pending_user_reqs: deque = deque()

        # Transfer state
        self._transfer_active = False
        self._transfer_event = threading.Event()
        self._abort_transfer = False
        self._last_transfer_ok = False
        self._transfer_error: str | None = None

        # Download state (machine → desktop, fcl chunks). The file is
        # reconstructed byte-exact ("|" → "\n" per chunk, mobile parity) so its
        # sha256 can be checked against the firmware's gcodeFileHash and so
        # cached previews line up 1:1 with the firmware's line numbering.
        self._download_name: str | None = None
        self._download_text: list[str] = []      # decoded chunk pieces
        self._download_line_count = 0
        self._download_total = 0
        self._download_size = 0                  # bytes, from the start reply
        self._download_last_line = 0             # currentFileLine of the last chunk kept
        self._download_started = False           # start reply received
        self._download_outstanding = 0           # chunk requests awaiting a reply
        self._download_retries = 0               # re-requests of the current chunk
        self._download_timer: QTimer | None = None

        os.makedirs(CACHE_DIR, exist_ok=True)

        # Polling timer (500 ms — mobile parity for serial; reduces from 20→10 cmd/sec)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(500)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_tick = 0

        # Safety timeout that clears the homing flag if no homingCompleted ever
        # arrives, so the badge can't get stuck on HOMING.
        self._homing_timeout = QTimer(self)
        self._homing_timeout.setSingleShot(True)
        self._homing_timeout.setInterval(HOMING_MAX_MS)
        self._homing_timeout.timeout.connect(self._end_homing)

        # "Job done" detection. The firmware sends no completion message for a
        # job, so the end is read off the jobRunning flag: true -> false, with
        # no pause, stop, alarm or disconnect in between. See _watch_job.
        self._job_watch: dict | None = None
        self._job_end_timer = QTimer(self)
        self._job_end_timer.setSingleShot(True)
        self._job_end_timer.setInterval(JOB_END_SETTLE_MS)
        self._job_end_timer.timeout.connect(self._confirm_job_end)

    # ── Public API ────────────────────────────────────────────────────────

    @property
    def is_serial_connected(self) -> bool:
        return self._serial.is_connected

    def cpuc(self, obj: dict) -> None:
        """Send a message to CPU-C through CPU-B's passthrough.

        CPU-B forwards any line carrying target "cpuc" verbatim over the
        2 Mbaud link and stays out of it; the reply comes back on the same
        stream tagged "from":"cpuc" (see _route)."""
        self.send({"target": "cpuc", **obj})

    def set_galvo_power(self, on: bool) -> None:
        """Drive CPU-C's galvo power relays.

        The state is shown as commanded straight away, then reconciled by the
        status read below. Without that the display is inverted for as long as
        the reply takes: the caller asks for ON, the cached value is still OFF,
        and anything redrawing from the cache in between shows OFF while the
        relays are closing. Reconciling rather than trusting the command keeps
        a refusal honest -- CPU-C's answer still has the last word.
        """
        on = bool(on)
        self.cpuc({"type": "command", "commandType": "setGalvoPower",
                   "value": on})
        if on != self._galvo_power:
            self._galvo_power = on
            self.galvo_power_changed.emit(on)
        self.request_galvo_status()

    def set_galvo_position(self, x: float, y: float) -> None:
        """Park the galvo mirrors at one point in the scan field.

        No optimistic update, unlike `set_galvo_power`: CPU-C refuses an
        out-of-range value outright instead of clamping it, so showing the
        asked-for point before the reply would be a straight lie on exactly
        the case worth seeing. The status read reconciles instead.

        This turns CPU-C's `galvoStreaming` off -- a parked point would be
        overwritten by the next sweep frame microseconds later -- so a job
        has to turn streaming back on explicitly. CPU-C answers with a
        `galvoPowerOff` warning if the relays are open; the frames still go
        out and the PIO holds them, so the head moves there once power
        arrives.
        """
        self.cpuc({"type": "command", "commandType": "setGalvoPosition",
                   "x": round(float(x), 4), "y": round(float(y), 4)})
        self.request_galvo_status()

    def set_laser_power(self, on: bool) -> None:
        """Run CPU-C's fiber-laser power sequence, up or down.

        Not three relay commands sent from here. The RFL-C200A wants interlock,
        then main power, then remote on, with settling between -- and a host
        that goes away mid-way would leave the laser half-powered, which is
        exactly the state nobody can reason about. CPU-C owns the sequence and
        steps it from its own loop; this asks for a direction and watches.

        The beam cannot come on as a result. Every step of the sequence forces
        the PWM power setpoint to zero and the MOD+ gate low, so what this
        energises is the laser's supply, not its emission.
        """
        self.cpuc({"type": "command", "commandType": "setLaserPower",
                   "value": bool(on)})
        self.request_galvo_status()

    def set_laser_red_light(self, on: bool) -> None:
        """RED_Ctrl on DB25 17: the 0.1-1 mW visible guide beam (guide 4.7.5).

        Nothing at 1080 nm, nothing armed, no watchdog -- a plain latch, and
        the only control here that is safe to leave on while you walk round the
        machine. The laser enters red-light external control mode by itself 20 s
        after power-on, so it works as soon as the power sequence has finished.

        It is also the test that makes emission testable. Pins 17 and 18 share
        return pin 20 and the same FET driver on our board, so whether the red
        beam lights tells you which GPIO level asserts ``Laser_EN`` -- the one
        fact about this board that is still assumed rather than measured.
        """
        self.cpuc({"type": "command", "commandType": "setLaserRedLight",
                   "value": bool(on)})

    def set_laser_armed(self, on: bool) -> None:
        """Laser_EN on DB25 18: the latch that lets a job fire at all.

        A latch, unlike `laser_test` below, and that is the whole point. Emission
        needs three things to agree -- this arm, the MOD+ gate, and a non-zero
        setpoint -- and a running job drives the last two itself, thousands of
        times a second, for as long as the build takes. No dead-man can hold for
        that, so the arm is held by the operator instead: set before the job,
        cleared after.

        Arming emits nothing on its own. It opens no gate and moves no setpoint;
        it makes the laser willing, and the file still decides where light goes.

        Before this existed, only `laser_test` ever asserted Laser_EN -- and it
        withdrew it again on release. A job therefore ran with the arm low from
        end to end: mirrors scanning, gate toggling, setpoint tracking S, and no
        light at all. A hand-held shot worked; a 131-layer cube produced nothing.

        No optimistic update: CPU-C refuses an arm outright when the supply is
        part-way up or a scan is already running, and a button that showed ARMED
        on a refusal would be the one lie this control must not tell. The status
        read reconciles instead.
        """
        self.cpuc({"type": "command", "commandType": "setLaserArmed",
                   "value": bool(on)})
        self.request_galvo_status()

    def laser_test(self, on: bool, power_pct: int = 0) -> None:
        """Hold-to-fire emission. THIS ONE EMITS -- 20 W at the floor, 200 W at
        the top, invisible, and instantly blinding off any specular surface.

        Not a latch, and deliberately not shaped like one. ``on=True`` must be
        repeated inside CPU-C's watchdog window or the firmware drops the beam
        by itself; the caller is a held button that repeats while it is held
        (see _HoldFire). That is why there is no ``stop()`` that has to arrive:
        a lost packet, a frozen UI, a closed laptop and a pulled cable all end
        the burst the same way, by the host simply going quiet.

        ``on=False`` is still sent on release, because it stops the beam in
        milliseconds instead of waiting out the watchdog. It is the fast path,
        not the mechanism.
        """
        msg = {"type": "command", "commandType": "laserTest", "value": bool(on)}
        if on:
            msg["power"] = int(power_pct)
        # Silent: a burst refreshes several times a second and would otherwise
        # bury the console it is meant to be watched from.
        self._send_silent({"target": "cpuc", **msg})

    @property
    def laser_red_light(self) -> bool:
        """True when CPU-C last reported the red guide beam lit."""
        return self._laser_red

    @property
    def laser_armed(self) -> bool:
        """True when CPU-C last reported Laser_EN asserted — the fiber is armed
        and a job's gate would produce light."""
        return self._laser_armed

    @property
    def laser_power(self) -> bool | None:
        """True when all three relays are closed, False when all three are
        open, None part-way -- which includes while a sequence is stepping."""
        return self._laser_power

    @property
    def laser_sequence(self) -> int:
        """0 when idle, otherwise the step CPU-C is on."""
        return self._laser_seq

    def request_galvo_status(self, silent: bool = False) -> None:
        """Ask CPU-C for its status. The periodic poll passes silent=True so a
        reading taken every couple of seconds does not fill the console."""
        msg = {"target": "cpuc", "type": "get", "getType": "getStatus"}
        if silent:
            self._send_silent(msg)
        else:
            self.send(msg)

    def request_oxygen(self, silent: bool = False) -> None:
        """Ask CPU-B for a chamber oxygen reading.

        CPU-B's own sensor, on its I2C1 header -- not a CPU-C passthrough, so
        this carries no `target`."""
        msg = {"type": "get", "getType": "getOxygen"}
        if silent:
            self._send_silent(msg)
        else:
            self.send(msg)

    @property
    def oxygen_percent(self):
        """Last reported chamber oxygen in percent, or None if unknown."""
        return self._oxygen_percent

    @property
    def diode_power(self) -> float:
        """The gantry diode's commanded power, percent.

        grbl's own spindle report, so it is already scaled by the spindle
        override. With ``$30=100`` full scale is 100, which makes the raw
        number a percentage with nothing to convert.
        """
        return self._diode_power

    @property
    def fiber_power(self) -> tuple[float, bool]:
        """The fiber's commanded setpoint in percent, and its gate.

        The gate matters: a rapid between two marks shuts it while leaving
        the setpoint where it was, so a non-zero power with a shut gate is
        the normal state mid-scan and means no light is coming out.
        """
        return self._fiber_power, self._fiber_gate

    @property
    def galvo_position(self) -> tuple[float, float]:
        """CPU-C's last reported mirror position, in mm of scan field."""
        return self._galvo_pos

    @property
    def galvo_power(self) -> bool | None:
        """Last galvo power state CPU-C reported, or None if it has not."""
        return self._galvo_power

    @property
    def is_offline_link(self) -> bool:
        """True while the developer offline mode is simulating a connection.

        This is what `is_ws_active` used to be. The WiFi transport is gone, but
        offline mode still needs a way to tell the gates a "link" is up, and
        every caller already asked `is_serial_connected or is_ws_active`."""
        return self._offline

    @property
    def is_offline(self) -> bool:
        """True while the developer offline (no-hardware) mode is active."""
        return self._offline

    @property
    def file_list_truncated(self) -> bool:
        """True when the machine's last file list was cut off at the firmware's
        8 KB reply limit, so files after the last one listed are missing."""
        return self._file_list_truncated

    @property
    def last_transfer_ok(self) -> bool:
        """Whether the most recent transfer finished, rather than being
        aborted or failing. ``transfer_done`` fires for all three."""
        return self._last_transfer_ok

    @property
    def last_transfer_error(self) -> str | None:
        """The firmware error that killed the most recent upload, or None if it
        completed or the user aborted it. Cleared when the next one starts."""
        return self._transfer_error

    @property
    def is_transfer_active(self) -> bool:
        """True while a file upload (desktop → machine) is in progress."""
        return self._transfer_active

    @property
    def is_downloading(self) -> bool:
        """True while a file download (machine → desktop) is in progress —
        including the ones the live preview starts to sync its cache."""
        return self._download_name is not None

    def current_job_position(self) -> dict:
        """Latest job (work-coordinate) position: keys jx, jy, jz."""
        return {k: self._last_pos.get(k, 0.0) for k in ("jx", "jy", "jz")}

    def current_position(self) -> dict:
        """Full latest position snapshot: job work coordinates (jx/jy/jz/ja) and
        machine absolute coordinates (mx/my/mz/ma)."""
        keys = ("jx", "jy", "jz", "ja", "jb", "mx", "my", "mz", "ma", "mb")
        return {k: self._last_pos.get(k, 0.0) for k in keys}

    def flags(self) -> dict:
        """Latest boolean machine flags (dryRunEnabled, procedureBusy, …)."""
        return dict(self._flags)

    def machine_status(self) -> str:
        """Latest normalized machine status ('Idle', 'Run', …), "" if unknown."""
        return self._last_status or ""

    def grbl_settings(self) -> dict:
        """GRBL `$N` settings last read with `$$` ({100: 800.0, …})."""
        return dict(self._grbl_settings)

    def request_grbl_settings(self) -> None:
        """Ask the controller for its `$$` listing. Each `$N=value` line of the
        reply is stored and emitted as grbl_setting_received."""
        self.send_raw("$$")

    def machine_info(self) -> dict:
        """Latest machine identity/info fields."""
        return dict(self._machine_info)

    def serial_port(self) -> str | None:
        """Device path of the USB serial link, or None.

        None on Ethernet, deliberately — there is no device path to give, and the
        one caller that needs a real one (the 1200 baud UF2 reboot touch) has no
        network equivalent. Use transport_peer() for something displayable."""
        return self._serial.port

    def transport_peer(self) -> str | None:
        """Identity of the active link: a device path, or 'host:port'."""
        return self._serial.peer

    def is_ethernet_transport(self) -> bool:
        """True when the machine is reached over Ethernet rather than USB."""
        return self._serial.is_ethernet

    def transport_preference(self) -> str:
        """Which transport the next connect will use: "auto", "usb" or "ethernet"."""
        return self._serial.preference

    def set_transport_preference(self, prefer: str) -> None:
        """Pin the link to "usb" or "ethernet", or back to "auto", and reconnect.

        Drops the current link on purpose: a live session cannot be moved between
        sockets, so switching is disconnect-then-rehunt. Not for mid-job use."""
        self._serial.set_preference(prefer)

    def release_serial(self) -> str | None:
        """Close the serial link and STOP hunting for it; returns the port.

        For the one operation that has to hold the port itself — the 1200 baud
        reboot touch. Closing alone is not enough: the discovery loop would
        reopen the port from its own thread a moment later and probe it, which
        at best races the touch and at worst is the thing holding the port when
        the touch tries to open it. `resume_serial()` puts it back.
        """
        port = self._serial.port
        self._serial.disconnect()
        return port

    def resume_serial(self) -> None:
        """Start looking for the machine again after `release_serial()`."""
        self._serial.start_auto_connect()

    def work_area_mm(self) -> tuple[float, float]:
        """Usable bed (width, depth) in mm."""
        return WORK_AREA_MM

    def file_meta(self, name: str) -> dict:
        """Full metadata dict for *name* from the last file list (or {})."""
        return dict(self._file_meta.get(name, {}))

    def opened_file_name(self) -> str | None:
        return self._opened_file

    def job_progress(self) -> dict:
        return dict(self._job_progress)

    @staticmethod
    def cached_file_path(name: str) -> str | None:
        """Local cache path for *name* if we have a copy, else None."""
        p = os.path.join(CACHE_DIR, name)
        return p if os.path.isfile(p) else None

    @staticmethod
    def forget_cached_file(name: str) -> None:
        """Drop the local copy of *name* (and its .fwhash sidecar). Called when
        the file is deleted from the machine: a new file saved later under the
        same name — a fresh scan as wave.ply — must not be served from the old
        copy, and nothing else checks a cached .ply for freshness."""
        for p in (os.path.join(CACHE_DIR, name),
                  os.path.join(CACHE_DIR, name + ".fwhash")):
            try:
                os.remove(p)
            except OSError:
                pass

    @staticmethod
    def cache_contents() -> list:
        """All cached files as (name, size_bytes), sorted by name."""
        try:
            return sorted(
                (n, os.path.getsize(os.path.join(CACHE_DIR, n)))
                for n in os.listdir(CACHE_DIR)
                if os.path.isfile(os.path.join(CACHE_DIR, n))
            )
        except OSError:
            return []

    def download_file(self, name: str) -> None:
        """Fetch *name* from the machine into the local cache.

        Pull-based protocol (mirrors the test app):
        startFileDownload → ack {fileName, fileSize, totalFileLines} → loop of
        get nextFileDownloadChunk → {fcl, currentFileLine, downloadedBytes, eof}
        until eof. Emits download_progress / download_done.

        A chunk reply can go missing — a request dropped while the serial link
        pauses, or one the firmware could not complete (it then sends nothing
        and rewinds). The firmware expects the client to ask
        again, so a late chunk is re-requested (_download_timeout) rather than
        failing the whole download."""
        if self._download_name is not None:
            self.log_received.emit("[Download] Another download is active", self.C_WARN)
            return
        self._download_cleanup()
        self._download_name = name
        self.cmd("startFileDownload", filename=name)
        self._download_timer = QTimer(self)
        self._download_timer.setSingleShot(True)
        self._download_timer.timeout.connect(self._download_timeout)
        self._download_timer.start(self._download_start_wait_ms(name))

    #: Waiting for a chunk reply before asking for it again, and how often.
    #: The firmware gives up on a chunk after 5 failed sends and closes the
    #: session 25 s after the last request, so this stays inside both.
    DOWNLOAD_CHUNK_WAIT_MS = 5000
    DOWNLOAD_CHUNK_RETRIES = 4

    def _download_start_wait_ms(self, name: str) -> int:
        """How long to wait for the startFileDownload reply. Current firmware
        answers at once; older firmware counts the file's lines first, which
        blocks it for ~2 s per MB (a 9.4 MB scan took ~20 s), so scale with
        the size the file list reported."""
        try:
            size = int(self._file_meta.get(name, {}).get("fileSize", 0))
        except (TypeError, ValueError):
            size = 0
        return 8000 + 3000 * size // 1_000_000

    def abort_download(self) -> None:
        if self._download_name is not None:
            self.cmd("abortFileDownload")
            self._download_failed(aborted=True)

    def start(self) -> None:
        """Start auto-connect: USB serial if a board is plugged in, else Ethernet.

        Serial gets a short head start so a plugged-in board always wins; see
        auto_transport.AutoTransport for the policy and why the adopted
        transport is then kept for the session."""
        self._serial.start_auto_connect()

    def stop(self) -> None:
        """Graceful shutdown."""
        self._serial.disconnect()

    # One canned "connected, idle" machine used by the developer offline mode.
    # Includes every boolean flag (so the gates open), a homed state (so the
    # homing overlay is already satisfied) and an attached distance sensor (so
    # the detect buttons are exercisable). Positions/RPM are zeroed.
    _OFFLINE_STATUS = {
        "result": "success",
        "machineStatus": "idle",
        "machineName": "Offline",
        "firmwareVersion": "offline",
        "machinePositionX": 0.0, "machinePositionY": 0.0,
        "machinePositionZ": 0.0, "machinePositionA": 0.0, "machinePositionB": 0.0,
        "jobPositionX": 0.0, "jobPositionY": 0.0,
        "jobPositionZ": 0.0, "jobPositionA": 0.0, "jobPositionB": 0.0,
        "currentFeedRate": 0, "feedRateOverride": 100,
        "currentSpindleRPM": 0,
        "dryRunEnabled": False,
        "dryRunActive": False, "procedureBusy": False,
        "jobRunning": False, "jobPaused": False, "jobResuming": False,
        "homedSincePowerOn": True,
    }

    def enter_offline_mode(self) -> None:
        """Developer offline mode (no hardware): simulate a connected, idle
        machine so the whole UI can be exercised.

        Serial auto-connect is deliberately left RUNNING. Offline mode used to
        call stop(), so a machine plugged in afterwards could never be found and
        the mode was a one-way trip. Keeping it up costs nothing (send(), _poll
        and _send_silent are all gated on a real transport, so nothing is
        transmitted and the console stays quiet) and it means hardware that
        appears later still takes over, see _leave_offline_for_real_link().

        Seeding one idle status populates every panel and satisfies the initial
        homing flow (homedSincePowerOn)."""
        if self._offline:
            return
        self._offline = True
        self._poll_timer.stop()           # nothing real to poll yet
        # Populate the UI from the canned status first (flags, position, info),
        # then announce the link as up so the splash fades and the gates open
        # with the machine state already in place.
        self._route(json.dumps(self._OFFLINE_STATUS))
        self.link_changed.emit(True)
        self.log_received.emit(
            "[Offline] Simulated machine — still searching for real hardware…",
            self.C_INFO)

    def exit_offline_mode(self) -> None:
        """Leave the developer offline mode by hand and go back to searching.

        Drops the simulated snapshot and reports the link as down, which brings
        the search splash back. Serial auto-connect was never stopped by
        enter_offline_mode(), so there is nothing to restart."""
        if not self._offline:
            return
        self._clear_offline_snapshot()
        self.link_changed.emit(False)
        self.log_received.emit(
            "[Offline] Left offline mode — searching for a machine…",
            self.C_INFO)

    def _leave_offline_for_real_link(self) -> None:
        """Real hardware connected while offline mode was running — drop the
        simulation and let the machine drive the UI.

        No link_changed is emitted here: the caller announces the real
        link itself (_select_machine emits it, serial reports through
        serial_state_changed), so the splash never flashes back in between."""
        if not self._offline:
            return
        self._clear_offline_snapshot()
        self.log_received.emit(
            "[Offline] Real machine connected — leaving offline mode.",
            self.C_INFO)

    def _clear_offline_snapshot(self) -> None:
        """Forget the canned offline machine: clear the flag, the identity shown
        in the top bar, and the status/flags snapshot so whatever connects next
        re-emits them as changes (they only fire on a delta)."""
        self._offline = False
        self._machine_info = {}
        self.machine_info_changed.emit({})
        self._reset_machine_state()

    def send(self, obj: dict) -> None:
        """Send a JSON command over serial, or into the offline simulation."""
        msg = json.dumps(obj, separators=(",", ":"))
        if self._serial.is_connected:
            self._serial.send_priority(msg)
            self.log_received.emit(f"[TX] {msg}", self.C_TX)
        else:
            return
        self._pending_user_reqs.append((time.monotonic(), msg))

    def cmd(self, command_type: str, **extra) -> None:
        if command_type in _JOB_STOP_COMMANDS and self._job_watch is not None:
            self._job_watch["stopped"] = True
        self.send({"type": "command", "commandType": command_type, **extra})

    def home(self, command_type: str = "grblHoming", **extra) -> None:
        """Send a homing command and flag homing in progress locally, so the UI
        immediately shows HOMING. The firmware's status replies are queued
        behind the blocking homing move, so the real 'Home' state doesn't arrive
        until it finishes — the mobile app drives this the same way (App.tsx
        onHomingStarted → homingInProgress → effectiveMachineStatus). Cleared on
        the homingCompleted message, on an alarm, on disconnect, or by timeout."""
        if command_type in _HOMING_COMMANDS:
            self._begin_homing()
        self.cmd(command_type, **extra)

    def _begin_homing(self) -> None:
        self._homing = True
        self._homing_timeout.start()
        if self._last_status != "Home":
            self._last_status = "Home"
            self.machine_status_changed.emit("Home")

    def _end_homing(self) -> None:
        if not self._homing:
            return
        self._homing = False
        self._homing_timeout.stop()

    def set(self, set_type: str, **extra) -> None:
        self.send({"type": "set", "setType": set_type, **extra})

    def get(self, get_type: str, **extra) -> None:
        """A `get` request. *extra* carries the request's own parameters —
        no getter currently uses it."""
        self.send({"type": "get", "getType": get_type, **extra})

    def jog(self, feed_rate: int, **axes) -> None:
        """Continuous-jog start / keepalive. Only the SIGN of each axis value
        matters (direction); the firmware jogs toward the soft-limit and stops
        on jog_cancel() or its own 350 ms keep-alive watchdog. Repeat this
        every ~120 ms while the button is held. Sent silently — it would flood
        the raw log otherwise (the poll suppresses the bare success acks)."""
        msg = {"type": "command", "commandType": "jog",
               "feedRate": feed_rate, **axes}
        if self._serial.is_connected:
            self._serial.send_priority(json.dumps(msg, separators=(",", ":")))

    def jog_cancel(self) -> None:
        """Stop a continuous jog immediately (GRBL 0x85). Safe when idle."""
        msg = {"type": "command", "commandType": "jogCancel"}
        if self._serial.is_connected:
            self._serial.send_priority(json.dumps(msg, separators=(",", ":")))

    def request_file_hash(self, filename: str) -> None:
        """Ask the firmware for a .nc file's stored SHA-256; the reply arrives
        via file_hash_received(fileName, sha256) — sha256 is "" when the
        machine has no stored hash for it (older file). Sent silently —
        callers use this as a background integrity check, not a console
        action."""
        self._hash_req_names.append(filename)
        self._send_silent_any({"type": "get", "getType": "gcodeFileHash",
                               "filename": filename})

    @staticmethod
    def cached_file_fw_hash(name: str) -> str | None:
        """The firmware-reported SHA-256 recorded when *name* was last
        downloaded into the cache (sidecar file), or None. Downloads are
        normalized by the firmware (blank/comment lines are not transferred),
        so cache freshness is tracked by comparing firmware hashes to each
        other — never to a locally computed digest."""
        try:
            with open(os.path.join(CACHE_DIR, name + ".fwhash")) as fh:
                return fh.read().strip().lower() or None
        except OSError:
            return None

    @staticmethod
    def _store_fw_hash(name: str, sha: str) -> None:
        try:
            with open(os.path.join(CACHE_DIR, name + ".fwhash"), "w") as fh:
                fh.write(sha)
        except OSError:
            pass

    def send_raw(self, text: str) -> None:
        """Send a raw (non-JSON) line — e.g. G-code passthrough like 'M3 S1000'."""
        if self._serial.is_connected:
            self._serial.send_priority(text)
            self.log_received.emit(f"[TX] {text}", self.C_TX)
        else:
            return
        self._pending_user_reqs.append((time.monotonic(), text))

    def start_transfer(self, local_path: str, remote_name: str) -> None:
        """Launch a JSON file-chunk transfer in a background thread."""
        try:
            with open(local_path) as fh:
                lines = [ln.strip() for ln in fh if ln.strip()]
        except OSError as exc:
            self.log_received.emit(f"[Transfer] Cannot read file: {exc}", self.C_ERR)
            return
        # Keep a local copy so Live Preview can render without re-downloading.
        try:
            shutil.copyfile(local_path, os.path.join(CACHE_DIR, remote_name))
        except OSError:
            pass
        file_date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Flag it now, not when the thread gets going, so listeners of
        # transfer_started already see is_transfer_active as True.
        self._transfer_active = True
        self.transfer_started.emit()
        threading.Thread(
            target=self._transfer_worker,
            args=(lines, remote_name, file_date),
            daemon=True,
        ).start()

    def abort_transfer(self) -> None:
        if self._transfer_active:
            self._abort_transfer = True
            self._transfer_event.set()     # don't sit out a long ack wait
            self.cmd("abortFileTransfer")
            self.log_received.emit("[Transfer] Aborted by user", self.C_WARN)

    def _fail_transfer(self, err: str, payload: dict) -> None:
        """End the running upload because the firmware rejected it, and say why.

        Three things have to happen, and only the last one is the visible part:

        * wake the worker — it is inside ``_transfer_event.wait(5.0)`` for an
          ack that will never arrive, and every remaining chunk would burn the
          same five seconds;
        * mark the transfer aborted, so it cannot end on the "Complete" branch
          and leave ``last_transfer_ok()`` true. A caller acting on that (the
          CAM page deletes its staged export) would throw away the only copy of
          a file the machine never stored;
        * tell the user which rejection it was.

        No ``abortFileTransfer`` is sent: the firmware has already dropped the
        temporary file on every error in the table, and a start that failed
        never opened one.

        First failure wins — a rejected chunk stream can answer several chunks
        with the same error before the worker stops."""
        if self._transfer_error is not None:
            return
        self._transfer_error = err
        self._abort_transfer = True
        self._transfer_event.set()
        self.log_received.emit(f"[Transfer] Rejected by machine: {err}", self.C_ERR)
        self.transfer_error.emit(*_transfer_error_notice(err, payload))

    # ── Download internals ────────────────────────────────────────────────

    def _download_chunk(self, p: dict) -> None:
        """Handle one {fcl, eof} chunk, then pull the next (test-app protocol).
        Each "|" terminates a line, so decoding is a plain "|"→"\\n" replace —
        this keeps the reconstruction byte-exact with the file on the SD card
        (mobile parity), which the sha256 integrity check below relies on."""
        self._download_outstanding = max(0, self._download_outstanding - 1)
        self._download_retries = 0
        chunk = p.get("fcl", "")
        # A chunk the firmware re-sent after a send it thought had failed
        # carries the same currentFileLine as the copy already kept: skip it.
        line = p.get("currentFileLine")
        dup = (isinstance(line, int) and self._download_last_line > 0
               and line <= self._download_last_line)
        if chunk and not dup and isinstance(line, int):
            # currentFileLine counts every line delivered so far, so this
            # chunk must start right where the last kept one ended. A gap
            # means a chunk was lost past recovery: fail rather than save a
            # file with lines missing.
            if line - chunk.count("|") != self._download_last_line:
                self.log_received.emit(
                    f"[Download] {self._download_name}: a chunk went missing "
                    f"(lines {self._download_last_line}→"
                    f"{line - chunk.count('|')}) — try again", self.C_ERR)
                self._raw_send({"type": "command",
                                "commandType": "abortFileDownload"})
                self._download_failed()
                return
        if chunk and not dup:
            self._download_text.append(chunk.replace("|", "\n"))
            self._download_line_count += chunk.count("|")
            if isinstance(line, int):
                self._download_last_line = line
        if bool(p.get("eof")):
            name = self._download_name
            path = os.path.join(CACHE_DIR, name)
            data = "".join(self._download_text)
            try:
                with open(path, "w", newline="") as fh:
                    fh.write(data)
            except OSError as exc:
                self.log_received.emit(f"[Download] Save failed: {exc}", self.C_ERR)
                path = ""
            self._download_cleanup()
            self.download_progress.emit(name, 100)
            self.download_done.emit(name, path)
            self.log_received.emit(f"[Download] Complete → {name}", self.C_TX)
            # Integrity check against the firmware's stored hash (.nc only —
            # the gcodeFileHash API rejects other extensions).
            if path and name.lower().endswith(".nc"):
                digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
                self._pending_hash_check = {name: digest}
                self.request_file_hash(name)
            return
        self.download_progress.emit(self._download_name, self._download_percent(p))
        # Only one request in flight: a late reply to a chunk that was already
        # re-requested must not start a second request chain.
        if self._download_outstanding == 0:
            self._request_download_chunk()

    def _download_percent(self, p: dict) -> int:
        """Progress from bytes when the firmware reports them (downloadedBytes
        / fileSize); older firmware only has lines. totalFileLines is 0
        ("unknown") for files over 32 KB on current firmware."""
        done = p.get("downloadedBytes")
        if isinstance(done, (int, float)) and self._download_size > 0:
            return max(0, min(99, round(done * 100 / self._download_size)))
        if self._download_total > 0:
            return min(99, round(self._download_line_count * 100
                                 / self._download_total))
        return 0

    def _request_download_chunk(self) -> None:
        self._download_outstanding += 1
        self._raw_send({"type": "get", "getType": "nextFileDownloadChunk"})
        if self._download_timer:
            self._download_timer.start(self.DOWNLOAD_CHUNK_WAIT_MS)

    def _download_timeout(self) -> None:
        """No reply in time. Before the start reply there is nothing to retry
        (a second startFileDownload would only be refused as already in
        progress); after it, ask for the chunk again a few times."""
        if self._download_name is None:
            return
        if not self._download_started:
            self._download_failed()
            return
        if self._download_retries >= self.DOWNLOAD_CHUNK_RETRIES:
            self._download_failed()
            return
        self._download_retries += 1
        self.log_received.emit(
            f"[Download] {self._download_name}: no reply, asking again "
            f"({self._download_retries}/{self.DOWNLOAD_CHUNK_RETRIES})",
            self.C_WARN)
        self._request_download_chunk()

    def _download_failed(self, aborted: bool = False) -> None:
        name = self._download_name or ""
        self._download_cleanup()
        if name:
            msg = "aborted" if aborted else "timed out"
            self.log_received.emit(f"[Download] {name} {msg}", self.C_WARN)
            self.download_done.emit(name, "")

    def _download_cleanup(self) -> None:
        self._download_name = None
        self._download_text = []
        self._download_line_count = 0
        self._download_total = 0
        self._download_size = 0
        self._download_last_line = 0
        self._download_started = False
        self._download_outstanding = 0
        self._download_retries = 0
        if self._download_timer:
            self._download_timer.stop()
            self._download_timer.deleteLater()
            self._download_timer = None

    # ── Internal helpers ──────────────────────────────────────────────────

    def _pop_pending_user_req(self) -> str | None:
        """Oldest user-initiated request still awaiting a reply, or None.
        Stale entries (reply consumed by a typed handler, or lost) are dropped
        first so they can't keep re-labelling poll misses as user traffic."""
        now = time.monotonic()
        q = self._pending_user_reqs
        while q and now - q[0][0] > USER_REQ_REPLY_WINDOW_S:
            q.popleft()
        return q.popleft()[1] if q else None

    def _echo_if_asked(self, p: dict, rx_label: str, rx_color: str) -> None:
        """Log a normally-silent reply when it answers something the user sent.

        Called instead of dropping such a reply on the floor. A pending request
        is only claimed when the reply is recognisably its answer, so a poll
        reply landing in the same window cannot consume it and leave the real
        answer invisible (see `_reply_answers`).
        """
        q = self._pending_user_reqs
        now = time.monotonic()
        while q and now - q[0][0] > USER_REQ_REPLY_WINDOW_S:
            q.popleft()
        if not q or not _reply_answers(q[0][1], p):
            return
        req = q.popleft()[1]
        self.log_received.emit(
            f"{rx_label} {json.dumps(p, separators=(',', ':'))} <= {req}",
            rx_color)

    def _send_silent(self, obj: dict) -> None:
        msg = json.dumps(obj, separators=(",", ":"))
        if self._serial.is_connected:
            self._serial.send(msg)

    def _send_silent_any(self, obj: dict) -> None:
        """Silent send. Kept as its own name for the call sites that predate
        serial being the only transport."""
        self._send_silent(obj)

    def _reset_overrides(self) -> None:
        """Return the feed override to 100% and re-read it. Mirrors the
        Android app, which enforces default overrides on every (re)connect and
        whenever a new file is opened (App.tsx ~9951)."""
        self._send_silent_any({"type": "command",
                               "commandType": "setFeedRateOverride",
                               "action": "reset"})
        self._send_silent_any({"type": "get", "getType": "getFeedRateOverride"})

    def _set_opened_file(self, name: str | None) -> None:
        """Track the opened file and run the Android-parity side effects on a
        change: the height map is bound to the opened file, so it is cleared
        whenever that file changes or closes (App.tsx ~10345); a newly opened
        file gets its line count fetched (for job progress / preview coloring)
        and starts from default overrides (App.tsx ~9958)."""
        if name == self._opened_file:
            return
        previous = self._opened_file
        self._opened_file = name
        if name is not None:
            self._send_silent_any(
                {"type": "get", "getType": "openedGcodeFileTotalLines"})
            if name != self._last_override_reset_file:
                self._reset_overrides()
                self._last_override_reset_file = name
        self.opened_file_changed.emit(name)

    # ── Polling ───────────────────────────────────────────────────────────

    def _poll(self) -> None:
        if self._transfer_active or self._download_name is not None:
            return
        t = self._poll_tick
        self._poll_tick += 1

        if self._serial.is_connected:
            # Serial polling reduced: 2 core queries per 500ms (5/sec) instead of
            # 4 per 200ms (20/sec), matching mobile app's stability. Defer the
            # feed rate and file list queries to infrequent ticks (every 2.5 sec).
            self._send_silent({"type": "get", "getType": "status"})
            self._send_silent({"type": "get", "getType": "positions"})
            if t % 5 == 0:
                self._send_silent({"type": "get", "getType": "currentFeedRate"})
                # The diode's power, on the same slow tick. It is grbl's
                # spindle report, which only changes when a line commands a
                # new S -- not something that needs watching at frame rate.
                self._send_silent({"type": "get",
                                   "getType": "currentSpindleRPM"})
            # jobProgress is poll-only in the firmware (it never pushes), and
            # it drives the job bar / ETA / preview progress coloring. Poll only
            # when a job is actually running (mobile parity); file list / opened
            # file every 2.5s (reduced from every cycle).
            if self._opened_file is not None and (
                    self._flags.get("jobRunning") or self._flags.get("jobPaused")):
                self._send_silent({"type": "get", "getType": "jobProgress"})
            # CPU-C's galvo state, at about 2.5 Hz. The power flag only changes
            # when something asks it to, but galvoX/galvoY move with every frame
            # during a scan, and a scan is short: at the head's usable 20000 mm/s
            # a whole layer is over in tens of milliseconds, so a slow poll shows
            # the mirrors parked at the end and never in motion. It rides the
            # dedicated CPU-C link, not the job stream.
            if t % 2 == 1:
                self.request_galvo_status(silent=True)
            # Oxygen every 5 s. An electrochemical cell responds in tens of
            # seconds, so polling it faster would only add traffic; offset from
            # the other 5 s pollers so the three do not land on one tick.
            if t % 5 == 3:
                self.request_oxygen(silent=True)
            if t % 5 == 1:
                self._send_silent({"type": "get", "getType": "fileList"})
                self._send_silent({"type": "get", "getType": "openedGcodeFileName"})
            if t % 10 == 2:
                self._send_silent({"type": "get", "getType": "getFeedRateOverride"})

    # ── Incoming routing ──────────────────────────────────────────────────

    def _note_grbl_limit(self, raw: str) -> None:
        """Turn GRBL's own soft-limit reports into the soft-limit notice.

        A refused move usually arrives as JSON ({"error":"softLimitExceeded"},
        handled in _route). But a motion that is already running when it meets
        travel -- a Frame tracing the job outline, a program -- is stopped by
        the controller itself, which says so only as a raw ``ALARM:2`` line;
        and a jog past travel comes back as ``error:15``. Both used to reach
        nothing but the console, so the machine fell silent into Alarm with no
        word of why. Throttled like the JSON notices.

        The firmware's macros (Frame, Go to XY0, …) check soft limits
        themselves before each move and stop short, leaving the machine Idle:
        ``CPUB: Soft-limit blocked command: G1 F1200 X-69.569 Y-61.715`` then
        ``CPUB: Macro aborted by soft limits at line: …``. That pair is one
        refusal, so both map to one key and the throttle shows one notice,
        naming the position the blocked move was heading for.
        """
        up = raw.upper()
        key = None
        notice = None
        m = re.match(r"ALARM:(\d+)\b", up)
        if m:
            code = int(m.group(1))
            self._last_alarm = (code, time.monotonic())
            if code == 2:
                key = "grblSoftLimitAlarm"
        elif up == "ERROR:15":
            key = "grblJogTravelExceeded"
        else:
            m = re.search(r"SOFT-LIMIT BLOCKED COMMAND:\s*(.*)$"
                          r"|ABORTED BY SOFT LIMITS? AT LINE:\s*(.*)$", up)
            if m:
                key = "macroSoftLimitBlocked"
                notice = _macro_soft_limit_notice(
                    m.group(1) or m.group(2) or "", self._last_pos,
                    bool(self._flags.get("jobRunning")))
        if key is None:
            return
        now = time.monotonic()
        if now - self._motion_error_at.get(key, 0.0) > 3.0:
            self._motion_error_at[key] = now
            self.motion_error.emit(*(notice or _MOTION_ERROR_NOTICES[key]))

    @property
    def last_alarm(self) -> tuple[int, float] | None:
        """(code, monotonic time) of the last ``ALARM:N`` seen, or None."""
        return self._last_alarm

    def _route_cpuc(self, p: dict) -> None:
        """A reply from CPU-C (galvo / laser). Only the galvo power state is
        tracked here; everything else is logged and dropped."""
        if "galvoPower" in p:
            state = bool(p["galvoPower"])
            if state != self._galvo_power:
                self._galvo_power = state
                self.galvo_power_changed.emit(state)
        if "laserInterlock" in p:
            relays = (bool(p.get("laserInterlock")),
                      bool(p.get("laserMainPower")),
                      bool(p.get("laserRemoteOn")))
            # None for any half-way state, not just while stepping: a relay
            # closed by hand leaves the laser in a condition no button should
            # claim is simply "on" or "off".
            powered = True if all(relays) else (False if not any(relays) else None)
            seq = int(p.get("laserSequence") or 0)
            if (powered, seq) != (self._laser_power, self._laser_seq):
                self._laser_power, self._laser_seq = powered, seq
                self.laser_power_changed.emit(powered, seq)
            if seq:
                # Follow a running sequence closely. The background poll runs
                # every couple of seconds and the first step lasts one, so the
                # display would jump from OFF to "main power" and never show
                # the interlock closing -- while the operator hears the relay.
                # Only while a sequence is live, so this adds no idle traffic.
                QTimer.singleShot(400, lambda: self.request_galvo_status(silent=True))

        if "laserRedLight" in p:
            red = bool(p["laserRedLight"])
            if red != self._laser_red:
                self._laser_red = red
                self.laser_red_light_changed.emit(red)

        # The arm, read back rather than remembered. CPU-C clears it by itself on
        # several paths the app never hears about directly -- the supply dropping,
        # a program finishing, a scan refused on a bad line -- so the button has to
        # follow the machine and never the other way round.
        if "laserArmed" in p:
            armed = bool(p["laserArmed"])
            if armed != self._laser_armed:
                self._laser_armed = armed
                self.laser_armed_changed.emit(armed)

        # The fiber's own setpoint, read back from CPU-C. Before the
        # galvoX/galvoY block below, which returns early on a malformed pair --
        # anything after it would be skipped on the one reply most likely to be
        # truncated.
        if "laserPower" in p:
            try:
                pct = float(p["laserPower"])
            except (TypeError, ValueError):
                pct = None
            gate = bool(p.get("laserGate"))
            if pct is not None and (pct, gate) != (self._fiber_power,
                                                   self._fiber_gate):
                self._fiber_power, self._fiber_gate = pct, gate
                self.fiber_power_changed.emit(pct, gate)

        if "galvoX" in p and "galvoY" in p:
            try:
                gx, gy = float(p["galvoX"]), float(p["galvoY"])
            except (TypeError, ValueError):
                return
            if (gx, gy) != self._galvo_pos:
                self._galvo_pos = (gx, gy)
                self.galvo_position_changed.emit(gx, gy)

    def _route(self, line: str) -> None:
        rx_label = "[RX]"
        rx_color = self.C_RX

        # Unblock transfer
        if self._transfer_active and '"result":"success"' in line:
            self._transfer_event.set()

        try:
            p = json.loads(line)
        except json.JSONDecodeError:
            # A file list cut off by the firmware's 8 KB reply limit.
            p = _salvage_file_list(line)

        # CPU-C's replies ride the same stream, tagged by CPU-B's mirror. They
        # must not fall through to the parsing below: CPU-C answers
        # getFirmwareVersion too, and its version would land in the machine
        # info as if it were CPU-B's.
        if isinstance(p, dict) and p.get("from") == "cpuc":
            self._route_cpuc(p)
            # The galvo status poll runs every couple of seconds and its reply
            # is twelve fields long. request_galvo_status(silent=True) kept the
            # REQUEST out of the log but nothing kept out the ANSWER, so the
            # console scrolled past anything the operator typed. Hidden like
            # the other polled getters -- and shown, like them, when it answers
            # something the user sent by hand.
            if "event" not in p and _CPUC_STATUS_KEYS.issubset(p.keys()):
                return self._echo_if_asked(p, "[CPU-C]", rx_color)
            self.log_received.emit(f"[CPU-C] {line}", rx_color)
            return
        if not isinstance(p, dict):
            # NOT `p is None`. json.loads() succeeds on a bare JSON scalar and
            # hands back a str/int/bool, which used to sail past that check and
            # reach p.get("result") below -- AttributeError, which killed the
            # reader and dropped the link. Anything that is not an object has
            # nothing to route, so it goes down the raw-text path.
            #
            # A `$N=value` line from a `$$` listing: remember it, then log it
            # like any other raw reply below.
            m = _GRBL_SETTING_RE.match(line.strip())
            if m:
                n, v = int(m.group(1)), float(m.group(2))
                self._grbl_settings[n] = v
                self.grbl_setting_received.emit(n, v)
            # Raw non-JSON line. GRBL "ok"/"error:N" are genuine replies to a
            # G-code line we sent, so they claim the pending user request. But
            # unsolicited controller pushes (ALARM:*, status <...>, [MSG:...],
            # the reset banner) are async — pairing them with the last click
            # would falsely imply causation, so log them alone and leave the
            # pending queue untouched.
            self._note_grbl_limit(line.strip())
            if _is_unsolicited_grbl_push(line.strip()):
                self.log_received.emit(f"{rx_label} {line}", rx_color)
                return
            req = self._pop_pending_user_req()
            text = f"{rx_label} {line}"
            self.log_received.emit(f"{text} <= {req}" if req else text, rx_color)
            return
        list_truncated = (isinstance(p, dict)
                          and bool(p.pop("_truncated", False)))

        ok = p.get("result") == "success"

        # Chamber oxygen. This is CPU-B's OWN sensor, so it is routed here and
        # not in _route_cpuc: that method only ever sees replies tagged
        # `"from":"cpuc"`, and a getOxygen reply carries no such tag, so a copy
        # of this placed there is simply never reached.
        #
        # The failure replies are routed too, and map to None. A sensor that has
        # stopped answering has to clear the reading rather than leave the last
        # good number sitting on screen looking live -- on a machine that melts
        # metal under inert gas, a stale oxygen number is worse than none.
        if "oxygenPercent" in p:
            try:
                percent = float(p["oxygenPercent"])
            except (TypeError, ValueError):
                percent = None
            if percent != self._oxygen_percent:
                self._oxygen_percent = percent
                self.oxygen_changed.emit(percent)
        elif p.get("error") in ("o2SensorNotFound", "o2SensorNoReply",
                                "o2SensorBadChecksum"):
            if self._oxygen_percent is not None:
                self._oxygen_percent = None
                self.oxygen_changed.emit(None)

        # Machine status
        if ok and "machineStatus" in p:
            s = _normalize_machine_status(p["machineStatus"])
            # While homing, keep reporting "home" (the real state is queued and
            # would otherwise show a stale Idle/Alarm). An alarm ends homing so
            # a genuine fault is surfaced (mobile parity).
            if self._homing:
                if s == "Alarm":
                    self._end_homing()
                else:
                    s = "Home"
            if s == "Alarm" and self._job_watch is not None:
                self._job_watch["stopped"] = True
            if s != self._last_status:
                self._last_status = s
                self.machine_status_changed.emit(s)

        # Positions
        pos_keys = {"machinePositionX", "machinePositionY", "machinePositionZ",
                    "machinePositionA",  "machinePositionB",
                    "jobPositionX",     "jobPositionY",     "jobPositionZ",
                    "jobPositionA",      "jobPositionB"}
        if ok and pos_keys.intersection(p):
            pos = {
                "mx": p.get("machinePositionX", self._last_pos.get("mx", 0.0)),
                "my": p.get("machinePositionY", self._last_pos.get("my", 0.0)),
                "mz": p.get("machinePositionZ", self._last_pos.get("mz", 0.0)),
                "ma": p.get("machinePositionA", self._last_pos.get("ma", 0.0)),
                "mb": p.get("machinePositionB", self._last_pos.get("mb", 0.0)),
                "jx": p.get("jobPositionX",     self._last_pos.get("jx", 0.0)),
                "jy": p.get("jobPositionY",     self._last_pos.get("jy", 0.0)),
                "jz": p.get("jobPositionZ",     self._last_pos.get("jz", 0.0)),
                "ja": p.get("jobPositionA",     self._last_pos.get("ja", 0.0)),
                "jb": p.get("jobPositionB",     self._last_pos.get("jb", 0.0)),
            }
            if pos != self._last_pos:
                self._last_pos = pos
                self.position_changed.emit(pos)

        # Feed rate
        if ok and "currentFeedRate" in p:
            try:
                self.feed_rate_changed.emit(int(p["currentFeedRate"]))
            except (TypeError, ValueError):
                pass

        # Diode laser power. grbl calls this the spindle speed, and CPU-B
        # passes the name through; on this machine that output drives the
        # diode. Emitted unconditionally rather than on a change, because the
        # read-out has nothing else to seed it from on reconnect.
        if ok and "currentSpindleRPM" in p:
            try:
                pct = float(p["currentSpindleRPM"])
            except (TypeError, ValueError):
                pct = None
            if pct is not None and pct != self._diode_power:
                self._diode_power = pct
                self.diode_power_changed.emit(pct)

        # Overrides
        if ok and "feedRateOverride" in p:
            try:
                self.feed_override_changed.emit(int(p["feedRateOverride"]))
            except (TypeError, ValueError):
                pass

        # Procedure completion messages (probe macros, homing)
        mtype = p.get("type")
        if isinstance(mtype, str) and mtype in _COMPLETION_TYPES:
            result = str(p.get("result", ""))
            if mtype == "homingCompleted":
                # Homing finished — drop the local HOMING override; the next
                # status poll surfaces the real (Idle/Alarm) state.
                self._end_homing()
            self.procedure_completed.emit(mtype, result, p)
            self.log_received.emit(f"{rx_label} {line}", rx_color)
            return

        # Boolean machine flags
        changed_flags = {}
        for k in _FLAG_KEYS:
            if k in p and isinstance(p[k], bool) and self._flags.get(k) != p[k]:
                self._flags[k] = p[k]
                changed_flags[k] = p[k]
        if changed_flags:
            self.machine_flags_changed.emit(changed_flags)
            self._watch_job(changed_flags)

        # Job progress (suppressed during downloads — their chunks reuse the
        # currentFileLine/totalFileLines keys and would move the job bar)
        if (self._download_name is None
                and ("currentFileLine" in p or "jobProgress" in p
                     or "totalFileLines" in p)):
            jp = dict(self._job_progress)
            try:
                if "currentFileLine" in p:
                    jp["currentLine"] = int(p["currentFileLine"])
                if "totalFileLines" in p:
                    jp["totalLines"] = int(p["totalFileLines"])
                if "estimatedRemainingSeconds" in p:
                    jp["etaSeconds"] = max(0, int(p["estimatedRemainingSeconds"]))
                if "jobProgress" in p:
                    jp["percent"] = max(0, min(100, int(p["jobProgress"])))
                elif jp["totalLines"] > 0:
                    jp["percent"] = max(0, min(100, round(jp["currentLine"] * 100 / jp["totalLines"])))
            except (TypeError, ValueError):
                pass
            if self._job_watch is not None:
                self._job_watch["peak"] = max(self._job_watch["peak"],
                                              int(jp.get("percent", 0) or 0))
            if jp != self._job_progress:
                self._job_progress = jp
                self.job_progress_changed.emit(dict(jp))

        # Machine identity / stats / persistent hardware settings
        info_changed = {}
        for k in ("machineName", "firmwareVersion", "deviceId",
                  "powerOnHours", "runHours", "jobCount",
                  "probeHeight"):
            if k in p and self._machine_info.get(k) != p[k]:
                self._machine_info[k] = p[k]
                info_changed[k] = p[k]
        if info_changed:
            self.machine_info_changed.emit(dict(self._machine_info))

        # Firmware debugging switches. Emitted on every reply, not on change:
        # a set is only answered with a bare success, so the re-read after it
        # is what confirms the switch, even when nothing changed.
        if ok and "debuggingBase" in p:
            self.debugging_settings_received.emit(
                {k: bool(p[k]) for k in DEBUGGING_KEYS if k in p})

        if ok and "machineStatus" not in p:
            # The opened file's MIN/MAX. Keyed on fileMinXmm, which no other
            # reply carries; `openedFileName` alone would also match a plain
            # file-name poll.
            if "fileMinXmm" in p:
                self.opened_file_bounds_received.emit(dict(p))
                return self._echo_if_asked(p, rx_label, rx_color)

        # Stored file hash (gcodeFileHash) — background integrity checks.
        if ok and "fileSha256" in p:
            fname = str(p.get("fileName", ""))
            sha = str(p.get("fileSha256", "")).strip().lower()
            try:
                self._hash_req_names.remove(fname)
            except ValueError:
                pass
            expected = self._pending_hash_check.pop(fname, None)
            if expected is not None:
                # Download just completed: record the firmware hash so cache
                # freshness can later be checked hash-to-hash (downloads are
                # normalized — blank/comment lines are not transferred — so a
                # local digest only matches for comment-free files).
                self._store_fw_hash(fname, sha)
                if expected == sha:
                    self.log_received.emit(
                        f"[Download] {fname} hash verified", self.C_INFO)
            self.file_hash_received.emit(fname, sha)
            return  # silent

        # Job history pages
        if ok and isinstance(p.get("jobHistory"), list):
            self.job_history_received.emit(p)
            return

        # Download start-ack: {fileName, totalFileLines} without fcl → pull 1st chunk
        if (self._download_name is not None and ok and not self._download_started
                and "fileName" in p and "totalFileLines" in p and "fcl" not in p):
            # totalFileLines is 0 ("unknown") for big files on current
            # firmware; progress then comes from downloadedBytes / fileSize.
            for attr, key in (("_download_total", "totalFileLines"),
                              ("_download_size", "fileSize")):
                try:
                    setattr(self, attr, max(0, int(p.get(key) or 0)))
                except (TypeError, ValueError):
                    setattr(self, attr, 0)
            self._download_started = True
            self._request_download_chunk()
            return

        # Download chunk: {fcl, eof} → store, then pull the next one
        if self._download_name is not None and isinstance(p.get("fcl"), str):
            self._download_chunk(p)
            return

        # Download failure (e.g. fileNotFound) while a download is pending
        if (self._download_name is not None and not ok
                and (p.get("error") in ("fileNotFound", "noFileDownloadInProgress")
                     or (not self._download_started and p.get("error") in (
                         "fileTransferInProgress", "fileDownloadInProgress")))):
            self._download_failed()
            return

        # File list (firmware uses "fileList"; older payloads used "gcodeFileList")
        if ok and ("fileList" in p or "gcodeFileList" in p):
            files = p.get("fileList", p.get("gcodeFileList"))
            if isinstance(files, list):
                self._file_meta = {
                    f.get("fileName", ""): f for f in files if isinstance(f, dict)
                }
                snap = tuple(
                    (f.get("fileName", ""), f.get("fileSize", 0), f.get("fileDate", ""))
                    for f in files if isinstance(f, dict)
                ) + (("__truncated__", list_truncated, ""),)
                if list_truncated != self._file_list_truncated:
                    self._file_list_truncated = list_truncated
                    if list_truncated:
                        self.log_received.emit(
                            f"[Files] The machine's file list is cut off at its "
                            f"8 KB reply limit: {len(files)} files listed, any "
                            f"after {files[-1].get('fileName', '?') if files else '?'} "
                            f"are missing. Delete old files to see them.",
                            self.C_WARN)
                if snap != self._file_list_snapshot:
                    self._file_list_snapshot = snap
                    self.file_list_changed.emit(files)
            return self._echo_if_asked(p, rx_label, rx_color)

        # Opened file (key varies: openedFileName / openedGcodeFileName)
        if ok and ("openedFileName" in p or "openedGcodeFileName" in p):
            name = str(p.get("openedFileName", p.get("openedGcodeFileName"))).strip() or None
            self._set_opened_file(name)
            return self._echo_if_asked(p, rx_label, rx_color)

        # User-facing motion rejections (mobile parity, App.tsx ~9491): the
        # firmware refused a move/jog. Surfaced as a popup, throttled per error
        # so a held jog's stream of rejections notifies only once.
        if not ok:
            err = p.get("error")
            # A rejected upload. Handled before the motion notices because the
            # worker thread is blocked on an ack that is never coming, and the
            # cost of not noticing is not just a missing message: it streams
            # the rest of the file at one five-second timeout per chunk into a
            # machine that has already deleted the temp file, then reports the
            # upload complete. See _fail_transfer.
            if self._transfer_active and err in _TRANSFER_ERROR_NOTICES:
                self._fail_transfer(err, p)
            notice = _MOTION_ERROR_NOTICES.get(err)
            if notice is not None:
                now = time.monotonic()
                if now - self._motion_error_at.get(err, 0.0) > 3.0:
                    self._motion_error_at[err] = now
                    self.motion_error.emit(*notice)

        # Expected polling miss: bare fileNotFound / noFileOpened /
        # fileHashNotFound (see USER_REQ_REPLY_WINDOW_S). fileNotFound doubles
        # as "no file open" for the openedGcodeFileName poll, so it also
        # clears the opened file. Shown only when a user request claims it.
        poll_miss = (not ok and len(p) == 2
                     and p.get("error") in ("fileNotFound", "noFileOpened",
                                            "fileHashNotFound"))
        if poll_miss:
            err = p.get("error")
            # Claim the answering user request BEFORE the side effects below:
            # closing the file has its own pending entry, which must
            # not be attributed to this (earlier) reply.
            req = self._pop_pending_user_req()
            # Only an UNCLAIMED fileNotFound is the openedGcodeFileName poll
            # miss — the same bare payload also answers user requests like
            # openGcodeFile/deleteGcodeFile on a missing file, and treating
            # those as "file closed" would wrongly clear the height map.
            if err == "fileNotFound" and req is None:
                self._set_opened_file(None)
            if err == "fileHashNotFound":
                from_download = bool(self._pending_hash_check)
                self._pending_hash_check.clear()
                if self._hash_req_names:
                    fname = self._hash_req_names.popleft()
                    if from_download:
                        self.log_received.emit(
                            f"[Download] {fname}: no stored hash on the machine "
                            f"(older file) — skipping verification", self.C_INFO)
                    # "" tells listeners the machine cannot verify this file.
                    self.file_hash_received.emit(fname, "")
                return
            if req is not None:
                self.log_received.emit(
                    f"{rx_label} {json.dumps(p, separators=(',', ':'))} <= {req}",
                    rx_color)
            return

        # Silent-key responses: the poll's own traffic, kept out of the log —
        # unless this one is the answer to something the user sent.
        if ok and _SILENT_KEYS.intersection(p.keys()):
            return self._echo_if_asked(p, rx_label, rx_color)

        # Everything else → log, tagged with the user request it answers when
        # one is pending; bare success acks from silent sends (jog keep-alives,
        # connect-time setup) stay silent.
        req = self._pop_pending_user_req()
        if ok and len(p) == 1 and req is None:
            return
        text = f"{rx_label} {json.dumps(p, separators=(',', ':'))}"
        self.log_received.emit(f"{text} <= {req}" if req else text, rx_color)

    # ── Transport callbacks ───────────────────────────────────────────────

    def _on_serial_line(self, line: str) -> None:
        # A parse failure on ONE line must not take the link down. This used to
        # propagate out of the reader and the app dropped the connection, which
        # on a laser machine is the worst possible response to a line it did
        # not recognise. Logged, not swallowed, so the offending line is
        # visible in the Console.
        try:
            self._route(line)
        except Exception as exc:                      # noqa: BLE001
            self.log_received.emit(
                f"[RX] unroutable line ({type(exc).__name__}: {exc}): {line}",
                self.C_ERR)

    def _watch_job(self, changed: dict) -> None:
        """Follow a job from jobRunning=true to its end (job_finished).

        Pause and resume keep the same job: jobRunning drops while paused, so
        the end is only judged once neither flag is set, and only after
        JOB_END_SETTLE_MS, in case jobPaused trails jobRunning by a poll."""
        if changed.get("jobRunning") is True:
            self._job_end_timer.stop()
            if self._job_watch is not None:
                self._job_watch.pop("ended", None)     # resumed: not over
            if self._job_watch is None:
                self._job_watch = {"file": self._opened_file or "",
                                   "started": time.monotonic(),
                                   "stopped": False, "peak": 0}
        elif (self._job_watch is not None
              and not self._flags.get("jobRunning")
              and not self._flags.get("jobPaused")):
            # the job ended NOW; the timer only confirms it is not a pause,
            # so its settle time must not count as run time
            self._job_watch.setdefault("ended", time.monotonic())
            self._job_end_timer.start()

    def _confirm_job_end(self) -> None:
        watch, self._job_watch = self._job_watch, None
        if watch is None:
            return
        if self._flags.get("jobRunning") or self._flags.get("jobPaused"):
            self._job_watch = watch          # back on (resume): keep watching
            return

        # The build is genuinely over, so put the arm down.
        #
        # CPU-C cannot do this itself, and that is not a gap in it. CPU-B streams
        # ONE layer's galvo block at a time and keeps the M600 for itself, so every
        # layer ends by running out of buffer and is reported as `programComplete`
        # with layer 0 -- CPU-C cannot tell the last layer from the first. It did
        # disarm on that event for an hour on 2026-12-14, and every build went dark
        # after layer one.
        #
        # This app is the only part of the system that knows a BUILD ended, so the
        # disarm belongs here. It is a courtesy, not the safety mechanism: the
        # operator's own disarm is that. It runs after a stop as well as after a
        # clean finish, so neither is a special case anyone has to remember.
        if self._laser_armed:
            self.set_laser_armed(False)

        peak = watch["peak"]
        if watch["stopped"] or (0 < peak < JOB_DONE_MIN_PERCENT):
            return
        self.job_finished.emit(watch["file"],
                               watch.get("ended", time.monotonic()) - watch["started"])

    def job_elapsed(self) -> float | None:
        """Seconds the job being watched has run so far, or None."""
        w = self._job_watch
        return None if w is None else time.monotonic() - w["started"]

    def _reset_machine_state(self) -> None:
        """Forget the accumulated machine snapshot (flags + status) so the next
        (re)connection re-emits them as changes. machine_flags_changed and
        machine_status_changed only fire on a *delta*, so without this a
        reconnect to a machine in the same state would silently skip them —
        which is how the initial homing overlay could fail to reappear on
        reconnect (its homed state never re-arrived)."""
        if self._flags:
            self._flags = {}
        self._last_status = None
        # GRBL settings belong to the machine just left; re-read on demand.
        self._grbl_settings = {}
        # The galvo state belonged to that link too. Back to "not known yet"
        # rather than a stale ON, which would read as a powered scan head.
        if self._galvo_power is not None:
            self._galvo_power = None
            self.galvo_power_changed.emit(None)
        # Same for the arm, and for a stronger reason: a button still reading
        # ARMED after the link went down claims something about a 200 W laser
        # that nothing on this end can still see. Forget it; the first status
        # read after a reconnect says what is actually true.
        if self._laser_armed:
            self._laser_armed = False
            self.laser_armed_changed.emit(False)
        # Also the tool length: it is emitted on a delta too, so a machine
        # reporting the same length as the last one would never re-emit and
        # the card would sit on its placeholder for good.
        self._end_homing()
        # A job seen only up to a disconnect has no known ending.
        self._job_watch = None
        self._job_end_timer.stop()

    def _on_serial_state(self, connected: bool, msg: str) -> None:
        self._serial_connected = connected
        self._pending_user_reqs.clear()
        self._last_override_reset_file = None
        self._reset_machine_state()
        if connected:
            # A cable turned up while the developer offline mode was simulating
            # a machine — drop the simulation first, so the identity/flags below
            # land on a clean slate and serial_state_changed (emitted at the end
            # of this handler) is what announces the link.
            self._leave_offline_for_real_link()
            # Ask the firmware to reply in JSON, then identify the device.
            self._send_silent({"type": "set", "setType": "setJsonSettings",
                               "jsonResponse": True})
            self._send_silent({"type": "get", "getType": "deviceId"})
            self._send_silent({"type": "get", "getType": "machineName"})
            # Enforce default overrides on every (re)connect (Android parity).
            self._reset_overrides()
        self._sync_poll_timer()
        self.serial_state_changed.emit(connected, msg)
        color = self.C_INFO
        self.log_received.emit(f"[Serial] {msg}", color)

    def _on_probe_status(self, msg: str) -> None:
        self.log_received.emit(f"[Discovery] {msg}", self.C_INFO)

    def _sync_poll_timer(self) -> None:
        """Run the poll timer iff serial is connected."""
        active = self._serial.is_connected
        if active and not self._poll_timer.isActive():
            self._poll_timer.start()
        elif not active and self._poll_timer.isActive():
            self._poll_timer.stop()

    # ── File transfer ─────────────────────────────────────────────────────

    def _raw_send(self, obj: dict) -> None:
        msg = json.dumps(obj, separators=(",", ":"))
        if self._serial.is_connected:
            self._serial.send(msg)

    def _transfer_worker(self, lines: list, filename: str, file_date: str) -> None:
        import time
        CHUNK = 50
        self._transfer_active = True
        self._transfer_event.clear()
        self._abort_transfer = False
        self._transfer_error = None
        # transfer_done fires from the finally block for success, abort AND
        # error alike, so callers that need to act only on a completed upload
        # (deleting a staged CAM export, say) have to check this afterwards.
        ok = False

        try:
            self._raw_send({"type": "command", "commandType": "abortFileTransfer"})
            time.sleep(0.5)
            self._raw_send({"type": "command", "commandType": "startFileTransfer",
                            "filename": filename, "filelines": len(lines),
                            "fileDate": file_date})
            time.sleep(0.5)
            self._transfer_event.clear()

            sent = 0
            while sent < len(lines) and not self._abort_transfer:
                end = min(sent + CHUNK, len(lines))
                payload = "|".join(lines[sent:end])
                self._raw_send({"type": "fc", "fcl": payload})
                sent = end
                self.transfer_progress.emit(sent)
                last = sent >= len(lines)
                if last:
                    # The ack to the last chunk only comes once the machine
                    # has copied and hashed the whole file (see
                    # TRANSFER_FINALIZE_TIMEOUT_S). Keep the link quiet until
                    # then: the poll stays off while _transfer_active is set.
                    self.transfer_finalizing.emit()
                wait_s = TRANSFER_FINALIZE_TIMEOUT_S if last else 5.0
                if not self._transfer_event.wait(timeout=wait_s):
                    self.log_received.emit(
                        "[Transfer] Warning: no ack – continuing…", self.C_WARN
                    )
                self._transfer_event.clear()

            if not self._abort_transfer:
                ok = True
                self.log_received.emit(
                    f"[Transfer] Complete → {filename}", self.C_TX
                )
        except Exception as exc:
            self.log_received.emit(f"[Transfer] Error: {exc}", self.C_ERR)
        finally:
            self._last_transfer_ok = ok
            # Re-emit the next file list even if unchanged: the file manager
            # holds a "processing" row until a post-upload list names the file.
            self._file_list_snapshot = ()
            self._transfer_active = False
            self._abort_transfer = False
            self.transfer_done.emit()
