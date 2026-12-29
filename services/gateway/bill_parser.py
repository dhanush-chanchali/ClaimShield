"""Read the itemised charges from a hospital bill, whatever its column layout.

A table needs a description column and an amount column. Where a bill has no table, lines ending
in an amount are accepted only if they add up to the total printed on the bill. Anything that
cannot be read is reported in plain words; nothing is guessed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import get_args

from services.model_service.audit_schemas import BillCategory, BillLineItem
from services.rag_service.ingestion import ExtractedPage, extract_pdf_pages


class BillError(ValueError):
    """The upload cannot be audited as a hospital bill."""


UNREADABLE = "Could not read this bill PDF."
SCANNED = "This bill appears scanned/image-based. Upload a text-searchable PDF."
NO_CHARGES = "No itemised charges found. Upload a bill with a list of items and amounts."
NOT_A_BILL = "This looks like a policy document, not a hospital bill."
BILL_AS_POLICY = "This looks like a hospital bill, not a policy. Upload your policy wording."

_CATEGORIES = frozenset(get_args(BillCategory))
_TOTAL_WORDS = re.compile(
    r"\b(?:sub[\s-]?total|total|discount|advance|paid|balance|payable|round\s*off|c?gst|sgst|igst|tax)\b",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?", re.IGNORECASE)

# First match wins, so the specific ones come before the general.
_CATEGORY_WORDS: tuple[tuple[BillCategory, str], ...] = (
    ("icu_rent", r"\bicu\b|\biccu\b|intensive\s+care"),
    ("surgical_package", r"\bpackage\b"),
    ("implants", r"implant|\bstent|\bplate\b|screw|prosthe|intraocular|\biol\b"),
    ("consumables", r"glove|\bmasks?\b|consumable|sanitiz|\bkit\b|diaper|thermometer|tissue|apron|syringe|attendant|mineral\s+water|shoe\s+cover|toiletr"),
    ("associated_medical", r"surgeon|an(?:a)?esth|consult|physician|doctor|\bvisit|\bo\.?t\.?\b|operation\s+theat|procedure|specialist|cath\s+lab"),
    ("pharmacy", r"medicine|pharmac|\bdrugs?\b|injection|antibiotic|tablet|\biv\s+fluid|vials?\b"),
    ("diagnostics", r"\btests?\b|\blab\b|x-?ray|\bct\b|\bmri\b|\bscan|ultrasound|\becg\b|\becho\b|blood|\bcount\b|culture|patholog|radiolog|profile|panel"),
    ("room_rent", r"\broom\b|bed\s+charge|\bward\b|accommodation|\bsuite\b|boarding"),
)

_POLICY_SIGNS = (
    r"exclu(?:sion|ded)",
    r"\bcover(?:ed|age|s)?\b|indemnif",
    r"sum\s+insured",
    r"waiting\s+period",
    r"co-?pay",
    r"\binsurer\b|insurance\s+(?:company|policy)|policy\s+wording",
    r"policy\s?holder|proposer|insured\s+person",
    r"room\s+rent",
    r"non-?payable|payable",
)
_BILL_SIGNS = re.compile(
    r"(?:inpatient|in-patient|hospital|final|provisional)\s+bill\b|total\s+billed|\bbill\s+(?:id|no\b|number)"
    r"|\binvoice\s+(?:no\b|number|date)",
    re.IGNORECASE,
)


def policy_signs(text: str) -> int:
    return sum(1 for pattern in _POLICY_SIGNS if re.search(pattern, text, re.IGNORECASE))


def looks_like_bill(first_page: str) -> bool:
    """A hospital bill says so at the top."""
    return bool(_BILL_SIGNS.search(first_page[:600]))


@dataclass(frozen=True)
class ParsedBill:
    bill_id: str
    items: list[BillLineItem]
    text: str
    stated_total: int | None
    notes: list[str] = field(default_factory=list)


def _rupees(cell: str) -> int | None:
    match = _AMOUNT.fullmatch(cell.strip())
    return round(float(match.group(1).replace(",", ""))) if match else None


def categorise(description: str) -> BillCategory:
    for category, words in _CATEGORY_WORDS:
        if re.search(words, description, re.IGNORECASE):
            return category
    return "other"


def _column(header: list[str], pattern: str, taken: set[int]) -> int | None:
    for index, name in enumerate(header):
        if index not in taken and re.search(pattern, name, re.IGNORECASE):
            taken.add(index)
            return index
    return None


def _columns(header: list[str]) -> dict[str, int] | None:
    taken: set[int] = set()
    found = {
        "description": _column(header, r"descri|particular|\bitems?\b|service|charge\s*head|details|procedure", taken),
        "amount": _column(header, r"amount|\bamt\b|\bnet\b|total|value|charges|\brs\b|\binr\b|₹", taken),
        "category": _column(header, r"category", taken),
        "quantity": _column(header, r"\bqty\b|quantity|units|\bdays\b|\bnos\b", taken),
        "rate": _column(header, r"\brate\b|unit\s*price|\bprice\b|per\s+unit", taken),
        "when": _column(header, r"date|time|batch", taken),
    }
    if found["description"] is None or found["amount"] is None:
        return None
    return {key: value for key, value in found.items() if value is not None}


def _item(
    number: int, description: str, amount: int, category: str = "", **extra: object
) -> BillLineItem | None:
    description = " ".join(description.split())[:300]
    if len(description) < 2 or amount <= 0:
        return None
    given = category.strip().lower().replace(" ", "_")
    lab = re.search(r"#(L-\d+)", description, re.IGNORECASE)
    invoice = re.search(r"#(PH-\d+)", description, re.IGNORECASE)
    chosen = given if given in _CATEGORIES else categorise(description)
    if "icu bed" in description.lower():
        chosen = "icu_rent"
    return BillLineItem(
        line_no=number,
        description=description,
        category=chosen,  # type: ignore[arg-type]
        amount_inr=amount,
        lab_order_id=lab.group(1) if lab else None,
        invoice_no=invoice.group(1) if invoice else None,
        **extra,  # type: ignore[arg-type]
    )


def _reader(row: list[str], columns: dict[str, int]) -> Callable[[str], str]:
    def cell(name: str) -> str:
        index = columns.get(name)
        return row[index].strip() if index is not None and index < len(row) else ""

    return cell


def _from_tables(pages: list[ExtractedPage]) -> list[BillLineItem]:
    items: list[BillLineItem] = []
    columns: dict[str, int] | None = None
    width = 0
    for page in pages:
        for table in page.tables:
            if not table:
                continue
            header = _columns(table[0])
            if header:
                columns, width, rows = header, len(table[0]), table[1:]
            elif columns and len(table[0]) == width:  # carried over to the next page
                rows = table
            else:
                continue
            for row in rows:
                cell = _reader(row, columns)
                amount = _rupees(cell("amount"))
                description = cell("description")
                if amount is None or not description or _is_total(description):
                    continue
                quantity = _rupees(cell("quantity"))
                number = int(row[0]) if row[0].strip().isdigit() and int(row[0]) > 0 else len(items) + 1
                item = _item(
                    number,
                    description,
                    amount,
                    cell("category"),
                    quantity=max(1, quantity or 1),
                    unit_price_inr=_rupees(cell("rate")),
                    timestamp=cell("when")[:64] or None,
                )
                if item:
                    items.append(item)
    return items


def _is_total(description: str) -> bool:
    """A totals row, not a charge that merely mentions a word like tax."""
    return bool(_TOTAL_WORDS.match(description.strip())) or bool(
        re.search(r"\b(?:grand|sub|net)\s*total\b|\btotal\s+(?:billed|amount|charges)\b", description, re.IGNORECASE)
    )


def _stated_total(text: str) -> int | None:
    found: list[int] = []
    pattern = re.compile(
        r"(?:grand\s+total|total\s+billed|net\s+(?:amount|payable|total)|total\s+amount|^\s*total)\b"
        r"[^\d\n]{0,20}(\d[\d,]*(?:\.\d{1,2})?)",
        re.IGNORECASE | re.MULTILINE,
    )
    for match in pattern.finditer(text.replace("|", " ")):
        found.append(round(float(match.group(1).replace(",", ""))))
    return max(found) if found else None


def _from_lines(text: str, total: int | None) -> list[BillLineItem]:
    """Untabulated bills. Lines must be numbered and priced in rupees, or add up to the total."""
    items: list[BillLineItem] = []
    numbered_only: list[BillLineItem] = []
    for line in text.splitlines():
        match = re.fullmatch(
            r"(?P<number>(?:line\s+)?\d{1,3}\s*[:.)]\s*)?(?P<what>.*?[A-Za-z].*?)[\s:.\-–—]+"
            r"(?P<currency>₹|rs\.?|inr)?\s*(?P<amount>\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?",
            line.strip(),
            re.IGNORECASE,
        )
        if not match or _TOTAL_WORDS.search(match.group("what")):
            continue
        amount = round(float(match.group("amount").replace(",", "")))
        what = match.group("what").strip(" —–-:")
        if item := _item(len(items) + 1, what, amount):
            items.append(item)
            if match.group("number") and match.group("currency"):
                numbered_only.append(item)
    if total is not None and abs(sum(i.amount_inr for i in items) - total) <= 1:
        return items
    return numbered_only


def parse_bill(pdf_path: Path) -> ParsedBill:
    try:
        pages = extract_pdf_pages(pdf_path)
    except Exception as exc:  # pdfplumber raises many unrelated types on damaged files
        raise BillError(UNREADABLE) from exc
    text = "\n".join(page.cleaned_text for page in pages)
    if len(text.strip()) < 30:
        raise BillError(SCANNED)
    if not looks_like_bill(pages[0].cleaned_text) and policy_signs(text) >= 4:
        raise BillError(NOT_A_BILL)

    total = _stated_total(text)
    items = _from_tables(pages) or _from_lines(text, total)
    if not items:
        raise BillError(NO_CHARGES)

    notes: list[str] = []
    summed = sum(item.amount_inr for item in items)
    if total is not None and abs(summed - total) > 1:
        notes.append(f"Line items add up to INR {summed:,} but the bill states INR {total:,}.")
    found = re.search(r"(SYNTH-BILL-[A-Z0-9-]+)", text) or re.search(
        r"\b(?:bill|invoice)\s*(?:id|no\.?|number)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,40})",
        text,
        re.IGNORECASE,
    )
    bill_id = found.group(1) if found else pdf_path.stem.upper()
    return ParsedBill(bill_id[:64] if len(bill_id) >= 2 else "BILL", items, text, total, notes)
