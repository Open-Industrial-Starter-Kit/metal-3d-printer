---
title: Technical File Skeleton
subtitle: Structure of the technical documentation per Annex IV of Regulation (EU) 2023/1230, machine description, scope boundary, quality measures, draft EU declaration of conformity and outline of the instructions for use
docid: CE-03
version: 0.2
date: 2026-12-07
status: Draft for joint review (InMachines / HSU)
ap: AP 5.2 ("vorläufige technische Unterlagen für CE-Zertifizierung")
commit: 05e9131
---

# 1 Purpose

This document is the frame of the future technical file. For each element that Annex IV Part A of Regulation (EU) 2023/1230 requires, it names where the content will live, what already exists in the open-source repository, and what is missing. It also holds the drafts that can be written now: machine description, scope boundary, quality measures, draft declaration, type plate and the outline of the instructions.

# 2 Machine description and intended use (Annex IV (a))

| Item | Content |
|---|---|
| Designation | OISK Metal 3D Printer |
| Type / model | To be fixed before the DoC (proposal: "OISK-M3D-D" diode configuration, "OISK-M3D-F" fiber configuration) |
| Manufacturer | InMachines Ingrassia GmbH, Röntgenstraße 18A, 21493 Schwarzenbek, Germany |
| Function | Laser powder bed fusion (PBF-LB/M): a blade recoater spreads a metal powder layer from a reservoir cylinder (A axis) onto a build platform (Z axis). A laser selectively melts the layer. The platform lowers by one layer thickness and the cycle repeats under a nitrogen atmosphere |
| Laser sources | (a) LASER TREE K60, 6 diodes, 450 nm ± 10 nm, 60 W mode (measured 69–71 W), 40 mm fixed focus, spot 0.15 × 0.25 mm, moved by X/Y gantry; (b) Raycus RFL-C200A, 200 W, 1080 nm, with innoSCAN II-20 galvo, F-theta 254 mm, 175 × 175 mm field |
| Axes | X 400 mm, Y 200 mm (laser head, MGN12, belts), Z 92 mm (build piston, SFU1204), A 102 mm (reservoir piston, SFU1204), B 425 mm (blade recoater) |
| Atmosphere | Nitrogen, chamber O₂ typically < 0.5 % after purge, monitored by integrated O₂ sensor |
| Thermal | Passive: no plate heater, no chamber pre-heat, no active cooling (to be confirmed against the components list, see CE-02 Q4) |
| Control | Metal 3D Printer Control Board V2: 3 × RP2350B (CPU-A grblHAL motion, CPU-B supervisor and communication, CPU-C galvo and fiber laser), 24 V DC 10 A; host software OLOS / slicer-control app over USB, Ethernet planned |
| Validated material | 316L (1.4404), gas atomised, 10–45 µm, layer 0.075 mm |
| Intended use | See CE-02 §2.1 (to be agreed). Recommendation: professional environments only, non-reactive powders only |
| Dimensions | Cabinet approx. 808 × 608 × 1582 mm (W × D × H, from the STEP model); 3 mm aluminium housing, nitrogen chamber sealed with rubber gaskets into the frame and a silicone door seal, door clamped by butterfly bolts, two LS14 laser safety windows (Edmund Optics, 100 × 200 mm), emergency stop on the front |
| Mass, supply data | To be measured: mass (CAD estimate 150–200 kg), mains voltage, frequency, rated current, compressed-air/N₂ supply pressure and flow |

# 3 Scope boundary – what is "the machine"

In the lab the prototype runs as a **system**: printer + containment tent with supply fan and extracting filter unit + gas plant (compressor, membrane nitrogen generator, compressed-air receiver, vacuum pump) + PC/operator station. **Decided 7 Dec 2026:** the tent, fan and filter unit are InMachines' lab infrastructure and will not be delivered, so option C is out. Still open: A or B, depending on whether the gas plant is delivered. The CE assessment needs one clear boundary, because everything inside it becomes InMachines' responsibility as manufacturer. If several machines are arranged to work together as a whole, that assembly may itself count as machinery (Annex III 1.3.5).

| Option | Inside the CE boundary | Consequence | Assessment |
|---|---|---|---|
| A – Printer only (recommended for the first CE) | Printer, control board, enclosure, internal gas lines up to an inlet connector, integrated O₂ sensor, safety chain, (new) integrated filtration/extraction | Gas supply and room measures are user-side requirements in the instructions (pressure, purity, flow, ventilation, O₂ room monitor) | Smallest file; clear interface; needs integrated powder capture (1.5.13) because the tent is outside |
| B – Printer + gas plant | Option A + compressor, N₂ generator, compressed-air receiver, vacuum pump | DoCs of all bought-in pressure equipment; assembly assessment; PED/SPVD interface | Feasible if all parts are bought CE-marked; no self-built PSA column |
| C – Complete system incl. tent and filter unit | Option B + containment tent + supply fan + extracting filter | Tent becomes part of the safeguarding concept | **Excluded** – tent, fan and filter are not delivered. They can appear in the instructions as an example of suitable room measures |

