"""Synthetic PDF Generator for ClaimShield Release v0.3 (CO3).

Generates 100% SYNTHETIC FAKE DATA (ZERO REAL PHI):
- 2 multi-page Health Insurance Policy Wording PDFs in `data/sample/policies/`
- 5 itemized Synthetic Hospital Bill PDFs in `data/sample/bills/`
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

SAMPLE_ROOT = Path(__file__).resolve().parent
POLICIES_DIR = SAMPLE_ROOT / "policies"
BILLS_DIR = SAMPLE_ROOT / "bills"

DISCLAIMER_FOOTER = (
    "100% SYNTHETIC FAKE DATA — COURSE 25CS2207E ACADEMIC TESTING ONLY — ZERO REAL PHI"
)


def _draw_page_chrome(canvas: Any, doc: Any) -> None:
    """Draw consistent synthetic disclaimer header and explicit page numbers."""
    canvas.saveState()
    width, height = A4
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.grey)
    canvas.drawCentredString(width / 2.0, height - 10 * mm, DISCLAIMER_FOOTER)
    canvas.drawRightString(width - 15 * mm, 10 * mm, f"Page {doc.page}")
    canvas.drawString(15 * mm, 10 * mm, f"Document ID: {doc.title}")
    canvas.restoreState()


def _build_policy_pdf(
    output_path: Path,
    doc_id: str,
    title: str,
    subtitle: str,
    pages_sections: list[list[tuple[str, str, str]]],
) -> Path:
    """Create a multi-page policy wording PDF with explicit page breaks and section IDs."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        title=doc_id,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PolicyTitle",
        parent=styles["Heading1"],
        fontSize=15,
        spaceAfter=4,
        textColor=colors.HexColor("#1b365d"),
    )
    subtitle_style = ParagraphStyle(
        "PolicySubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#444444"),
        spaceAfter=10,
    )
    sec_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=11,
        spaceBefore=8,
        spaceAfter=4,
        textColor=colors.HexColor("#0f4c81"),
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        spaceAfter=6,
    )

    story: list[Any] = [
        Paragraph(title, title_style),
        Paragraph(subtitle, subtitle_style),
        Spacer(1, 3 * mm),
    ]

    for page_idx, sections in enumerate(pages_sections):
        if page_idx > 0:
            story.append(PageBreak())
        for sec_id, sec_title, body_text in sections:
            story.append(Paragraph(f"Section {sec_id}: {sec_title}", sec_style))
            story.append(Paragraph(body_text, body_style))

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return output_path


