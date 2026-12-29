"""Read a whole policy PDF: every clause, and the details printed on its schedule.

Works on real wordings as well as the samples. Nothing is dropped except page headers and
footers that repeat, so `PolicyText.clauses` can be shown as the complete document. The same
pass produces sentences that remember their page and clause, which pre_admission.py searches.

No LLM is used, and nothing read here is stored or logged.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from services.rag_service.line_index import PolicyIndex
from services.rag_service.security_guard import SecurityGuard

MONEY = r"(?:INR|Rs\.?|₹|`)\s*([\d,]*\d(?:\.\d+)?)\s*(lakhs?\b|lacs?\b|crores?\b|cr\b|L\b)?"
SUM_INSURED = r"(?:sum\s+insured|SI)\b"

# =============================================================================
# Structure
# =============================================================================


@dataclass
class Clause:
    """A heading and everything under it, up to the next heading."""

    ref: str | None
    title: str
    page: int
    end_page: int
    lines: list[str] = field(default_factory=list)
    line_pages: list[int] = field(default_factory=list)
    optional: bool = False
    annexure: bool = False

    def add(self, page: int, line: str) -> None:
        self.lines.append(line)
        self.line_pages.append(page)
        self.end_page = page

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True)
class Sentence:
    text: str
    page: int
    section: str | None
    line_start: int = 1
    line_end: int = 1
    is_title: bool = False
    in_table: bool = False
    # From covers the buyer may or may not have added, so not safe to rely on.
    optional: bool = False
    annexure: bool = False
    # Set for a list of conditions under a heading such as "24 Months waiting period".
    wait: tuple[int, str] | None = None

    def has(self, pattern: str) -> bool:
        return re.search(pattern, self.text, re.IGNORECASE) is not None

    @property
    def is_definition(self) -> bool:
        return self.has(r"^.{0,110}?\b(?:means|mean|shall\s+mean)\b")


@dataclass(frozen=True)
class PolicyText:
    doc_id: str
    index: PolicyIndex
    clauses: tuple[Clause, ...]
    sentences: tuple[Sentence, ...]
    # Lines that try to give instructions to whatever reads the document.
    injected_lines: tuple[tuple[int, int], ...] = ()

    @property
    def page_count(self) -> int:
        return len(self.index.pages)

    @property
    def unreadable_pages(self) -> list[int]:
        return self.index.unreadable_pages

    @property
    def tables(self) -> list[tuple[int, list[tuple[str, ...]]]]:
        return [(p.number, [row.cells for row in p.rows]) for p in self.index.pages if p.rows]

    def rules(self, *, annexure: bool = False) -> Iterator[Sentence]:
        """Sentences that can set a rule: body text first, then tables, then headings."""
        usable = [
            s
            for s in self.sentences
            if not s.optional and not s.is_definition and (annexure or not s.annexure)
        ]
        yield from (s for s in usable if not s.is_title and not s.in_table)
        yield from (s for s in usable if s.in_table)
        yield from (s for s in usable if s.is_title)


def _is_table_row_noise(line: str) -> bool:
    return not re.search(r"[A-Za-z]{2}", line)


_UNITS = r"(?!(?i:lakhs?|lacs?|crores?|years?|months?|days?|hours?|%)\b)"
_NAMED_RE = re.compile(
    r"^\s*(?i:Section|Clause|Annexure|Appendix|Part)\s*[-:]?\s*([A-Z]{2}-\d+\.\d+|[A-Z]{1,4}\b|\d+(?:\.\d+)*)"
    r"\s*[:.)\-–—]*\s*(.*)$"
)
_CODED_RE = re.compile(r"^\s*([A-Z]{2}-\d+\.\d+)\s*[:.)\-]?\s+(.+)$")
_DECIMAL_RE = re.compile(rf"^\s*(\d{{1,2}}(?:\.\d{{1,2}}){{1,3}})\s*[:.)\-]?\s+{_UNITS}([A-Z(“\"].*)$")
_SINGLE_RE = re.compile(r"^\s*(\d{1,2}|[A-Z]|[IVX]{1,4})[.)]\s*([A-Z(].*)$")
_ITEM_RE = re.compile(r"^\s*(?:[•●▪‣◦*✓➢-]|\(?(?:\d{1,2}|[a-zA-Z]|[ivxIVX]{1,5})[.)])\s*(?=\S)")
_WAIT_LIST_RE = re.compile(
    r"^\W*(?:(?:[ivxIVX]{1,4}|[a-zA-Z]|\d)[.)]\W{0,3})?(\d{1,3})\s*[-\s]?(days?|months?|years?)\s+waiting\s+period\W*$",
    re.IGNORECASE,
)
_SENTENCE_RE = re.compile(r"(?<=[.;])\s+(?=[A-Z(•])")
_EXCLUSION_CODE_RE = re.compile(r"\bExcl\s*[-–.]?\s*\d{1,2}\b")


def _item_style(line: str) -> str | None:
    match = _SINGLE_RE.match(line)
    if not match:
        return None
    return "number" if match.group(1).isdigit() else "letter"


def _heading(line: str, before: str, after: str) -> tuple[str | None, str] | None:
    """`(reference, title)` when a line opens a new clause."""
    if match := _NAMED_RE.match(line):
        title = match.group(2).strip()
        reads_as_title = not title or title[0].isupper() or title[0] in "(“\""
        if reads_as_title and len(line) <= 160 and not (len(line) > 80 and line.rstrip().endswith(".")):
            word = line.split()[0].title()
            ref = match.group(1)
            return (ref if "-" in ref or "." in ref else f"{word} {ref}"), title or line.strip()
    if match := _CODED_RE.match(line) or _DECIMAL_RE.match(line):
        return match.group(1), match.group(2)
    if match := _SINGLE_RE.match(line):
        style = _item_style(line)
        # One of a run of numbered lines is a list item, not a heading.
        if style in (_item_style(before), _item_style(after)) or line.rstrip().endswith((",", ";")):
            return None
        return match.group(1), match.group(2)
    letters = re.sub(r"[^A-Za-z]", "", line)
    if len(letters) >= 8 and letters.isupper() and len(line) <= 90 and len(line.split()) >= 2:
        neighbours = re.sub(r"[^A-Za-z]", "", before + after)
        if not neighbours.isupper() and not re.search(r"\d{3}", line):
            return None, line.strip()
    return None


def _short_title(title: str) -> str:
    """The name of a clause whose text runs on from its heading."""
    title = re.split(r"\s+(?:means|mean|is|are|shall)\s|:\s", title, maxsplit=1)[0].strip(" :-–—.")
    if len(title) <= 90:
        return title
    return title[:90].rsplit(" ", 1)[0] + " …"


def _repeated_lines(pages: list[tuple[int, list[str]]]) -> set[str]:
    """Headers and footers, compared with their digits blanked so page numbers match."""
    seen: Counter[str] = Counter()
    for _, lines in pages:
        seen.update({_shape(line) for line in [*lines[:5], *lines[-5:]]})
    needed = max(3, len(pages) * 0.4)
    return {shape for shape, count in seen.items() if count >= needed}


def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", line).strip()


def read_policy_text(index: PolicyIndex) -> PolicyText:
    guard = SecurityGuard()
    injected = {
        (page.number, number)
        for page in index.pages
        for number, line in enumerate(page.lines, start=1)
        if guard.sanitize_untrusted_document(line).injection_detected
    }
    bodies = [(page.number, list(enumerate(page.lines, start=1))) for page in index.pages]
    repeated = _repeated_lines([(number, [text for _, text in lines]) for number, lines in bodies])
    kept: list[tuple[int, int, str]] = []
    shown: set[str] = set()
    for page_number, lines in bodies:
        for line_number, text in lines:
            if (page_number, line_number) in injected:
                continue
            shape = _shape(text)
            if shape in repeated:
                if shape in shown:
                    continue
                shown.add(shape)
            kept.append((page_number, line_number, text))

    clauses, sentences = _split(kept)
    for page in index.pages:
        for row in page.rows:
            cells = [cell for cell in row.cells if cell]
            text = " | ".join(cells)
            tainted = any((page.number, n) in injected for n in range(row.line_start, row.line_end + 1))
            if len(cells) > 1 and not _is_table_row_noise(text) and not tainted:
                sentences.append(
                    Sentence(
                        text,
                        page.number,
                        None,
                        line_start=row.line_start,
                        line_end=row.line_end,
                        in_table=True,
                    )
                )
    return PolicyText(
        doc_id=index.doc_id,
        index=index,
        clauses=tuple(clauses),
        sentences=tuple(sentences),
        injected_lines=tuple(sorted(injected)),
    )


def _split(lines: list[tuple[int, int, str]]) -> tuple[list[Clause], list[Sentence]]:
    clauses: list[Clause] = []
    sentences: list[Sentence] = []
    widest: Counter[int] = Counter()
    for page, _, line in lines:
        widest[page] = max(widest[page], len(line))

    current = Clause(ref=None, title="", page=lines[0][0] if lines else 1, end_page=1)
    optional_ref: str | None = None
    annexure = False
    wait: tuple[int, str] | None = None
    buffer: list[tuple[int, str]] = []
    buffer_page = current.page

    def make(text: str, page: int, first: int, last: int, **extra: object) -> None:
        sentences.append(
            Sentence(
                text,
                page,
                current.ref,
                line_start=first,
                line_end=last,
                optional=current.optional,
                annexure=current.annexure,
                **extra,  # type: ignore[arg-type]
            )
        )

    def flush() -> None:
        starts: list[int] = []
        length = 0
        for _, text in buffer:
            starts.append(length)
            length += len(text) + 1
        body = " ".join(text for _, text in buffer)
        numbers = [number for number, _ in buffer]
        buffer.clear()
        if not body.strip():
            return
        position = 0
        for part in [body] if wait else _SENTENCE_RE.split(body):
            if not part.strip():
                continue
            start = body.index(part, position)
            position = start + len(part)
            covered = [n for n, at in zip(numbers, starts, strict=True) if at < position]
            first = [n for n, at in zip(numbers, starts, strict=True) if at <= start]
            make(part.strip(), buffer_page, first[-1], covered[-1], wait=wait)

    title_open = False
    for index, (page, number, line) in enumerate(lines):
        before = lines[index - 1][2] if index else ""
        after = lines[index + 1][2] if index + 1 < len(lines) else ""
        if page != buffer_page:
            flush()
            buffer_page = page

        if title_open:  # a heading that wrapped inside its brackets
            title_open = False
            current.title += f" {line}"
            current.add(page, line)
            continue

        if waits := _WAIT_LIST_RE.match(line):
            flush()
            count, unit = int(waits.group(1)), waits.group(2).lower()
            wait = (count * 12, "months") if unit.startswith("year") else (count, unit.rstrip("s") + "s")
            current.add(page, line)
            make(line, page, number, number, is_title=True)
            continue

        # Each standard exclusion starts afresh, so its quote is its own.
        if _EXCLUSION_CODE_RE.search(line):
            flush()
            wait = None
            buffer_page = page

        found = _heading(line, before, after)
        # Inside a list of conditions, only a decimal or named heading ends the list.
        if found and wait and _SINGLE_RE.match(line):
            found = None if re.match(r"^\s*(?:\d|[a-z])", line) else found
        if found:
            flush()
            wait = None
            ref, title = found
            if re.match(r"\s*(?:annexure|appendix)\b", line, re.IGNORECASE) or re.search(
                r"\blist\s+(?:of\s+)?(?:[IV]+\b|non-?medical|expenses\s+generally\s+excluded)",
                title,
                re.IGNORECASE,
            ):
                annexure = True
            elif ref and ref.startswith("Section "):
                annexure = False
            if re.search(r"\boptional\b", title[:80], re.IGNORECASE):
                optional_ref = ref
            elif optional_ref and not (ref or "").startswith(f"{optional_ref.rstrip('.')}."):
                optional_ref = None
            runs_on = len(line) > 90 or re.search(r"\s(?:means|mean)\s", title) is not None
            current = Clause(
                ref=ref,
                title=_short_title(title),
                page=page,
                end_page=page,
                lines=[line],
                line_pages=[page],
                optional=optional_ref is not None,
                annexure=annexure,
            )
            clauses.append(current)
            buffer_page = page
            if runs_on:
                buffer.append((number, line))
            else:
                title_open = line.count("(") > line.count(")")
                make(line, page, number, number, is_title=True)
            continue

        if not clauses:
            clauses.append(current)
            current.title = line[:90]
        current.add(page, line)
        if not wait and (_ITEM_RE.match(line) or _ends_paragraph(before, line, widest[page])):
            flush()
            buffer_page = page
        buffer.append((number, line))
    flush()
    return clauses, sentences


def _ends_paragraph(line: str, following: str, widest: int) -> bool:
    """A line well short of the margin, followed by a capital, is a line of its own."""
    return len(line) < 0.45 * widest and bool(re.match(r"[A-Z(₹\d]", following))


# =============================================================================
# Schedule details
# =============================================================================

_DATE = r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?[\s\-][A-Za-z]{3,9}[\s\-,]+\d{4}"
_SEP = r"\s*(?:\((?:[^)]{0,12})\))?\s*[:|\-–]*\s*"

# (code, pattern). The first group is the value. Tried on each line, then on each table row.
_FIELDS: tuple[tuple[str, str], ...] = (
    ("uin", r"\bUIN\b\s*(?i:No\.?|Number)?\s*[:|\-–]*\s*([A-Z]{3,}[A-Z0-9]*\d[A-Z0-9]*)"),
    (
        "policy_number",
        r"(?i:(?<!previous )(?<!prev )\bpolicy\s*(?:no\b\.?|number|certificate\s+no\.?))"
        + _SEP
        + r"((?=[\w/\-]*\d)[A-Z0-9][A-Z0-9/\-]{5,})",
    ),
    (
        "policyholder",
        r"^\W*(?i:(?:name\s+of\s+(?:the\s+)?(?:policy\s?holder|proposer|insured(?:\s+person)?)"
        r"|(?:policy\s?holder|proposer|insured)(?:'s)?\s+name|name/id))"
        + _SEP
        + r"([A-Z][A-Za-z.&' ]{2,60})",
    ),
    (
        "first_start",
        r"(?i:first\s+(?:policy\s+)?inception|first\s+enrol\w*|insured\s+since)[^\d]{0,30}(" + _DATE + ")",
    ),
    (
        "persons_covered",
        r"(?i:(?:total\s+)?(?:no\.?|number)\s+of\s+(?:persons?|members?|lives)\s*(?:covered|insured))"
        + _SEP
        + r"(\d{1,6})\b",
    ),
    ("cover_type", r"^\W*(?i:(?:cover(?:age)?|policy|plan)\s+type(?:\s+basis)?)" + _SEP + r"([A-Z][A-Za-z /]{3,40})"),
    ("premium", r"(?i:(?:total|gross|net|annual)\s+premium(?:\s+(?:payable|paid))?)[^\d%]{0,20}(\d[\d,]{3,}(?:\.\d{1,2})?)"),
    ("tpa", r"^\W*(?i:name\s+of\s+(?:the\s+)?TPA|TPA\s+name|TPA\s*[:|])" + _SEP + r"([A-Z][A-Za-z.&() ]{4,70})"),
    ("nominee", r"^\W*(?i:name\s+of\s+(?:the\s+)?nominee|nominee(?:'s)?\s+name)" + _SEP + r"([A-Z][A-Za-z.' ]{2,60})"),
)
_INSURER_RE = re.compile(
    r"((?:[A-Z][\w&'().\-]*\s+){1,7}(?:Insurance|Assurance|INSURANCE|ASSURANCE)\s+(?:Company|COMPANY|Co\.?|CO\.?)?\s*(?:Limited|LIMITED|Ltd\.?|LTD\.?))"
)


@dataclass(frozen=True)
class Detail:
    code: str
    value: str
    page: int


def _numbered_lines(policy: PolicyText) -> list[tuple[int, str]]:
    return [pair for c in policy.clauses for pair in zip(c.line_pages, c.lines, strict=True)]


def _policy_name(policy: PolicyText) -> Detail | None:
    """The product name from the top of the first page."""
    for line in [line for page, line in _numbered_lines(policy) if page == 1][:14]:
        if len(line) > 100 or line.endswith((".", ",")) or re.search(r"\bUIN\b|https?:|www\.", line):
            continue
        if not re.search(r"\bpolicy\b|\bplan\b|insurance", line, re.IGNORECASE):
            continue
        if re.search(r"\b(?:company|limited|ltd|policy\s*(?:no|number))\b", line, re.IGNORECASE):
            continue
        name = re.sub(r"\s*[—–:\-|]*\s*\(?(?:policy\s+)?(?:wordings?|document|terms.*)\)?\s*(?:\(.*\))?$", "", line, flags=re.IGNORECASE)
        name = name.strip(" –—:-|")
        if len(name) >= 6 and re.search(r"[A-Za-z]{3}", name) and name.lower() not in {"policy", "insurance"}:
            return Detail("policy_name", name, 1)
    return None


def _insured_people(policy: PolicyText) -> list[Detail]:
    """Rows of a table with a name column beside a relationship, age or birth date."""
    people: list[Detail] = []
    for page, rows in policy.tables:
        for index, header in enumerate(rows):
            names = [i for i, c in enumerate(header) if re.search(r"\bname\b", c, re.IGNORECASE) and len(c) < 60]
            others = [
                i
                for i, c in enumerate(header)
                if len(c) < 40 and re.search(r"relation|\bage\b|birth|\bDOB\b|gender", c, re.IGNORECASE)
            ]
            if not names or not others or names[0] in others:
                continue
            for row in rows[index + 1 :]:
                name = row[names[0]] if names[0] < len(row) else ""
                if not re.fullmatch(r"[A-Za-z][A-Za-z.' ]{2,60}", name):
                    continue
                extra = [row[i] for i in others if i < len(row) and row[i]]
                people.append(Detail("insured_person", " · ".join([name, *extra]), page))
            break
    return people[:20]


def policy_details(policy: PolicyText) -> list[Detail]:
    """What identifies this policy: product, insurer, numbers, dates and people."""
    details: list[Detail] = []
    if name := _policy_name(policy):
        details.append(name)

    lines = _numbered_lines(policy)
    # The insurer names itself throughout, so the commonest company name is the right one.
    insurers: Counter[str] = Counter()
    first_page: dict[str, int] = {}
    for page, line in lines:
        for match in _INSURER_RE.finditer(line):
            value = re.sub(
                r"^(?:(?:Insurer|The|THE|M/s\.?|For|By|Of|With)\s*:?\s+)+", "", " ".join(match.group(1).split())
            )
            insurers[value] += 1
            first_page.setdefault(value, page)
    if insurers:
        value = insurers.most_common(1)[0][0]
        details.append(Detail("insurer", value, first_page[value]))

    rows = [(s.page, s.text) for s in policy.sentences if s.in_table]
    for code, pattern in _FIELDS:
        regex = re.compile(pattern)
        for page, line in [*lines, *rows]:
            if len(line) > 220:
                continue
            if match := regex.search(line):
                value = match.group(1).strip(" :-|,.")
                if re.search(r"sum insured|schedule|policy|age\b", value, re.IGNORECASE):
                    continue
                details.append(Detail(code, value, page))
                break

    by_page: dict[int, list[str]] = {}
    for page, line in lines:
        by_page.setdefault(page, []).append(line)
    period = re.compile(
        rf"(?:period\s+of\s+(?:insurance|cover)|policy\s+period|cover\s+period).{{0,60}}?({_DATE}).{{0,60}}?({_DATE})",
        re.IGNORECASE,
    )
    for page, page_lines in by_page.items():
        if match := period.search(" ".join(page_lines)):
            details.append(Detail("period", f"{match.group(1)} – {match.group(2)}", page))
            break
    details.extend(_insured_people(policy))
    return details