**Open-source aspect.** The design files are published under CERN-OHL-S-2.0. Publishing files is not placing a product on the market. Anyone who builds and puts a machine into service, or sells one, becomes its manufacturer and must carry out the conformity assessment. InMachines' technical file can be published as a template, but the DoC applies only to machines that InMachines itself places on the market. The repository README and the instructions should say this.

# 4 Annex IV Part A – map of the technical file

| Annex IV | Required element | Where it will live | Exists today | Status |
|---|---|---|---|---|
| (a) | Complete description and intended use | CE-03 §2, instructions §1–2 | README (specifications), settings workbook | [PART] |
| (b) | Risk assessment documentation: (i) list of applicable EHSRs, (ii) protective measures and residual risks | CE-02 + CE-01 §5 (R3) | This draft | [PART] |
| (c) | Design and manufacturing drawings and schemes (components, sub-assemblies, circuits) | `cad/` (Fusion 360, STEP), `pcb/` (schematic, Altium, manufacturing data) | Yes; **machine wiring schematic "in preparation"**; safety circuit diagram missing; 2D drawings for manufactured parts partly | [PART] |
| (d) | Descriptions needed to understand drawings and operation | `pcb/MetalPrinter_V2_Documentation.md`, board user manual, `firmware/*/README.md` | Board well documented; machine-level description missing | [PART] |
| (e) | References of harmonised standards applied (and parts) | CE-01 §4 (R2) → final list in DoC | Draft list | [PART] |
| (f) | Other technical specifications where harmonised standards are not applied | CE-01 R3 "Planned measure" column | – | [OPEN] |
| (g) | Reports of calculations, tests, inspections | New folder `ce/evidence/` | Process test campaign (Tests 1–22) is process data, not safety evidence | [OPEN] |
| (h) | Means used in production to ensure conformity with the design | CE-03 §5 | – | [OPEN] |
| (i) | Instructions for use and information of Annex III 1.7.4 | CE-03 §7 outline → instructions document | Not started | [OPEN] |
| (j) | Declaration of incorporation (partly completed machinery) | – | Not applicable (complete machine) | [NA] |
| (k) | DoCs of incorporated products under other Union legislation | `ce/evidence/supplier_DoC/` | See CE-01 R5. Includes declarations of incorporation of partly completed machinery built in (e.g. innoSCAN II galvo – requested) | [OPEN] |
| (l) | Internal measures for series production | CE-03 §5 | – | [OPEN] |
| (m) | Source code / logic of safety-related software (on request of an authority) | `firmware/` (public) | Public, but safety functions are not yet defined in it | [PART] |
| (n) | Sensor-fed / autonomous machinery description | – | Not applicable (no autonomous behaviour) | [NA] |
| (o) | Results of research and tests on components for safe assembly | `ce/evidence/` | – | [OPEN] |

**Proposed folder structure in the repository**

```
ce/
  README.md                        index of this folder
  CE-01_Requirements_Database.pdf  AP 5.1 a
  CE-02_Preliminary_Risk_Assessment.pdf
  CE-03_Technical_File_Skeleton.pdf
  CE-04_Gap_List_and_Action_Plan.pdf
  src/                             Markdown sources of the PDFs
  tools/build.py                   rebuilds the PDFs
  evidence/                        (to come) test reports, supplier DoCs, calculations
```

Retention: the technical documentation must be kept for **10 years** after the machine is placed on the market and made available to authorities on request.

# 5 Quality measures (Annex IV (h), (l); AP 5.2 "Qualitätsmanagement")

A certified QM system (e.g. ISO 9001) is not required for Module A. What the file needs is a description of how each built machine matches the assessed design. Proposal for a lightweight production control:

| Measure | Content |
|---|---|
| Design freeze and versioning | Each machine refers to a tagged repository release (git tag) covering CAD, PCB, firmware and BOM. Changes after release are assessed for impact on the risk assessment (change log in `ce/`) |
| Bill of materials control | Released BOM with manufacturer part numbers; safety-relevant parts (safety relay, door switch, E-stop, laser window, PSU, laser modules) marked as "no substitution without assessment" |
| Incoming inspection | Laser window type and rating, laser module type and power class, supplier DoCs on file |
| Final test per machine (routine test) | PE continuity, insulation resistance and voltage test (EN 60204-1 §18); functional test of SF1–SF7 with a checklist; O₂ purge test; laser power check; labels present; serial number recorded |
| Records | Test record per serial number, kept with the technical file |
| Firmware | Released firmware binaries with version and hash; version readable on the machine; update log (Annex III 1.2.1(f)) |
| Field feedback | Contact for incident reports; review of open-source community issues that touch safety |

