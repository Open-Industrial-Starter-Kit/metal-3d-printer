---
title: Preliminary Risk Assessment
subtitle: Risk assessment according to EN ISO 12100:2010, structured on the hazards of EN ISO/ASTM 52938-1:2025, with required performance levels of the safety functions
docid: CE-02
version: 0.1
date: 2026-12-07
status: Draft for joint review (InMachines / HSU) – preliminary, to be repeated on the final design
ap: AP 5.2 ("(vorläufige) Risikobewertung")
commit: 05e9131
---

# 1 Scope and method

**Object.** OISK Metal 3D Printer, prototype at commit `05e9131`, in both laser configurations: (a) diode configuration, LASER TREE K60, 60 W, 450 nm, moved by the X/Y gantry; (b) fiber configuration, Raycus RFL-C200A, 200 W, 1080 nm, with innoSCAN II galvo and F-theta lens. The machine includes the Control Board V2 with firmware for CPU-A, CPU-B and CPU-C. The gas plant, containment tent and air filter are assessed **at the interface**, because their inclusion in the machine scope is still open (see CE-03 §3).

**Why "preliminary".** Anlage N1 AP 5.2 asks for a preliminary risk assessment during development. The machine is a TRL 5 prototype. Several protective measures exist only as plans, and some design data are not documented yet (mass, 230 V wiring, enclosure material thickness). The assessment must be repeated on the final design before a declaration of conformity.

**Method.** EN ISO 12100:2010, clause 5: (1) determine the limits of the machine, (2) identify hazards over all life phases, (3) estimate risk, (4) evaluate risk, (5) reduce risk with the three-step method (inherently safe design → safeguarding → information for use). The hazard list follows the groups of EN ISO 12100 Annex B and the hazards that EN ISO/ASTM 52938-1 addresses for PBF-LB machines. The full text of EN ISO/ASTM 52938-1 was **not available** for this draft: once it is obtained, its Annex A must be checked line by line against Section 3.

**Risk estimation.** A simple matrix in the style of ISO/TR 14121-2:

| Severity S | Meaning | | Likelihood L | Meaning |
|---|---|---|---|---|
| 1 | Minor, first aid | | 1 | Very unlikely (requires several independent failures) |
| 2 | Reversible injury, lost time | | 2 | Unlikely (single failure or rare misuse) |
| 3 | Irreversible injury (e.g. eye damage, amputation of a finger, sensitisation) | | 3 | Possible (foreseeable misuse, occasional exposure) |
| 4 | Death or multiple serious injuries | | 4 | Likely (normal operation exposes the person) |

Risk R = S × L. [L] R ≤ 3: acceptable. [M] R = 4–6: reduce as far as practicable, residual risk to be documented. [H] R ≥ 8: not acceptable, must be reduced.

"Initial" is the risk of the design **without** the protective measure in question. "Residual" assumes the **planned** measures of the "Measures" column are implemented and validated. The "Prototype" column says what the current machine already has.

# 2 Limits of the machine

## 2.1 Use limits

| Item | Definition (proposal – to be agreed) |
|---|---|
| Intended use | Laser powder bed fusion of metal parts from **non-reactive** metal powders (validated: 316L / 1.4404, gas atomised, 10–45 µm) under nitrogen atmosphere, in professional environments |
| Not intended | Reactive or pyrophoric powders (aluminium, titanium, magnesium alloys) unless a separate assessment is done; argon-free operation with reactive alloys; operation with the door open; use in private households; use by children; use in explosive atmospheres |
| Users | Operators instructed by the machine owner (SMEs, FabLabs, makerspaces, university labs). Maintenance personnel with laser safety instruction. Builders of the open-source machine (assembly phase) |
| Foreseeable misuse | Defeating the door sensor (e.g. magnet, tape) to watch the process or speed up powder refill; running without nitrogen; opening the door straight after a build; handling powder without respiratory protection; using a household vacuum cleaner on powder; commanding the laser over Ethernet/USB while someone works at the open machine; flashing modified firmware; replacing the window with ordinary glass/acrylic; operating with a different laser module |
| Environment | Indoor, 15–30 °C, non-condensing, room with mechanical ventilation, mains 230 V 50 Hz, compressed air 8 bar or nitrogen supply |

