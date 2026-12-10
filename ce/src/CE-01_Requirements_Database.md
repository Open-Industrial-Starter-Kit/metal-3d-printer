---
title: Requirements Database
subtitle: Legislation, standards, essential health and safety requirements, document library and bought-in components for the OISK Metal 3D Printer
docid: CE-01
version: 0.2
date: 2026-12-07
status: Draft for joint review (InMachines / HSU)
ap: AP 5.1 (deliverable a) and AP 5.2
commit: 05e9131
---

# 1 Purpose and how to use this document

Anlage N1 of the contract asks, under **AP 5.1 a**, for a "database with all documents and requirements needed for certification". Under **AP 5.2** it asks for the identification of the relevant legislation and standards as a step towards the preliminary technical documentation. This document is that database. It brings together four registers that point to each other:

| Register | Section | Answers the question |
|---|---|---|
| R1 Legislation | 3 | Which EU acts apply to the machine, and which do not (with the reasons)? |
| R2 Standards | 4 | Which standards give the technical solutions, which type they are (A/B/C), and whether they are in our library? |
| R3 EHSR checklist | 5 | For each essential health and safety requirement of Annex III of Regulation (EU) 2023/1230: does it apply, how is it met, where is the evidence, what is open? |
| R4 Document library | 6 | Which files from the AP 5.1 collection are usable, outdated, mislabelled or missing? |
| R5 Bought-in components | 7 | Which purchased parts need a declaration, certificate or rating from their supplier? |

The machine under assessment is the **OISK Metal 3D Printer** as documented in the repository at commit `05e9131` (7 Dec 2026): an LPBF machine with a 60 W 450 nm diode laser (built and validated with 316L) and a planned 200 W 1080 nm fiber laser with galvo scanner (dual configuration), five stepper axes, a 3 mm aluminium enclosure under nitrogen, and the Control Board V2.

Status tags used throughout: [OK] covered and evidenced, [PART] partly covered or not yet evidenced, [OPEN] not addressed, [NA] not applicable.

# 2 Regulatory timeline and conformity route

<div class="warn" markdown="1">
**The legal basis changes before the machine can be CE marked.** Directive 2006/42/EC applies to machinery placed on the market up to and including **19 January 2027**. From **20 January 2027** the Machinery Regulation **(EU) 2023/1230** applies, with no transition period. The prototype will not be placed on the market before that date, so all preparation work in this folder is done against **Regulation (EU) 2023/1230**. Annex N1 refers to the "Maschinenrichtlinie"; we read that as "the EU machinery legislation in force when the machine is placed on the market".
</div>

| Date | Event | Consequence for this machine |
|---|---|---|
| 19 Jan 2027 | Last day of Directive 2006/42/EC | Not relevant: no market placement planned before then |
| 20 Jan 2027 | Regulation (EU) 2023/1230 applies | Annex III EHSRs, Annex IV technical file, Annex V DoC |
| 11 Dec 2027 | Cyber Resilience Act (EU) 2024/2847: main obligations apply (reporting obligations since 11 Sep 2026) | Applies if the machine is sold after this date with Ethernet/USB connectivity, see R1 |
| 31 Dec 2026 | End of the dtec.bw extension | Preparation documents (this folder) are the deliverable, not a CE marking |

**Conformity route.** LPBF / additive manufacturing machines are not listed in Annex I (Parts A and B) of Regulation (EU) 2023/1230. The route is therefore **internal production control, Module A (Annex VI)**: the manufacturer runs the assessment, compiles the technical file and signs the EU declaration of conformity. No notified body is required. *Caveat:* Annex I Part B item 17 lists "logic units to ensure safety functions". If InMachines later sells its own safety logic as a separate product, that product would need a notified body. Using a certified, commercially available safety relay inside the machine avoids this.

**Placing on the market of an open-source design.** CE obligations attach to whoever places a physical machine on the market. Publishing the design files is not placing on the market. Third parties who build a machine from the files and put it into service, or sell it, become manufacturers themselves. The instructions and repository README should say this clearly (see CE-03).

# 3 R1 – Legislation register

