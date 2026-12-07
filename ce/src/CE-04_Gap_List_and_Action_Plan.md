---
title: Gap List and Action Plan
subtitle: What has to change in the design, the evidence and the documentation of the OISK Metal 3D Printer before a CE declaration under Regulation (EU) 2023/1230
docid: CE-04
version: 0.1
date: 2026-12-07
status: Draft for joint review (InMachines / HSU)
ap: AP 5.1 / AP 5.2
commit: 05e9131
---

# 1 Summary

The project has a solid **library** of legislation and standards (AP 5.1) and a well-documented prototype in the open-source repository. What is missing for CE is mostly **not paperwork but design**. The safety functions of the machine currently live in firmware, or do not exist yet. The **powder and gas safety** relies on infrastructure (containment tent, room air filter, external gas plant) that sits outside the machine. Until these two points are solved, the remaining documentation cannot be finished, because the risk assessment, the circuit diagrams, the tests and the instructions all depend on them.

The project ends on **31 Dec 2026**. The contract asks for preparation documents (AP 5.1 a, AP 5.2 a), not a CE marking of the metal printer. The plan therefore has two horizons:

- **Horizon 1 – by end of project:** close the preparation work and hand over a consistent set to HSU (this folder plus decisions D1–D4).
- **Horizon 2 – after the project, towards CE:** design changes, evidence and instructions, carried out on the final design.

# 2 Decisions needed first

| ID | Decision | Options | Recommendation | Affects |
|---|---|---|---|---|
| D1 | Legal basis | 2006/42/EC or (EU) 2023/1230 | **2023/1230** – no market placement possible before 20 Jan 2027 | All documents |
| D2 | Machine boundary | A printer only · B + gas plant · C + tent and filter | **A** for the first CE, with a defined gas interface and integrated powder capture | CE-03 §3, CE-02 H23–H26 |
| D3 | Intended environment | Professional only · also households | **Professional only** (SMEs, FabLabs, makerspaces, labs) | EMC test level, instructions, CE-02 §2.1 |
| D4 | Laser configurations | One machine with two options · two variants · diode only first | **Diode configuration first**, fiber as a second variant with its own classification and guard assessment | CE-02 H01–H04, test plan |

# 3 Action list

Priority: **P1** blocks the rest of the CE work · **P2** needed for the technical file · **P3** improves quality, can follow. Horizon: **H1** by 31 Dec 2026 · **H2** after the project.

<div class="landscape small" markdown="1">

