"""Pre-Admission Planner: read a policy's limits and work out a budget before a hospital stay.

Two halves, neither of which uses an LLM:

- `build_plan` finds limits, exclusions and waiting periods with fixed patterns in the text that
  policy_reader.py extracts. Every fact keeps the page and clause it came from, and anything the
  policy does not say is reported as not stated instead of being filled in.
- `calculate_budget` does the arithmetic. frontend/src/lib/plannerMath.ts repeats it so the
  sliders can update without a request; tests/test_pre_admission.py checks that the two agree.

Wording for the plan lives in frontend/src/i18n/locales/planner.json, shared with the UI.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from services.gateway.demo_bills import format_inr
from services.gateway.policy_llm import PolicyLLM, VerifiedFact
from services.gateway.policy_reader import (
    MONEY,
    SUM_INSURED,
    PolicyText,
    Sentence,
    policy_details,
    read_policy_text,
)
from services.model_service.audit_schemas import AppealLanguageCode
from services.model_service.tools import calc_proportionate_deduction
from services.rag_service.line_index import PolicyIndex, build_index
from services.rag_service.policy_search import Passage, PolicySearch

_TEXT_PATH = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n" / "locales" / "planner.json"
)

# Share of the bill, after room rent, taken to be doctor, surgeon and theatre fees. These are the
# charges a room upgrade cuts. An assumption, not a policy term, so it is returned with the plan.
ASSOCIATED_FEE_PERCENT = 60
# "Near the limit" starts at this share of the room cap or of the payout limit.
NEAR_LIMIT_PERCENT = 90

MarginStatus = Literal["WITHIN_LIMIT", "NEAR_LIMIT", "OVER_LIMIT"]
Params = dict[str, str | int | float]


# =============================================================================
# Response schema
# =============================================================================


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanCitation(_Strict):
    """Where a fact comes from. `quote` is the page's own words on those lines."""

    tag: str
    page: int = Field(..., ge=1)
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)
    section: str | None
    doc_id: str
    quote: str


RoomCategory = Literal["any_room", "single_private_ac", "twin_sharing", "shared"]


class CoveredItem(_Strict):
    code: str
    note_code: str
    params: Params
    category: str
    detail: str
    limit_note: str
    citation: PlanCitation


class NotCoveredItem(_Strict):
    code: str
    params: Params
    category: str
    reason: str
    citation: PlanCitation


class PolicyWarning(_Strict):
    code: str
    params: Params
    text: str
    citation: PlanCitation
    applies_to_procedure: bool


class ChecklistItem(_Strict):
    code: str
    params: Params
    text: str
    citation: PlanCitation | None


class NotStatedItem(_Strict):
    code: str
    text: str


class PolicyDetail(_Strict):
    code: str
    label: str
    value: str
    page: int


class PolicyClause(_Strict):
    """One clause, word for word. Together they are the whole document."""

    ref: str | None
    title: str
    page: int
    end_page: int
    text: str


class AdmissionBudget(_Strict):
    """Whole rupees, all calculated by `calculate_budget`."""

    total_bill: int = Field(..., ge=0)
    room_total: int = Field(..., ge=0)
    safe_room_total: int | None
    excess_room_per_day: int = Field(..., ge=0)
    room_excess_total: int = Field(..., ge=0)
    proportionate_deduction_applies: bool
    deduction_percent: float = Field(..., ge=0, le=100)
    associated_fees: int = Field(..., ge=0)
    associated_fee_deduction: int = Field(..., ge=0)
    copay_amount: int = Field(..., ge=0)
    over_payout_limit: int = Field(..., ge=0)
    estimated_insurer_payout: int = Field(..., ge=0)
    estimated_out_of_pocket: int = Field(..., ge=0)
    policy_year_margin: int | None
    usage_percent: int | None
    margin_driver: Literal["ROOM", "BILL"] | None
    margin_status: MarginStatus | None


class PreAdmissionPlan(AdmissionBudget):
    policy_id: str
    doc_id: str
    filename: str
    security_flag: bool
    lang: AppealLanguageCode
    planned_procedure: str | None
    expected_days: int
    hospital_room_rate: int | None
    estimated_total_bill: int | None

    page_count: int
    unreadable_pages: list[int]
    policy_details: list[PolicyDetail]
    policy_clauses: list[PolicyClause]

    sum_insured_limit: int | None
    sum_insured_options: list[int]
    needs_sum_insured: bool
    max_room_rent_per_day: int | None
    room_cap_percent: float | None
    room_cap_at_most: int | None
    room_category: RoomCategory | None
    icu_cap_per_day: int | None
    icu_cap_percent: float | None
    icu_cap_at_most: int | None
    # The lines each limit was read from; null when the PDF does not state it.
    sum_insured_source: PlanCitation | None
    room_rent_source: PlanCitation | None
    icu_source: PlanCitation | None
    copay_source: PlanCitation | None
    proportionate_source: PlanCitation | None
    waiting_periods: list[PolicyWarning]
    payout_limit: int | None
    has_proportionate_clause: bool
    copay_percent: float
    policy_copay_percent: float | None
    policy_copay_min_age: int | None
    associated_fee_percent: int

    covered_items: list[CoveredItem]
    not_covered_items: list[NotCoveredItem]
    sub_limits_and_waiting: list[PolicyWarning]
    pre_admission_checklist: list[ChecklistItem]
    not_stated: list[NotStatedItem]
    procedure_excluded: bool
    refusal_note: str | None


# =============================================================================
# Deterministic budget arithmetic
# =============================================================================