## 2.2 Space limits

Machine footprint and operating area: **to be measured** on the final design. The prototype is used inside a containment tent, with the gas plant (compressor, membrane nitrogen generator, buffer tank, vacuum pump) outside the tent and the operator station *inside* the tent. Axis ranges: X 400 mm, Y 200 mm, Z 92 mm, A 102 mm, B (recoater) 425 mm; X/Y up to 60 000 mm/min at 6 000 mm/s², B at 2 000 mm/s².

## 2.3 Time limits

Build times of several hours (validated part: 463 layers, about 6 h); unattended operation during a build is foreseeable. Wear parts: recoater blade, PTFE inserts, seals, laser protective window, filter elements, O₂ sensor (life > 2 years per datasheet). Laser module life per manufacturer data.

## 2.4 Life phases considered

Transport · assembly and installation (including **self-build from the open-source files**) · commissioning · setup (powder loading, levelling, build plate fitting) · production (purge, build, cool-down) · part and powder removal · cleaning · maintenance and fault finding (including laser alignment and firmware update) · decommissioning and disposal (contaminated filters and powder).

# 3 Hazard identification, risk estimation and reduction

<div class="landscape small" markdown="1">

| ID | Group / life phase | Hazardous situation | Initial S·L | Measures (D = design, G = guard/safety function, I = information) | Prototype today | Residual S·L | EHSR / standard |
|---|---|---|---|---|---|---|---|
| **H01** | Laser / production | Direct or reflected beam of the 60 W 450 nm diode laser reaches eye or skin through an open door or a gap | 3·3 = 9 [H] | D: closed enclosure, no line of sight to the beam path; G: door interlock **SF2** cuts laser power in hardware (PLr d); I: Class 1 label, Class 4 inside | Stainless cabinet + window; door sensor read by software only | 3·1 = 3 [L] | 1.5.12 · EN 60825-1, EN ISO 11553-1 |
| **H02** | Laser / production | Invisible 1080 nm beam of the 200 W fiber laser escapes; no aversion reaction | 3·3 = 9 [H] | As H01; Raycus interlock loop wired through safety relay; guide (red pilot) beam only with door closed or in service mode | Interlock relay driven by CPU-C GPIO in series with door connectors A/B | 3·1 = 3 [L] | 1.5.12 · EN 60825-1, EN ISO 11553-1 |
| **H03** | Laser / production | Beam burns through enclosure wall or window when galvo/gantry stops with the laser on (static beam) | 3·2 = 6 [M] | D: enclosure and window assessed per **EN 60825-4** for the foreseeable exposure at 60 W and 200 W (time to burn-through > time to detection + shutdown); G: galvo/axis motion monitoring – laser off on stall or stream underrun | LS14 window rated D LB5 (450 nm) / DIRM LB5 (1064–1085 nm); no assessment | 3·1 = 3 [L] | 1.5.12 · EN 60825-4 |
| **H04** | Laser / setup, maintenance | Exposure during alignment, lens cleaning or window change with enclosure open | 3·3 = 9 [H] | G: service mode with laser power locked out, only pilot beam (Class 2 or lower) permitted; key-operated mode selector; I: laser safety officer, eyewear for both wavelengths, procedure | Not defined | 3·1 = 3 [L] (with procedure) | 1.2.5, 1.5.12 · EN ISO 11553-1 |
| **H05** | Laser / control | Laser fired by a remote command (Ethernet/USB/JSON API, G-code `M3`) while the door is open or a person is at the machine | 3·3 = 9 [H] | G: SF2 is hardware, independent of firmware commands; D: laser commands refused unless "machine ready" (door closed + reset) | `startJob`/`resumeJob` refuse with `doorOpen` only when `housingInstalled`; manual laser commands not gated | 3·1 = 3 [L] | 1.1.9, 1.2.1 |
| **H06** | Laser / production | Bright process light (melt pool, plasma) viewed through the window – glare, blue-light | 2·3 = 6 [M] | D: window filter attenuates process light; I: do not stare | LS14 amber window | 1·2 = 2 [L] | 1.5.10 |
| **H07** | Mechanical / setup | Fingers crushed or sheared between recoater blade (B axis, 425 mm travel) and cylinder edges or frame while refilling powder or levelling | 2·3 = 6 [M] | G: door interlock stops motion (**SF3**, PLr b); setup mode with reduced speed and hold-to-run; I: warning label | Motion with open door possible (`allowMotionWhenDoorOpen`) | 2·1 = 2 [L] | 1.3.7, 1.3.8 · EN ISO 14119, 13857 |
| **H08** | Mechanical / setup | Finger trapped between rising build/reservoir piston (Z/A ball screw, high force, slow) and cylinder rim | 2·2 = 4 [M] | As H07; D: soft-limits, no motion with door open in production mode | Inductive limit switches | 2·1 = 2 [L] | 1.3.7 |
| **H09** | Mechanical / production | Entanglement or pinching at belts and pulleys of X/Y/B and Z/A drives | 2·2 = 4 [M] | G: fixed guards on all belt drives accessible from outside the chamber (tool-removable, captive screws) | Covers partly | 2·1 = 2 [L] | 1.4.2.1 · EN ISO 14120, 13857 |
| **H10** | Mechanical / maintenance | Unexpected start of motion or laser after power return, E-stop release or door closing | 3·2 = 6 [M] | G: no automatic restart; manual reset **SF4** (PLr d for laser, b for motion); I: lockable main switch | Automatic homing at power-up disabled (CNC firmware heritage); no reset device | 3·1 = 3 [L] | 1.2.3, 1.2.6, 1.6.3 · EN ISO 14118 |
| **H11** | Mechanical / all | No way to stop all hazards quickly in an emergency | 3·2 = 6 [M] | G: emergency stop **SF1** (cat. 0 for laser, cat. 0/1 for motion, PLr d) on the machine front and at the operator station | None | 3·1 = 3 [L] | 1.2.4.3 · EN ISO 13850 |
| **H12** | Mechanical / transport, installation | Machine tips over or falls during transport; crushing during lifting | 3·2 = 6 [M] | D: stability check, lifting points, transport locks; I: mass and lifting instructions | Mass not documented | 3·1 = 3 [L] | 1.1.5, 1.3.1 |
| **H13** | Mechanical / all | Cuts on sheet-metal edges, door and covers | 1·3 = 3 [L] | D: deburr, fold edges | Unknown | 1·2 = 2 [L] | 1.3.4 |
| **H14** | Mechanical / pressure | Collapse of cabinet or window if the chamber is evacuated during purging | 3·2 = 6 [M] | D: clarify purge method; if vacuum is used, design for ΔP or use flushing only; pressure relief | Vacuum pump in start-up sequence – role unclear | 3·1 = 3 [L] | 1.3.2 |
| **H15** | Electrical / all | Contact with 230 V parts (PSU terminals, heater, mains inlet) | 4·2 = 8 [H] | D: IP2X protection, PE conductor to cabinet, frame and door, insulated mains wiring, main disconnector, fuses; tests per EN 60204-1 §18 (PE continuity, insulation, voltage test) | Not documented | 4·1 = 4 [M] → acceptable with tests | 1.5.1 · EN 60204-1 |
| **H16** | Electrical / maintenance | Stored charge in PSUs / capacitors (24 V bulk 4×470 µF, ±15 V) after switch-off | 1·2 = 2 [L] | I: wait time on label if > 60 V; SELV on board | 24 V SELV | 1·1 = 1 [L] | 1.5.1 |
| **H17** | Electrical / fault | Overcurrent or short circuit causes fire in wiring or board | 3·2 = 6 [M] | D: fusing per circuit, wire sizing, flame-retardant materials | Board dual-fused, input current monitor | 3·1 = 3 [L] | 1.5.1, 1.5.6 |
| **H18** | Static / powder handling | Electrostatic discharge ignites a powder cloud; ESD damage to electronics | 3·2 = 6 [M] | D: earth all conductive parts in the powder path (cylinders, blade, scoops, containers); avoid insulating parts in contact with powder clouds; I: antistatic tools | PTFE inserts, plastic tubes | 3·1 = 3 [L] | 1.5.2 · EN 1127-1 |
| **H19** | Thermal / part removal | Burns from build plate, part or laser head after the build (passive design accumulates heat) | 2·3 = 6 [M] | D: cool-down wait before unlock (status shown); I: hot-surface label, gloves | No temperature on bed | 2·1 = 2 [L] | 1.5.5 · EN ISO 13732-1 |
| **H20** | Fire / production | Powder or condensate ignites when O₂ in the chamber is too high (insufficient purge, leak, door seal failure) | 3·2 = 6 [M] | G: **SF5** laser enable only when O₂ below threshold (e.g. < 1 %) and gas flow present (PLr b–c, to determine); D: leak-tight chamber; I: purge procedure | O₂ sensor (I²C, DFRobot SEN0465) – process monitoring only | 3·1 = 3 [L] | 1.5.6 · EN ISO 19353, EN ISO/ASTM 52938-1 |
| **H21** | Fire / cleaning, maintenance | Fire of fine condensate (soot) in filters or during cleaning; self-heating of collected fines | 3·2 = 6 [M] | D: passivation or wet collection of filter residues; I: cleaning procedure, no household vacuum cleaner, metal waste container | Not defined | 3·1 = 3 [L] | 1.5.6, 1.6.5 |
| **H22** | Explosion / powder handling | Dust cloud of fine 316L powder ignited during sieving, refilling or unpacking (outside inert chamber) | 4·1 = 4 [M] | D: obtain explosion data (KSt, MIE, MIT) for the powder; keep quantities small; inerted handling; I: ATEX-rated vacuum, no ignition sources | Containment tent | 4·1 = 4 [M] (to confirm with data) | 1.5.7 · EN 1127-1 |
| **H23** | Substances / setup, part removal, cleaning | Inhalation of metal powder (respirable fraction, Ni and Cr content); skin sensitisation (Ni) | 3·4 = 12 [H] | D: closed powder handling, glovebox or extraction at the door, H13/H14 filtration integrated into the machine; G: door opening only after extraction run; I: PPE (FFP3, nitrile gloves), SDS reference, hygiene rules | Containment tent + recirculating air filter (outside machine scope); PM2.5/PM10 sensor input | 3·2 = 6 [M] | 1.5.13 · EN ISO 14123-1, EN ISO/ASTM 52931 |
| **H24** | Substances / production, cleaning | Process fumes and condensate (metal oxide nanoparticles; possible Cr(VI) compounds from stainless steel) | 3·3 = 9 [H] | D: gas circulation with filter inside the chamber; extraction before door opening; I: measurement advice for the user | Not defined | 3·1 = 3 [L] | 1.5.13 |
| **H25** | Gas / production, maintenance | Asphyxiation from nitrogen leaking into a small room or into the containment tent where the operator sits | 4·2 = 8 [H] | D: limit N₂ flow, leak-tight connections; G: room/tent O₂ monitor with alarm (user side or supplied); move operator station outside the tent; I: ventilation requirement in the instructions | Operator station is inside the tent | 4·1 = 4 [M] | 1.1.7, 1.5.13 |
| **H26** | Pressure / maintenance | Compressed air or nitrogen line (8 bar) bursts or hose whips; stored energy in buffer tank | 2·2 = 4 [M] | D: rated components, hose restraint, isolation and vent valve; CE-marked receivers (PED/SPVD) | FSA valve 10 bar rating | 2·1 = 2 [L] | 1.5.3 · EN ISO 4414 |
| **H27** | Noise / production | Noise from compressor, vacuum pump, fans, galvo | 1·3 = 3 [L] | D: place gas plant away from operator; measure | Not measured | 1·2 = 2 [L] | 1.5.8 |
| **H28** | Ergonomics / setup | Lifting powder containers and build plates (316L: 4–6 kg per litre); awkward reach into the chamber | 2·2 = 4 [M] | D: container size ≤ 10 kg, working height; I: handling instructions | Not defined | 1·2 = 2 [L] | 1.1.6 |
| **H29** | Ergonomics / production | Chamber not lit; poor view of the bed through amber window leads to opening the door | 2·2 = 4 [M] | D: chamber lighting; camera view in OLOS | Not defined | 1·2 = 2 [L] | 1.1.4 |
| **H30** | Control / all | Fault in MCU firmware or board (e.g. stuck GPIO, crossed RS-232 pair on V2) leaves laser enabled | 3·2 = 6 [M] | G: safety functions in hardware (safety relay + contactors / STO-type cut of laser supply), not in MCU; fail-safe default states of relays | Relays default open when unpowered (to verify) | 3·1 = 3 [L] | 1.2.1 · EN ISO 13849-1 |
| **H31** | Control / maintenance | Unauthorised or faulty firmware update (`$UF2`, USB, picotool) changes safety-relevant behaviour; no record | 3·2 = 6 [M] | D: keep safety functions out of firmware; identify safety-critical software; version shown in UI; firmware update log; restrict remote bootloader entry | `$UF2` reachable over the CPU-B link | 3·1 = 3 [L] | 1.1.9, 1.2.1(f) |
| **H32** | Control / production | Loss of PC/Ethernet/USB connection during a build leaves laser on or motion running | 2·2 = 4 [M] | D: watchdog → laser off, feed hold; documented state | CNC watchdog exists (serial ping); laser behaviour not documented | 2·1 = 2 [L] | 1.2.6 |
| **H33** | Control / operation | Wrong parameters (power, speed) or wrong powder cause excessive spatter, fire or part failure | 2·2 = 4 [M] | D: parameter limits in slicer/firmware; validated profiles; I: material list | Validated 316L recipe | 2·1 = 2 [L] | 1.2.1, 1.7.4 |
| **H34** | Assembly (self-build) | Builder of the open-source machine wires the safety chain wrongly or omits it | 3·3 = 9 [H] | D: pre-wired, tested safety module; poka-yoke connectors; I: commissioning test procedure for each safety function; clear statement that the builder becomes the manufacturer | Not addressed | 3·2 = 6 [M] | 1.5.4, 1.7.4 |
| **H35** | Maintenance | Contact with powder when changing filters, recoater blade or seals | 2·3 = 6 [M] | D: bag-in/bag-out filter; I: PPE, procedure | Not defined | 2·1 = 2 [L] | 1.6.1, 1.5.13 |
| **H36** | Disposal | Contaminated filters and powder disposed of as normal waste | 2·2 = 4 [M] | I: disposal instructions (hazardous waste codes), WEEE take-back | Not defined | 1·2 = 2 [L] | 1.7.4 |
| **H37** | Slip, trip | Spilled powder and hoses on the floor | 1·3 = 3 [L] | D: spill tray, hose routing | Tent floor | 1·2 = 2 [L] | 1.5.15 |

