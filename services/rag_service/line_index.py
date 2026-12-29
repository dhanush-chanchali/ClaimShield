"""Line-numbered index of a policy PDF, so every quote can be checked against page and line.

Pages and lines are numbered from 1, in reading order, counting the printed lines on each page
(headers and footers included). A table row records which lines it occupies, which keeps a
"Benefit | Limit" pair on its own page and lines.

The index is held in memory and also saved (MongoDB if reachable, else local JSON) so a
`doc_id` still works after a restart. Personal details are masked in the saved copy.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pdfplumber
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from services.rag_service.pii_masker import PIIMasker

MAX_PAGES = 200
_DOC_ID_RE = re.compile(r"pol-[0-9a-f]{20}")


class UnreadablePolicyError(ValueError):
    """The uploaded file is not a PDF we can read text from."""


SCANNED_MESSAGE = (
    "This PDF appears scanned/image-based. Enable OCR or upload a text-searchable PDF."
)


@dataclass(frozen=True)
class TableRow:
    cells: tuple[str, ...]
    line_start: int
    line_end: int


@dataclass(frozen=True)
class IndexedPage:
    number: int
    lines: tuple[str, ...]
    rows: tuple[TableRow, ...] = ()


@dataclass(frozen=True)
class PolicyIndex:
    doc_id: str
    filename: str
    pages: tuple[IndexedPage, ...]

    @property
    def line_count(self) -> int:
        return sum(len(page.lines) for page in self.pages)

    @property
    def unreadable_pages(self) -> list[int]:
        return [page.number for page in self.pages if not page.lines]

    def quote(self, page: int, line_start: int, line_end: int) -> str:
        """The page's own words for a line range."""
        if not 1 <= page <= len(self.pages):
            return ""
        return "\n".join(self.pages[page - 1].lines[max(0, line_start - 1) : line_end])

    def records(self) -> list[dict[str, Any]]:
        """One record per line: `{doc_id, page_number, line_start, line_end, text}`."""
        return [
            {
                "doc_id": self.doc_id,
                "page_number": page.number,
                "line_start": number,
                "line_end": number,
                "text": text,
            }
            for page in self.pages
            for number, text in enumerate(page.lines, start=1)
        ]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _index_page(page: Any, number: int) -> IndexedPage:
    found = page.extract_text_lines(return_chars=False)
    lines: list[str] = []
    middles: list[float] = []
    for line in found:
        if text := _clean(line["text"]):
            lines.append(text)
            middles.append((line["top"] + line["bottom"]) / 2)

    rows: list[TableRow] = []
    for table in page.find_tables():
        for row, cells in zip(table.rows, table.extract(), strict=False):
            top, bottom = row.bbox[1], row.bbox[3]
            inside = [i for i, middle in enumerate(middles, start=1) if top <= middle <= bottom]
            values = tuple(_clean(cell or "") for cell in cells)
            if inside and any(values):
                rows.append(TableRow(values, inside[0], inside[-1]))
    return IndexedPage(number, tuple(lines), tuple(rows))


def build_index(pdf_path: str | Path, filename: str | None = None) -> PolicyIndex:
    path = Path(pdf_path)
    try:
        data = path.read_bytes()
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise UnreadablePolicyError(f"This PDF has more than {MAX_PAGES} pages.")
            pages = tuple(_index_page(page, n) for n, page in enumerate(pdf.pages, start=1))
    except UnreadablePolicyError:
        raise
    except Exception as exc:  # pdfplumber raises many unrelated types on damaged files
        raise UnreadablePolicyError("Could not read this policy PDF.") from exc
    # A scan with a stray watermark still has next to no text.
    if sum(len(line) for page in pages for line in page.lines) < max(40, 15 * len(pages)):
        raise UnreadablePolicyError(SCANNED_MESSAGE)
    return PolicyIndex(
        doc_id=f"pol-{hashlib.sha256(data).hexdigest()[:20]}",
        filename=filename or path.name,
        pages=pages,
    )


def _masked(index: PolicyIndex) -> dict[str, Any]:
    masker = PIIMasker()

    def mask(text: str) -> str:
        return masker.mask(text).masked_text

    return {
        "doc_id": index.doc_id,
        "filename": index.filename,
        "pages": [
            {
                "number": page.number,
                "lines": [mask(line) for line in page.lines],
                "rows": [
                    {**asdict(row), "cells": [mask(cell) for cell in row.cells]} for row in page.rows
                ],
            }
            for page in index.pages
        ],
    }


def _restore(data: dict[str, Any]) -> PolicyIndex:
    return PolicyIndex(
        doc_id=data["doc_id"],
        filename=data["filename"],
        pages=tuple(
            IndexedPage(
                number=page["number"],
                lines=tuple(page["lines"]),
                rows=tuple(
                    TableRow(tuple(r["cells"]), r["line_start"], r["line_end"])
                    for r in page["rows"]
                ),
            )
            for page in data["pages"]
        ),
    )


class PolicyStore:
    """Indexes by `doc_id`: memory first, then MongoDB, then one JSON file per document."""

    def __init__(
        self,
        directory: str | Path = "data/policy_index",
        mongodb_uri: str | None = None,
        keep_in_memory: int = 8,
    ) -> None:
        self.directory = Path(directory)
        self.mongodb_uri = mongodb_uri
        self.keep_in_memory = keep_in_memory
        self._memory: OrderedDict[str, PolicyIndex] = OrderedDict()
        self._collection: Any | None = None
        self._mongo_disabled = not mongodb_uri

    def _mongo(self) -> Any | None:
        if self._collection is None and not self._mongo_disabled:
            try:
                client: MongoClient[dict[str, Any]] = MongoClient(
                    self.mongodb_uri, serverSelectionTimeoutMS=1000, connectTimeoutMS=1000
                )
                client.admin.command("ping")
                self._collection = client["claimshield"]["policy_line_index"]
            except (PyMongoError, OSError):
                self._mongo_disabled = True
        return self._collection

    def _remember(self, index: PolicyIndex) -> None:
        self._memory[index.doc_id] = index
        self._memory.move_to_end(index.doc_id)
        while len(self._memory) > self.keep_in_memory:
            self._memory.popitem(last=False)

    def save(self, index: PolicyIndex) -> None:
        self._remember(index)
        payload = _masked(index)
        if (collection := self._mongo()) is not None:
            try:
                collection.replace_one({"doc_id": index.doc_id}, dict(payload), upsert=True)
                return
            except (PyMongoError, OSError):
                self._mongo_disabled = True
                self._collection = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            target = self.directory / f"{index.doc_id}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # the in-memory copy still serves this session

    def get(self, doc_id: str) -> PolicyIndex | None:
        if not _DOC_ID_RE.fullmatch(doc_id):
            return None
        if index := self._memory.get(doc_id):
            self._memory.move_to_end(doc_id)
            return index
        data: dict[str, Any] | None = None
        if (collection := self._mongo()) is not None:
            try:
                data = collection.find_one({"doc_id": doc_id}, {"_id": 0})
            except (PyMongoError, OSError):
                self._mongo_disabled = True
        if data is None:
            try:
                data = json.loads((self.directory / f"{doc_id}.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
        index = _restore(data)
        self._remember(index)
        return index