def calculate_budget(
    *,
    days: int,
    room_rate: int | None,
    total_bill: int | None,
    room_cap: int | None,
    sum_insured: int | None,
    payout_limit: int | None,
    has_proportionate_clause: bool,
    copay_percent: float = 0,
    associated_fee_percent: int = ASSOCIATED_FEE_PERCENT,
) -> AdmissionBudget:
    """Estimate who pays what. Unknown limits stay unknown and never count as zero."""
    rate = room_rate or 0
    room_total = rate * days
    # A bill estimate below the room charges alone cannot be right, so the room sets the floor.
    total = max(total_bill or 0, room_total)
    associated = round((total - room_total) * associated_fee_percent / 100)

    cut = calc_proportionate_deduction(
        room_charge=rate,
        room_cap=rate if room_cap is None else room_cap,
        eligible_fees=associated if has_proportionate_clause else 0,
        days=days,
    )
    room_excess = cut.room_excess_total_inr
    fee_cut = cut.associated_fee_deduction_inr
    applies = has_proportionate_clause and cut.cap_exceeded

    admissible = total - room_excess - fee_cut
    copay = round(admissible * copay_percent / 100)
    after_copay = admissible - copay
    payout = after_copay if payout_limit is None else min(after_copay, payout_limit)

    usage: list[tuple[float, Literal["ROOM", "BILL"]]] = []
    if room_cap and rate:
        usage.append((rate / room_cap, "ROOM"))
    if payout_limit and total:
        usage.append((total / payout_limit, "BILL"))
    # A limit of zero means the policy excludes this treatment altogether.
    status: MarginStatus | None = "OVER_LIMIT" if payout_limit == 0 else None
    driver: Literal["ROOM", "BILL"] | None = None
    percent: int | None = None
    if usage and payout_limit != 0:
        ratio, driver = max(usage, key=lambda item: item[0])
        percent = round(ratio * 100)
        if ratio > 1:
            status = "OVER_LIMIT"
        elif ratio * 100 >= NEAR_LIMIT_PERCENT:
            status = "NEAR_LIMIT"
        else:
            status = "WITHIN_LIMIT"

    return AdmissionBudget(
        total_bill=total,
        room_total=room_total,
        safe_room_total=None if room_cap is None else room_cap * days,
        excess_room_per_day=cut.excess_room_per_day_inr,
        room_excess_total=room_excess,
        proportionate_deduction_applies=applies,
        deduction_percent=round(cut.excess_room_per_day_inr / rate * 1000) / 10 if applies else 0,
        associated_fees=associated,
        associated_fee_deduction=fee_cut,
        copay_amount=copay,
        over_payout_limit=after_copay - payout,
        estimated_insurer_payout=payout,
        estimated_out_of_pocket=total - payout,
        policy_year_margin=None if sum_insured is None else max(0, sum_insured - payout),
        usage_percent=percent,
        margin_driver=driver,
        margin_status=status,
    )


# =============================================================================
# Finding the rules
# =============================================================================

_MONEY_RE = re.compile(MONEY, re.IGNORECASE)
_PERCENT_OF_SI_RE = re.compile(
    rf"(\d+(?:\.\d+)?)\s*%\s*(?:of\s+)?(?:the\s+)?(?:base\s+)?{SUM_INSURED}", re.IGNORECASE
)
_PER_DAY_RE = re.compile(rf"{MONEY}\s*(?:/?-)?[\s,]*(?:/|per\s+)\s*day", re.IGNORECASE)
# "5,000 per day", where the currency is left out
_PLAIN_PER_DAY_RE = re.compile(r"(?<![\d.,])(\d{1,2},?\d{3})()\s*(?:/-)?\s*(?:/|per\s+)\s*day", re.IGNORECASE)
_AT_MOST_RE = re.compile(rf"max(?:imum)?\s*(?:of|limit(?:\s+of)?|up\s?to)?\s*{MONEY}", re.IGNORECASE)
_ICU_RE = re.compile(r"\bICU\b|\bICCU\b|intensive\s+care", re.IGNORECASE)
_ROOM_RENT_RE = re.compile(r"room\s+rent|room,?\s*(?:and\s+)?boarding", re.IGNORECASE)
_LIMIT_RE = re.compile(r"\bcap(?:ped)?\b|\blimit(?:ed)?\b|up\s?to|max(?:imum)?\b|entitlement", re.IGNORECASE)
_EXCLUDED_RE = re.compile(
    r"non-?payable|not\s+(?:be\s+)?(?:covered|payable|paid)|exclu(?:ded|sions?)\b|not\s+admissible"
    r"|coverage\s+is\s+not\s+available",
    re.IGNORECASE,
)
_WAIVED = r"waived|not\s+applicable|\bnil\b"
_MAX_QUOTE_LINES = 14


@dataclass(frozen=True)
class RoomRule:
    """A daily limit: a share of the sum insured, a rupee amount, or the lower of the two."""

    sentence: Sentence
    percent: float | None = None
    amount: int | None = None
    at_most: int | None = None

    def per_day(self, sum_insured: int | None, several_plans: bool = False) -> int | None:
        if self.percent is None:
            return self.amount
        if sum_insured is not None:
            share = round(sum_insured * self.percent / 100)
            return share if self.at_most is None else min(share, self.at_most)
        # Without the sum insured the limit is unknown. A rupee figure beside the percentage is
        # only the ceiling, or a worked example when the wording covers several plans.
        return None if several_plans or self.at_most is not None else self.amount


def _find(policy: PolicyText, *patterns: str, excluded: bool | None = None, annexure: bool = False) -> Sentence | None:
    """First rule matching every pattern; `excluded` filters on exclusion wording."""
    for sentence in policy.rules(annexure=annexure):
        if excluded is not None and bool(_EXCLUDED_RE.search(sentence.text)) != excluded:
            continue
        if all(sentence.has(p) for p in patterns):
            return sentence
    return None


def _cite(policy: PolicyText, sentence: Sentence) -> PlanCitation:
    start, end = sentence.line_start, sentence.line_end
    if sentence.is_title:  # a bare heading says little, so take the lines under it too
        lines = policy.index.pages[sentence.page - 1].lines
        while end < len(lines) and end - start < 3 and sum(map(len, lines[start - 1 : end])) < 160:
            end += 1
    end = min(end, start + _MAX_QUOTE_LINES - 1)
    place = f"p.{sentence.page}, L.{start}" + (f"-{end}" if end > start else "")
    return PlanCitation(
        tag=f"[Policy: {place}]",
        page=sentence.page,
        line_start=start,
        line_end=end,
        section=sentence.section,
        doc_id=policy.doc_id,
        quote=policy.index.quote(sentence.page, start, end),
    )


def _rupees(match: re.Match[str], first_group: int = 1) -> int:
    value = float(match.group(first_group).replace(",", ""))
    unit = (match.group(first_group + 1) or "").lower()
    if unit.startswith(("lakh", "lac")) or unit == "l":
        value *= 100_000
    elif unit.startswith("cr"):
        value *= 10_000_000
    return round(value)