</div>

**Result.** 9 hazards are rated [H] initially (H01, H02, H04, H05, H15, H23, H24, H25, H34). With the planned measures, all become [L] or [M]. The remaining [M] risks (H15 with tests, H22, H23, H25, H34) are accepted with residual-risk information. **For none of the [H] risks does the prototype yet contain the measures that the residual rating assumes.** The enclosure and the containment tent help, but the measures that carry the reduction are not built yet: a hardware safety chain, an integrated capture of powder and fumes, and a scope decision for the gas plant.

# 4 Protective measures that carry most of the risk reduction

1. **Hardwired safety chain** (SF1–SF4): safety relay (certified, PL e capable), coded two-channel door switch, E-stop, reset button, two contactors or a safe cut-off in the 24 V supply of the diode laser, the Raycus interlock loop and REMOTE_PWRON in the same chain, driver enable/power cut for the axes. The Control Board V2 only *reads* the chain status; it cannot override it.
2. **Laser guard verification** (H03): EN 60825-4 assessment of the cabinet material and window for both sources, including the foreseeable static-beam case.
3. **Integrated powder and fume capture** (H23, H24): the tent shows that containment works, but the machine itself must provide the capture (1.5.13). Options: glovebox ports on the door, an extraction run before door release, a filtration unit as part of the machine.
4. **Gas safety** (H20, H25): O₂ enable for the laser inside the chamber; ambient O₂ monitoring and ventilation for the room.
5. **Information**: limits, residual risks, PPE, powder SDS, commissioning tests (especially for self-builders).