# 6 Drafts: EU declaration of conformity and type plate

## 6.1 Draft EU declaration of conformity (Annex V Part A, Regulation (EU) 2023/1230)

<div class="callout" markdown="1">
**EU Declaration of Conformity No. [optional]**

1. Machinery: OISK Metal 3D Printer, type [OISK-M3D-…], serial number [……]
2. Manufacturer: InMachines Ingrassia GmbH, Röntgenstraße 18A, 21493 Schwarzenbek, Germany
3. This declaration of conformity is issued under the sole responsibility of the manufacturer.
4. Object of the declaration: laser powder bed fusion machine for metal parts, [type], [serial], [year]; [colour image optional]
5. The object of the declaration described above is in conformity with the relevant Union harmonisation legislation:
   Regulation (EU) 2023/1230 (machinery); Directive 2014/30/EU (electromagnetic compatibility); Directive 2011/65/EU (RoHS) as amended; [Regulation (EU) 2024/2847 if placed on the market after 11 Dec 2027]
6. References to the harmonised standards applied, including date of publication, or other technical specifications: [final list from CE-01 R2, with editions and, for partial application, the clauses applied]
7. Conformity assessment procedure: internal production control (Module A, Annex VI)
8. Additional information: person authorised to compile the technical documentation: [name, address in the EU]

Signed for and on behalf of: InMachines Ingrassia GmbH
[Place, date] · [Name, function] · [Signature]
</div>

Under the Regulation, the declaration may be provided in digital form, if the machine or its packaging says where it can be accessed.

## 6.2 Type plate (Annex III 1.7.3)

Business name and full address of the manufacturer · designation of the machinery · type/model · serial number · year of construction · CE marking · electrical data (voltage, frequency, rated current), gas supply data (medium, pressure) · laser classification label (Class 1 product, embedded Class 4) per EN 60825-1 · WEEE symbol.

# 7 Outline of the instructions for use (Annex III 1.7.4, EN ISO 20607)

The instructions may be supplied in digital form. The machine must then say where to find them, they must be printable and downloadable, and they must stay online for at least 10 years. A user who asks at the time of purchase gets a paper copy free of charge within one month. In makerspaces and FabLabs, use by non-professional users is reasonably foreseeable, so the **essential safety information must also be supplied on paper** (Art. 10(7) of the Regulation). Language: German and English at least.

1. **General information** – manufacturer, type, serial number, version of the instructions, DoC (or where to find it), open-source licence and who is the manufacturer of a self-built machine
2. **Intended use and limits** – materials, environments, user qualification, foreseeable misuse (CE-02 §2.1)
3. **Safety** – laser class and residual laser risks, powder hazards (from the powder SDS; 316L: H317, H351, H372; class D powder or sand to extinguish), nitrogen, hot surfaces, PPE (laser eyewear for 450 nm and 1080 nm; FFP3, full-face mask EN 136 with P3 filters, or powered respirator EN 12941 TH3P; nitrile gloves; Type 5/6 antistatic coverall; ESD safety shoes; filtering respirators give no protection against nitrogen / oxygen deficiency), safety functions and how to test them, labels on the machine
4. **Description** – components, controls, indicators, operating modes, technical data (supply, noise, mass, dimensions)
5. **Transport, installation and commissioning** – lifting, location, ventilation and O₂ monitor, gas and electrical connection, earthing, first commissioning checklist including SF1–SF7 validation
6. **Operation** – powder handling and loading, purge, starting a build, monitoring, pause and stop, cool-down, part and powder removal, sieving and reuse of powder
7. **Cleaning and maintenance** – schedule, filters, window and lens, recoater blade, seals, O₂ sensor replacement, safe isolation and lock-out
8. **Fault finding** – alarms and messages, what the user may and may not do
9. **Software** – OLOS/slicer, firmware versions, safe update procedure, network connection and cyber-security advice
10. **Decommissioning and disposal** – powder and filter waste in closed antistatic bags; waste code per powder SDS (316L: 12 01 02) unless the local authority classifies contaminated filters and PPE as hazardous; WEEE
11. **Annexes** – wiring diagrams, spare parts list, declaration of conformity, test record template

# 8 Next steps for this document

- Decide the scope option (A, B or C) and the type designations.
- Complete §2 with measured data.
- Create `ce/evidence/` and start collecting supplier DoCs (CE-01 R5).
- Turn §7 into the instructions once the safety chain design is fixed (CE-04).