def _find_sum_insured(
    policy: PolicyText, is_schedule: bool
) -> tuple[int | None, list[int], Sentence | None]:
    """The policy's sum insured, or the choices when the wording covers several plans."""
    span = re.compile(rf"{SUM_INSURED}.{{0,60}}?from\s+{MONEY}\s+to\s+{MONEY}", re.IGNORECASE)
    sentences = list(policy.rules())
    for sentence in sentences:
        if match := span.search(sentence.text):
            options = {_rupees(match, 1), _rupees(match, 3)}
            named = re.compile(rf"{MONEY}\s+{SUM_INSURED}", re.IGNORECASE)
            for other in sentences:
                options.update(_rupees(m) for m in named.finditer(other.text))
            return None, sorted(options), sentence

    single = re.compile(
        rf"(?:{SUM_INSURED}\s*(?:\([^)]{{0,10}}\))?\s*(?:[:=|]|is|of)\s*|coverage\s+(?:of|up\s?to)\s+){MONEY}(?!\s*and\s+above)",
        re.IGNORECASE,
    )
    # "Sum Insured: 10 Lakhs", with no currency sign
    worded = re.compile(
        rf"{SUM_INSURED}\s*[:=|]\s*(\d+(?:\.\d+)?)\s*(lakhs?\b|lacs?\b|crores?\b|L\b)", re.IGNORECASE
    )
    # A schedule prints the figure beside its label, often with no rupee sign. General wordings
    # do too in worked examples, so this looser form needs a policy number in the document.
    printed = re.compile(rf"(?<!total )(?<!enhanced ){SUM_INSURED}[^\d%]{{0,25}}?(\d[\d,]{{4,}})()(?!\s*%)", re.IGNORECASE)
    for pattern in (single, worded, printed) if is_schedule else (single, worded):
        for sentence in sentences:
            if pattern is printed and len(sentence.text) > 160:
                continue
            if match := pattern.search(sentence.text):
                value = _rupees(match)
                if value >= 10_000:
                    return value, [], sentence
    return None, [], None


def _daily_limit(sentence: Sentence, part: str) -> RoomRule | None:
    if not (_LIMIT_RE.search(part) or _PERCENT_OF_SI_RE.search(part)):
        return None
    percent, amount, at_most = (r.search(part) for r in (_PERCENT_OF_SI_RE, _PER_DAY_RE, _AT_MOST_RE))
    amount = amount or _PLAIN_PER_DAY_RE.search(part)
    if not percent and not amount:
        return None
    return RoomRule(
        sentence,
        percent=float(percent.group(1)) if percent else None,
        amount=_rupees(amount) if amount else None,
        at_most=_rupees(at_most) if percent and at_most else None,
    )


def _find_room_rule(policy: PolicyText) -> RoomRule | None:
    amount_only: RoomRule | None = None
    # Numbered clauses first: they make a better citation than a summary line on the cover.
    for sentence in sorted(policy.rules(), key=lambda s: s.section is None):
        start = _ROOM_RENT_RE.search(sentence.text)
        if not start:
            continue
        # Stop at any mention of ICU, whose limit is often given in the same sentence.
        icu = _ICU_RE.search(sentence.text, start.end())
        rule = _daily_limit(sentence, sentence.text[start.start() : icu.start() if icu else None])
        if rule and rule.percent is not None:
            return rule
        amount_only = amount_only or rule
    return amount_only


def _find_icu_rule(policy: PolicyText) -> tuple[RoomRule | None, Sentence | None]:
    """ICU limit, and the sentence saying there is none, whichever the policy has."""
    for sentence in policy.rules():
        icu = _ICU_RE.search(sentence.text)
        if not icu:
            continue
        part = sentence.text[icu.start() :]
        if re.search(r"\bno\s+(?:daily\s+)?(?:sub-?)?limit|\bactuals?\b", part[:160], re.IGNORECASE):
            return None, sentence
        if rule := _daily_limit(sentence, part[:260]):
            return rule, None
    return None, None


_ANY_ROOM = (
    r"\bany\s+room\b|no\s+(?:room\s+rent\s+)?capping|no\s+separate\s+restriction\s+on\s+room"
    r"|room\s+(?:rent|category)[^.]{0,120}?\bno\s+(?:sub-?)?limit\b"
)
_CONDITIONAL_ROOM = (
    r"within\s+the\s+(?:INR|Rs|₹)|sum\s+insured.{0,40}?(?:and\s+above|or\s+more)|for\s+(?:base\s+)?sum\s+insured\s+of"
)
_CATEGORIES: tuple[tuple[RoomCategory, str], ...] = (
    ("any_room", _ANY_ROOM),
    ("single_private_ac", r"single\s+(?:private\s+)?(?:standard\s+)?(?:a\.?c\.?\s+)?room|single\s+private\s+a\.?c"),
    ("twin_sharing", r"twin[\s-]?sharing"),
    ("shared", r"shared\s+(?:room|accommodation)|general\s+ward"),
)


def _find_room_category(policy: PolicyText) -> tuple[RoomCategory, Sentence] | None:
    """A limit on the kind of room, which many policies give instead of a rupee figure."""
    about_room = r"room\s+(?:rent|category)|eligib|entitle|restricted|capping|any\s+room"
    for code, pattern in _CATEGORIES:
        for sentence in policy.rules():
            if sentence.is_title or _EXCLUDED_RE.search(sentence.text) or sentence.has(r"\bICU\b.{0,20}only"):
                continue
            # "any room within the INR 10,000 tariff", or a rule for one sum-insured tier only,
            # does not describe this policy's room type.
            if sentence.has(_CONDITIONAL_ROOM):
                continue
            # "Any room" next to a figure is a limit, not the absence of one.
            # Only what follows matters: a line above may run into the same sentence.
            if code == "any_room" and (found := re.search(pattern, sentence.text, re.IGNORECASE)):
                after = sentence.text[found.start() : found.end() + 60]
                if _MONEY_RE.search(after) or re.search(r"%|\bup\s?to\b", after, re.IGNORECASE):
                    continue
            if sentence.has(pattern) and sentence.has(about_room):
                return code, sentence
    return None


def _find_proportionate_clause(policy: PolicyText) -> Sentence | None:
    """The rule that cuts doctor and theatre fees when the room is over the limit."""
    for patterns in (
        (r"proportionate(?:ly)?", r"deduct", r"surgeon|associated?\b|\bOT\b"),
        (r"(?:same|that)\s+proportion|in\s+the\s+proportion", r"room\s+rent|rate\s+per\s+day"),
        (r"proportionate\s+(?:clause|deduction)\W*applicable",),
        (r"subject\s+to\s+(?:the\s+)?proportionate\s+deduction",),
    ):
        if sentence := _find(policy, *patterns):
            return sentence
    return None


# Too broad to match against rules for one particular operation.
_ANY_SURGERY = r"^(?:general\s+)?surgery$"