| # | Legal act | Applies? | Reason | What it requires from us |
|---|---|---|---|---|
| L1 | **Regulation (EU) 2023/1230** Machinery | [OK] Yes | Power-driven assembly with moving parts for a specific application | Risk assessment, Annex III EHSRs, Annex IV technical file, instructions, DoC (Annex V A), CE marking, type plate |
| L2 | Directive 2006/42/EC Machinery | [NA] No | Repealed for products placed on the market from 20 Jan 2027 | Use only as background and for harmonised-standard references |
| L3 | Directive 2014/30/EU EMC | [OK] Yes | Machine contains PWM drives, steppers, switch-mode PSUs, a galvo and an MCU board | EMC assessment and tests (emission + immunity), reference in DoC. Environment class (industrial vs residential/light industry) depends on the intended use, see note N1 |
| L4 | Directive 2014/35/EU Low voltage | [PART] Indirectly | Annex III 1.5.1 of 2023/1230 applies the LVD safety objectives to machinery; conformity assessment for electrical risks is governed solely by the Machinery Regulation | No separate LVD reference in the DoC; electrical safety demonstrated via EN 60204-1 |
| L5 | Directive 2011/65/EU RoHS (as amended, incl. 2017/2102 and Annex II amendments) | [OK] Yes | Electrical and electronic equipment; benchtop machine for labs is unlikely to qualify as a "large-scale stationary industrial tool" | Supplier RoHS declarations for all EEE parts, own PCB built RoHS-compliant, EN IEC 63000 technical documentation, reference in DoC |
| L6 | Regulation (EC) 1907/2006 REACH | [PART] Yes, Art. 33 | Articles containing SVHC > 0.1 % w/w (e.g. lead in brass/aluminium alloys, cable PVC) | Supplier SVHC information, Art. 33 information duty. The 316L powder is a substance supplied by third parties: user needs its SDS (refer to it in the instructions) |
| L7 | Directive 2012/19/EU WEEE (ElektroG in DE) | [OK] Yes | EEE placed on the DE market | Registration with stiftung ear before sale (B2B), crossed-out wheelie bin marking, take-back information |
| L8 | Directive 2014/68/EU Pressure equipment | [PART] To clarify | Compressed air at 8 bar with a 90 L compressed-air receiver (BWB, 11 bar, CE 0036) feeding the nitrogen generator (Parker MIDIGAS2, CE). The zip components sheet also lists a self-built PSA column (S235 tube Ø219.5 mm, 10 bar valves) | If the gas plant is part of the machine scope: use only CE-marked pressure equipment and keep their DoCs. **Do not build the PSA column in-house** unless a full PED assessment is done. If the gas plant is user-supplied: specify the interface (pressure, purity, connector) in the instructions |
| L9 | Directive 2014/29/EU Simple pressure vessels | [PART] To clarify | Air or nitrogen receivers below 30 bar may fall under SPVD instead of PED | Same as L8 – buy CE-marked receiver |
| L10 | Directive 2014/34/EU ATEX equipment | [PART] Likely not applicable | m4p™ 316l SDS (REACH, version 3, 17.07.2020): not explosive, not flammable, ignition temperature > 500 °C, glow temperature > 400 °C, minimum ignition energy > 1000 mJ. A 2023 test study (Processes 11(10):2943) found 316L (D50 ≈ 39 µm) non-explosive: Pmax < 0.4 bar, no KSt, MIE > 1000 mJ, cloud ignition 950 °C – lowest risk grade. EN ISO/ASTM 52938-1 excludes operation *in* explosive atmospheres | Record this in an explosion assessment (EN 1127-1): no explosive atmosphere is formed by 316L, so ATEX does not apply to the machine. Still to confirm: the current m4p SDS, and the behaviour of process condensate/fines (not covered by the SDS). Restrict the intended use to non-combustible powders |
| L11 | Regulation (EU) 2024/2847 Cyber Resilience Act | [PART] From 11 Dec 2027 | Product with digital elements: Ethernet (W5500), USB, firmware update via `$UF2` | If placed on the market after 11 Dec 2027: CRA conformity, vulnerability handling, SBOM. Until then: Annex III 1.1.9 and 1.2.1 of 2023/1230 already cover protection against corruption |
| L12 | Directive 2014/53/EU Radio equipment | [NA] No | The CPU-B port removed WiFi/BLE (ESP32-C3); Control Board V2 has no radio | Re-check if a radio module is ever added |
| L13 | Regulation (EU) 2023/988 General product safety | [NA] Largely no | Covered by sector legislation (Machinery Regulation) for the same risks; target users are professional (SMEs, FabLabs) | Only relevant for risks not covered by L1 |
| L14 | Laser – no specific EU act | [NA] | Laser radiation is an EHSR of the Machinery Regulation (Annex III 1.5.12) | Use EN 60825-1, EN 60825-4, EN ISO 11553-1, EN ISO/ASTM 52938-1 |
| L15 | Workplace laws (Directive 1999/92/EC ATEX workplace, 2006/25/EC artificial optical radiation, Gefahrstoffverordnung, TRGS 528 / TRGS 900) | [NA] User side | These bind the employer operating the machine, not the manufacturer | Give users the information they need: laser class, emissions, powder hazards, inert gas, PPE |
| L16 | ProdSG / 9. ProdSV (DE) | [NA] | National implementation of the Directive; a Regulation applies directly | None beyond L1 |

**Note N1 – EMC environment.** Annex N1 (4.1) says the machine should be usable in factories, FabLabs *and private households*. Residential use requires EMC emission limits for residential, commercial and light-industrial environments (EN IEC 61000-6-3 / EN 61000-6-1 or a product standard), which are stricter than industrial limits (EN IEC 61000-6-4 / -6-2). We recommend limiting the intended use to **professional environments (SMEs, FabLabs, makerspaces, labs) and excluding private households**. Reasons: laser Class 4 inside, metal powder handling, nitrogen. This decision drives the EMC test plan and the instructions.

# 4 R2 – Standards register

Type A = basic safety standard, B = generic safety standard, C = machine-specific. "Library" refers to the AP 5.1 collection (see R6 for the quality of each file). Harmonisation: standards cited under Directive 2006/42/EC do **not** automatically give a presumption of conformity under Regulation (EU) 2023/1230; check the Commission's list for 2023/1230 before using them in the DoC.

<div class="landscape" markdown="1">

