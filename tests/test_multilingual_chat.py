"""Telugu and Hindi questions about an English policy."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from services.gateway.multilingual import script_of, to_english
from services.gateway.policy_chat import PolicyChatRequest, PolicyChatResponse, answer_question
from services.gateway.policy_llm import PolicyLLM
from services.gateway.pre_admission import build_plan
from services.model_service.client import LLMClient
from services.rag_service.line_index import PolicyIndex, build_index

DEMO = Path(__file__).resolve().parent.parent / "data/sample/trap_demo/trap_policy_5000_cap.pdf"
SCRIPT = {"te": re.compile(r"[\u0c00-\u0c7f]"), "hi": re.compile(r"[\u0900-\u097f]")}
NOT_FOUND = {
    "te": "అప్‌లోడ్ చేసిన పాలసీ PDFలో ఈ సమాచారం కనిపించలేదు.",
    "hi": "अपलोड की गई पॉलिसी PDF में यह जानकारी नहीं मिली।",
}


@pytest.fixture(scope="module")
def index() -> PolicyIndex:
    return build_index(DEMO)


def _ask(index: PolicyIndex, question: str, lang: str = "en", **kwargs: Any) -> PolicyChatResponse:
    llm = kwargs.pop("llm", None)
    request = PolicyChatRequest(doc_id=index.doc_id, question=question, lang=lang, **kwargs)
    return answer_question(index, request, llm)


@pytest.mark.parametrize(
    ("question", "english"),
    [
        ("రూమ్ రెంట్ లిమిట్ ఎంత?", "room rent"),
        ("గది అద్దె పరిమితి ఎంత?", "room rent"),
        ("कमरे का किराया कितना है?", "room rent"),
        ("वेटिंग पीरियड कितना है?", "waiting period"),
        ("प्रतीक्षा अवधि क्या है?", "waiting period"),
        ("ఐసీయూ పరిమితి ఎంత?", "icu"),
        ("आईसीयू की सीमा क्या है?", "icu"),
        ("కో-పే ఎంత?", "co-pay"),
        ("सह-भुगतान कितना है?", "co-pay"),
        ("సమ్ ఇన్ష్యూర్డ్ ఎంత?", "sum insured"),
        ("बीमा राशि कितनी है?", "sum insured"),
        ("దంత చికిత్స కవర్ అవుతుందా?", "dental"),
        ("क्या दांत का इलाज कवर है?", "dental"),
        ("ప్రసవం కవర్ అవుతుందా?", "maternity"),
        ("क्या मातृत्व खर्च मिलेगा?", "maternity"),
        ("అంబులెన్స్ ఖర్చు ఇస్తారా?", "ambulance"),
        ("डिस्चार्ज के कागज", "discharge documents"),
        ("మాస్కులకు బీమా ఉందా?", "consumables"),
        ("क्या उपभोग्य वस्तुएं कवर हैं?", "consumables"),
        ("दवा का खर्च मिलेगा?", "medicines"),
    ],
)
def test_telugu_and_hindi_terms_become_english(question: str, english: str) -> None:
    assert to_english(question).text.lower().startswith(english)


def test_script_detection() -> None:
    assert script_of("रूम रेंट") == "hi"
    assert script_of("ICU పరిమితి ఎంత?") == "te"
    assert script_of("What is the ICU limit?") is None


@pytest.mark.parametrize(
    ("question", "lang"),
    [("రూమ్ రెంట్ లిమిట్ ఎంత?", "te"), ("कमरे का किराया कितना है?", "hi")],
)
@pytest.mark.parametrize("selected", ["same", "en"])
def test_answer_is_in_the_question_language_with_exact_lines(
    index: PolicyIndex, question: str, lang: str, selected: str
) -> None:
    reply = _ask(index, question, lang if selected == "same" else "en")
    assert reply.supported
    assert reply.answer_lang == lang
    assert SCRIPT[lang].search(reply.answer) and "₹5,000" in reply.answer
    assert reply.answer.startswith(("అప్‌లోడ్ చేసిన పాలసీ PDF ప్రకారం", "अपलोड की गई पॉलिसी PDF के अनुसार"))
    for c in reply.citations:
        assert c.quote == index.quote(c.page, c.line_start, c.line_end)
        assert not SCRIPT[lang].search(c.quote)  # the proof stays word for word


def test_selected_language_applies_to_an_english_question(index: PolicyIndex) -> None:
    reply = _ask(index, "What is the room rent limit?", "te")
    assert reply.answer_lang == "te" and SCRIPT["te"].search(reply.answer)
    english = _ask(index, "What is the room rent limit?")
    assert english.answer.startswith("Room rent is limited")


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("పెంపుడు జంతువుల సర్జరీకి బీమా ఉందా?", "te"),
        ("क्या बाल प्रत्यारोपण कवर है?", "hi"),
        ("को-पे कितना है?", "hi"),
        ("వెయిటింగ్ పీరియడ్ ఎంత?", "te"),
    ],
)
def test_refusals_are_translated_and_never_guessed(
    index: PolicyIndex, question: str, lang: str
) -> None:
    reply = _ask(index, question)
    assert not reply.supported and reply.citations == []
    assert reply.answer == NOT_FOUND[lang]


def test_history_does_not_answer_a_question_that_was_not_understood(index: PolicyIndex) -> None:
    history = [{"role": "user", "content": "कमरे का किराया कितना है?"}]
    assert not _ask(index, "और बाल प्रत्यारोपण?", history=history).supported
    assert _ask(index, "और?", history=history).supported


def test_waiting_periods_are_never_reported_as_not_covered(tmp_path: Path) -> None:
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    body = getSampleStyleSheet()["Normal"]
    path = tmp_path / "w.pdf"
    SimpleDocTemplate(str(path)).build(
        [
            Paragraph(line, body)
            for line in (
                "D. EXCLUSIONS",
                "36 Months waiting period",
                "1. Treatment for joint replacement unless arising from accident",
            )
        ]
    )
    reply = _ask(build_index(path), "మోకాలి మార్పిడికి వెయిటింగ్ పీరియడ్ ఎంత?")
    assert reply.supported and "36" in reply.answer
    assert "వర్తించదు" not in reply.answer


@pytest.mark.parametrize("marker", ["", "i. ", "(ii) ", "2. ", "A) "])
def test_waiting_list_heading_keeps_every_digit(tmp_path: Path, marker: str) -> None:
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    body = getSampleStyleSheet()["Normal"]
    path = tmp_path / "m.pdf"
    lines = (f"{marker}36 Months waiting period", "1. Treatment for joint replacement")
    SimpleDocTemplate(str(path)).build([Paragraph(line, body) for line in lines])
    plan = build_plan(path)
    assert [w.params["months"] for w in plan.waiting_periods] == [36]


class _FakeClient(LLMClient):
    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.system = ""

    def chat(self, messages: Any, **_: Any) -> Any:  # type: ignore[override]
        self.system = messages[0]["content"]
        content = json.dumps({"supported": True, "answer": self.answer, "used": [1]})
        return type("R", (), {"content": content, "estimated_cost_usd": 0.0})()


def test_llm_must_answer_in_the_requested_script(index: PolicyIndex) -> None:
    good = _FakeClient("గది అద్దె పరిమితి రోజుకు ₹5,000.")
    reply = _ask(index, "రూమ్ రెంట్ లిమిట్ ఎంత?", llm=PolicyLLM(good))
    assert reply.provider_used == "llm" and reply.answer_lang == "te"
    assert "Telugu script" in good.system

    english = _FakeClient("The room rent limit is ₹5,000.")
    fallback = _ask(index, "రూమ్ రెంట్ లిమిట్ ఎంత?", llm=PolicyLLM(english))
    assert fallback.provider_used == "local_extractive" and SCRIPT["te"].search(fallback.answer)