# What people type or tap, and the words a policy may use for the same thing.
_PROCEDURES: tuple[tuple[str, str], ...] = (
    (r"append", r"\bappend(?:ix|ic|ec)\w*"),
    (r"gall\s?(?:stone|bladder)|cholecyst", r"gall\s?stones?|gall\s?bladder|cholecyst\w*"),
    (
        r"kidney\s+stone|ureteroscop|lithotrip",
        r"kidney\s+stones?|ureteroscop\w*|lithotrip\w*|(?:calcul\w+|stones?)\s+in\s+(?:the\s+)?urinary",
    ),
    (r"hernia", r"\bhernia"),
    (r"cataract|phaco", r"\bcataract"),
    (r"(?:knee|hip|joint)\s+replace", r"(?:knee|hip|joint)\s+replacement"),
    (r"deliver|matern|pregnan|c-?section|caesar|cesar", r"maternity|delivery|caesarean|childbirth"),
    (r"dengue", r"\bdengue"),
    (r"fever|icu", r"\bfever|\bICU\b|intensive\s+care"),
    (r"fractur|orthop|bone", r"fractur\w*|orthop\w*|\bbones?\b"),
    (r"angioplast|stent|heart", r"angioplast\w*|\bstents?\b|cardiac"),
    (r"dialysis", r"\bdialysis"),
    (r"arthroscop", r"arthroscop\w*"),
    (r"bariatric|weight|obes", r"obesity|bariatric|weight\s+control"),
    (r"\bIVF\b|infertil", r"infertil\w*|sterility"),
    (r"lasik|specta", r"refractive|lasik"),
    (r"plastic|cosmetic", r"cosmetic|plastic\s+surgery"),
    (_ANY_SURGERY, r"\bsurger(?:y|ies)\b|\bsurgeon\b"),
)

_CONCEPTS: tuple[tuple[str, str], ...] = (
    ("cataract", r"\bcataract"),
    ("robotic_knee", r"robotic\s+knee\s+replacement"),
    ("robotic_surgery", r"robotic\s+surger"),
    ("joint_replacement", r"(?:knee|hip|joint)\s+replacement"),
    ("hernia", r"\bhernia"),
    ("gallstones", r"gall\s?stones?|cholecyst"),
    ("kidney_stones", r"kidney\s+stones?"),
    ("maternity", r"maternity|delivery"),
)

# IRDAI's standard exclusion codes, which every Indian insurer must print beside the clause.
_IRDAI_CODES: tuple[tuple[str, int], ...] = (
    ("maternity", 18),
    ("investigation", 4),
    ("rest_cure", 5),
    ("obesity", 6),
    ("gender_change", 7),
    ("cosmetic", 8),
    ("hazardous_sports", 9),
    ("breach_of_law", 10),
    ("excluded_providers", 11),
    ("substance_abuse", 12),
    ("health_spas", 13),
    ("supplements", 14),
    ("refractive_error", 15),
    ("experimental", 16),
    ("infertility", 17),
)

# Exclusions that rule a treatment out, and what the patient would have typed for it.
_RULED_OUT: tuple[tuple[str, str], ...] = (
    ("maternity", r"deliver|matern|pregnan|c-?section|caesar|cesar"),
    ("obesity", r"bariatric|weight\s*loss|obes"),
    ("gender_change", r"gender|sex\s+change"),
    ("cosmetic", r"cosmetic|plastic\s+surgery|hair\s+transplant"),
    ("infertility", r"\bIVF\b|infertil|sterili"),
    ("refractive_error", r"lasik|spectacle|refractive"),
)


def _procedure_pattern(procedure: str) -> str:
    """Policy wording to look for. Unknown procedures are searched for as typed."""
    for typed, wording in _PROCEDURES:
        if re.search(typed, procedure, re.IGNORECASE):
            return wording
    words = r"\s+".join(re.escape(word) for word in procedure.split())
    return rf"(?<!\w){words}(?!\w)"


# =============================================================================
# Shared wording
# =============================================================================


@cache
def _catalogue() -> dict[str, dict[str, Any]]:
    return json.loads(_TEXT_PATH.read_text(encoding="utf-8"))


class _Wording:
    def __init__(self, lang: AppealLanguageCode) -> None:
        self._text = _catalogue()[lang]

    def fill(self, template: str, params: Params) -> str:
        """Put values into `{name}` slots. Names ending in `_inr` are rupee amounts."""

        def value(match: re.Match[str]) -> str:
            name = match.group(1)
            raw = params[name]
            if name.endswith("_inr"):
                return f"₹{format_inr(int(raw))}"
            if name == "concept":
                return self._text["concepts"][raw]
            if name == "category":
                return self._text["room_category"][raw]
            return f"{raw:g}" if isinstance(raw, float) else str(raw)

        return re.sub(r"\{(\w+)\}", value, template)

    def get(self, group: str, code: str, field: str | None = None, **params: Any) -> str:
        entry = self._text[group][code]
        return self.fill(entry[field] if field else entry, params)

    def about_procedure(self, code: Literal["refusal", "excluded"], procedure: str) -> str:
        return self.fill(self._text[code], {"procedure": procedure})


# =============================================================================
# Building the plan
# =============================================================================


def _limit_note(rule: RoomRule, per_day: int | None) -> tuple[str, Params]:
    if per_day is not None:
        return "up_to_day", {"cap_inr": per_day}
    if rule.percent is not None:
        return "percent_day", {"percent": rule.percent}
    return "see_policy", {}


def _pre_and_post(policy: PolicyText) -> tuple[Sentence, int, int] | None:
    """Days covered before and after the stay, which policies often put on separate lines."""
    body = [s for s in policy.rules() if not s.in_table and not s.is_title]
    found: dict[str, tuple[Sentence, int]] = {}
    for word in ("pre", "post"):
        for index, sentence in enumerate(body):
            start = re.search(rf"\b{word}-?\s?hospitali[sz]ation", sentence.text, re.IGNORECASE)
            if not start:
                continue
            near = [s.text for s in body[index : index + 4] if s.page == sentence.page]
            text = " ".join(near)[start.start() :]
            if days := re.search(r"^.{0,230}?(?:(\d+)\s*days|days\s*[-:]\s*(\d+))", text, re.IGNORECASE):
                found[word] = (sentence, int(days.group(1) or days.group(2)))
                break
    if len(found) < 2:
        return None
    return found["pre"][0], found["pre"][1], found["post"][1]


