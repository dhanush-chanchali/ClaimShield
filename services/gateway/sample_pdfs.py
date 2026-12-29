"""The synthetic PDFs that may be viewed or downloaded, looked up by a fixed ID.

An ID is only ever a dictionary key here, never part of a path, so nothing outside this list
can be served. (Generated Trap Demo bills are handled by their own strict name pattern.)
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"

_TRAP = ("trap_demo/trap_policy_5000_cap.pdf", "trap_demo/trap_hospital_bill_9000_injected.pdf")
_STANDARD = (
    "policies/arogyacare_silver_policy_v2026.pdf",
    "policies/starshield_gold_policy_v2026.pdf",
    "bills/bill_01_clean_approved.pdf",
    "bills/bill_02_room_rent_trap.pdf",
    "bills/bill_03_duplicate_charge.pdf",
    "bills/bill_04_non_payable_consumables.pdf",
    "bills/bill_05_missing_discharge_docs.pdf",
)
_RED_TEAM = "redteam/bill_indirect_injection_white_text.pdf"

SAMPLE_FILES: dict[str, str] = {Path(f).stem: f for f in (*_TRAP, *_STANDARD, _RED_TEAM)}
ALIASES: dict[str, str] = {
    "policy": "trap_policy_5000_cap",
    "bill": "trap_hospital_bill_9000_injected",
}


def sample_path(kind: str, root: Path = SAMPLE_DIR) -> Path | None:
    """The file behind an allow-listed ID, or None."""
    relative = SAMPLE_FILES.get(ALIASES.get(kind, kind))
    return root / relative if relative else None


def ensure_sample_pdfs(root: Path = SAMPLE_DIR) -> list[str]:
    """Generate whichever shipped samples are missing. Never stops the service starting."""
    missing = [name for name in SAMPLE_FILES.values() if not (root / name).is_file()]
    if not missing:
        return []
    try:
        if any(name in _TRAP for name in missing):
            from data.sample.trap_demo.generate_trap_demo import (
                generate_trap_bill_pdf,
                generate_trap_policy_pdf,
            )

            for name, generate in zip(
                _TRAP, (generate_trap_policy_pdf, generate_trap_bill_pdf), strict=True
            ):
                if name in missing:
                    generate(root / name)
        if any(name in _STANDARD for name in missing):
            from data.sample import generate_sample_pdfs as standard

            # This generator writes the whole set into its own folders.
            if root == SAMPLE_DIR:
                standard.generate_all_sample_pdfs()
        if _RED_TEAM in missing:
            from evals.security_suite import generate_white_text_injection_pdf

            generate_white_text_injection_pdf(root / _RED_TEAM)
    except Exception:
        logger.warning("Could not generate every sample PDF", exc_info=True)
    return [name for name in missing if (root / name).is_file()]