| # | Standard | Title (short) | Type | Covers | In library | Use for this machine |
|---|---|---|---|---|---|---|
| S1 | **EN ISO/ASTM 52938-1:2025** | AM of metals – EHS – Part 1: Safety requirements for PBF-LB machines | **C** | All significant hazards of laser powder-bed metal machines | **No – obtain** | **Primary reference.** Its Annex A hazard list should be the backbone of the risk assessment. Excludes operation in explosive atmospheres and pyrophoric feedstock |
| S2 | EN ISO/ASTM 52931:2023 | AM of metals – EHS – General principles for use of metallic materials | B/guide | Powder handling, storage, exposure, fire | No – obtain | Powder hazards, instructions for powder handling |
| S3 | EN ISO 12100:2010 | General principles – risk assessment and risk reduction | A | Method | Yes (BS EN) | Method of CE-02 |
| S4 | ISO/TR 14121-2:2012 | Risk assessment – practical guidance | Guide | Method | Preview only (8 p.) | Risk estimation method of CE-02 |
| S5 | EN ISO 13849-1:2023 | Safety-related parts of control systems – Part 1 | B1 | PL of safety functions | **2008 edition, Bulgarian** – replace | Door/laser interlock, E-stop, reset |
| S6 | EN ISO 13849-2:2012 | SRP/CS – Part 2: Validation | B1 | Validation | No | Validation of the safety functions |
| S7 | EN IEC 62061:2021 | Functional safety of control systems | B1 | SIL alternative to 13849 | No | Only if a programmable safety controller is used |
| S8 | EN ISO 13850:2015 | Emergency stop – principles for design | B2 | E-stop | Yes | Verify the existing E-stop (mains cut-off): device to IEC 60947-5-5, reset behaviour, position |
| S9 | EN ISO 14119:2013 (check 2024 revision) | Interlocking devices associated with guards | B2 | Door interlock | No – obtain | Door switch selection, defeat resistance |
| S10 | EN ISO 14120:2015 | Guards – fixed and movable | B2 | Enclosure, covers | No – obtain | Cabinet, covers, door |
| S11 | EN ISO 14118:2017 | Prevention of unexpected start-up | B2 | Restart, isolation | No | Reset after door/E-stop/power loss |
| S12 | EN ISO 13857:2019 | Safety distances (upper and lower limbs) | B1 | Openings, gaps | No | Gaps in enclosure, cable penetrations |
| S13 | EN 60204-1:2018 | Electrical equipment of machines | B2 | Electrical safety | Yes (BS EN) | 230 V input, PE, disconnector, wiring, documentation |
| S14 | EN 60825-1:2014 + A11:2021 | Safety of laser products – classification | B | Laser class, labels | **FDIS draft only** – replace | Classify machine (target Class 1), labels, embedded Class 4 |
| S15 | EN 60825-4:2006 + A1/A2 | Laser guards | B | Enclosure and window resistance to beam | No – obtain | Prove enclosure withstands 60 W / 200 W beam (foreseeable exposure) |
| S16 | EN ISO 11553-1:2020 | Laser processing machines – laser safety | B/C | Laser processing machines | Preview only (12 p.) – obtain | Laser safety requirements, interlocks, beam termination |
| S17 | EN ISO 19353:2019 | Fire prevention and protection | B | Fire | No | Powder and condensate fire, filter fire |
| S18 | EN 1127-1:2019 | Explosion prevention – basic concepts | B | Dust explosion | 2007 edition – replace | Explosion assessment (L10) |
| S19 | EN ISO 14123-1:2015 | Reduction of risks from hazardous substances emitted by machinery | B | Powder, fumes | No | Containment and capture concept |
| S20 | EN 1093 series | Evaluation of emission of airborne hazardous substances | B | Measurement | No | Optional: emission measurement at the door during powder handling (without the tent) |
| S21 | EN ISO 4414:2010 | Pneumatic fluid power – safety | B | Compressed air, valves | No | Gas supply and solenoid valves |
| S22 | EN ISO 13732-1:2008 | Ergonomics – hot surfaces | B | Burns | No | Build plate, part and laser head temperatures |
| S23 | EN IEC 61000-6-2 / -6-4 (industrial) or -6-1 / -6-3 (residential, light industry) | EMC generic standards | – | EMC | No | Per note N1 |
| S24 | EN IEC 63000:2018 | Technical documentation for RoHS | – | RoHS | No | RoHS file |
| S25 | EN ISO 20607:2019 | Instruction handbook – drafting principles | B | Instructions | No (reading list mis-cites it as EN ISO 14159) | Structure of the instructions |
| S26 | EN 61310-1/-2/-3 | Indication, marking and actuation | B | Signals, markings, controls | No | Labels, indicators, E-stop colours |
| S27 | EN ISO 7010:2020 | Graphical symbols – safety signs | – | Signs | No | Laser, hot surface, powder, gas signs |
| S28 | EN 894 series | Ergonomics of displays and control actuators | B | HMI | No | Operator station |
| S29 | EN ISO 11202 / EN ISO 3744 | Noise emission measurement | B | Noise | No (EN ISO 3741 listed) | Noise declaration if > 70 dB(A) at operator position |
| S30 | IEC 62443-4-2 / EN 18031 series / prEN 50742 | Cyber security of components | – | Annex III 1.1.9 | No | Protection against corruption; prepares CRA |
| S31 | DIN SPEC 3105-1/-2:2020 | Open Source Hardware – documentation and assessment | – | Contractual (Anlage N1 2.3) | Yes (ResearchGate copy) | Documentation release, not CE |
| S32 | VDI 4500 sheets 1, 2, 4 | Technical documentation | – | Documentation practice | Yes | Structure of the instructions |
| S33 | ISO/ASTM 52900:2021 | AM terminology | – | Terms | No | Consistent terms in the documents |

</div>

**Standards in the reading list that do not apply to this machine:** EN 1032 (vibration of mobile machinery), EN 50223 (electrostatic flock application), EN ISO 11161 (integrated manufacturing systems), EN 61496-1 (electro-sensitive protective equipment – unless a light curtain is added), EN 62745 (cableless control – not used), EN ISO 11145 (laser vocabulary only), IEC 62368-1 (IT equipment – relevant only for bought-in PSUs), EN ISO 13855 (approach speeds – only with ESPE).

**Corrections to the reading list** (`Reading List.docx`): it was written for "our CNC" and needs a version for the metal printer. EN 1837 is a standard, not a directive. EN 62061 is described with the title of EN 61800-5-2. EN ISO 14159 is about hygiene; the instruction handbook standard is EN ISO 20607. EN ISO 12100 is the A-type standard, not the Low Voltage Directive. The C-type standard EN ISO/ASTM 52938-1 is missing.

# 5 R3 – Annex III EHSR checklist (Regulation (EU) 2023/1230, Part 1)

Numbering checked against the Regulation text in the library (`Directive-2006_42 new 2023 version.pdf`, OJ L 165, 29.6.2023). Parts 2 to 6 of Annex III (food, hand-held, wood, mobility, lifting, underground, lifting persons) do not apply. "Evidence" names the document that will hold the proof; CE-02 refers to the hazard IDs of the risk assessment.

<div class="landscape small" markdown="1">

