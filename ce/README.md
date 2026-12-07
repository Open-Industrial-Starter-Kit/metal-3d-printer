# CE preparation - OISK Metal 3D Printer

Preparation documents for a future CE conformity assessment of the OISK Metal 3D Printer, prepared under the dtec.bw project Fab City (contract extension UT7115 HSU/UniBw H - InMachines, Anlage N1, AP 5.1 and AP 5.2).

> These documents prepare a conformity assessment. They are **not** a declaration of conformity and do not state that the machine complies with any legislation or standard.

| Document | Contents | Contract |
| --- | --- | --- |
| **[CE-01 Requirements Database](CE-01_Requirements_Database.pdf)** | Legislation register, standards register, Annex III EHSR checklist of Regulation (EU) 2023/1230, review of the AP 5.1 document library, bought-in components register | AP 5.1 a, AP 5.2 |
| **[CE-02 Preliminary Risk Assessment](CE-02_Preliminary_Risk_Assessment.pdf)** | Limits of the machine, 37 hazards with risk estimation and measures, safety functions with required performance level | AP 5.2 |
| **[CE-03 Technical File Skeleton](CE-03_Technical_File_Skeleton.pdf)** | Annex IV map, machine description, scope boundary, production control, draft EU declaration of conformity, outline of the instructions | AP 5.2 a |
| **[CE-04 Gap List and Action Plan](CE-04_Gap_List_and_Action_Plan.pdf)** | Decisions needed, 35 actions with priority and horizon | AP 5.1 / 5.2 |

## Legal basis

The Machinery Regulation (EU) 2023/1230 replaces Directive 2006/42/EC on 20 January 2027. The machine will not be placed on the market before that date, so these documents use the Regulation.

## Editing

The PDFs are built from the Markdown sources in [src](src):

```
pip install markdown weasyprint
python3 ce/tools/build.py ce/src ce
```

Edit the source, rebuild, and commit the source and the PDF together.

## License

Creative-Commons-Attribution-ShareAlike 4.0 International - **[CC BY-SA 4.0](../LICENSE_CC_BY_SA_4.0.txt)**