| ID | Area | Gap found | Action | Refs | Prio | Horizon | Owner |
|---|---|---|---|---|---|---|---|
| A01 | Documents | Contract text and library still built on Directive 2006/42/EC | Confirm D1 with HSU; rename the Regulation PDF in the library | CE-01 §2 | P1 | H1 | InMachines + HSU |
| A02 | Documents | C-type standard EN ISO/ASTM 52938-1:2025 and several B-standards missing; some library files are drafts, previews, outdated, mislabelled or in Bulgarian | Obtain the standards listed in CE-01 §6 (via HSU library access); clean up the library (drop/rename per R4) | CE-01 R2, R4 | P1 | H1 | HSU (access), InMachines |
| A03 | Documents | Reading list and components sheet mix the CNC and the metal printer | Replace the reading list by CE-01 R2; split the components sheet per machine; remove spindle and 48 V adapter | CE-01 §4, R5 | P2 | H1 | InMachines |
| A04 | Scope | Machine boundary undefined (tent, filter, gas plant) | Take decision D2; write the gas interface specification (pressure, purity, flow, connector) | CE-03 §3 | P1 | H1 | InMachines + HSU |
| A05 | Safety chain | No emergency stop on board or machine | Add E-stop (EN ISO 13850) at machine front and operator station, into a certified safety relay | CE-02 H11, SF1 | P1 | H2 | InMachines |
| A06 | Safety chain | Door is a software input on an end-stop channel; grblHAL `SAFETY_DOOR_ENABLE` commented out; CPU-B lid interlock removed from the spindle gate; inductive sensor type | Coded two-channel safety door switch (EN ISO 14119) into the safety relay; relay contacts cut diode-laser 24 V supply, Raycus interlock loop and REMOTE_PWRON; second contact path disables axis drives | CE-02 H01, H02, H05, H07, SF2, SF3 | P1 | H2 | InMachines |
| A07 | Safety chain | No manual reset; restart behaviour after door/E-stop/power return not defined | Reset button outside danger zone; firmware reads chain status and refuses start until reset; document behaviour | CE-02 H10, SF4 | P1 | H2 | InMachines |
| A08 | Safety chain | Board relays (K1 laser 1, K2–K4 fiber) driven by MCU GPIO; default state after reset not documented | Verify fail-safe default (open when unpowered/reset); keep MCU relays as *operational* switches behind the safety relay | CE-02 H30, Q8 | P1 | H2 | InMachines |
| A09 | Safety chain | No PL calculation | Design SF1–SF7 with category, MTTFd, DCavg, CCF; calculate PL (e.g. with SISTEMA); validation plan per EN ISO 13849-2 | CE-02 §5 | P2 | H2 | InMachines |
| A10 | Safety chain | Operating modes inherited from CNC firmware (`allowMotionWhenDoorOpen`, dry run, housing setting) | Define production / setup / service modes; lockable selector; remove CNC options that can defeat safety | CE-01 1.2.5, CE-02 H04, SF7 | P2 | H2 | InMachines |
| A11 | Control board | V2 has no input or output dedicated to a safety relay; RS-232 pair crossed (erratum) | Board V3: safety-relay status input, separate laser supply switching through external contactors, fix erratum | CE-02 H30 | P2 | H2 | InMachines |
| A12 | Laser | Machine not classified; enclosure and window not assessed for beam resistance | Classify per EN 60825-1 (target Class 1, embedded Class 4); EN 60825-4 guard assessment for 60 W/450 nm and 200 W/1080 nm (static beam case); labels | CE-02 H01–H03 | P1 | H2 | InMachines |
| A13 | Laser | Static-beam case (galvo/gantry stall with laser on) | Decide SF6 or prove passive guard is sufficient (A12) | CE-02 H03, SF6 | P2 | H2 | InMachines |
| A14 | Powder | Containment relies on tent and room filter outside the machine | Design integrated capture: extraction run before door release and/or glovebox ports; H13/H14 filtration; bag-in/bag-out filter | CE-02 H23, H24, H35 | P1 | H2 | InMachines |
| A15 | Powder | No explosion characteristics, no SDS in the library | Request SDS and KSt/MIE/MIT data from Fehrmann and m4p; write explosion assessment (EN 1127-1); decide ATEX applicability | CE-01 L10, CE-02 H22 | P2 | H1 | InMachines |
| A16 | Powder | Static electricity in powder path (PTFE inserts, plastic tubes) | Earthing concept for cylinders, blade, containers; antistatic tools | CE-02 H18 | P2 | H2 | InMachines |
| A17 | Gas | Operator station inside the tent next to the nitrogen plant | Move operator station outside; specify ventilation and room O₂ monitor in instructions | CE-02 H25 | P1 | H1 (prototype) | InMachines |
| A18 | Gas | Chamber O₂ used only as process value | Laser enable only below O₂ threshold with gas flow (SF5); decide sensor channel architecture for PL c | CE-02 H20, SF5 | P2 | H2 | InMachines |
| A19 | Gas / pressure | Components sheet lists a self-built PSA nitrogen generator (S235 column, 10 bar) | Do not build in-house; use CE-marked generator and receivers; collect DoCs | CE-01 L8/L9 | P2 | H1 | InMachines |
| A20 | Mechanical | Vacuum pump in the start-up sequence; unclear if the cabinet is evacuated | Clarify; if yes, calculate cabinet and window for ΔP, add relief | CE-02 H14, Q2 | P2 | H1 | InMachines |
| A21 | Electrical | 230 V side not documented (PSUs, heater, mains inlet, PE); machine wiring schematic "in preparation" | Machine wiring and safety circuit diagrams; main disconnector (lockable); PE bonding; EN 60204-1 routine tests | CE-01 1.5.1, CE-02 H15, H17 | P1 | H2 | InMachines |
| A22 | Electrical | Chamber heater (230 V, 600 W) in components sheet vs "passive thermal" README | Confirm removal or add thermal cut-off and assessment | CE-02 Q4 | P2 | H1 | InMachines |
| A23 | EMC | No EMC assessment | Pre-compliance scan (conducted and radiated emission, ESD, burst) at an accredited lab or with HSU equipment; standards per D3 | CE-01 L3 | P2 | H2 | InMachines + HSU |
| A24 | RoHS / WEEE | No supplier declarations; no WEEE registration | Collect RoHS/REACH declarations (CE-01 R5); EN IEC 63000 file; register with stiftung ear before first sale | CE-01 L5–L7 | P2 | H2 | InMachines |
| A25 | Software | Remote reboot to bootloader (`$UF2`), firmware not signed, no update log; JSON API can command lasers | Identify safety-critical software (should be none once A06 is done); log firmware versions; restrict bootloader entry; plan for CRA (from 11 Dec 2027) | CE-01 1.1.9, CE-02 H31 | P2 | H2 | InMachines |
| A26 | Software | Behaviour on loss of PC/Ethernet/USB connection not documented for lasers | Watchdog: laser off + feed hold on comms loss; document | CE-02 H32 | P2 | H2 | InMachines |
| A27 | Mechanical | Belts/pulleys accessible; edges; stability, mass, lifting points unknown | Fixed guards, edge finishing, measure mass, stability check, transport locks | CE-02 H09, H12, H13 | P2 | H2 | InMachines |
| A28 | Thermal | Surface temperatures after build unknown | Measure; define cool-down; label | CE-02 H19 | P3 | H2 | InMachines |
| A29 | Noise | Not measured | Measure at operator position; declare if > 70 dB(A) | CE-01 1.5.8 | P3 | H2 | InMachines |
| A30 | Ergonomics | No chamber lighting; powder container size | Add lighting/camera; define container size | CE-02 H28, H29 | P3 | H2 | InMachines |
| A31 | Self-build | Open-source builders may omit or mis-wire the safety chain | Pre-wired safety module; poka-yoke connectors; commissioning test for each SF in the assembly guide; README statement on manufacturer duties | CE-02 H34, CE-03 §3 | P2 | H2 | InMachines |
| A32 | QM | No production control described | Implement CE-03 §5 (release tags, BOM control, routine test record) | CE-03 §5 | P2 | H2 | InMachines |
| A33 | Instructions | No instructions for use; README makes claims on use | Write instructions per CE-03 §7; align README (Annex III 1.7.5) | CE-03 §7 | P2 | H2 | InMachines |
| A34 | Risk assessment | CE-02 not checked against EN ISO/ASTM 52938-1 Annex A | Check line by line once the standard is available (A02); repeat RA on the final design | CE-02 Q7 | P1 | H1/H2 | InMachines + HSU |
| A35 | Contract | Annex N1 §5 asks that the certification process and lessons learned are given to HSU | Hand over this folder; add a "lessons learned" section after the OLSK Small Laser v3 certification so it can serve as a blueprint | Anlage N1 §5 | P2 | H1 | InMachines |

</div>

# 4 Suggested sequence

1. **Now – end of project (H1):** D1–D4, A01–A04, A15, A17, A19, A20, A22, A34 (as far as the standard is available), A35. Hand over CE-01 to CE-04 to HSU as the AP 5.1 a / AP 5.2 a deliverables.
2. **Safety design (H2, first):** A05–A08, A12, A14, A21. These change the hardware and must be done before the other evidence is produced.
3. **Evidence (H2):** A09, A13, A16, A18, A23, A24, A25–A30.
4. **Documentation and release (H2):** A31–A33, final risk assessment, technical file, DoC.

# 5 Reuse for the other OISK machines

Most of this set can serve as a blueprint for the other Open Lab Starter Kit / OISK machines (Anlage N1 §5): CE-01 R1, R4 and the method in CE-02 carry over directly. CE-01 R2/R3 and CE-02 §3 must be redone per machine. The hardwired safety chain of A05–A08 (safety relay + door switch + E-stop + reset) is a reusable building block for all laser machines of the kit.