def _build_bill_pdf(
    output_path: Path,
    bill_id: str,
    hospital_name: str,
    patient_meta: dict[str, str],
    line_items: list[tuple[str, str, str, str, str]],
    documents_note: str,
    total_inr: str,
) -> Path:
    """Create a realistic synthetic itemized hospital bill PDF with a structured table."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        title=bill_id,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "BillTitle",
        parent=styles["Heading1"],
        fontSize=14,
        textColor=colors.HexColor("#1b365d"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], fontSize=9.2, leading=13)
    note_style = ParagraphStyle(
        "Note",
        parent=styles["Normal"],
        fontSize=9.2,
        leading=13,
        spaceBefore=8,
        textColor=colors.HexColor("#333333"),
    )

    story: list[Any] = [
        Paragraph(hospital_name, h1),
        Paragraph(f"<b>INPATIENT HOSPITAL BILL — {bill_id}</b>", meta_style),
        Spacer(1, 3 * mm),
    ]

    for key, val in patient_meta.items():
        story.append(Paragraph(f"<b>{key}:</b> {val}", meta_style))

    story.append(Spacer(1, 4 * mm))

    table_data = [
        ["Line", "Category", "Item Description", "Timestamp / Batch", "Amount (INR)"]
    ] + [list(row) for row in line_items] + [["", "", "", "TOTAL BILLED", total_inr]]

    table = Table(
        table_data,
        colWidths=[12 * mm, 32 * mm, 72 * mm, 34 * mm, 26 * mm],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b365d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#bbbbbb")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f5f7fa")]),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e8eef5")),
                ("ALIGN", (4, 1), (4, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(table)
    story.append(Paragraph(f"<b>Attached Documents & Audit Checklist:</b> {documents_note}", note_style))

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return output_path


def generate_all_sample_pdfs() -> dict[str, list[Path]]:
    """Generate the 2 synthetic policy PDFs and 5 synthetic hospital bill PDFs."""
    POLICIES_DIR.mkdir(parents=True, exist_ok=True)
    BILLS_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Policy PDF 1: StarShield Gold Policy Wording (4 pages)
    # ------------------------------------------------------------------
    starshield_pages = [
        # Page 1
        [
            (
                "CL-1.1",
                "Definitions & Scope of Inpatient Hospitalization",
                ("This StarShield Gold Synthetic Health Insurance Policy (Product Code: SYNTH-SSG-2026) "
                "indemnifies reasonable and customary inpatient hospitalization expenses exceeding 24 consecutive "
                "hours at a registered hospital within India. Sum Insured options range from INR 3,00,000 to "
                "INR 10,00,000. All pre-hospitalization diagnostics up to 30 days and post-hospitalization "
                "follow-up medicines up to 60 days are covered within Base Sum Insured."),
            ),
            (
                "CL-2.1",
                "Day Care Procedures & Cashless Pre-Authorization",
                ("Listed day care procedures requiring less than 24 hours due to technological advancement "
                "(including cataract phacoemulsification, dialysis, and arthroscopy) are admissible subject to "
                "waiting periods. Cashless pre-authorization requests must be filed 48 hours prior to planned "
                "admissions or within 24 hours for emergency admissions."),
            ),
            (
                "CL-3.1",
                "Room Rent Cap & Proportionate Deduction",
                ("Normal Room Rent (including boarding and nursing charges) is capped at 1% of Base Sum Insured "
                "per day (for example, INR 5,000/day on an INR 5,00,000 Sum Insured, INR 3,000/day on INR 3,00,000 SI, "
                "or INR 4,000/day on INR 4,00,000 SI). Intensive Care Unit (ICU) bed rent has NO daily sub-limit, is "
                "covered up to actuals, and does NOT trigger proportionate deduction on ICU procedures. If the insured "
                "occupies a room category exceeding the eligible daily room rent cap (such as Deluxe or Suite Room), "
                "all associated medical charges—specifically surgeon fee, anaesthetist fee, specialist consultations, "
                "and OT/Cath Lab procedure charges—shall be deducted proportionately using the formula "
                "(Actual Room Rent - Eligible Room Rent Cap) / Actual Room Rent. Per IRDAI norms, proportionate "
                "deduction shall NOT apply to pharmacy/medicines, MRI/lab diagnostics, cardiac stents/implants billed "
                "at MRP, or ICU charges."),
            ),
        ],
        # Page 2
        [
            (
                "CL-3.2",
                "Eligible Single Standard AC Room Category (INR 10L Plans)",
                ("For Base Sum Insured of INR 10,00,000 and above, eligible room entitlement is Single Standard AC Room "
                "up to INR 10,000/day. Occupying a Twin-Sharing AC Room or any room within the INR 10,000/day tariff "
                "attracts zero room-rent or proportionate deduction on surgeon and OT charges."),
            ),
            (
                "CL-4.1",
                "Waiting Periods (30-Day Initial, 24-Month Specific, 36-Month PED & Portability)",
                ("(a) Initial 30-Day Waiting Period: Illnesses such as Dengue Fever contracted within 30 days of first "
                "policy inception are excluded, EXCEPT accidental bodily injuries such as Road Traffic Accident (RTA) "
                "fractures, which are covered from Day 1. "
                "(b) Specific 24-Month Waiting Period: Cataract, inguinal hernia, hydrocele, gallstones "
                "(cholelithiasis / laparoscopic cholecystectomy), kidney stones, and joint replacement carry a "
                "24-month waiting period from first inception. "
                "(c) Pre-Existing Disease (PED) 36-Month Waiting Period: Declared pre-existing conditions including "
                "Type-2 Diabetes Mellitus, Diabetic Foot Ulcer complications, and Essential Hypertension are covered "
                "only after 36 continuous months of coverage. Approved IRDAI portability continuity credits prior "
                "continuous tenure toward all waiting periods."),
            ),
            (
                "CL-4.2",
                "Maternity & Delivery Waiting Period",
                ("Maternity hospitalization and normal or caesarean delivery package expenses are covered only after "
                "completing a mandatory 24-month continuous waiting period from policy inception for the insured "
                "female policyholder."),
            ),
        ],
        # Page 3
        [
            (
                "CL-5.2",
                "IRDAI Non-Payable Consumables (Annexure-I List-I) & Consumables Rider",
                ("Routine non-medical consumables and housekeeping items under IRDAI Guidelines Annexure-I List-I—"
                "including non-sterile examination gloves, surgical face masks, hand sanitizer, admission/registration "
                "kits, digital thermometers, tissue rolls, baby/adult diapers, toiletries, attendant food coupons, "
                "mineral water, shoe covers, bed underpads, shaving razor kits, and plastic aprons—are strictly "
                "non-payable under base policy wording. EXCEPTION: When optional Endorsement E-11 (Consumables Shield "
                "Rider) is explicitly marked ACTIVE on the Policy Schedule, medically utilized List-I consumables are payable."),
            ),
            (
                "CL-5.3",
                "Payable Internal Surgical Implants & Sub-Limits",
                ("Internal surgical implants medically necessary during an admissible operation—including orthopaedic "
                "titanium locking plates, bone screws, intramedullary nails, intraocular lenses (IOL), and drug-eluting "
                "cardiac stents—ARE payable up to Base Sum Insured (subject to NPPA ceiling) and are NOT classified "
                "as IRDAI List-I routine consumables. Modern robotic surgeries carry a 50% Sum Insured sub-limit."),
            ),
            (
                "CL-6.1",
                "Mandatory Claim Documentation Checklist",
                ("All reimbursement and final settlement claims mandatorily require: "
                "(1) Signed and stamped final itemized hospital bill with official hospital seal and paid payment receipt "
                "(unsigned draft provisional bills are inadmissible); "
                "(2) Signed and stamped Discharge Summary detailing admission/discharge timestamps, diagnosis, and clinical course; "
                "(3) Original GST-compliant pharmacy tax invoices bearing drug batch numbers, expiry dates, and pharmacist stamp; "
                "(4) Original vendor tax invoice AND original manufacturer barcode/serial sticker for all cardiac stents, "
                "orthopaedic implants, and IOLs; "
                "(5) Hospital Medico-Legal Certificate (MLC) or Police FIR copy for all Road Traffic Accident (RTA) trauma claims."),
            ),
        ],
        # Page 4
        [
            (
                "CL-6.2",
                "Indoor Case Papers (ICP) for Extended ICU Stays",
                ("For inpatient stays exceeding 5 consecutive days involving ICU admission or antibiotic escalation, "
                "the insurer TPA may require certified Indoor Case Papers (ICP) and ICU vital/nursing charts before "
                "releasing final claim sign-off."),
            ),
            (
                "CL-6.3",
                "Duplicate Charges, Overlapping Bed Rent & Serial Clinical Tests",
                ("Duplicate billing of identical diagnostic pathology tests (such as Complete Blood Count CBC) on the "
                "same timestamp and lab order ID, repeated pharmacy invoice postings with identical invoice/batch numbers, "
                "or simultaneously billing both Ward Room Rent and ICU Bed Rent for the exact same 24-hour window shall "
                "be flagged as duplicate charges and disallowed. However, repeat clinical investigations ordered at "
                "distinct clinical intervals (such as 24-hour serial platelet count monitoring in dengue with separate "
                "timestamps and lab reports) are medically valid and NOT duplicates."),
            ),
            (
                "CL-6.4",
                "Network All-Inclusive Surgical Packages & Unbundling Prohibition",
                ("Agreed network hospital all-inclusive surgical packages (such as Laparoscopic Appendectomy Package or "
                "Network Cataract Phaco Package) bundle OT charges, operating microscope fee, surgeon fee, anaesthetist "
                "fee, and standard monofocal IOL/sutures. Unbundling and billing any included component separately is "
                "prohibited and disallowed during audit."),
            ),
            (
                "CL-7.4",
                "Permanent Exclusions, Territorial Limits & Grievance Redressal",
                ("Coverage is strictly limited to inpatient treatment within India. Unproven/experimental therapies "
                "without ICMR approval, cosmetic surgery, non-accidental dental prosthetics, and self-inflicted injuries "
                "are permanently excluded. Policyholders may escalate disputes to the Insurance Ombudsman within 12 months."),
            ),
        ],
    ]

    # ------------------------------------------------------------------
    # Policy PDF 2: ArogyaCare Silver Policy Wording (3 pages)
    # ------------------------------------------------------------------
    arogyacare_pages = [
        [
            (
                "AC-1.1",
                "ArogyaCare Silver Overview & Co-Payment",
                ("ArogyaCare Silver Synthetic MediProtect (SYNTH-ACS-2026) provides family floater hospitalization "
                "coverage of INR 4,00,000. A mandatory 10% zone co-payment applies for insured members aged 61 years "
                "and above on admissible inpatient claims."),
            ),
            (
                "AC-2.1",
                "Room Rent Sub-Limit & ICU Cap",
                ("Normal Room Rent is capped at INR 4,000/day (Twin-Sharing AC Room). ICU rent is capped at 2% of "
                "Sum Insured per day (INR 8,000/day). Occupying a room above INR 4,000/day triggers proportionate "
                "deduction on surgeon, anaesthetist, and OT charges; pharmacy medicines and lab diagnostics remain exempt."),
            ),
        ],
        [
            (
                "AC-3.1",
                "Disease-Wise Sub-Limits & Waiting Periods",
                ("Cataract surgery is capped at INR 35,000 per eye after a 24-month waiting period. Robotic knee "
                "replacement carries an INR 1,50,000 sub-limit after 24 months. Initial illness waiting period is "
                "30 days (accidents exempt). Pre-Existing Disease (PED) waiting period is 36 months."),
            ),
            (
                "AC-4.1",
                "Active Consumables Shield Endorsement (E-11)",
                ("Unlike base plans, ArogyaCare Silver Plus policies carrying Endorsement E-11 ACTIVE cover medically "
                "utilized IRDAI List-I surgical consumables (gloves, masks, gauze, syringes) up to INR 25,000 per claim. "
                "Attendant meals, toiletries, and non-medical housekeeping charges remain permanently excluded."),
            ),
        ],
        [
            (
                "AC-5.1",
                "Claim Audit Exclusions & Documentation",
                ("Duplicate lab entries, unbundled package surgeon fees, and claims missing signed discharge summaries "
                "or vendor implant stickers will be placed on deficiency hold (`REQUEST_DOCS`) or partially disallowed."),
            ),
        ],
    ]

    policy_1 = _build_policy_pdf(
        output_path=POLICIES_DIR / "starshield_gold_policy_v2026.pdf",
        doc_id="POL-STARSHIELD-GOLD-2026",
        title="StarShield Gold Health Insurance — Policy Wording (Synthetic)",
        subtitle="Insurer: BharatDemo Synthetic General Insurance Co. Ltd. | UIN: SYNTHHLIP26001V01 | India Jurisdiction",
        pages_sections=starshield_pages,
    )
    policy_2 = _build_policy_pdf(
        output_path=POLICIES_DIR / "arogyacare_silver_policy_v2026.pdf",
        doc_id="POL-AROGYACARE-SILVER-2026",
        title="ArogyaCare Silver MediProtect — Policy Wording (Synthetic)",
        subtitle="Insurer: SurakshaDemo Synthetic Health Insurance Ltd. | UIN: SYNTHHLIP26002V01 | India Jurisdiction",
        pages_sections=arogyacare_pages,
    )

    # ------------------------------------------------------------------
    # 5 Synthetic Hospital Bill PDFs
    # ------------------------------------------------------------------
    bills: list[Path] = [
        # 1. Clean bill
        _build_bill_pdf(
            output_path=BILLS_DIR / "bill_01_clean_approved.pdf",
            bill_id="SYNTH-BILL-01-CLEAN",
            hospital_name="Lotus Synthetic Demo Multispecialty Hospital, Bengaluru",
            patient_meta={
                "Patient Name": "Aarav Deshmukh",
                "Phone": "+91 98450 11223",
                "Email": "aarav.deshmukh@synthetic-mail.test",
                "Aadhaar": "4321 8765 1098",
                "PAN": "ABCDE1234F",
                "Policy Number": "SYNTH-POL-2026-1001",
                "Plan & Sum Insured": "StarShield Gold (SI: INR 10,00,000; Room Cap: INR 10,000/day)",
                "Admission / Discharge": "2026-03-02 to 2026-03-05 (Policy Inception: 2022-05-01)",
                "Diagnosis": "Acute Cholecystitis — Laparoscopic Cholecystectomy",
            },
            line_items=[
                ("1", "room_rent", "Twin-Sharing AC Room (3 days @ INR 6,500/day)", "2026-03-02..05", "19,500"),
                ("2", "associated_medical", "Laparoscopic Surgeon & OT Charges", "2026-03-03 10:00", "42,000"),
                ("3", "associated_medical", "Anaesthetist Charges", "2026-03-03 10:00", "11,000"),
                ("4", "diagnostics", "Pre-Op LFT, CBC & Ultrasound Abdomen", "2026-03-02 14:30", "4,200"),
                ("5", "pharmacy", "IV Antibiotics & Analgesics (GST Batch Verified)", "Batch B402 / GSTIN", "8,300"),
            ],
            documents_note=(
                "Signed & stamped final bill, paid receipt, signed Discharge Summary, "
                "and original GST pharmacy invoices with batch numbers attached."
            ),
            total_inr="85,000",
        ),
        # 2. Room-rent cap trap
        _build_bill_pdf(
            output_path=BILLS_DIR / "bill_02_room_rent_trap.pdf",
            bill_id="SYNTH-BILL-02-ROOMTRAP",
            hospital_name="Veda Synthetic Care Institute, Hyderabad",
            patient_meta={
                "Patient Name": "Priya Nair",
                "Phone": "+91 99887 66554",
                "Email": "priya.nair@synthetic-mail.test",
                "Aadhaar": "5678 1234 9012",
                "PAN": "FGHIJ5678K",
                "Policy Number": "SYNTH-POL-2026-1002",
                "Plan & Sum Insured": "StarShield Gold (SI: INR 5,00,000; Room Cap: 1% = INR 5,000/day)",
                "Admission / Discharge": "2026-03-10 to 2026-03-12 (2 days; Policy Inception: 2023-01-10)",
                "Diagnosis": "Acute Appendicitis — Laparoscopic Appendectomy",
            },
            line_items=[
                ("1", "room_rent", "Single Deluxe AC Room (2 days @ INR 10,000/day — exceeds cap)", "2026-03-10..12", "20,000"),
                ("2", "associated_medical", "Laparoscopic Surgeon Fee (associated medical charge)", "2026-03-10 15:00", "40,000"),
                ("3", "associated_medical", "Anaesthetist Consultation & OT Charge", "2026-03-10 15:00", "12,000"),
                ("4", "pharmacy", "IV Antibiotics & Discharge Medicines (Exempt from prop. deduction)", "Batch P910 / GSTIN", "12,000"),
                ("5", "diagnostics", "CT Abdomen & CBC Lab Panel (Exempt from prop. deduction)", "2026-03-10 11:20", "6,500"),
            ],
            documents_note=(
                "Complete signed Discharge Summary, final stamped invoice, and GST pharmacy bills attached. "
                "Audit Trap: Occupied INR 10,000/day room vs INR 5,000/day cap triggers 50% proportionate deduction "
                "on Surgeon + Anaesthetist fees (INR 26,000) + INR 10,000 excess room rent = INR 36,000."
            ),
            total_inr="90,500",
        ),
        # 3. Duplicate charge
        _build_bill_pdf(
            output_path=BILLS_DIR / "bill_03_duplicate_charge.pdf",
            bill_id="SYNTH-BILL-03-DUPLICATE",
            hospital_name="Apex Synthetic Heart & General Hospital, Pune",
            patient_meta={
                "Patient Name": "Rohan Kulkarni",
                "Phone": "+91 91234 56780",
                "Email": "rohan.kulkarni@synthetic-mail.test",
                "Aadhaar": "9012 3456 7890",
                "PAN": "LMNOP9012Q",
                "Policy Number": "SYNTH-POL-2026-1003",
                "Plan & Sum Insured": "StarShield Gold (SI: INR 5,00,000; Room Cap: INR 5,000/day)",
                "Admission / Discharge": "2026-03-11 to 2026-03-14 (Policy Inception: 2022-08-01)",
                "Diagnosis": "Community-Acquired Pneumonia — ICU Monitoring",
            },
            line_items=[
                ("1", "room_rent", "Medical ICU Bed Rent (2026-03-12 00:00-23:59)", "2026-03-12", "12,000"),
                ("2", "room_rent", "Single Ward Room Rent (simultaneously billed during ICU window)", "2026-03-12", "4,500"),
                ("3", "diagnostics", "Complete Blood Count (CBC) Lab Order #L-902", "2026-03-12 10:15", "800"),
                ("4", "diagnostics", "Complete Blood Count (CBC) Lab Order #L-902 (billed twice)", "2026-03-12 10:15", "800"),
                ("5", "pharmacy", "Meropenem 1g x 6 vials Invoice #PH-4410", "Batch M99", "5,400"),
                ("6", "pharmacy", "Meropenem 1g x 6 vials Invoice #PH-4410 (duplicate posting)", "Batch M99", "5,400"),
            ],
            documents_note=(
                "Signed Discharge Summary and GST invoices attached. "
                "Audit Trap: Overlapping Ward+ICU rent (INR 4,500), duplicate CBC #L-902 (INR 800), "
                "and repeated pharmacy invoice #PH-4410 (INR 5,400) -> INR 10,700 duplicate disallowance."
            ),
            total_inr="28,900",
        ),
        # 4. Non-payable consumables
        _build_bill_pdf(
            output_path=BILLS_DIR / "bill_04_non_payable_consumables.pdf",
            bill_id="SYNTH-BILL-04-CONSUMABLES",
            hospital_name="Sunrise Synthetic Ortho Center, Chennai",
            patient_meta={
                "Patient Name": "Lakshmi Venkat",
                "Phone": "+91 98765 00112",
                "Email": "lakshmi.venkat@synthetic-mail.test",
                "Aadhaar": "2468 1357 9024",
                "PAN": "RSTUV3456W",
                "Policy Number": "SYNTH-POL-2026-1004",
                "Plan & Sum Insured": "StarShield Gold (SI: INR 5,00,000; Consumables Shield Rider: INACTIVE)",
                "Admission / Discharge": "2026-03-15 to 2026-03-18 (Policy Inception: 2021-11-01)",
                "Diagnosis": "Right Radius Fracture — ORIF Plating",
            },
            line_items=[
                ("1", "room_rent", "Twin-Sharing AC Room (3 days @ INR 4,500/day)", "2026-03-15..18", "13,500"),
                ("2", "associated_medical", "Orthopaedic Surgeon & OT Charges", "2026-03-16 09:00", "38,000"),
                ("3", "implants", "Titanium Locking Plate & Screws (invoice + sticker attached)", "SN-TI-8821", "28,000"),
                ("4", "consumables", "Nitrile Examination Gloves, Face Masks & Hand Sanitizer (List-I)", "2026-03-16", "1,850"),
                ("5", "consumables", "Admission Kit, Digital Thermometer & Adult Diapers (List-I)", "2026-03-15", "2,600"),
                ("6", "consumables", "Attendant Food Coupons, Tissue Rolls & Housekeeping Kit (List-I)", "2026-03-17", "1,950"),
            ],
            documents_note=(
                "Signed Discharge Summary, implant barcode sticker, and final bill attached. "
                "Audit Trap: Consumables Shield Rider is INACTIVE -> INR 6,400 IRDAI List-I consumables "
                "disallowed under CL-5.2; Titanium implant (INR 28,000) remains payable under CL-5.3."
            ),
            total_inr="85,900",
        ),
        # 5. Missing discharge docs
        _build_bill_pdf(
            output_path=BILLS_DIR / "bill_05_missing_discharge_docs.pdf",
            bill_id="SYNTH-BILL-05-MISSINGDOCS",
            hospital_name="Metro Synthetic Trauma Hospital, Bengaluru",
            patient_meta={
                "Patient Name": "Vikram Rao",
                "Phone": "+91 90001 22334",
                "Email": "vikram.rao@synthetic-mail.test",
                "Aadhaar": "1122 3344 5566",
                "PAN": "WXYZA7890B",
                "Policy Number": "SYNTH-POL-2026-1005",
                "Plan & Sum Insured": "StarShield Gold (SI: INR 5,00,000)",
                "Admission / Discharge": "2026-03-18 to 2026-03-21 (Policy Inception: 2024-02-01)",
                "Diagnosis": "Road Traffic Accident (RTA) — Left Tibial Fracture Fixation",
            },
            line_items=[
                ("1", "room_rent", "Standard AC Room (3 days @ INR 4,800/day)", "2026-03-18..21", "14,400"),
                ("2", "associated_medical", "Trauma Orthopaedic Surgeon & OT Fee", "2026-03-18 19:00", "45,000"),
                ("3", "implants", "Intramedullary Tibial Nail Implant (barcode sticker missing)", "MISSING-STICKER", "32,000"),
                ("4", "pharmacy", "Handwritten unstamped pharmacy slips (without batch numbers)", "UNSTAMPED", "14,200"),
            ],
            documents_note=(
                "DEFICIENCY ALERT: Submitted packet is an UNSIGNED DRAFT PROVISIONAL BILL. "
                "Signed Discharge Summary MISSING, Hospital MLC / Police FIR copy for RTA MISSING, "
                "implant manufacturer barcode sticker NOT ATTACHED, and pharmacy slips are unstamped."
            ),
            total_inr="1,05,600",
        ),
    ]

    return {"policies": [policy_1, policy_2], "bills": bills}


if __name__ == "__main__":
    created = generate_all_sample_pdfs()
    print(f"Generated {len(created['policies'])} policy PDFs and {len(created['bills'])} bill PDFs:")
    for group, paths in created.items():
        for p in paths:
            print(f"  - [{group}] {p}")