| EHSR | Requirement | Applies | Current state (repo, 7 Dec 2026) | Planned measure / evidence | Standard | Status |
|---|---|---|---|---|---|---|
| 1.1.2 | Principles of safety integration (inherent design → safeguards → information); intended use and reasonably foreseeable misuse | Yes | No documented intended use, limits or misuse | Define limits and intended use (CE-02 §2, CE-03 §2) | EN ISO 12100 | [OPEN] |
| 1.1.3 | Materials and products (substances used/created) | Yes | 316L powder, nitrogen, PTFE inserts, foam insulation, silicone sheet | Material list with temperature ratings; powder SDS reference | EN ISO/ASTM 52931 | [PART] |
| 1.1.4 | Lighting | Yes | Not documented | Chamber lighting for inspection through the window and during cleaning | EN 1837 | [OPEN] |
| 1.1.5 | Handling (mass, lifting points, transport) | Yes | Cabinet approx. 808 × 608 × 1582 mm (from STEP model); mass not weighed (CAD estimate 150–200 kg with 3 mm aluminium housing) | Weigh; centre of gravity, lifting points, transport locks for axes | EN ISO 12100 | [PART] |
| 1.1.6 | Ergonomics (incl. human–machine interface, fatigue, psychological stress) | Yes | Operator station (lab: inside the tent); manual powder loading | Workstation layout, powder container mass, reach into chamber | EN 894, EN 1005 | [PART] |
| 1.1.7 | Operating positions (hazardous atmosphere) | Yes | Lab only (not delivered): operator works inside the containment tent, which is ventilated by a supply fan and an extracting filter unit | Machine side: limit nitrogen flow, keep gas inside the chamber. Instructions: room ventilation and O₂ monitoring requirements, with the lab tent as an example (CE-02 H25) | EN ISO/ASTM 52938-1 | [OPEN] |
| 1.1.8 | Seating | No | – | – | – | [NA] |
| 1.1.9 | **Protection against corruption** (connections, safety-critical software identified, protected, intervention evidence) | Yes | Ethernet, USB on every CPU, `$UF2` reboot-to-bootloader over the CPU-B link, JSON API that can command the laser | Identify safety-critical software; keep safety functions in hardware; protect/sign firmware updates; log firmware versions; disable remote laser commands with door open | EN 18031 / IEC 62443-4-2 (as guidance) | [OPEN] |
| 1.2.1 | **Safety and reliability of control systems** (faults, logic errors, human error, malicious attempts; tracing log of safety software versions for 5 years) | Yes | Fiber: two-channel hardware interlock – each Raycus interlock channel through one K4 pole in series with a door-sensor input (J45/J46), bypass jumpers P5/P6 in parallel. Diode: relay K1 (normally open, off at power-off/reset) switched only by CPU-A; door handled in software (`SAFETY_DOOR_ENABLE` commented out in grblHAL). Raycus fault/interlock status readable over RS-232 and Laser_Err | Fiber: keep the J45/J46 architecture, fit safety-rated door contacts, remove P5/P6 jumpers, add channel discrepancy detection. Diode: add the door/E-stop contacts in its 24 V supply. Document PL per CE-02 §5 | EN ISO 13849-1/-2 | [OPEN] |
| 1.2.2 | Control devices (visible, identifiable, outside danger zone, E-stop) | Yes | E-stop (red mushroom) on the front panel and a rocker switch on the left side; all other control via PC (Universal Gcode Sender in the prototype photos, OLOS planned); no physical start/reset | Physical control panel: main switch, E-stop, reset, laser-ready indicator | EN 60204-1, EN 61310 | [OPEN] |
| 1.2.3 | Starting (only by deliberate action) | Yes | Start via software command; resume after pause possible. After E-stop release the mains returns and all three CPUs reboot: grblHAL has homing enabled (`$22=3`), hard limits on, soft limits off (`$20=0`); whether it starts locked in Alarm until homing is not verified | Start only with door closed + reset done; no automatic restart after power return | EN ISO 14118 | [PART] |
| 1.2.4.1–4 | Normal stop, operational stop, **emergency stop**, assembly stop | Yes | E-stop on the front panel interrupts the 24 V control supply to the coil of an Eltako R12-200 installation relay (2 NO, 16 A / 250 V); the relay contacts switch L and N of the whole machine → stop category 0. Single channel; the relay is not force-guided and not monitored; releasing the E-stop re-energises the relay and powers the machine up again without a separate reset. Mains cabinet (photo 7 Dec): Siemens 5SV3 312-6 RCCB 25 A / 30 mA (2-pole), two Siemens 5SL6116-6 MCBs B16, Mean Well 24 V DIN-rail PSU for the E-stop circuit, Eltako R12-200-24V DC installation relay (2 NO, 16 A / 250 V) switching the machine mains, Wago terminals | Replace by a safety relay (PL d capable) driving two contactors with mirror contacts in series in the mains, with a reset push button (self-hold): gives two channels, fault detection and no restart on E-stop release or mains return; the door switch can join the same safety relay. Keep the RCCB and MCBs. Second E-stop at the operator station if out of reach | EN ISO 13850, EN 60204-1, EN ISO 13849-1 | [PART] |
| 1.2.5 | Selection of control or operating modes (e.g. service/alignment with door open) | Yes | `allowMotionWhenDoorOpen` and dry-run modes exist in CPU-B firmware (inherited from CNC) | Define modes: production, setup (motion at reduced speed, laser off), service (pilot laser only); lockable mode selector | EN ISO 11553-1, EN 60204-1 | [OPEN] |
| 1.2.6 | Failure of power supply or communication network connection | Yes | Connection watchdog exists (CNC heritage); behaviour of fiber/diode laser on comms loss not documented | Laser off on comms loss / MCU reset (fail-safe relay states); no restart after power return | EN ISO 13849-1 | [PART] |
| 1.3.1 | Stability | Yes | Not assessed | Stability check, feet, anchoring advice | EN ISO 12100 | [OPEN] |
| 1.3.2 | Break-up during operation | Yes | Enclosure under vacuum during purge? (vacuum pump in start-up sequence) | Clarify if cabinet is evacuated; if yes, structural check of cabinet and window | – | [OPEN] |
| 1.3.3 | Falling or ejected objects | Limited | Spatter inside closed chamber | Enclosure contains spatter | EN ISO 14120 | [PART] |
| 1.3.4 | Surfaces, edges, angles | Yes | 3 mm aluminium sheet housing | Deburring, edge protection in design rules | – | [PART] |
| 1.3.5 | Combined machinery | Maybe | Tent, fan and filter unit are lab infrastructure, not delivered; gas plant still open | Decide on the gas plant (CE-03 §3) | – | [PART] |
| 1.3.7 / 1.3.8 | Moving parts (recoater blade, pistons, belts, gantry) and choice of protection | Yes | Moving parts inside closed chamber; motion with door open possible in firmware | Interlocked door stops motion (or reduced speed in setup mode); fixed guards on belts/pulleys outside the chamber | EN ISO 14120, 14119, 13857 | [PART] |
| 1.3.9 | Uncontrolled movements | Yes | Z/A ball screws (SFU1204, 4 mm lead, not self-locking) with belt reduction to the steppers; per InMachines the pistons do not drift when unpowered (friction + reduction ratio) | Confirm with a documented test at full powder load (record in `ce/evidence/`) | – | [PART] |
| 1.4.1 | Guards and protective devices – general | Yes | 3 mm aluminium housing, two LS14 viewing windows, door with sensor | Robust construction, not easily bypassed, no extra hazards | EN ISO 14120 | [PART] |
| 1.4.2.1 | Fixed guards (only removable with tools, fixings stay attached) | Yes | Covers riveted/screwed | Check captive fasteners for service covers | EN ISO 14120 | [PART] |
| 1.4.2.2 | **Interlocking movable guards** (door) | Yes | Door is sealed with silicone and clamped with about eight butterfly (wing) bolts (tool-less, deliberate, slow to open) **No door sensor fitted** (7 Dec 2026). The board has a door input on an end-stop channel (CPU-A) and two door-sensor inputs J45/J46 in the fiber interlock channels | Coded safety door switch (ISO 14119 type 2/4) with two channels into safety relay | EN ISO 14119 | [OPEN] |
| 1.4.3 | Protective devices | No (no ESPE planned) | – | – | – | [NA] |
| 1.5.1 | Electricity supply (LVD safety objectives) | Yes | 24 V board; mains side: RCCB 30 mA (Siemens 5SV3, 25 A) and two B16 MCBs (Siemens 5SL6) in the machine cabinet, cable duct and terminal wiring; PE connected. PSU NDR-240-24 and wiring diagram not documented | Main disconnector, PE bonding of cabinet/frame/door, fusing, IP2X, cable routing, wiring diagram | EN 60204-1 | [OPEN] |
| 1.5.2 | Static electricity | Yes | Powder handling, PTFE parts, plastic tubes | Earth all conductive parts in powder path; antistatic tools | EN 1127-1, IEC/TS 60079-32-1 | [OPEN] |
| 1.5.3 | Energy other than electricity (compressed air, nitrogen) | Yes | 8 bar compressed air, compressed-air receiver (90 L) feeding the N₂ generator; nitrogen flow to the chamber set by a manual valve through a filter (not switched by the machine) | Isolation/vent valve, pressure limit, hose restraint | EN ISO 4414 | [OPEN] |
| 1.5.4 | Errors of fitting | Yes | Many connectors (DB25, DB15, XH); swapping axis or laser cables | Keyed/labelled connectors; poka-yoke (Anlage N1 4.9) | – | [PART] |
| 1.5.5 | Extreme temperatures | Yes | Passive thermal design; accumulated heat in substrate; laser head housing | Measure surface temperatures; cool-down time before door opening | EN ISO 13732-1 | [OPEN] |
| 1.5.6 | Fire | Yes | Laser on metal powder; O₂ < 0.5 % after purge; filter collecting condensate | Laser enable only below O₂ threshold; fire-safe filter handling; no flammable materials near beam | EN ISO 19353, EN ISO/ASTM 52938-1 | [PART] |
| 1.5.7 | Explosion | Yes | 316L powder not explosive per m4p™ 316l SDS (REACH, version 3, 17.07.2020) and published tests | Explosion assessment (L10); condensate to check | EN 1127-1 | [PART] |
| 1.5.8 | Noise | Yes | Galvo, steppers, fans; compressor and vacuum pump outside | Measure; declare if > 70 dB(A) | EN ISO 11202 | [OPEN] |
| 1.5.9 | Vibrations | No (stationary, not hand-held) | – | – | – | [NA] |
| 1.5.10 | Radiation (non-ionising, UV/blue light from melt pool) | Yes | Viewing window LS14 | Window rating covers process light | EN 12254 (screens), EN 60825-4 | [PART] |
| 1.5.11 | External radiation | Limited | EMC immunity | Covered by EMC (L3) | – | [PART] |
| 1.5.12 | **Laser radiation** (no accidental radiation; protect against direct, reflected, diffuse, secondary radiation; safe observation optics) | Yes | Class 4 diode (60 W, 450 nm) and Class 4 fiber (200 W, 1080 nm) inside enclosure; housing 3 mm aluminium; two Edmund Optics LS14 DBY windows (100 × 200 mm) rated for 450 nm and 1064–1085 nm (EN 207 LB5 = 10 W/cm² for the short test exposure). Direct beam cannot reach the window: diode fixed pointing down, galvo fixed at the top with a scan field limited to about the working area. No classification of the machine yet | Classify machine as Class 1 per EN 60825-1; laser guard assessment per EN 60825-4 for both sources; interlocked access; labels | EN 60825-1/-4, EN ISO 11553-1 | [OPEN] |
| 1.5.13 | **Emissions of hazardous substances** (inhalation, skin, eyes) | Yes | Machine: chamber sealed with rubber gaskets in the frame and silicone on the door, door clamped with butterfly bolts; PM2.5/PM10 sensor input on board. Lab only (not delivered): tent with supply fan and extracting filter unit | Integrate capture at the machine (glovebox-style or extraction at door); powder handling procedure; filter class H13/H14 | EN ISO 14123-1, EN ISO/ASTM 52931 | [PART] |
| 1.5.14 | Risk of being trapped | Limited (chamber too small to enter) | – | Confirm by dimensions | – | [PART] |
| 1.5.15 | Slipping, tripping, falling | Yes | Spilled powder around the machine; hoses | Powder spill tray; hose routing | – | [OPEN] |
| 1.5.16 | Lightning | No | – | – | – | [NA] |
| 1.6.1 | Maintenance (adjustment and maintenance points outside danger zones, with machine stopped) | Yes | Lens/window cleaning, filter change, recoater blade change | Maintenance plan; laser off and isolated | – | [OPEN] |
| 1.6.2 | Access to operating and servicing points | Yes | – | Check reach into chamber and to electronics | EN ISO 13857 | [OPEN] |
| 1.6.3 | Isolation of energy sources (lockable) | Yes | Rocker switch on left side (function to confirm); E-stop is not an isolating device; no lockable main switch documented | Lockable main disconnector; gas isolation valve; capacitor discharge info | EN 60204-1 | [OPEN] |
| 1.6.4 | Operator intervention | Yes | Part removal, powder refill, depowdering | Procedures that minimise intervention; tools | – | [OPEN] |
| 1.6.5 | Cleaning of internal parts | Yes | Powder residue and condensate inside chamber | Cleaning procedure without exposure (wet cleaning / ATEX vacuum) | EN ISO/ASTM 52931 | [OPEN] |
| 1.7.1 | Information and warnings on the machine (in the official language(s)) | Yes | None documented | Labels: laser class, hot surface, inert gas, powder, electrical | EN 60825-1, EN ISO 7010, EN 61310 | [OPEN] |
| 1.7.2 | Warning of residual risks | Yes | – | Warning devices (laser-on lamp, O₂ status) | EN 61310 | [OPEN] |
| 1.7.3 | Marking (name, address, designation, type, serial no., year, CE) | Yes | – | Type plate design (CE-03 §6) | – | [OPEN] |
| 1.7.4 | Instructions for use (may be digital, paper on request) | Yes | README, settings workbook, board user manual exist (not user instructions) | Instructions per CE-03 §7 | EN ISO 20607 | [OPEN] |
| 1.7.5 | Sales literature must not contradict instructions | Yes | README makes claims on use and material | Align README with intended use | – | [PART] |