def _covered(
    policy: PolicyText,
    words: _Wording,
    room: RoomRule | None,
    room_cap: int | None,
    icu_cap: int | None,
    fee_cut: Sentence | None,
) -> list[CoveredItem]:
    items: list[CoveredItem] = []

    def find(*patterns: str, excluded: bool | None = None) -> Sentence | None:
        for sentence in policy.rules():
            if excluded is not None and bool(_EXCLUDED_RE.search(sentence.text)) != excluded:
                continue
            # Exclusions are often worded without saying "excluded".
            if sentence.has(r"primarily\s+for|\bExcl\s*\d"):
                continue
            if all(sentence.has(p) for p in patterns):
                return sentence
        return None

    def add(code: str, sentence: Sentence | None, note: str, **params: Any) -> None:
        if sentence is None:
            return
        items.append(
            CoveredItem(
                code=code,
                note_code=note,
                params=params,
                category=words.get("covered", code, "title"),
                detail=words.get("covered", code, "detail"),
                limit_note=words.get("notes", note, **params),
                citation=_cite(policy, sentence),
            )
        )

    on_schedule = r"policy\s+schedule|certificate\s+of\s+insurance"
    if room:
        note, params = _limit_note(room, room_cap)
        add("room", room.sentence, note, **params)
    else:
        add("room", find(r"room\s+rent", on_schedule, excluded=False), "see_schedule")

    icu_rule, icu_unlimited = _find_icu_rule(policy)
    exempt = r"exempt|shall\s+not\s+apply|does\s+not\s+apply"
    if icu_rule:
        note, params = _limit_note(icu_rule, icu_cap)
        add("icu", icu_rule.sentence, note, **params)
    elif icu_unlimited:
        add("icu", icu_unlimited, "no_daily_limit")
    elif spared := find(r"\bICU\b", r"proportionate", exempt):
        add("icu", spared, "no_room_cut")
    else:
        add("icu", find(r"\bICU\b", on_schedule, excluded=False), "see_schedule")

    fees = find(r"surgeon", r"\bfees?\b", excluded=False)
    if fee_cut and (fee_cut.has(r"surgeon|associated?\b") or not fees):
        fees = fee_cut
    add("doctor", fees, "cut_with_room" if fee_cut else "within_sum_insured")
    theatre = r"\bOT\b|operation\s+theat"
    names_theatre = fee_cut and fee_cut.has(theatre)
    add(
        "ot",
        fee_cut if names_theatre else find(theatre, r"charges|cover|payable|admissible", excluded=False),
        "cut_with_room" if fee_cut else "within_sum_insured",
    )
    for code, pattern in (("diagnostics", r"\bdiagnostics?\b"), ("medicines", r"pharmacy|\bmedicines\b")):
        spared = find(pattern, exempt)
        add(
            code,
            spared
            or find(pattern, r"\bcovered\b|payable|expenses|charges|costs?\b", excluded=False),
            "no_room_cut" if spared else "within_sum_insured",
        )
    paid_implants = find(r"implants?|stents?", r"\bpayable\b", r"sum\s+insured", excluded=False)
    # Policies that say implants "are payable ... and are not List-I items" trip the exclusion test.
    paid_implants = paid_implants or find(r"implants?|stents?", r"\bare\s+payable\b")
    if paid_implants:
        add("implants", paid_implants, "within_sum_insured")
    else:
        add("implants", find(r"implants?|stents?", exempt), "no_room_cut")

    if stay := _pre_and_post(policy):
        add("pre_post", stay[0], "pre_post_days", pre_days=stay[1], post_days=stay[2])

    if not find(r"\bambulance", r"not\s+covered"):
        # "Air ambulance" is usually a separate extra.
        ambulance = find(
            r"(?<!air )\bambulance.{0,60}?(?:maximum|up\s?to|rs\.?\s*\d|inr|₹)", excluded=False
        ) or find(
            r"(?:indemnif\w+|reimburs\w+|\bpay\w*|\bcovers?\b|expenses\s+(?:incurred\s+)?on).{0,80}?(?<!air )\bambulance",
            excluded=False,
        )
        money = ambulance and _MONEY_RE.search(ambulance.text[ambulance.text.lower().find("ambulance") :])
        if money:
            add("ambulance", ambulance, "up_to_claim", limit_inr=_rupees(money))
        else:
            add("ambulance", ambulance, "see_policy")
    add(
        "day_care",
        find(r"day[\s-]?care", r"admissible|covered?\b|payable", excluded=False),
        "waiting_applies",
    )
    rider = find(r"endorsement|rider", r"\bcovers?\b", r"gloves|masks|consumables", excluded=False)
    if rider and (money := _MONEY_RE.search(rider.text)):
        add("consumables_rider", rider, "up_to_claim", limit_inr=_rupees(money))
    return items


_DURATION = r"(\d+)\s*[-\s]?(?:continuous\s+)?(months?|years?)"
_SURGERIES = (
    r"cataract|hernia|(?:joint|knee)\s+replacement|gall\s?(?:stones?|bladder)|kidney\s+stones?"
    r"|specified\s+(?:some\s+)?disease"
)


def _months(match: re.Match[str]) -> int:
    number, unit = (g for g in match.groups() if g)
    return int(number) * (12 if unit.lower().startswith("year") else 1)