# 5 Safety functions and required performance level (PLr)

Determined with the risk graph of EN ISO 13849-1 (Annex A): S1 slight / S2 serious; F1 seldom-to-less-often or short exposure / F2 frequent-to-continuous or long exposure; P1 possible under specific conditions / P2 scarcely possible.

| SF | Safety function | Trigger → safe state | S | F | P | PLr | Notes |
|---|---|---|---|---|---|---|---|
| SF1 | Emergency stop | E-stop pressed → laser supplies cut (stop cat. 0), axes stopped (cat. 0 or 1), galvo power off | S2 | F1 | P2 | **d** | EN ISO 13850 sets a minimum of PL c; d chosen to match SF2 since it shares the laser cut-off path |
| SF2 | Door interlock – laser | Door not closed → laser emission impossible (diode supply cut; Raycus interlock loop open; REMOTE_PWRON off) | S2 | F1 | P2 | **d** | Eye damage irreversible; door opened at least once per build. Use a coded safety switch (ISO 14119) – the inductive SN04-P end-stop type is not suitable |
| SF3 | Door interlock – motion | Door not closed → axis drives disabled (or reduced speed, hold-to-run in setup mode) | S1 | F2 | P1 | **b** | Low forces on recoater/gantry; Z/A pistons slow. Revisit if crushing force at Z/A pistons > 150 N |
| SF4 | Manual reset / prevention of unexpected start-up | After SF1/SF2 or power return → no laser or motion until deliberate reset outside the danger zone | S2 | F1 | P2 | **d** (laser) | Per EN ISO 13849-1 §5.2.2 – see notes in `Issues.docx` |
| SF5 | Inert-gas enable of laser | Chamber O₂ above threshold or no gas flow → laser disabled | S2 | F1 | P1 | **c** (preliminary) | Fire protection; a standard O₂ sensor + firmware reaches at most PL b – use a second channel or a safety-rated O₂ monitor if PL c is confirmed |
| SF6 | Static-beam protection | Galvo/axis stall or stream underrun while laser on → laser off | S2 | F1 | P2 | to be determined | Can be dropped if EN 60825-4 shows the enclosure withstands the static beam for the reaction time of the operator to E-stop |
| SF7 | Service mode (alignment) | Key switch to "service" → only pilot beam available, process laser locked out | S2 | F1 | P2 | **d** | Implemented through SF2 contacts; the mode selector must not bypass the laser cut-off |