</div>

**Summary.** Of the 51 rows, 4 do not apply. The current prototype partly covers 21, and 26 are open. The open items with the largest effect on the design are 1.2.1/1.2.4/1.4.2.2 (hardwired safety chain), 1.5.12 (laser classification and guard assessment), 1.5.13 and 1.5.7 (powder), and 1.1.9 (protection against corruption). CE-04 turns these into an action plan.

# 6 R4 – Document library (AP 5.1 collection)

Review of each file in `AP 5.1 Shared/Documents`. Action codes: **keep**, **replace** (obtain current edition or full text), **rename** (file name does not match content), **drop** (not relevant to this machine).

<div class="small" markdown="1">

| File | Actual content | Assessment | Action |
|---|---|---|---|
| Directive-2006_42 new 2023 version.pdf | Regulation (EU) 2023/1230, OJ L 165, 29.6.2023 | Main legal basis | keep, rename `Regulation-2023_1230 Machinery.pdf` |
| Directive-2006_42 Machining Directive English.pdf | Directive 2006/42/EC, OJ 2006 | Background only | keep |
| Directive-2006_42 Machining Directive German.pdf | 2006/42/EC consolidated DE 26.07.2019 | Duplicate of next file | drop one copy |
| Directive-2006_42.pdf | Same as above (DE consolidated) | Duplicate | drop |
| Directive-2004_35 electrical equipment … .pdf | Actually **Directive 2014/35/EU** (LVD) – 2004/35 is the Environmental Liability Directive | Mislabelled duplicate of LVD | drop |
| Directive-2014_35 Low Voltage.pdf | Directive 2014/35/EU | Indirect relevance (1.5.1) | keep |
| Directive-2014_30 Electromagnetic Compatibility_.pdf | Directive 2014/30/EU | Applies | keep |
| Directive-ROHS 2017-2102.pdf | Commission **proposal** COM(2017) 38, not the adopted act | Not the legal text | replace with consolidated Directive 2011/65/EU |
| Directive-Reach 1907-2006.pdf | Actually **Regulation (EC) 440/2008** (REACH test methods, 739 p.) | Mislabelled | replace with consolidated REACH 1907/2006 (Art. 33, Annex XVII) |
| Directive-2014_68 Pressure Equipment.pdf | Directive 2014/68/EU | Depends on gas-plant scope | keep |
| Directive-2014_29 Simple Pressure Vessels .pdf | Directive 2014/29/EU | Depends on gas-plant scope | keep |
| Directive-2014_34_ Explosive Atmosphere .pdf | Directive 2014/34/EU | To assess (L10) | keep |
| Directive-2023-988 roduct Safety Regulation (EU) .pdf | Regulation (EU) 2023/988 GPSR | Largely not applicable | keep (fix name) |
| BS-ISO 12100-2010 Safety of Machines.pdf | BS EN ISO 12100:2010 incl. corr. 2011 | Current A-standard | keep |
| BS-60204-1 Safety of Machines .pdf | BS EN 60204-1:2018 | Current | keep |
| HS EN ISO 13850-2015.pdf | BS EN ISO 13850:2015 | Current | keep |
| HS-ISO.13849-1.2008.pdf | BDS EN ISO 13849-1:2008, **in Bulgarian** | Superseded (2015, now 2023) | replace with EN ISO 13849-1:2023 + 13849-2 |
| HS-ISO 14121-1-… .pdf | ISO 14121-1:2007 | **Withdrawn**, replaced by ISO 12100:2010 | drop |
| HS-ISO TR 14121-2-2012 … .pdf | ISO/TR 14121-2:2012, 8-page excerpt | Incomplete | replace with full text |
| HS-ISO-11553-1-2020.pdf | ISO 11553-1:2020, 12-page preview | Incomplete | replace with EN ISO 11553-1:2020 full text |
| HS-IEC 60825-1 Laser Safety.pdf | IEC 60825-1 Ed. 3 **FDIS** (draft) | Draft, not citable | replace with EN 60825-1:2014+A11:2021 |
| HS-IEC 62368-1 … .pdf | IEC 62368-1:2010 Ed. 1 | Not applicable to the machine; outdated | drop |
| BS-1127_1 Explosive atmospheres.pdf | BS EN 1127-1:2007 | Superseded by EN 1127-1:2019 | replace |
| DIN SPEC 3105-1 Open Source Hardware- .pdf | ResearchGate copy of DIN SPEC 3105-1:2020 | Contractual, not CE | keep |
| Issues.docx | Notes: ISO 13849-1 manual reset/restart/local control; ISO 13850 to check; "no mention of the laser pointer" in IEC 60825-1 | Useful – input to safety functions SF2/SF3 | keep, update |
| Comments/HS - ISO 13849.docx | Reading notes on ISO 13849-1:2006, written for the CNC | Useful method notes | keep |
| Read/3D-PRINTING-EQUIP-SAFETY-GUIDELINE_EDITION2.pdf | Industry compliance guideline for AM equipment | Good orientation | keep |
| Read/Q&A 3D Printers Printed Products.pdf | European Commission Q&A (Ares(2020)1876396): 3D printers are machinery; lists EN ISO 12100, EN 60204-1, EN ISO 13849-1, EN ISO 13850, EN ISO 11553-1, EN 1127-1, EN ISO 19353, EN 60825-1/-4 for metal laser printers | Confirms our standards set (pre-dates 52938-1) | keep |
| Read/AM Standards.pdf, Additive_Manufacturing.pdf | BSI slides (2013/2017); book chapter on AM quality standards | Background (part quality, not machine safety) | keep as background |
| Read/ISO_12100…MacSafe, EN-ISO-12100relation…, SafetyofMachines…, Safety-of-Machinery_*.pdf, VDI 4500, axelent Risikobeurteilung | Guides and training material | Background | keep |
| Reading List.docx | A/B standards list written for "our CNC" | Errors listed in §4 | replace by R2 of this document |
| Use of DIN Open Spec 3105.xlsx | DIN SPEC 3105 terms, TsDC IDs, life cycle | Contractual documentation | keep |
| Parts/Components Documentation.xlsx + datasheets | ~55 components (see R5) | Mixes CNC and metal printer parts | keep, split per machine |

