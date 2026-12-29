"""Questions about one uploaded policy, answered only from its own lines.

Common questions (room rent, ICU, co-pay, waiting periods, what is covered) are answered from
the same facts the planner reads, so the two never disagree, and in the chosen language.
Anything else is found by search and shown in the policy's own words. When neither finds
evidence the answer is a refusal. A configured LLM may phrase the answer (see policy_llm.py).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.gateway.multilingual import script_of, to_english
from services.gateway.policy_llm import PolicyLLM
from services.gateway.policy_reader import PolicyText, read_policy_text
from services.gateway.pre_admission import PlanCitation, PreAdmissionPlan, _Wording, build_plan
from services.model_service.audit_schemas import AppealLanguageCode
from services.rag_service.line_index import PolicyIndex
from services.rag_service.policy_search import Passage, PolicySearch, content_terms, tokens
from services.rag_service.security_guard import SecurityGuard


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatTurn(_Strict):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=4000)


class PolicyChatRequest(_Strict):
    doc_id: str = Field(..., max_length=40)
    question: str = Field(..., min_length=2, max_length=500)
    lang: AppealLanguageCode = "en"
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)
    privacy_mode: bool = False


class ChatCitation(_Strict):
    page: int = Field(..., ge=1)
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)
    quote: str
    relevance_score: float = Field(..., ge=0, le=1)


class PolicyChatResponse(_Strict):
    answer: str
    # The language the answer is written in, which the question's script can override.
    answer_lang: AppealLanguageCode = "en"
    supported: bool
    citations: list[ChatCitation]
    security_flag: bool
    provider_used: Literal["llm", "local_extractive"]


# Questions with a prepared answer. Telugu and Hindi questions are turned into these English
# terms first (see multilingual.py).
_TOPICS: tuple[tuple[str, str], ...] = (
    ("icu", r"\bicu\b|intensive\s+care"),
    ("room", r"room\s*rent|room\s+(?:limit|cap|charge|category|type)|accommodation|boarding"),
    ("waiting", r"waiting|cooling\s+period|pre-?existing|\bped\b"),
    ("copay", r"co-?\s?pay"),
    ("sum_insured", r"sum\s+insured|cover(?:age)?\s+amount|total\s+cover"),
    ("consumables", r"glove|mask|consumable|disposable|non-?payable"),
    ("dental", r"dental|teeth|tooth"),
    ("maternity", r"maternity|pregnan|childbirth|delivery"),
    ("ambulance", r"ambulance"),
    ("preauth", r"pre-?\s?authori|cashless|before\s+admission|inform\s+the"),
    ("pre_post", r"(?:pre|post)-?\s?hospitali"),
    ("day_care", r"day[\s-]?care"),
    ("medicines", r"\bmedicines?\b|pharmacy"),
    ("diagnostics", r"\btests?\b|diagnostic"),
)

# Questions that ask for a figure. If the policy states none, lines that merely mention the
# subject are not an answer.
_AMOUNT_TOPICS = frozenset({"room", "icu", "copay", "sum_insured"})

# Words that belong to each topic, so anything else in the question marks it as more specific.
_TOPIC_WORDS: dict[str, str] = {
    "icu": "icu iccu intensive care unit room rent bed category",
    "room": "room rent cap category type accommodation boarding daily nursing",
    "waiting": "waiting wait period cooling preexisting ped disease illness month year days initial",
    "copay": "copay percentage share",
    "sum_insured": "suminsured total coverage",
    "consumables": "glove mask consumable disposable nonpayable item",
    "dental": "dental teeth tooth work",
    "maternity": "maternity pregnancy pregnant childbirth delivery normal",
    "ambulance": "ambulance road",
    "preauth": "preauthorization cashless admission inform approval before notice",
    "pre_post": "prehospitalisation posthospitalisation pre post hospitalisation discharge days",
    "day_care": "daycare procedure",
    "medicines": "medicine pharmacy drug",
    "diagnostics": "test diagnostic scan lab",
}


def passages_of(policy: PolicyText) -> list[Passage]:
    """Sentences (with a little of what follows) and table rows, each under its heading."""
    passages: list[Passage] = []
    body = [s for s in policy.sentences if not s.in_table]
    heading = ""
    for index, sentence in enumerate(body):
        if sentence.is_title:
            heading = sentence.text
        group = [sentence]
        for following in body[index + 1 : index + 3]:
            if following.page != sentence.page or following.is_title:
                break
            if sum(len(s.text) for s in group) >= 140:
                break
            group.append(following)
        passages.append(
            Passage(
                text=" ".join(s.text for s in group),
                heading=heading,
                page=sentence.page,
                line_start=sentence.line_start,
                line_end=max(s.line_end for s in group),
            )
        )
    passages.extend(
        Passage(s.text, "", s.page, s.line_start, s.line_end) for s in policy.sentences if s.in_table
    )
    return passages


def _topic(question: str) -> str | None:
    for code, pattern in _TOPICS:
        if re.search(pattern, question, re.IGNORECASE):
            return code
    return None


def _cited(citation: PlanCitation, score: float = 1.0) -> ChatCitation:
    return ChatCitation(
        page=citation.page,
        line_start=citation.line_start,
        line_end=citation.line_end,
        quote=citation.quote,
        relevance_score=score,
    )


def _topic_answer(
    topic: str, plan: PreAdmissionPlan, words: _Wording
) -> tuple[str, list[PlanCitation]] | None:
    """A sentence built from the planner's facts, or None when the policy does not say."""

    def say(code: str, **params: object) -> str:
        return words.get("chat", code, **params)

    if topic == "room" and plan.room_rent_source:
        source = [plan.room_rent_source]
        parts: list[str] = []
        if plan.max_room_rent_per_day is not None:
            parts.append(say("room_amount", cap_inr=plan.max_room_rent_per_day))
            if plan.room_cap_percent is not None and plan.sum_insured_limit is not None:
                parts.append(
                    say("formula", percent=plan.room_cap_percent, sum_inr=plan.sum_insured_limit)
                )
        elif plan.room_cap_percent is not None:
            parts.append(say("room_percent", percent=plan.room_cap_percent))
            if plan.room_cap_at_most is not None:
                parts.append(say("at_most", cap_inr=plan.room_cap_at_most))
        if plan.room_category == "any_room":
            parts.append(say("any_room"))
        elif plan.room_category:
            parts.append(say("room_category", category=plan.room_category))
        if parts and plan.proportionate_source:
            parts.append(say("proportionate"))
            source.append(plan.proportionate_source)
        return (" ".join(parts), source) if parts else None

    if topic == "icu" and plan.icu_source:
        if plan.icu_cap_per_day is not None:
            return say("icu_amount", cap_inr=plan.icu_cap_per_day), [plan.icu_source]
        if plan.icu_cap_percent is not None:
            return say("icu_percent", percent=plan.icu_cap_percent), [plan.icu_source]
        if re.search(r"\bno\b|actuals", plan.icu_source.quote, re.IGNORECASE):
            return say("icu_no_limit"), [plan.icu_source]

    if topic == "copay" and plan.copay_source and plan.policy_copay_percent is not None:
        if plan.policy_copay_min_age:
            text = say("copay_age", percent=plan.policy_copay_percent, age=plan.policy_copay_min_age)
        else:
            text = say("copay", percent=plan.policy_copay_percent)
        return text, [plan.copay_source]

    if topic == "sum_insured" and plan.sum_insured_source and plan.sum_insured_limit is not None:
        text = say("sum_insured", sum_inr=plan.sum_insured_limit)
        return text, [plan.sum_insured_source]

    if topic == "waiting" and plan.waiting_periods:
        relevant = [w for w in plan.waiting_periods if w.applies_to_procedure]
        chosen = relevant or plan.waiting_periods
        return "; ".join(w.text for w in chosen) + ".", [w.citation for w in chosen]

    codes = {
        "consumables": ("consumables", "consumables_unless_rider"),
        "dental": ("dental",),
        "maternity": ("maternity",),
        "ambulance": ("ambulance",),
    }.get(topic, ())
    for item in plan.not_covered_items:
        if item.code in codes:
            return f"{item.category}: {item.reason}.", [item.citation]
    if topic == "maternity":
        for warning in plan.waiting_periods:
            if warning.code == "maternity_wait":
                return f"{warning.text}.", [warning.citation]
    for covered in plan.covered_items:
        if covered.code == topic:
            return f"{covered.category}: {covered.limit_note}.", [covered.citation]

    if topic == "preauth":
        for step in plan.pre_admission_checklist:
            if step.code == "preauth_timing" and step.citation:
                return step.text, [step.citation]
    return None


