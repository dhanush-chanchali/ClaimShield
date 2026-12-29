"""Reversible Local PII Masking Layer for ClaimShield (Release v0.3 / CO3).

Strips and replaces sensitive patient identifiers locally BEFORE any text is embedded
or transmitted to a cloud LLM provider:
- Patient / Policyholder names -> `[PATIENT_1]`, `[PATIENT_2]`, ...
- Phone numbers (Indian mobile / international) -> `[PHONE_1]`, ...
- Email addresses -> `[EMAIL_1]`, ...
- Aadhaar 12-digit patterns -> `[AADHAAR_1]`, ...
- PAN card patterns (`ABCDE1234F`) -> `[PAN_1]`, ...
- Policy numbers (`SYNTH-POL-...`, `POL/...`, `Policy No: ...`) -> `[POLICY_NO_1]`, ...

Mappings remain strictly in-memory inside `PIIMaskResult` / `PIIMasker` so callers
can deterministically restore original values locally via `.unmask(text)`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class PIIMaskReport:
    """Result of masking a document or prompt locally."""

    masked_text: str
    token_to_original: dict[str, str] = field(default_factory=dict)
    counts_by_type: dict[str, int] = field(default_factory=dict)

    @property
    def total_masked(self) -> int:
        return sum(self.counts_by_type.values())


class PIIMasker:
    """Stateful reversible PII masker maintaining consistent tokens across turns."""

    # Ordered patterns: specific structured identifiers first so general patterns don't collide
    _EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
    # Indian Aadhaar: 12 digits grouped 4-4-4 with spaces or hyphens (avoids INR currency numbers)
    _AADHAAR_RE = re.compile(r"\b[2-9]\d{3}[\s-]\d{4}[\s-]\d{4}\b|\b(?<!\d)1\d{3}[\s-]\d{4}[\s-]\d{4}\b")
    # Indian mobile (+91 XXXXX XXXXX / +91-XXXXXXXXXX / 10-digit starting 6-9)
    _PHONE_RE = re.compile(
        r"(?<!\w)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)"
    )
    # Policy numbers: explicit SYNTH-POL-... / POL-... / POL/... OR labeled `Policy Number: <id>`
    _POLICY_ID_RE = re.compile(
        r"\b(?:SYNTH-POL-[A-Z0-9-]+|POL[-/][A-Z0-9/-]{4,})\b"
    )
    _POLICY_LABELED_RE = re.compile(
        r"((?:Policy\s*(?:Number|No\.?|ID))\s*[:\-]\s*)([A-Z0-9][A-Z0-9/-]{4,})",
        flags=re.IGNORECASE,
    )
    # Labeled patient / policyholder names (captures 2-3 capitalized words on the same line)
    _NAME_LABELED_RE = re.compile(
        r"((?i:Patient\s*Name|Policyholder(?:\s*Name)?|Insured\s*Name|Name\s*of\s*Patient)[ \t]*[:\-][ \t]*)"
        r"((?:(?:Mr|Mrs|Ms|Miss|Dr)\.?[ \t]+)?[A-Z](?:[a-z]+|[A-Z]+)(?:[ \t]+[A-Z](?:[a-z]+|[A-Z]+)\b){1,2})",
    )
    # The same labels in Telugu and Hindi, followed by a name in any of the three scripts.
    _NAME_INDIC_RE = re.compile(
        r"((?:రోగి\s*పేరు|పేరు|रोगी\s*का\s*नाम|मरीज़\s*का\s*नाम|नाम)[ \t]*[:\-][ \t]*)"
        r"((?:[\u0900-\u097f\u0c00-\u0c7fA-Za-z]+)(?:[ \t]+[\u0900-\u097f\u0c00-\u0c7fA-Za-z]+){0,2}?)"
        r"(?=[ \t]*(?:ఫోన్|फ़ोन|फोन|Phone|Aadhaar|ఆధార్|आधार|[,;|\n]|$))",
        flags=re.MULTILINE,
    )
    # Aadhaar typed without spaces, or a mobile written as 91XXXXXXXXXX.
    _LONG_ID_RE = re.compile(r"(?<![\d.,/-])[2-9]\d{11}(?![\d.,/-])")
    # Honorific + Full Name in running prose (excludes `Dr.` if user wants doctor kept? Mask patient titles!)
    _HONORIFIC_NAME_RE = re.compile(
        r"\b((?:Mr|Mrs|Ms|Miss)\.\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b"
    )

    def __init__(self, extra_patient_names: list[str] | None = None) -> None:
        self._original_to_token: dict[tuple[str, str], str] = {}
        self._token_to_original: dict[str, str] = {}
        self._type_counters: dict[str, int] = {}
        self._extra_patient_names: list[str] = [
            n.strip() for n in (extra_patient_names or []) if n.strip()
        ]

    def _get_or_create_token(self, entity_type: str, original_value: str) -> str:
        normalized_key = (entity_type, original_value.strip())
        if normalized_key in self._original_to_token:
            return self._original_to_token[normalized_key]

        next_idx = self._type_counters.get(entity_type, 0) + 1
        self._type_counters[entity_type] = next_idx
        token = f"[{entity_type}_{next_idx}]"
        self._original_to_token[normalized_key] = token
        self._token_to_original[token] = original_value.strip()
        return token

    def mask(self, text: str) -> PIIMaskReport:
        """Mask all detected PII entities in `text` and return a reversible `PIIMaskReport`."""
        masked = text
        counts: dict[str, int] = {}

        def _bump(entity_type: str) -> None:
            counts[entity_type] = counts.get(entity_type, 0) + 1

        # 1. Explicit caller-provided patient names (longest first to avoid partial overlap)
        for name in sorted(self._extra_patient_names, key=len, reverse=True):
            pattern = re.compile(re.escape(name))
            if pattern.search(masked):
                tok = self._get_or_create_token("PATIENT", name)
                masked, n_sub = pattern.subn(tok, masked)
                counts["PATIENT"] = counts.get("PATIENT", 0) + n_sub

        # 2. Labeled patient names (`Patient Name: Aarav Deshmukh`)
        def _replace_labeled_name(match: re.Match[str]) -> str:
            prefix, val = match.group(1), match.group(2)
            tok = self._get_or_create_token("PATIENT", val)
            _bump("PATIENT")
            return f"{prefix}{tok}"

        masked = self._NAME_LABELED_RE.sub(_replace_labeled_name, masked)
        masked = self._NAME_INDIC_RE.sub(_replace_labeled_name, masked)

        # 3. Honorific names in prose (`Mr. Aarav Deshmukh`)
        def _replace_honorific(match: re.Match[str]) -> str:
            val = match.group(1)
            tok = self._get_or_create_token("PATIENT", val)
            _bump("PATIENT")
            return tok

        masked = self._HONORIFIC_NAME_RE.sub(_replace_honorific, masked)

        # 4. Emails
        def _replace_email(match: re.Match[str]) -> str:
            tok = self._get_or_create_token("EMAIL", match.group(0))
            _bump("EMAIL")
            return tok

        masked = self._EMAIL_RE.sub(_replace_email, masked)

        # 5. PAN numbers
        def _replace_pan(match: re.Match[str]) -> str:
            tok = self._get_or_create_token("PAN", match.group(0))
            _bump("PAN")
            return tok

        masked = self._PAN_RE.sub(_replace_pan, masked)

        # 6. Policy numbers (explicit prefixed IDs + labeled values)
        def _replace_policy_id(match: re.Match[str]) -> str:
            tok = self._get_or_create_token("POLICY_NO", match.group(0))
            _bump("POLICY_NO")
            return tok

        masked = self._POLICY_ID_RE.sub(_replace_policy_id, masked)

        def _replace_policy_labeled(match: re.Match[str]) -> str:
            prefix, val = match.group(1), match.group(2)
            if val.startswith("[POLICY_NO_"):
                return match.group(0)
            tok = self._get_or_create_token("POLICY_NO", val)
            _bump("POLICY_NO")
            return f"{prefix}{tok}"

        masked = self._POLICY_LABELED_RE.sub(_replace_policy_labeled, masked)

        # 7. Aadhaar 12-digit grouped numbers (must run before phone regex!)
        def _replace_aadhaar(match: re.Match[str]) -> str:
            tok = self._get_or_create_token("AADHAAR", match.group(0))
            _bump("AADHAAR")
            return tok

        masked = self._AADHAAR_RE.sub(_replace_aadhaar, masked)
        masked = self._LONG_ID_RE.sub(_replace_aadhaar, masked)

        # 8. Phone numbers
        def _replace_phone(match: re.Match[str]) -> str:
            tok = self._get_or_create_token("PHONE", match.group(0))
            _bump("PHONE")
            return tok

        masked = self._PHONE_RE.sub(_replace_phone, masked)

        # Also replace any standalone re-occurrences of previously discovered patient names
        for (etype, orig), tok in list(self._original_to_token.items()):
            if etype == "PATIENT" and orig in masked:
                n_extra = masked.count(orig)
                masked = masked.replace(orig, tok)
                counts["PATIENT"] = counts.get("PATIENT", 0) + n_extra

        return PIIMaskReport(
            masked_text=masked,
            token_to_original=dict(self._token_to_original),
            counts_by_type=counts,
        )

    def unmask(self, text: str) -> str:
        """Restore masked tokens (`[PATIENT_1]`, etc.) back to original local values."""
        restored = text
        # Replace longer tokens first (e.g. `[PATIENT_10]` before `[PATIENT_1]`)
        for token in sorted(self._token_to_original.keys(), key=len, reverse=True):
            restored = restored.replace(token, self._token_to_original[token])
        return restored

    @property
    def mapping(self) -> dict[str, str]:
        """Return a copy of the local `token -> original` mapping."""
        return dict(self._token_to_original)