</div>

**Missing from the library (obtain):** EN ISO/ASTM 52938-1:2025, EN ISO/ASTM 52931, EN ISO 13849-1:2023 and -2, EN ISO 14119, EN ISO 14120, EN ISO 14118, EN 60825-1 (published), EN 60825-4, EN ISO 11553-1 (full), EN ISO 19353, EN 1127-1:2019, EN IEC 61000-6-x, EN IEC 63000, EN ISO 20607, Directive 2011/65/EU (consolidated), REACH (consolidated), Regulation (EU) 2024/2847 (CRA). Licensed standards can be accessed through the HSU library (DIN Media / Nautos) – to be agreed with HSU.

# 7 R5 – Bought-in components register

Source: `Components Documentation.xlsx` (AP 5.1 zip) cross-checked with `OISK_Metal_3D_Printer_BOM_Preliminary.xlsx` and the PCB documentation. "Evidence needed" is what the technical file must contain for that part (Annex IV (k): DoCs of incorporated products covered by other Union legislation).

<div class="landscape small" markdown="1">

| Group | Component (part no.) | Used for | Safety relevance | Evidence needed | Status / remark |
|---|---|---|---|---|---|
| Laser | LASER TREE K60 (6-diode, 450 nm, 60 W+, 24 V 10 A) | Diode LPBF source | Class 4 source; measured 69–71 W | Manufacturer DoC, laser class label, IEC 60825-1 data, emission data | [OPEN] Consumer-market module; documentation quality to check |
| Laser | Raycus RFL-C200A (200 W CW/modulated, 1080 ± 5 nm, M² < 1.3, 5 m delivery cable; 220 V ± 10 % AC, max. 1100 W; air-cooled; 450 × 236 × 665 mm, < 50 kg) | Fiber source (planned) | Class 4 (label per IEC 60825-1:2007), red pilot 0.1–1 mW labelled Class 2M. DB25 interlock = volt-free contact loop, **response time < 500 ms**; own key switch, START button and emergency stop on the laser; controllable also over its own RS-232 and Ethernet (default IP 192.168.0.10), incl. a "shutter open" command; default after power-on: external modulation (MOD gates emission) | Raycus DoC (CE label shown in guide); user guide available. Check supply range: 220 V + 10 % = 242 V, while EU mains may reach 253 V (230 V + 10 %) | [PART] |
| Optics | Innotech innoSCAN II-20, digital, 1064 nm (20 mm aperture, XY2-100, deflection ±0.35 rad typ., ±15 V / max. 3 A, ripple ≤ 120 mV) | Beam deflection (fiber configuration) | Contains **no means to switch off or attenuate the beam** (integrator's job); XY2-100 status signals not used, so no fault feedback; documented failure mode: beam no longer deflected (static beam). Mirrors (20 mm, 1064 nm): 1 kW CW, 350 W/cm² | Innotech declares it partly completed machinery under 2006/42/EC, but the declaration in the installation manual (V1.0, 12 Sep 2022) is a placeholder → request the declaration of incorporation and EMC/RoHS DoC; confirm mirror coating covers 1080 ± 5 nm | [PART] Installation manual available |
| Optics | F-theta SH-1064-175-254-12-FS; beam expander SHK-1064-2 | Fiber path | Back-reflection | Datasheets | [PART] |
| Laser guard | 2 × Edmund Optics Laser Safety Window LS14 DBY, 100 × 200 × 3 mm, polymer, amber, VLT 35 % | Viewing window (door) | Key element of Class 1 enclosure | EN 207/208 ratings (D LB5 at 315–534 nm, DIRM LB5 at 1064–1085 nm per datasheet); EN 60825-4 suitability for 60 W / 200 W foreseeable exposure; Edmund certificate of conformance | [PART] Ratings cover both wavelengths, but LB5 = 10 W/cm² only; direct beam excluded by geometry (fixed diode, fixed galvo, scan field away from window); remaining: show that specular reflections (fiber: within about ±20° of vertical, galvo ±0.35 rad) cannot reach the window, or add a metal shutter |
| Power | Mean Well NDR-240-24 (240 W, 24 V, 10 A), confirmed fitted 10 Dec 2026 (the components list showed NDR-480) | Board and currently 2 of 6 × CL57T (approx. 4–6 A typical, up to approx. 8 A) | 230 V input. Not sufficient for all 6 drivers (approx. 15–24 A at 24 V) – separate driver supply needed (e.g. NDR-480-48). The diode laser (K60, 24 V 10 A) cannot share this supply – confirm how it is powered | Mean Well DoC / CB report | [PART] |
| Power | HF100W-D-L / HF100W-TA (±15 V, 5 V) | Galvo supply | 230 V input | DoC (supplier unclear) | [OPEN] Board can generate ±15 V itself – decide |
| Power | Nobsound 48 V 5 A GaN adapter | CNC spindle | – | – | [NA] CNC part, remove from metal printer list |
| Drives | 6 × CL57T closed-loop drivers (confirmed 10 Dec 2026; 2 currently powered); Z and A: StepperOnline NEMA 24 closed-loop, 5 A rated; X, Y, B per components list (23E1K-12, 17E1K-07, 23HS30) | Axes | Datasheet V4.0: ENA input optional, "default no connection"; over-voltage, over-current and following-error protection with alarm output | DoC (EMC/RoHS); confirm ENA is wired, otherwise the door cannot disable the drives (SF3) | [PART] |
| Motion | SFU1204 ball screws, MGN12 guides, shafts, bearings, belts, pulleys | Axes, recoater | Mechanical | Datasheets (no CE) | [OK] No declaration needed |
| Frame | Aluminium profiles 30×30/30×60, brackets, feet, T-nuts, AlMg3 covers, 7075 plates | Structure | Stability | Load data (remarks: "no certificate, figure out max load") | [PART] Calculation, not certificate, is the evidence |
| Seals | PTFE, silicone sheet (−60 to +220 °C), insulation foam (−50 to +150 °C), door seal TPE | Gas tightness | Temperature, flammability near beam | Temperature ratings | [PART] |
| Heating | Heater 96a2-220v-600w (Amazon) + fan ME45101V1 | Chamber heating | 230 V, fire | DoC; thermal cut-off | [OPEN] README says no chamber heating – confirm removed |
| Sensors | End stops SN04-P inductive (10–30 V); **no door sensor fitted** | Axis limits | Door sensing is safety-relevant | Select a safety door switch (EN ISO 14119, e.g. coded magnetic/RFID or tongue switch with positive opening), two contacts: one per fiber interlock channel (J45/J46) plus a contact for the diode 24 V supply; SN04-P stays for limits | [OPEN] |
| Sensors | O₂ sensor DFRobot SEN0465 (0–25 %, I²C) | Chamber O₂ | Process interlock (fire) | Datasheet: electrochemical, 2-year working life, at least 5 min warm-up | [PART] Not a safety-rated sensor; replacement interval and warm-up belong in the instructions |
| Sensors | Pressure sensor M3234 / MSP300; temp/humidity SEN0148; dust SDS011; NTC3950 | Monitoring | Information only | Datasheets | [OK] |
| Gas | FSA solenoid valve M-1/4-24-C (10 bar, IP65); fittings PC16; PE tube 16/12 mm | Gas plant | Pressure | Datasheet; pressure rating ≥ supply | [PART] |
| Gas | Parker domnick hunter MIDIGAS2NCBLN (Pt 636512121, s/n 15MG0151, 2015): N₂ generator 3.0 m³/h at 0.5 % O₂, inlet 6 bar / outlet 4.9 bar (factory), operating 6–10 barg, vessel test 14.3 barg, 29.3 L, 98 kg, 115/230 V AC, CE 0038 | Lab N₂ supply | Pressure equipment, N₂ source | Parker DoC on file | [PART] CE-marked; lab infrastructure unless the gas plant is delivered (D2) |
| Gas | BWB Behälter-Werk receiver K-SK 3400 (no. 742588, 2015): PS 11 bar, V 90 L, −10…80 °C, CE 0036 | Compressed-air receiver feeding the N₂ generator (per InMachines) | PS·V ≈ 990 bar·L | BWB DoC on file; operator inspections under BetrSichV (user side) | [PART] CE-marked; lab infrastructure unless delivered |
| Gas | Structio International oil-less piston vacuum pump HC400A2: 40 L/min, 220 V, 280 W, −98 kPa, insulation class B, thermally protected, CE | Removes the nitrogen from the chamber quickly; line normally closed, opened by a manual valve only when needed (per InMachines) | Can pull close to full vacuum – the 3 mm aluminium chamber is not designed for that (CE-02 H14); exhaust carries N₂ and possibly fines | Structio DoC; limit underpressure (relief valve / pressure switch); filter before the pump (fitted – type to record); exhaust into the 350 m² workshop | [PART] Occasional manual use; filter fitted; add vacuum gauge + relief valve |
| Gas | Compressor (8 bar) | Lab compressed air | Pressure, noise | DoC | [OPEN] Model not yet recorded |
| Gas | CMS 260 molecular sieve; S235JR tube Ø219.5×5 (PSA column) | Self-built N₂ generator | Pressure vessel designed in-house | Full PED assessment if built | [OPEN] Recommend not to build |
| PPE (lab, user side) | 3M 4520 coverall (Type 5/6, EN ISO 13982-1, EN 13034, EN 1073-2 class 1, EN 1149-5 antistatic); Elten Renzo XXW Mid ESD S3 safety shoes (EN ISO 20345:2022 S3 SR FO SC LG, ESD); HYGOSTAR nitrile gloves, extra-long 40 cm, powder-free; JSP Force 10 Typhoon full-face mask (EN 136) with P3 R D PressToCheck filters; Schweisskraft GRIND AIR TH3 PAPR; laser eyewear LS16 (NoIR CTR) and LS17 (IR only); antistatic LDPE bags ("Level 5", antistat.com) for all powder-contaminated waste; bimiti ESD rubber mat 300 × 60 cm, 2 mm (dissipative green top layer, conductive black bottom layer; no resistance values stated) on the tent floor and work table; tent frame and mats bonded to protective earth; vacuum cleaner Metabo ASA 30 H PC (dust class H, antistatic hose, PressClean filter cleaning), dedicated to the 316L powder only – its manual excludes combustible dusts; 316L is not flammable per its SDS, so the Metabo is suitable for 316L (other powders: check SDS, ACD-certified or wet-separator vacuum if combustible) | Powder handling, cleaning, waste | Good reference set for the instructions; full-face P3 mask also protects eyes from powder; antistatic bags and coverall reduce ESD ignition risk | Name as recommended PPE in the instructions (user side, not delivered) | [NA] User side |
| Containment | Containment tent, supply fan, BOFA AD Access extractor (180 m³/h, HEPA 99.997 % at 0.3 µm, carbon; CE/UKCA) | Lab powder containment | Manual warns against sparks, explosive dusts and pyrophoric particles; used filters with metal powder are hazardous waste (EWC 15 02 02*) | – | [NA] InMachines lab infrastructure, not delivered; describe as an example installation in the instructions, with a spark arrestor / fire-safe pre-separation recommended for metal powder |
| Feedstock | 316L powder (only supplier going forward): m4p material solutions (Magdeburg) m4p™ 316l.03, PSD −45/+15 µm, art. 70503-011, batch 17921996, 10 kg in 3.6 L vacuum-packed drum (delivery note AB4750-001, 27.05.2026) | Material | m4p™ 316l SDS (REACH, version 3, 17.07.2020): GHS07/GHS08, Danger; H317 skin sensitisation, H351 suspected carcinogen, H372 organ damage (repeated exposure), H412; composition Fe bal., Cr 16–18 %, Ni 11–14 %, Mo 2–3 %, Mn ≤ 2 %, Si ≤ 1 %. German limits (TRGS 900) cited: Ni 0.006 mg/m³ (alveolar), Mn 0.02 mg/m³ (alveolar) / 0.2 mg/m³ (inhalable), Cr 2 mg/m³ (inhalable). Extinguishing: class D powder or dry sand – no water jet, foam or CO₂. Waste code 12 01 02; not dangerous goods | EN 10204 3.1 certificates on file; m4p SDS found online (version 2020 – request the current version from m4p) | [PART] |
| Control | Metal 3D Printer Control Board V2 (own design) | Control | Contains SRP/CS parts | Schematic, BOM, EMC/RoHS evidence, errata | [PART] |
| CNC parts | Spindle 48 V 500 W ER16 (Wuhan…) | CNC only | – | – | [NA] remove from metal printer list |

</div>

# 8 Maintenance of this database

This document is generated from `ce/src/CE-01_Requirements_Database.md` in the repository (`python3 ce/tools/build.py ce/src ce`). Update the source, rebuild the PDF and commit both. Keep R1–R5 in step with CE-02 (hazard IDs) and CE-04 (action IDs).