def _verdict(quote: str, heading: str) -> str:
    """Say covered or not only when the lines say so outright."""
    text = f"{heading} {quote}"
    if re.search(
        r"not\s+(?:be\s+)?(?:covered|payable|admissible|paid)|non-?payable|\bexcl(?:uded|usions?)\b|\bExcl\s*\d",
        text,
        re.IGNORECASE,
    ):
        return "found_excluded"
    return "found"


def answer_question(
    index: PolicyIndex, request: PolicyChatRequest, llm: PolicyLLM | None = None
) -> PolicyChatResponse:
    """Answer in the script the question is written in, else in the selected language."""
    lang = script_of(request.question) or request.lang
    words = _Wording(lang)
    policy = read_policy_text(index)
    tainted = bool(policy.injected_lines)

    def respond(
        answer: str,
        citations: list[ChatCitation],
        *,
        provider: Literal["llm", "local_extractive"] = "local_extractive",
        flag: bool = tainted,
    ) -> PolicyChatResponse:
        return PolicyChatResponse(
            answer=answer,
            answer_lang=lang,
            supported=bool(citations),
            citations=citations[:4],
            security_flag=flag,
            provider_used=provider,
        )

    def local(answer: str, citations: list[ChatCitation]) -> PolicyChatResponse:
        # "According to the policy PDF you uploaded:" in Telugu and Hindi.
        return respond(f"{words.get('chat', 'according')} {answer}".strip(), citations)

    def refuse(**kwargs: object) -> PolicyChatResponse:
        return respond(words.get("chat", "not_found"), [], **kwargs)  # type: ignore[arg-type]

    if not SecurityGuard().inspect_user_query(request.question).is_safe:
        return respond(words.get("chat", "blocked"), [], flag=True)

    def english(question: str) -> tuple[str, bool]:
        """The question's English search text, and whether some of it was not understood."""
        if script_of(question) is None:
            return question, False
        translated = to_english(question)
        return translated.text, bool(translated.unknown)

    question, not_understood = english(request.question.strip())
    topic = _topic(question)
    if topic is None and not not_understood and not content_terms(question) and request.history:
        # "And for that?" leans on the previous question.
        earlier = [t.content for t in request.history if t.role == "user"]
        if earlier:
            question = f"{english(earlier[-1])[0]} {question}".strip()
            topic = _topic(question)
    # Answering only the part that was understood would answer a different question.
    if not_understood and topic is None:
        question = ""

    passages = passages_of(policy)
    search = PolicySearch(passages)

    if llm is not None and question:
        hits = search.search(question, top_k=8)
        if not hits and topic:
            hits = search.search(_TOPIC_WORDS[topic].split()[0], top_k=8)
        if hits:
            candidates = [hit.passage for hit in hits]
            history = [t.content for t in request.history if t.role == "user"]
            reply = llm.answer(index, candidates, request.question, lang, history)
            if reply is not None:
                supported, text, used = reply
                if not supported:
                    return refuse(provider="llm")
                cited = [
                    ChatCitation(
                        page=candidates[i].page,
                        line_start=candidates[i].line_start,
                        line_end=candidates[i].line_end,
                        quote=index.quote(
                            candidates[i].page, candidates[i].line_start, candidates[i].line_end
                        ),
                        relevance_score=hits[i].score,
                    )
                    for i in used
                ]
                return respond(text, cited, provider="llm")

    if topic:
        specific = [t for t in content_terms(question) if t not in tokens(_TOPIC_WORDS[topic])]
        # A waiting period can be asked about one operation; other topics must be asked plainly.
        if not specific or topic == "waiting":
            procedure = " ".join(specific) or None
            if procedure is None or search.search(procedure, top_k=1):
                plan = build_plan(index, lang=lang, planned_procedure=procedure)
                if found := _topic_answer(topic, plan, words):
                    text, sources = found
                    return local(text, [_cited(source) for source in sources])
            if topic in _AMOUNT_TOPICS:
                return refuse()

    hits = search.search(question, top_k=3)
    if not hits:
        return refuse()
    best = [hit for hit in hits if hit.score >= hits[0].score * 0.75]
    citations: list[ChatCitation] = []
    covered_lines: list[tuple[int, int, int]] = []
    for hit in best:
        p = hit.passage
        if any(
            p.page == page and p.line_start <= end and p.line_end >= start
            for page, start, end in covered_lines
        ):
            continue
        covered_lines.append((p.page, p.line_start, p.line_end))
        citations.append(
            ChatCitation(
                page=p.page,
                line_start=p.line_start,
                line_end=p.line_end,
                quote=index.quote(p.page, p.line_start, p.line_end),
                relevance_score=hit.score,
            )
        )
    verdict = _verdict(citations[0].quote, best[0].passage.heading)
    # A waiting period often sits under "Exclusions" but means covered later, not never.
    if topic == "waiting" or re.search(r"waiting\s+period", citations[0].quote, re.IGNORECASE):
        verdict = "found"
    lead = words.get("chat", verdict)
    return local(lead, citations)