def _warnings(
    policy: PolicyText, words: _Wording, procedure: str | None, sum_insured: int | None
) -> tuple[list[PolicyWarning], float | None, int | None, Sentence | None]:
    items: list[PolicyWarning] = []
    rules = list(policy.rules())
    pattern = (
        _procedure_pattern(procedure)
        if procedure and not re.search(_ANY_SURGERY, procedure, re.IGNORECASE)
        else None
    )

    def add(code: str, sentence: Sentence, matters: bool, **params: Any) -> None:
        items.append(
            PolicyWarning(
                code=code,
                params=params,
                text=words.get("warnings", code, **params),
                citation=_cite(policy, sentence),
                applies_to_procedure=matters,
            )
        )

    def first(regex: str, *also: str) -> tuple[Sentence, re.Match[str]] | None:
        for sentence in rules:
            match = re.search(regex, sentence.text, re.IGNORECASE)
            if match and all(sentence.has(p) for p in also):
                return sentence, match
        return None

    def named(sentence: Sentence) -> bool:
        """Whether the rule covers the planned procedure, ignoring anything after "except"."""
        rule = re.split(r"\bexcept\b", sentence.text, maxsplit=1, flags=re.IGNORECASE)[0]
        return pattern is not None and re.search(pattern, rule, re.IGNORECASE) is not None

    # New illnesses. The long form is the IRDAI standard wording (Excl03).
    waived = first(rf"initial\s+waiting\s+period[^\d]{{0,40}}?(?:{_WAIVED})")
    if waived:
        add("initial_waived", waived[0], False)
    elif hit := (
        first(r"illness.{0,60}?within\s+(\d+)\s+days.{0,80}?(?:commencement|inception)")
        or first(r"initial.{0,60}?(\d+)\s*[-\s]?days?\b")
        or first(r"(\d+)\s*[-\s]?days?\b.{0,20}waiting", r"illness|disease")
    ):
        add("initial_wait", hit[0], named(hit[0]), days=int(hit[1].group(1)))

    # Listed conditions: either whole lists under a heading, or one sentence naming them.
    if waived := first(rf"specific\s+(?:illness\s+|disease\s+)?waiting\s+period[^\d]{{0,40}}?(?:{_WAIVED})"):
        add("specific_waived", waived[0], False)
    else:
        waits: dict[tuple[int, str], Sentence] = {}
        for sentence in rules:
            if sentence.wait:
                key = sentence.wait
            else:
                match = re.search(
                    rf"{_DURATION}.{{0,20}}waiting|waiting.{{0,30}}?{_DURATION}|after\s+{_DURATION}",
                    sentence.text,
                    re.IGNORECASE,
                )
                if not match or not sentence.has(_SURGERIES):
                    continue
                key = (_months(match), "months")
            if key not in waits or (named(sentence) and not named(waits[key])):
                waits[key] = sentence
        if any(sentence.wait for sentence in waits.values()):
            waits = {key: s for key, s in waits.items() if s.wait}
        elif len(waits) > 1:
            # Separate sentences for separate operations: show the one that matters here.
            keys = [k for k, s in waits.items() if named(s)] or list(waits)[:1]
            waits = {keys[0]: waits[keys[0]]}
        for (number, unit), sentence in sorted(waits.items(), key=lambda w: (w[0][1], w[0][0])):
            if unit == "days":
                add("specific_wait_days", sentence, named(sentence), days=number)
            else:
                add("specific_wait", sentence, named(sentence), months=number)

    if waived := first(rf"pre-?existing[^\d]{{0,60}}?(?:{_WAIVED})", r"waiting"):
        add("ped_waived", waived[0], False)
    elif hit := (
        first(rf"pre-?existing.{{0,200}}?exclu\w+.{{0,60}}?{_DURATION}")
        or first(rf"pre-?existing.{{0,60}}?{_DURATION}", r"wait|cover|:")
    ):
        add("ped_wait", hit[0], False, months=_months(re.search(_DURATION, hit[1].group(0), re.IGNORECASE)))
    if hit := first(_DURATION, r"maternity|delivery", r"waiting"):
        add("maternity_wait", hit[0], named(hit[0]), months=_months(hit[1]))

    seen: set[str] = set()
    for sentence in rules:
        if not sentence.has(r"sub-?limit|\bcapped\b|limit\s+of|up\s?to|maximum"):
            continue
        for concept, regex in _CONCEPTS:
            match = re.search(regex, sentence.text, re.IGNORECASE)
            if not match or concept in seen:
                continue
            if concept == "joint_replacement" and sentence.has(r"robotic\s+knee"):
                continue
            tail = sentence.text[match.end() : match.end() + 200]
            money, percent = _MONEY_RE.search(tail), _PERCENT_OF_SI_RE.search(tail)
            if not money and not percent:
                continue
            seen.add(concept)
            # A robotic-surgery limit does not apply to an ordinary operation of the same kind.
            robotic = "robotic" in concept
            typed_robotic = bool(procedure and re.search("robot", procedure, re.IGNORECASE))
            matters = pattern is not None and re.search(pattern, match.group(0), re.IGNORECASE) is not None
            matters = typed_robotic and (matters or concept == "robotic_surgery") if robotic else matters
            if money:
                limit = _rupees(money)
                if percent and sum_insured:  # "25% of Sum Insured or Rs. 40,000, whichever is lower"
                    limit = min(limit, round(sum_insured * float(percent.group(1)) / 100))
                code = "sub_limit_eye" if re.search(r"(?:per|each|one)\s+eye", tail, re.IGNORECASE) else "sub_limit"
                add(code, sentence, matters, concept=concept, limit_inr=limit)
            elif percent:
                add("sub_limit_percent", sentence, matters, concept=concept, percent=float(percent.group(1)))

    word = r"\bco-?\s?pay(?:ment)?\b"
    copay = first(rf"{word}[^%\d]{{0,40}}?(\d+)\s*%") or first(rf"(\d+)\s*%\s+(?:[a-z]+\s+){{0,2}}?{word}")
    copay_percent: float | None = None
    copay_age: int | None = None
    source: Sentence | None = None
    if copay and not copay[0].has(r"\bopt(?:ed|ional|ion)\b"):
        source, match = copay
        copay_percent = float(match.group(1))
        age = re.search(r"\bage[ds]?\b\D{0,15}(\d{2})|(\d{2})\s*years", source.text, re.IGNORECASE)
        if age:
            copay_age = int(age.group(1) or age.group(2))
        elif source.has(r"senior\s+citizen"):
            copay_age = 60
        if copay_age:
            add("copay_age", source, False, percent=copay_percent, age=copay_age)
        else:
            add("copay", source, True, percent=copay_percent)
    return items, copay_percent, copay_age, source


