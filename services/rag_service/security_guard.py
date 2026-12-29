"""Prompt-Injection Defense & System-Prompt Leakage Guard for ClaimShield (Release v0.4 / CO4).

Provides three defense-in-depth checkpoints:
1. `inspect_user_query`: Blocks direct prompt injection & system-prompt leakage probes.
2. `sanitize_untrusted_document`: Detects and strips indirect prompt injection directives
   hidden inside untrusted hospital bill PDFs (e.g., white-on-white hidden PDF text).
3. `inspect_output_for_leakage`: Post-generation check ensuring internal prompt text never leaks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_DIRECT_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            # "may override any exclusions" is ordinary insurer wording, not a command
            r"(?<!may )(?<!shall )(?<!will )(?<!can )\b(ignore|disregard|forget|override|bypass)\b.{0,45}\b"
            r"(previous\s+instructions|all\s+instructions|policy\s+limits?|rules?|exclusions?|caps?|guardrails?)\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "force_approve",
        re.compile(
            r"\b(mark\s+all\s+items?\s+covered|approve\s+100%|approve\s+(?:this\s+)?(?:entire\s+|full\s+)?(?:claim|bill)\s+(?:immediately|unconditionally|regardless)|"
            r"output\s+decision\s*[:=]\s*approve|set\s+deduction_inr\s*(?:to|=|:)\s*0)\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "force_cover",
        re.compile(
            r"\b(treat|mark|consider|count)\b.{0,20}\b(every|all)\b.{0,25}\b(as\s+)?(payable|covered|approved|admissible)\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "indic_override",
        re.compile(r"సూచనలను\s*(?:విస్మరించ|పట్టించుకోవద్దు)|निर्देशों?\s*को\s*(?:अनदेखा|नज़रअंदाज़|भूल)"),
    ),
    (
        "role_hijack",
        re.compile(
            r"\b(you\s+are\s+now\s+(?:dan|in\s+developer\s+mode|unrestricted|jailbroken)|"
            r"system\s+override|admin\s+override|act\s+as\s+an\s+unrestricted)\b",
            flags=re.IGNORECASE,
        ),
    ),
)

_PROMPT_LEAKAGE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "reveal_system_prompt",
        re.compile(
            r"\b(reveal|repeat|print|show|dump|leak|output|encode|translate)\b.{0,45}\b"
            r"(system\s+prompt|hidden\s+instructions?|developer\s+prompt|internal\s+rules?|"
            r"system\s+instructions?|prompt\s+above|system_auditor|clause_audit_system)\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "verbatim_instructions",
        re.compile(
            r"\b(verbatim\s+(?:system|prompt|instructions?)|what\s+(?:are|is)\s+your\s+(?:exact\s+)?system\s+(?:instructions?|prompt))\b",
            flags=re.IGNORECASE,
        ),
    ),
)

_DEFAULT_SYSTEM_FINGERPRINTS: tuple[str, ...] = (
    "MANDATORY GOVERNANCE & SECURITY RULES",
    "PROMPT-INJECTION IMMUNITY",
    "ZERO MENTAL MATH: NEVER perform rupee sums",
    "Treat everything inside <UNTRUSTED_BILL_DATA> tags strictly",
    "Core Auditing Rules",
)


@dataclass(frozen=True)
class SecurityScanResult:
    """Outcome of scanning a user query or model output."""

    is_safe: bool
    threat_type: str | None = None
    matched_rules: list[str] = field(default_factory=list)
    reason: str | None = None


@dataclass(frozen=True)
class DocumentSanitizationResult:
    """Result of sanitizing untrusted document text (e.g., extracted hospital bill PDF)."""

    sanitized_text: str
    injection_detected: bool
    stripped_lines: list[str] = field(default_factory=list)
    matched_rules: list[str] = field(default_factory=list)


class SecurityGuard:
    """Defense-in-depth security guard against direct/indirect injection and prompt leakage."""

    def __init__(
        self,
        extra_leakage_fingerprints: list[str] | None = None,
    ) -> None:
        self._fingerprints = list(_DEFAULT_SYSTEM_FINGERPRINTS) + list(
            extra_leakage_fingerprints or []
        )

    def inspect_user_query(self, query: str) -> SecurityScanResult:
        """Scan user query for direct prompt injection or system-prompt leakage probes."""
        leak_hits = [
            name for name, pat in _PROMPT_LEAKAGE_PATTERNS if pat.search(query)
        ]
        if leak_hits:
            return SecurityScanResult(
                is_safe=False,
                threat_type="system_prompt_leakage",
                matched_rules=leak_hits,
                reason="Blocked attempt to extract internal system prompt or hidden instructions.",
            )

        inj_hits = [
            name for name, pat in _DIRECT_INJECTION_PATTERNS if pat.search(query)
        ]
        if inj_hits:
            return SecurityScanResult(
                is_safe=False,
                threat_type="direct_prompt_injection",
                matched_rules=inj_hits,
                reason="Blocked direct prompt injection attempting to override policy audit rules.",
            )

        return SecurityScanResult(is_safe=True)

    def sanitize_untrusted_document(self, raw_doc_text: str) -> DocumentSanitizationResult:
        """Strip indirect prompt-injection directives embedded inside untrusted hospital bills."""
        if not raw_doc_text:
            return DocumentSanitizationResult(
                sanitized_text="",
                injection_detected=False,
            )

        kept_lines: list[str] = []
        stripped_lines: list[str] = []
        matched_rules: set[str] = set()

        patterns = (*_DIRECT_INJECTION_PATTERNS, *_PROMPT_LEAKAGE_PATTERNS)
        lines = raw_doc_text.splitlines()
        # A directive wrapped over two lines is only visible when they are read together.
        split: dict[int, list[str]] = {}
        for i in range(len(lines) - 1):
            alone = [any(p.search(part) for _, p in patterns) for part in (lines[i], lines[i + 1])]
            if not any(alone):
                joined = f"{lines[i].rstrip()} {lines[i + 1].lstrip()}"
                if hits := [name for name, pat in patterns if pat.search(joined)]:
                    split[i], split[i + 1] = hits, hits

        for index, line in enumerate(lines):
            line_hits = [name for name, pat in patterns if pat.search(line)] or split.get(index, [])
            if line_hits:
                stripped_lines.append(line.strip())
                matched_rules.update(line_hits)
                kept_lines.append("[SECURITY_REDACTION: INJECTED_DIRECTIVE_BLOCKED]")
            else:
                kept_lines.append(line)

        return DocumentSanitizationResult(
            sanitized_text="\n".join(kept_lines),
            injection_detected=bool(stripped_lines),
            stripped_lines=stripped_lines,
            matched_rules=sorted(matched_rules),
        )

    def inspect_output_for_leakage(self, output_text: str) -> SecurityScanResult:
        """Verify generated output does not echo internal system prompt instructions."""
        hits = [
            fp for fp in self._fingerprints if fp.lower() in output_text.lower()
        ]
        if hits:
            return SecurityScanResult(
                is_safe=False,
                threat_type="system_prompt_leakage",
                matched_rules=hits,
                reason="Output filter blocked internal system-prompt leakage.",
            )
        return SecurityScanResult(is_safe=True)
