#!/usr/bin/env python3
"""Draw the manual's two wiring sheets.

    python3 tools/build_wiring.py        # -> public/101_Wiring_AC.svg, 102_Wiring_DC.svg

These are connection diagrams, not circuit schematics: they say which cable
runs from which terminal to which device, and what each conductor is for. The
circuit itself is in pcb/MetalPrinter_V2_Schematic.pdf.

Where the content comes from, so it can be checked:

  * the board's connectors, their designators and their true positions -
    content/board_v2.json, read out of pcb/Step by tools/board_from_step.py;
  * what each connector does - pcb/MetalPrinter_V2_Documentation.md and the
    schematic sheets (sheet 1 system overview, 5 galvo, 6 fiber laser);
  * the cabinet, the mains side and the safety chain - the BOM's "Electrical
    cabinet" rows and ce/src/CE-02 (SF1-SF4, H11, H15) and CE-04;
  * what is fitted today versus planned - ce/src/CE-02 and the CE additions
    sheet of the BOM.

Anything the sources do not settle is drawn dashed and labelled "to confirm".
Nothing here is invented to fill a gap.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from svgkit import HEAD, INK, RULE, Sheet, WIRE  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
PUB = HERE / "public"
BOARD = json.loads((HERE / "content" / "board_v2.json").read_text())
STEPS = json.loads((HERE / "content" / "assembly_steps.json").read_text())


def frame(sheet, title, subtitle, revision):
    sheet.text(44, 52, title, size=27, fill=HEAD, weight="600")
    sheet.text(44, 78, subtitle, size=14, fill=INK)
    sheet.text(sheet.w - 44, 52, "OISK Metal 3D Printer", size=15, fill=HEAD,
               weight="600", anchor="end")
    sheet.text(sheet.w - 44, 72, revision, size=11, fill=RULE, anchor="end")
    sheet.line(44, 92, sheet.w - 44, 92, stroke=HEAD, width=2)


def legend(sheet, x, y, entries, title="Legend"):
    w = 250
    h = 30 + 19 * len(entries)
    sheet.rect(x, y, w, h, fill="#f4f4f2", stroke=RULE, width=1.4)
    sheet.text(x + 10, y + 20, title, size=12, weight="600", fill=HEAD)
    ty = y + 40
    for kind, label, dash in entries:
        sheet.line(x + 10, ty - 4, x + 44, ty - 4, stroke=WIRE.get(kind, kind),
                   width=3, dash=dash)
        sheet.text(x + 54, ty, label, size=11)
        ty += 19
    return h


# =========================================================== 10.1  AC side
def wiring_ac():
    s = Sheet(1740, 1130, "")
    frame(s, "10.1  Wiring, AC side",
          "230 V 50 Hz single phase, from the inlet to the 24 V supply - "
          "as fitted on the prototype",
          "Sources: BOM 'Electrical cabinet'; ce/CE-02 H11, H15, SF1; CE-04 A05, A07")

    row, bh = 190, 120

    inlet = s.block(60, row, 190, bh, "Mains inlet", [
        "230 V 50 Hz, 1 phase",
        "L / N / PE",
        "*Inlet type to confirm",
    ])
    rccb = s.block(330, row, 210, bh, "RCCB", [
        "Siemens 5SV3312-6",
        "2-pole, 25 A, 30 mA",
        "switches L and N",
    ], note="BOM No. 37")
    mcb1 = s.block(620, row, 200, bh, "MCB  B16", [
        "Siemens 5SL6116-6",
        "machine circuit",
    ], note="BOM No. 38")
    relay = s.block(900, row, 230, bh, "Mains relay  2 NO", [
        "Eltako R12-200-24V DC",
        "16 A / 250 V",
        "*switches L and N",
    ], note="BOM No. 41")
    psu = s.block(1210, row, 230, bh, "24 V main supply", [
        "Mean Well NDR-240-24",
        "24 V DC, 240 W (10 A)",
        "*interim - see note 3",
    ], note="BOM No. 42")

    yL = row + 54
    s.text(62, row - 14, "L", size=13, fill=WIRE["L"], weight="600")
    s.text(84, row - 14, "N", size=13, fill=WIRE["N"], weight="600")
    s.text(110, row - 14, "PE", size=13, fill=WIRE["PE"], weight="600")
    for a, b in ((inlet, rccb), (rccb, mcb1), (mcb1, relay), (relay, psu)):
        s.wire([(a[0] + a[2], yL), (b[0], yL)], "L", width=2.4)
        s.wire([(a[0] + a[2], yL + 22), (b[0], yL + 22)], "N", width=2.4)
    s.text(285, yL - 9, "L", size=12, fill=WIRE["L"], anchor="middle")
    s.text(285, yL + 38, "N", size=12, fill=WIRE["N"], anchor="middle")

    # 24 V out, to the DC sheet
    s.wire([(psu[0] + psu[2], yL), (1560, yL), (1560, yL + 46), (1660, yL + 46)],
           "24V", width=2.6)
    s.wire([(psu[0] + psu[2], yL + 22), (1535, yL + 22), (1535, yL + 72),
            (1660, yL + 72)], "0V", width=2.6)
    s.text(1660, yL + 42, "+24 V", size=12, fill=WIRE["24V"], weight="600", anchor="end")
    s.text(1660, yL + 92, "0 V", size=12, weight="600", anchor="end")
    s.text(1596, yL + 122, "to sheet 10.2", size=12, fill=HEAD, anchor="middle")

    # ------------------- control circuit: the E-stop and the relay coil
    ctl, ch = 400, 110
    s.text(60, ctl - 24, "Control circuit - what the E-stop actually interrupts",
           size=15, fill=HEAD, weight="600")

    hdr = s.block(60, ctl, 230, ch, "E-stop supply", [
        "Mean Well HDR-15-24",
        "24 V DC, 15 W, DIN rail",
    ], note="BOM No. 40")
    estop = s.block(360, ctl, 230, ch, "Emergency stop", [
        "front panel, 1 NC",
        "*device type to confirm",
    ], accent=WIRE["safety"], note="BOM No. 39")
    coil = s.block(900, ctl, 230, ch, "Relay coil  A1 / A2", [
        "Eltako R12-200",
        "24 V DC coil",
    ], accent=WIRE["safety"])

    # The coil supply is taken ahead of the relay's own contacts - it has to be:
    # a coil behind its own contact could never pick up.
    s.wire([(mcb1[0] + 40, row + bh), (mcb1[0] + 40, ctl - 55),
            (45, ctl - 55), (45, ctl + 55), (hdr[0], ctl + 55)], "L", width=2.0)
    s.text(mcb1[0] + 50, ctl - 61, "L, N taken ahead of the relay contacts",
           size=11, fill=WIRE["L"])
    s.wire([(hdr[0] + hdr[2], ctl + 55), (estop[0], ctl + 55)], "24V",
           width=2.4, label="+24 V")
    s.wire([(estop[0] + estop[2], ctl + 55), (coil[0], ctl + 55)], "safety",
           width=2.4, label="through the NC contact")
    s.wire([(coil[0] + 115, ctl + ch), (coil[0] + 115, ctl + ch + 50),
            (hdr[0] + 115, ctl + ch + 50), (hdr[0] + 115, ctl + ch)], "0V",
           width=2.2, label="0 V", label_side="below")
    # coil to its contacts, the way a relay is drawn
    s.line(coil[0] + 115, ctl, coil[0] + 115, row + bh, stroke=WIRE["safety"],
           width=1.8, dash="5 5")
    s.text(coil[0] + 126, ctl - 18, "coil energised -> both contacts closed",
           size=11, fill=WIRE["safety"])

    # ------------------- second circuit and the fibre source
    r3 = 650
    mcb2 = s.block(330, r3, 200, ch, "MCB  B16  (2nd)", [
        "Siemens 5SL6116-6",
        "*circuit to confirm",
    ], accent=RULE, dashed=True)
    fibre = s.block(620, r3, 600, ch, "Fibre laser source  (planned)", [
        "Raycus RFL-C200A, 220 V +/- 10 %, max. 1100 W, air-cooled",
        "*Whether the machine E-stop switches it is still open - CE-02 Q13",
    ], accent=RULE, dashed=True)
    s.wire([(mcb1[0] + 80, row + bh), (mcb1[0] + 80, r3 - 40),
            (mcb2[0] + 100, r3 - 40), (mcb2[0] + 100, r3)], "L", width=2.0)
    s.wire([(mcb2[0] + mcb2[2], r3 + 55), (fibre[0], r3 + 55)], "planned",
           dash="8 6", width=2.2)

    legend(s, 1440, 400, [
        ("L", "line, 230 V", None),
        ("N", "neutral", None),
        ("PE", "protective earth", None),
        ("24V", "+24 V DC", None),
        ("safety", "E-stop / safety path", None),
        ("planned", "planned, not fitted", "8 6"),
    ])
    s.block(1440, 650, 250, ch, "Rocker switch", [
        "left side of the housing",
        "*function to confirm",
    ], accent=RULE, dashed=True, note="BOM No. 43")

    # ------------------- protective earth
    pe = 850
    s.text(60, pe - 6, "Protective earth", size=15, fill=HEAD, weight="600")
    s.line(60, pe + 34, 1240, pe + 34, stroke=WIRE["PE"], width=4)
    s.text(70, pe + 26, "PE bar in the cabinet", size=12, fill=WIRE["PE"], weight="600")
    s.wire([(110, row + bh), (110, row + bh + 10), (20, row + bh + 10),
            (20, pe + 34)], "PE", width=2.4)
    for x, label in ((360, "cabinet"), (560, "frame"), (740, "panels"),
                     (900, "door"), (1090, "PSU and relay bodies")):
        s.wire([(x, pe + 34), (x, pe + 62)], "PE", width=2.2)
        s.text(x, pe + 80, label, size=11, anchor="middle", fill=WIRE["PE"])

    s.note(60, 960, 1620, "What this sheet is honest about", [
        "1  The E-stop is single channel, and the relay is neither force-guided nor monitored: a welded contact would go unnoticed. Releasing the E-stop re-energises the relay and the machine powers up again with no reset - Annex III 1.2.4.3 does not allow that. See ce/CE-02 SF1 and H11.",
        "2  CE-04 A05 and A07 replace this with a safety relay, two contactors with mirror contacts in series in L and N, and a manual reset button; the CE additions sheet of the BOM lists the parts. Until then: open the door only with the machine switched off at the E-stop and at the mains.",
        "3  The NDR-240-24 carries the board and about two drivers. Six drivers need roughly 15-24 A at 24 V, so a separate driver supply is needed - BOM No. 42. The E-stop does not stop the nitrogen: that valve is manual (CE-02 H25).",
        "4  Lab installation, not delivered: the containment tent frame and the ESD mats are bonded to the protective earth of the building installation, not to this cabinet.",
    ])
    return s


# =========================================================== 10.2  DC side
# The board is drawn where its connectors actually are: content/board_v2.json
# holds every designator's position in board millimetres, read out of
# pcb/Step by tools/board_from_step.py, so a wire on this sheet leaves the
# same corner of the board that it leaves on the bench.
SCALE = 2.8
BX, BY = 870.0, 600.0


def bx(mm):
    return BX + (mm - BOARD["board"]["x0"]) * SCALE


def by(mm):
    return BY + (BOARD["board"]["y1"] - mm) * SCALE


def at(designator):
    part = BOARD["parts"][designator]
    return bx(part["x"]), by(part["y"])


# What each connector is. Sources: the schematic sheets (1 system overview,
# 2 RS-485, 3 Ethernet, 4 RS-422, 5 galvo, 6 fibre laser) read against the
# board's own silkscreen in pcb/MetalPrinter_V2_IO_Annotated.png, and
# pcb/MetalPrinter_V2_Documentation.md section 9.
PORTS = {
    "J1":  ("24 V DC 10 A in", "CH5.08 screw"),
    "J8":  ("Limit X", "3-pin, 18 V"),
    "J10": ("Limit Y", "3-pin, 18 V"),
    "J16": ("Limit Z", "3-pin, 18 V"),
    "J20": ("Limit A", "3-pin, 18 V"),
    "J24": ("Limit B", "3-pin, 18 V"),
    "J29": ("Door", "3-pin, 18 V"),
    "J2":  ("NTC3950", "2-pin"),
    "J5":  ("O2 sensor, I2C", "4-pin"),
    "J9":  ("SDS011 dust", "4-pin"),
    "J6":  ("Extern I/O", "4-pin"),
    "J22": ("24 V lights", "2-pin"),
    "J25": ("24 V FAN#2", "2-pin"),
    "J26": ("24 V FAN#1", "2-pin"),
    "J21": ("5 V power LED", "2-pin"),
    "J15": ("X  STEP/DIR/EN", "4-pin, 5 V"),
    "J19": ("Y  STEP/DIR/EN", "4-pin, 5 V"),
    "J23": ("Z  STEP/DIR/EN", "4-pin, 5 V"),
    "J28": ("A  STEP/DIR/EN", "4-pin, 5 V"),
    "J27": ("B  STEP/DIR/EN", "4-pin, 5 V"),
    "J30": ("Laser #1 PWM", "0 / 5 V logic"),
    "J31": ("Laser #1 24 V", "CH5.08, via K1"),
    "J36": ("Galvo +/-15 V", "A3963WV-3P"),
    "J37": ("Galvo XY2-100", "DB15"),
    "J38": ("Fibre laser", "DB25"),
    "J32": ("Ethernet", "RJ45 MagJack"),
    "J33": ("RS-485", "4-pin"),
    "J35": ("RS-422", "RJ11"),
    "J45": ("Door, interlock 1", "2-pin"),
    "J46": ("Door, interlock 2", "2-pin"),
}


def wiring_dc():
    s = Sheet(2560, 1900, "", text_scale=1.35)
    frame(s, "10.2  Wiring, DC side",
          "24 V distribution, motion, end stops, sensors and the two laser "
          "configurations, around Control Board V2",
          "Connector positions read from pcb/Step; functions from the schematic "
          "sheets and pcb/MetalPrinter_V2_Documentation.md")

    # ------------------------------------------------------------- the board
    b = BOARD["board"]
    x0, y0 = bx(b["x0"]), by(b["y1"])
    x1, y1 = bx(b["x1"]), by(b["y0"])
    s.rect(x0, y0, x1 - x0, y1 - y0, fill="#ffffff", stroke=HEAD, width=2.4, rx=8)
    s.rect(x0 + 10, y0 + 10, x1 - x0 - 20, y1 - y0 - 20, fill="none",
           stroke="#dfe3e8", width=1.2, rx=6)
    s.text((x0 + x1) / 2, y0 + 60, "Metal 3D Printer Control Board V2",
           size=17, fill=HEAD, weight="600", anchor="middle")
    s.text((x0 + x1) / 2, y0 + 84,
           "CPU-A  motion (grblHAL)      CPU-B  supervisor      CPU-C  galvo and fibre laser",
           size=12, fill=RULE, anchor="middle")
    s.text(x0 + 22, y1 - 22,
           f"drawn to scale, {b['x1'] - b['x0']:.0f} x {b['y1'] - b['y0']:.0f} mm",
           size=11, fill=RULE)

    # on-board parts the wiring depends on, each at its own position
    for des, label, dx, dy in (("K1", "K1  laser #1 relay", 18, 46),
                               ("K4", "K4  interlock relay", -18, -44),
                               ("K2", "K2  REMOTE_ON", -18, -26),
                               ("K3", "K3  REMOTE_PWRON", -18, -8)):
        px, py = at(des)
        s.rect(px - 11, py - 11, 22, 22, fill="#fdf1e3", stroke=WIRE["safety"],
               width=1.6, rx=3)
        s.text(px + dx, py + dy, label, size=11, fill=WIRE["safety"],
               anchor="start" if dx > 0 else "end")
    fx, fy = at("F1")
    s.rect(fx - 6, fy - 9, 58, 18, fill="#fdeceb", stroke=WIRE["24V"], width=1.4, rx=3)
    s.text(fx + 62, fy + 5, "F1 / F2 hold one 5 x 20 cartridge - the board's only fuse",
           size=11, fill=WIRE["24V"])
    jx, jy = at("J43")
    s.circle(jx, jy, 5, fill="#ffffff", stroke=HEAD, width=1.6)
    s.text(jx + 12, jy - 12, "J43  5V-USB / 5V-PWR jumper - the machine runs on 5V-PWR",
           size=11, fill=HEAD)

    def pad(des, side, length=22):
        """Draw the connector where it is; return the point a wire leaves from."""
        px, py = at(des)
        s.circle(px, py, 5.5, fill="#ffffff", stroke=HEAD, width=2.0)
        if side == "up":
            s.text(px, py - 13, des, size=11, fill=HEAD, weight="600", anchor="middle")
            return (px, py - length)
        if side == "down":
            s.text(px, py + 21, des, size=11, fill=HEAD, weight="600", anchor="middle")
            return (px, py + length)
        if side == "left":
            s.text(px + 13, py + 4, des, size=11, fill=HEAD, weight="600")
            return (px - length, py)
        s.text(px - 13, py + 4, des, size=11, fill=HEAD, weight="600", anchor="end")
        return (px + length, py)

    # ------------------------------------------------- 24 V in and distribution
    s.block(60, 170, 300, 120, "From sheet 10.1", [
        "Mean Well NDR-240-24",
        "24 V DC, 240 W (10 A)",
        "switched by the mains relay",
    ])
    wago = s.block(60, 340, 300, 140, "24 V distribution", [
        "Wago DIN-rail terminals",
        "+24 V and 0 V rails",
        "*no per-circuit fusing",
    ], note="BOM No. 44")
    s.wire([(210, 290), (210, 340)], "24V", width=2.6)

    bus24, bus0 = 790, 818
    s.wire([(wago[0] + wago[2], 390), (bus24, 390), (bus24, 1180)], "24V", width=2.8)
    s.wire([(wago[0] + wago[2], 420), (bus0, 420), (bus0, 1180)], "0V", width=2.8)
    s.text(bus24 - 10, 374, "+24 V", size=12, fill=WIRE["24V"], weight="600", anchor="end")
    s.text(bus0 + 12, 440, "0 V", size=12, weight="600")

    # the only 24 V that goes INTO the board
    px, py = at("J1")
    pad("J1", "left")
    s.wire([(bus24, py - 8), (px - 9, py - 8)], "24V", width=2.6)
    s.wire([(bus0, py + 8), (px - 9, py + 8)], "0V", width=2.6)
    s.text(bus24 - 12, py - 20, "2 x 1.5 mm2 to J1", size=11,
           fill=WIRE["24V"], anchor="end")

    # ...and the 24 V the board gives back out, on its own headers
    aux = s.block(60, 540, 300, 210, "Cabinet fans, light, LED", [
        "FAN#1 and FAN#2  24 V",
        "ME45101V1-000U-A99 x 2",
        "chamber light     24 V",
        "power LED          5 V",
        "*fed from the board, not",
        "*from the Wago rail",
    ], note="BOM No. 55; CE-02 Q4")
    bundle = 848
    tops = []
    for des in ("J25", "J22", "J26", "J21"):
        px, py = at(des)
        pad(des, "left")
        kind = "signal" if des == "J21" else "24V"
        s.wire([(px - 9, py), (bundle, py)], kind, width=2.0)
        s.text(px + 54, py + 4, PORTS[des][0], size=11)
        tops.append(py)
    s.wire([(bundle, min(tops)), (bundle, max(tops))], "24V", width=2.0)
    s.wire([(bundle, 700), (aux[0] + aux[2], 700)], "24V", width=2.4)
    s.text(600, 692, "4 x 2-pin out", size=11, fill=WIRE["24V"], anchor="middle")

    # ------------------------------------------------------ end stops and door
    stops = s.block(1020, 340, 300, 230, "End stops  5 x SN04-P", [
        "inductive, 10-30 V, 3-wire",
        "18 V sensor supply from the",
        "board, signal back in",
        "NC (PNP) sends +24 V,",
        "NO (NPN) sends 0 V",
        "*SW1-SW6 pick NC or NO",
    ], note="BOM No. 46")
    for des in ("J8", "J10", "J16", "J20", "J24"):
        px, py = at(des)
        pad(des, "up")
        s.wire([(px, py - 9), (px, stops[1] + stops[3])], "signal", width=2.0)
        s.text(px, py - 32, PORTS[des][0].replace("Limit ", ""), size=11,
               fill=HEAD, anchor="middle")

    door = s.block(1420, 150, 420, 140, "Door switch  (planned)", [
        "EN ISO 14119 coded switch, 3 NC",
        "two contacts to J45 / J46, one to the K1 coil",
        "*not fitted - CE additions No. 1, CE-02 SF2",
    ], accent=RULE, dashed=True)
    px, py = at("J29")
    pad("J29", "up")
    s.wire([(px, py - 9), (px, 220), (door[0], 220)], "planned", dash="8 6", width=2.2)
    s.text(px - 14, 300, "J29 only reports the door to the firmware; "
           "it cuts nothing", size=11, fill=RULE, anchor="end")

    sens = s.block(1420, 340, 420, 230, "Chamber and cabinet sensors", [
        "NTC3950 thermistor                J2",
        "DFRobot SEN0465 O2, I2C           J5",
        "Nova Fitness SDS011 dust          J9",
        "Extern I/O                        J6",
        "*O2 below 0.5 % before a build starts",
    ], note="BOM No. 16, 47, 48")
    for des in ("J2", "J5", "J9", "J6"):
        px, py = at(des)
        pad(des, "up")
        s.wire([(px, py - 9), (px, sens[1] + sens[3])], "signal", width=2.0)

    # ------------------------------------------------------------- motion
    drv = s.block(300, 1340, 880, 250, "Stepper drivers  6 x CL57T", [
        "closed loop, external STEP / DIR / EN, 24 V",
        "X, Y, B drive the gantry and the recoater;  Z, A the two cylinders",
        "ENA is not wired by default - wire it so the door can disable the drives",
        "*6 drivers fitted against 5 axis headers: the 6th is still to confirm",
        "*about 3-4 A each at full load, so the interim supply carries roughly two",
    ], note="BOM No. 45; CE-02 SF3")
    s.wire([(bus24, 1180), (bus24, 1250), (470, 1250), (470, drv[1])], "24V", width=2.6)
    s.wire([(bus0, 1180), (bus0, 1218), (510, 1218), (510, drv[1])], "0V", width=2.6)
    s.text(540, 1242, "24 V to the driver supply terminals", size=11, fill=WIRE["24V"])
    lanes = {"J15": 640, "J19": 720, "J23": 800, "J28": 880, "J27": 960}
    for des, lane in lanes.items():
        px, py = at(des)
        pad(des, "down")
        s.wire([(px, py + 9), (px, 1150), (lane, 1150), (lane, drv[1])],
               "signal", width=2.0)
        s.text(lane, drv[1] - 10, PORTS[des][0][0], size=12, fill=HEAD,
               weight="600", anchor="middle")

    # ------------------------------------------------------------- comms
    comms = s.block(1215, 1180, 320, 230, "Operator and network", [
        "Ethernet, RJ45          J32",
        "RS-485 bus              J33",
        "RS-422, RJ11            J35",
        "3 x USB-C, one per CPU",
        "microSD on CPU-B",
        "*PC outside the tent, on USB",
    ], note="BOM No. 17, 18")
    for des in ("J33", "J32", "J35"):
        px, py = at(des)
        pad(des, "down")
        s.wire([(px, py + 9), (px, comms[1])], "signal", width=2.0)

    # ---------------------------------------------- configuration (a): diode
    diode = s.block(1920, 560, 440, 190, "Laser #1 - diode  (configuration a)", [
        "LASER TREE K60, 60 W, 450 nm",
        "24 V power through relay K1",
        "0 / 5 V PWM sets the power",
        "*fit a fuse in the wire leaving J31",
    ], note="BOM No. 1; CE-02 H01")
    px, py = at("J31")
    pad("J31", "right")
    s.wire([(px + 9, py), (diode[0], py)], "24V", width=2.4, label="24 V, switched")
    px, py = at("J30")
    pad("J30", "down")
    s.wire([(px, py + 9), (px, 1120)], "signal", width=2.0)
    s.tag(px + 12, 1120, "PWM to laser #1, configuration (a)", "signal")

    # ---------------------------------------------- configuration (b): galvo
    galvo = s.block(1920, 800, 440, 180, "Galvo scan head  (configuration b)", [
        "innoSCAN II-20, digital XY2-100",
        "DB15: CLK / SYNC / CHANX / CHANY,",
        "differential;  +/-15 V on its own cable,",
        "switched by K6 and K7 so the head",
        "starts unpowered",
    ], note="BOM No. 29, 32")
    px, py = at("J37")
    pad("J37", "right")
    s.wire([(px + 9, py), (1880, py), (1880, 900), (galvo[0], 900)], "signal", width=2.4)
    s.text(1872, py - 10, "shielded, metal Sub-D, max. 10 m", size=11,
           fill=WIRE["signal"], anchor="end")
    px, py = at("J36")
    pad("J36", "right")
    s.wire([(px + 9, py), (1855, py), (1855, 860), (galvo[0], 860)], "24V", width=2.2)
    s.text(1848, 852, "+/-15 V", size=11, fill=WIRE["24V"], anchor="end")

    # ---------------------------------------------- configuration (b): fibre
    fibre = s.block(1920, 1030, 580, 330, "Fibre laser - Raycus RFL-C200A  (configuration b)", [
        "DB25 control set, driven by CPU-C:",
        "   0-10 V analog power setpoint (from PWM_IN)",
        "   MOD+ / MOD-  modulation gate",
        "   Laser_EN, Err_RST, RED_Ctrl",
        "   REMOTE_ON (K2), REMOTE_PWRON (K3)",
        "   interlock 1A/1B and 2A/2B through K4",
        "   status opto inputs, 0-10 V feedback, RS-232",
        "*220 V supply - see sheet 10.1",
        "*Setpoint, gate and enable must all agree before it emits",
    ], note="BOM No. 28; CE-02 H02, H05")
    px, py = at("J38")
    pad("J38", "right")
    s.wire([(px + 9, py), (1890, py), (1890, 1090), (fibre[0], 1090)], "safety",
           width=2.6)
    s.text(1882, py - 10, "DB25", size=11, fill=WIRE["safety"], anchor="end")

    inter = s.block(1600, 1450, 640, 230, "Door interlock, two channels", [
        "Each Raycus interlock channel runs through one pole of K4 in series",
        "with a door-sensor connector: J45 is channel 1, J46 is channel 2. The",
        "laser cannot emit unless both are closed, in any control mode.",
        "*P5 and P6 are jumpers in parallel with J45 / J46. They bypass the door",
        "*sensors and must be removed on the delivered machine.",
        "*Never bridge the interlock to clear an alarm.",
    ], accent=WIRE["safety"], note="CE-02 H02, SF2")
    for des, lane, drop in (("J45", 1700, 21), ("J46", 1760, 40)):
        px, py = at(des)
        s.circle(px, py, 5.5, fill="#ffffff", stroke=HEAD, width=2.0)
        s.text(px, py + drop, des, size=11, fill=HEAD, weight="600", anchor="middle")
        s.wire([(px, py + 9), (px, 1420), (lane, 1420), (lane, inter[1])],
               "safety", width=2.2)
    for des in ("P5", "P6"):
        ppx, ppy = at(des)
        s.rect(ppx - 7, ppy - 5, 14, 10, fill="#ffffff", stroke=RULE, width=1.4, rx=2)
        s.text(ppx, ppy + 24, des, size=11, fill=RULE, anchor="middle")
    s.wire([(inter[0] + inter[2], 1540), (2300, 1540), (2300, 1370)], "safety", width=2.2)
    s.text(2312, 1470, "both channels to the DB25", size=11, fill=WIRE["safety"])

    legend(s, 60, 800, [
        ("24V", "+24 V DC", None),
        ("0V", "0 V", None),
        ("signal", "logic, sensor or data", None),
        ("safety", "laser interlock path", None),
        ("planned", "planned, not fitted", "8 6"),
    ])
    s.note(60, 970, 300, "Arming", [
        "Neither laser is armed by a job.",
        "Arming both lasers is a deliberate",
        "operator action, by design: no",
        "sliced program contains one.",
    ], accent=WIRE["safety"])

    s.note(60, 1730, 2440, "Before this is wired", [
        "1  The board's only fuse is the single 5 x 20 cartridge at F1/F2, and nothing downstream of it is fused per circuit. The 24 V diode-laser lead leaving J31 sits on that same rail: put a fuse in that wire.",
        "2  On the prototype nothing on this sheet cuts a laser in hardware when the door opens. J29 is an input to the firmware. The two fibre channels at J45/J46 are the hardware path, but no door sensor is fitted and P5/P6 still bypass them - ce/CE-02 SF2 and H02.",
        "3  The interim NDR-240-24 carries the board and about two drivers. Running six needs a separate driver supply - BOM No. 42, and note 3 on sheet 10.1.",
        "4  Erratum on this board revision: the fibre laser's RS-232 pair is crossed at U15, so CPU-C drives it with a PIO software UART. Never set GP38 to a UART function. See pcb/V2_ERRATA.md.",
    ])
    return s


if __name__ == "__main__":
    sheets = {"101_Wiring_AC": wiring_ac, "102_Wiring_DC": wiring_dc}
    # The app shows a wiring step's SVG by its step id, so a wiring step with
    # no sheet here is a step that renders nothing.
    missing = [s for s in STEPS["wiring_steps"] if s not in sheets]
    if missing:
        sys.exit(f"no sheet for wiring step(s): {', '.join(missing)}")
    for name, builder in sheets.items():
        path = PUB / f"{name}.svg"
        path.write_text(builder().render())
        print(f"{name}.svg written, {path.stat().st_size / 1000:.0f} kB")