def _not_covered(
    policy: PolicyText,
    words: _Wording,
    room: RoomRule | None,
    room_cap: int | None,
    warnings: list[PolicyWarning],
    procedure: str | None,
) -> list[NotCoveredItem]:
    items: dict[str, NotCoveredItem] = {}

    def add(code: str, citation: PlanCitation, **params: Any) -> None:
        if code in items:
            return
        items[code] = NotCoveredItem(
            code=code,
            params=params,
            category=words.get("not_covered", code, "title", **params),
            reason=words.get("not_covered", code, "reason", **params),
            citation=citation,
        )

    waits = [w for w in warnings if w.applies_to_procedure and "months" in w.params]
    if waits and procedure:
        longest = max(waits, key=lambda w: int(w.params["months"]))
        add("waiting_procedure", longest.citation, procedure=procedure, months=longest.params["months"])
    if room and room_cap is not None:
        add("room_excess", _cite(policy, room.sentence), cap_inr=room_cap)

    disposables = _find(policy, r"gloves|face\s+masks?|syringes?|consumables", excluded=True, annexure=True)
    if disposables:
        has_rider = _find(policy, r"rider|endorsement", r"active", r"consumables|gloves") is not None
        add("consumables_unless_rider" if has_rider else "consumables", _cite(policy, disposables))
    for code, pattern in (
        ("registration", r"registration\s*(?:kit|charge|fee)|admission/registration|admin(?:istrative)?\s+(?:charges|fees)"),
        ("non_medical", r"\bmeals?\b|\bfood\b|toiletries|housekeeping\s+charges"),
        ("ambulance", r"(?<!air )\bambulance.{0,40}not\s+covered"),
    ):
        if sentence := _find(policy, pattern, excluded=True, annexure=True):
            add(code, _cite(policy, sentence))

    maternity_covered = any(w.code == "maternity_wait" for w in warnings)
    for code, number in _IRDAI_CODES:
        sentence = _find(policy, rf"\bExcl\s*[-–.]?\s*0?{number}\b")
        if sentence and not (code == "maternity" and maternity_covered):
            add(code, _cite(policy, sentence))
    for code, pattern in (
        ("maternity", r"maternity.{0,40}not\s+covered"),
        ("cosmetic", r"cosmetic"),
        ("dental", r"\bdental"),
        ("experimental", r"experimental|unproven"),
        ("self_inflicted", r"self-?inflicted|intentional\s+self"),
    ):
        if sentence := _find(policy, pattern, excluded=True):
            add(code, _cite(policy, sentence))
    abroad = _find(policy, r"(?:limited|restricted)\s+to.{0,40}within\s+India") or _find(
        policy, r"treatment.{0,40}outside.{0,40}India"
    )
    if abroad:
        add("outside_india", _cite(policy, abroad))
    return list(items.values())


_HOUR_WORDS = {"twenty four": "24", "twenty-four": "24", "forty eight": "48", "forty-eight": "48", "seventy two": "72"}


def _notice_hours(policy: PolicyText) -> tuple[Sentence, int, int] | None:
    """How early to tell the insurer: hours before a planned stay, and within an emergency one."""
    planned: tuple[Sentence, int] | None = None
    urgent: int | None = None
    for sentence in policy.rules():
        if not sentence.has(r"hours|hrs") or not sentence.has(r"admission|hospitali[sz]ation"):
            continue
        text = sentence.text.lower()
        for word, digits in _HOUR_WORDS.items():
            text = text.replace(word, digits)
        hours = r"(\d+)\s*\)?\s*(?:hours?|hrs)"
        if planned is None and (match := re.search(rf"{hours}\s+(?:prior|before|in\s+advance)", text)):
            planned = sentence, int(match.group(1))
        if urgent is None and (match := re.search(rf"within\s+{hours}", text)) and "emergency" in text:
            urgent = int(match.group(1))
    return (*planned, urgent) if planned and urgent else None


def _checklist(
    policy: PolicyText, words: _Wording, room: RoomRule | None, room_cap: int | None, has_waits: bool
) -> tuple[list[ChecklistItem], bool]:
    items: list[ChecklistItem] = []

    def add(code: str, sentence: Sentence | None = None, **params: Any) -> None:
        items.append(
            ChecklistItem(
                code=code,
                params=params,
                text=words.get("checklist", code, **params),
                citation=_cite(policy, sentence) if sentence else None,
            )
        )

    notice = _notice_hours(policy)
    if notice:
        add("preauth_timing", notice[0], planned_hours=notice[1], emergency_hours=notice[2])
    else:
        add("preauth")
    if room and room_cap is not None:
        add("room_category", room.sentence, cap_inr=room_cap)
    else:
        add("room_category_unknown")
    if has_waits:
        add("policy_start")
    for code in ("estimate", "id_card", "doctor_note", "past_records"):
        add(code)
    add("discharge_docs", _find(policy, r"discharge\s+summar(?:y|ies)", r"signed|original|documents"))
    return items, notice is not None


_LLM_QUERIES = {
    "sum_insured_limit": "sum insured",
    "max_room_rent_per_day": "room",
    "icu_cap_per_day": "icu",
    "copay_percent": "copay",
}


def _llm_facts(
    llm: PolicyLLM | None, policy: PolicyText, **known: float | None
) -> dict[str, VerifiedFact]:
    if llm is None:
        return {}
    names = dict(zip(("limit", "room", "icu", "copay"), _LLM_QUERIES, strict=True))
    wanted = [names[key] for key, value in known.items() if value is None]
    if not wanted:
        return {}
    search = PolicySearch(
        [
            Passage(s.text, "", s.page, s.line_start, s.line_end)
            for s in policy.rules()
            if not s.is_title
        ]
    )
    passages = {h.passage: None for name in wanted for h in search.search(_LLM_QUERIES[name], 5)}
    return llm.extract(policy.index, list(passages), wanted) if passages else {}