**Validation** (EN ISO 13849-2): for each SF, a test protocol with fault injection (open/short channel, welded contact simulation) is part of the commissioning instructions, also for self-builders.

# 6 Residual risks for the instructions for use

- Class 4 laser radiation inside the enclosure during service with covers removed: trained personnel, eyewear for 450 nm and 1080 nm.
- Metal powder: inhalation and skin contact during handling, cleaning and filter change; PPE and hygiene measures; follow the powder SDS.
- Possible formation of combustible dust clouds outside the machine during powder handling; no ignition sources; ATEX-rated vacuum cleaner.
- Nitrogen: asphyxiation in poorly ventilated rooms; minimum ventilation and O₂ monitor.
- Hot build plate and part after the build: cool-down time.
- Reactive powders are excluded from the intended use.

# 7 Assumptions and open questions

| # | Open question | Owner | Needed for |
|---|---|---|---|
| Q1 | Is the gas plant (compressor, N₂ generator, buffer tank, vacuum pump) part of the machine as supplied, or user-provided? | InMachines + HSU | Scope, PED, H25/H26 |
| Q2 | Is the chamber evacuated during purge (vacuum pump), or only flushed? | InMachines | H14 |
| Q3 | Will the final machine have both laser configurations, or two variants? | InMachines | Classification, SF2 wiring |
| Q4 | Is the 230 V chamber heater (components list) part of the design? The README states a passive thermal design | InMachines | H15, H17, H19 |
| Q5 | Measured mass and dimensions of the machine | InMachines | H12 |
| Q6 | Explosion data (KSt, MIE, MIT) and SDS for both powder batches | Powder suppliers | H22, L10 |
| Q7 | Full text of EN ISO/ASTM 52938-1:2025 to check Annex A against Section 3 | HSU library | Completeness |
| Q8 | Do the board relays (K1–K7) default to open when the MCU resets or loses power? | InMachines | H30 |
| Q9 | Intended environment: professional only (recommended) or also households? | InMachines + HSU | EMC (CE-01 N1), H23 |
