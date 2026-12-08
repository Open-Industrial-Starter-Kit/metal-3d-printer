# Control Board V2 — Errata and Changes for the Next Revision

Faults **confirmed on the fitted board**, with the rework that makes V2 usable and the change
the next design should carry. This is deliberately separate from
[MetalPrinter_V2_Documentation.md](MetalPrinter_V2_Documentation.md) §11 *Open Points / To Verify*,
which collects things read off the schematic that still want checking. Everything here was measured.

| # | Part | Problem | Next revision |
| --- | --- | --- | --- |
| [1](#1-r17--delete-it) | **R17** | 8.2 Ω in series with the entire logic 5 V rail | **Delete.** Make `5V` and `MCU5V` one net |
| [2](#2-p2--the-ethernet-rail-has-no-default) | **P2** | 2-pin jumper gates the whole Ethernet rail, shipped unfitted | Net tie, or 0 Ω fitted by default |
| [3](#3-gp38gp39--the-laser-rs-232-pair-is-crossed) | **U15 / GP38-39** | RS-232 pair to the fiber laser is backwards vs the pin mux | Exchange the two connections at U15 |

---

## 1. R17 — delete it

**Confirmed 2026-12-08. This is the one that stops the machine running on its own power supply.**

As drawn, the logic 5 V path is:

```
24V --> pw1 (LM2596S-5.0, sheet 1 "24V to 5V") --> D3 --> L1 --> net 5V
     --> R17 (8R2, 1 W, 2512) --> net MCU5V --> J43 pin 3 ("5V-PWR")
```

`MCU5V` has exactly one destination, `J43` pin 3. `J43` pin 2 is `VSYS`, and `VSYS` feeds **all four**
NCP1117-3.3 regulators — U18 (CPU-A), U21 (CPU-B), U24 (CPU-C) and U27 (Ethernet). So in the
**5V-PWR** jumper position, which is the position the machine runs in, the entire board's logic
current passes through R17.

**Measured:** 1.46 V across R17 at ~180 mA, i.e. 8.1 Ω — the value is real. That put `TP21`
(U27's output, the Ethernet 3.3 V rail) at **2.8 V** idle and **2.4 V** with the Ethernet PHY
running, against the W5500's **2.97 V minimum**. All four regulators were in dropout. Moving `J43`
to **5V-USB**, which bypasses R17 entirely, gave 3.3 V — which is what isolated the resistor as the
cause.

It is also a thermal fault waiting to happen. 8.2 Ω at a 1 W rating reaches its full rated
dissipation at only **349 mA**, and idle draw alone was ~180 mA. A board with three MCUs working,
the galvo interface live and the Ethernet PHY up exceeds 349 mA, so the part would be run at or
over its rating in series with the whole machine.

**Rework on V2 (done, verified):** replace R17 with a **0 Ω 2512 or a short wire link**.

- Do **not** simply depopulate it. `MCU5V`'s only source is net `5V` *through* R17, so open pads
  kill the 5V-PWR input and the board will only ever run from USB.
- Do **not** use a solder bridge. A 2512 land pattern leaves 4–5 mm between pads; a bridge that
  wide is a joint that will crack open intermittently under full load.

After the rework, on 5V-PWR: `TP21` = **3.29 V**, Ethernet `linkUp` true, `PHYCFGR` = 0xBF
(100BASE-TX full duplex), 24 V input current 70 mA. Before it: 2.4 V and 68 mA.

**Next revision:** remove R17 and join `5V` to `MCU5V` as a single net. Nothing is lost — fault
protection on this rail already comes from the LM2596's own current limit and the single 24 V
cartridge fuse upstream. If a protective or sensing element is genuinely wanted there, use a
polyfuse or a low-side sense resistor sized for the board's full current, not a dropper.

---

## 2. P2 — the Ethernet rail has no default

**Confirmed 2026-12-08.**

```
VSYS --> U27 (NCP1117-3.3) --> TP21 --> P2 (2-pin header, TSW-102-26-G-S) --> 3V3E --> FB1 --> 3V3EA
```

`P2` shipped **unfitted**, so the entire W5500 domain had never been powered. Every symptom traced
back to it: no MagJack LED, Windows reporting "network cable unplugged", and CPU-B hanging at boot.

Two things make this worse than an ordinary missing jumper:

- **It fails misleadingly.** An unpowered W5500 still half-answers SPI through its ESD protection
  diodes, so a firmware probe reads a plausible `VERSIONR` = 0x04 and `begin()` succeeds. The chip
  looks present and healthy while its PHY is dead.
- **It bricked the board.** With the rail down, the driver's level-sensitive interrupt stays
  asserted forever and CPU-B never reaches `loop()` again — recoverable only via BOOTSEL. CPU-B
  firmware now guards against this by refusing to start Ethernet unless `INTn` reads HIGH, but the
  guard exists because of this footprint.

**Next revision:** make it a net tie, or a 0 Ω fitted by default. If the ability to isolate the
Ethernet rail is worth keeping, a 0 Ω plus a test point gives the same measurement access without
the boot trap — or keep the header but fit a shunt in production and say so on the silkscreen.

---

## 3. GP38/GP39 — the laser RS-232 pair is crossed

**Confirmed 2026-12-04 on the bench, not from the schematic alone.** Working around it in firmware,
so this is not urgent, but it should not be reproduced.

| CPU-C pin | net | U15 (SP3223EEA) pin | what that pin is |
| --- | --- | --- | --- |
| **GP38** | `RFL_UARTTX` (via R107, 0 Ω) | 15 = **R1OUT** | receiver **output** |
| **GP39** | `RFL_UARTRX` (via R108, 0 Ω) | 13 = **T1IN** | driver **input** |

The transceiver therefore wants CPU-C's **transmit on GP39** and its **receive on GP38**. The RP2350
function mux offers exactly the opposite and nothing else: GP38 can only be UART1 **TX** or CTS,
GP39 only UART1 **RX** or RTS. **Hardware UART1 cannot serve this link in either direction**, and it
fails silently — the code looks correct and the laser simply never replies.

It is also electrically wrong: configuring GP38 as UART1 TX parks a push-pull driver against the
transceiver's `R1OUT` through a 0 Ω link. That survived only because the SP3223 sits in
auto-shutdown while the laser is off. **Never set GP38 to a UART function on this board.**

**Workaround in V2 (in tree, working):** a PIO software UART on PIO0 —
`firmware/CPU-C/laser_uart.pio`, TX on GP39 and RX on GP38. The galvo owns PIO2.

**Next revision:** exchange the two connections at U15 so that **GP38 reaches T1IN (pin 13)** and
**GP39 reaches R1OUT (pin 15)**. A netlist change only, no part changes. The net names
`RFL_UARTTX` / `RFL_UARTRX` should be corrected to match at the same time, since they currently
describe the opposite of what the pins do.

---

## Schematic and silkscreen cleanups

Cosmetic, but each one has already cost debugging time:

- **Sheet 1** carries the heading *"AC-DC 5V/2A PCB-Mount Power Module"* over the LM2596S-5.0 block.
  The BOM contains no such module. The heading is leftover and should be deleted or moved to the
  reference-designs area of the sheet, so the buck's own block reads unambiguously. (Related:
  Documentation §11 item 2.)
- **The CPU-B sheet's current-sense block** is titled *"…monitoring the 48V DC"*; the board has only
  a 24 V input. (Documentation §11 item 1.)
- **`F1`/`F2` are the two clips of one cartridge holder**, not two fuses in series. The drawn
  cartridge body is a dotted graphic rather than a wire, which reads as two separate fuses at a
  glance. Worth annotating.