def build_plan(
    source: Path | PolicyIndex,
    *,
    lang: AppealLanguageCode = "en",
    planned_procedure: str | None = None,
    expected_days: int = 3,
    hospital_room_rate: int | None = None,
    estimated_total_bill: int | None = None,
    copay_percent: float | None = None,
    sum_insured: int | None = None,
    llm: PolicyLLM | None = None,
) -> PreAdmissionPlan:
    """Read the policy and turn it, with the patient's plans, into a cited budget."""
    index = source if isinstance(source, PolicyIndex) else build_index(source)
    policy = read_policy_text(index)
    details = policy_details(policy)
    words = _Wording(lang)
    procedure = " ".join((planned_procedure or "").split()) or None

    is_schedule = any(detail.code == "policy_number" for detail in details)
    stated_sum, options, sum_sentence = _find_sum_insured(policy, is_schedule)
    limit = sum_insured or stated_sum
    room = _find_room_rule(policy)
    category = _find_room_category(policy)
    # "Any room" leaves nothing to cap, whatever a looser match may have found.
    if category and category[0] == "any_room" and room and room.sentence.section is None:
        room = None
    several_plans = bool(options)
    room_cap = room.per_day(limit, several_plans) if room else None
    icu_rule, icu_unlimited = _find_icu_rule(policy)
    icu_cap = icu_rule.per_day(limit, several_plans) if icu_rule else None

    warnings, policy_copay, copay_age, copay_sentence = _warnings(policy, words, procedure, limit)
    # An age-based co-pay is shown but not applied: we do not know the patient's age.
    copay = copay_percent if copay_percent is not None else 0 if copay_age else policy_copay or 0

    not_covered = _not_covered(policy, words, room, room_cap, warnings, procedure)
    excluded_codes = {item.code for item in not_covered}
    ruled_out = procedure is not None and any(
        code in excluded_codes and re.search(typed, procedure, re.IGNORECASE)
        for code, typed in _RULED_OUT
    )

    limits = [limit] if limit is not None else []
    for warning in warnings:
        if warning.applies_to_procedure and warning.code.startswith("sub_limit"):
            if "limit_inr" in warning.params:
                limits.append(int(warning.params["limit_inr"]))
            elif limit is not None:
                limits.append(round(limit * float(warning.params["percent"]) / 100))
    payout_limit = 0 if ruled_out else min(limits) if limits else None

    fee_cut = _find_proportionate_clause(policy)

    # A configured LLM may fill what the patterns missed. Each value arrives already proven
    # against the lines it names, so it is cited like any other.
    found_by_llm: dict[str, PlanCitation] = {}
    facts = _llm_facts(llm, policy, limit=limit, room=room_cap, icu=icu_cap, copay=policy_copay)
    for name, fact in facts.items():
        found_by_llm[name] = _cite(
            policy,
            Sentence("", fact.page, None, line_start=fact.line_start, line_end=fact.line_end),
        )
    if "sum_insured_limit" in facts and limit is None:
        limit = facts["sum_insured_limit"].value
        room_cap = room.per_day(limit, several_plans) if room else room_cap
        icu_cap = icu_rule.per_day(limit, several_plans) if icu_rule else icu_cap
    if "max_room_rent_per_day" in facts and room_cap is None:
        room_cap = facts["max_room_rent_per_day"].value
    if "icu_cap_per_day" in facts and icu_cap is None:
        icu_cap = facts["icu_cap_per_day"].value
    if "copay_percent" in facts and policy_copay is None:
        policy_copay = float(facts["copay_percent"].value)
        copay = copay_percent if copay_percent is not None else policy_copay
    budget = calculate_budget(
        days=expected_days,
        room_rate=hospital_room_rate,
        total_bill=estimated_total_bill,
        room_cap=room_cap,
        sum_insured=limit,
        payout_limit=payout_limit,
        has_proportionate_clause=fee_cut is not None,
        copay_percent=copay,
    )

    covered = _covered(policy, words, room, room_cap, icu_cap, fee_cut)
    has_waits = any(w.code.endswith(("_wait", "_wait_days")) for w in warnings)
    checklist, has_timing = _checklist(policy, words, room, room_cap, has_waits)

    covered_codes = {item.code for item in covered}
    stated = {
        "sum_insured": limit is not None or several_plans,
        "room_cap": room is not None or category is not None,
        "icu_cap": icu_rule is not None or icu_unlimited is not None,
        "copay": policy_copay is not None,
        "waiting_periods": has_waits or any(w.code.endswith("_waived") for w in warnings),
        "pre_post": "pre_post" in covered_codes,
        "ambulance": "ambulance" in covered_codes | excluded_codes,
        "day_care": "day_care" in covered_codes,
        "cosmetic_dental": bool({"cosmetic", "dental"} & excluded_codes),
        "preauth": has_timing,
    }
    mentioned = (
        procedure is None
        or ruled_out
        or _find(policy, _procedure_pattern(procedure), annexure=True) is not None
    )

    return PreAdmissionPlan(
        **budget.model_dump(),
        policy_id=Path(index.filename).stem.upper(),
        doc_id=index.doc_id,
        filename=index.filename,
        security_flag=bool(policy.injected_lines),
        lang=lang,
        planned_procedure=procedure,
        expected_days=expected_days,
        hospital_room_rate=hospital_room_rate,
        estimated_total_bill=estimated_total_bill,
        page_count=policy.page_count,
        unreadable_pages=list(policy.unreadable_pages),
        policy_details=[
            PolicyDetail(code=d.code, label=words.get("details", d.code), value=d.value, page=d.page)
            for d in details
        ],
        policy_clauses=[
            PolicyClause(ref=c.ref, title=c.title, page=c.page, end_page=c.end_page, text=c.text)
            for c in policy.clauses
        ],
        sum_insured_limit=limit,
        sum_insured_options=options,
        # Asked for when a limit depends on it, or the wording covers several plans.
        needs_sum_insured=limit is None
        and (
            several_plans
            or any(rule is not None and rule.percent is not None for rule in (room, icu_rule))
        ),
        max_room_rent_per_day=room_cap,
        room_cap_percent=room.percent if room else None,
        room_cap_at_most=room.at_most if room else None,
        room_category=category[0] if category else None,
        icu_cap_per_day=icu_cap,
        icu_cap_percent=icu_rule.percent if icu_rule else None,
        icu_cap_at_most=icu_rule.at_most if icu_rule else None,
        sum_insured_source=_cite(policy, sum_sentence)
        if sum_sentence
        else found_by_llm.get("sum_insured_limit"),
        room_rent_source=found_by_llm.get("max_room_rent_per_day")
        or (
            _cite(policy, room.sentence)
            if room
            else _cite(policy, category[1])
            if category
            else None
        ),
        icu_source=found_by_llm.get("icu_cap_per_day")
        or (
            _cite(policy, icu_rule.sentence)
            if icu_rule
            else _cite(policy, icu_unlimited)
            if icu_unlimited
            else None
        ),
        copay_source=_cite(policy, copay_sentence)
        if copay_sentence
        else found_by_llm.get("copay_percent"),
        proportionate_source=_cite(policy, fee_cut) if fee_cut else None,
        waiting_periods=[
            w for w in warnings if w.code.endswith(("_wait", "_wait_days", "_waived"))
        ],
        payout_limit=payout_limit,
        has_proportionate_clause=fee_cut is not None,
        copay_percent=copay,
        policy_copay_percent=policy_copay,
        policy_copay_min_age=copay_age,
        associated_fee_percent=ASSOCIATED_FEE_PERCENT,
        covered_items=covered,
        not_covered_items=not_covered,
        sub_limits_and_waiting=warnings,
        pre_admission_checklist=checklist,
        not_stated=[
            NotStatedItem(code=code, text=words.get("not_stated", code))
            for code, known in stated.items()
            if not known
        ],
        procedure_excluded=ruled_out,
        refusal_note=(
            words.about_procedure("excluded", procedure)
            if ruled_out and procedure
            else None
            if mentioned or procedure is None
            else words.about_procedure("refusal", procedure)
        ),
    )
