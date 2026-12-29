"""Find the lines of one policy that answer a question: BM25 and TF-IDF with insurance synonyms.

Runs entirely on this machine. A passage only counts if it actually contains what was asked
about (or a synonym), which is what lets the chatbot say "not found" instead of guessing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer

_PHRASES: tuple[tuple[str, str], ...] = (
    (r"tooth[\s-]?(?:paste|brush)(?:es)?", "toiletry"),
    (r"co[\s-]?pay(?:ment)?s?", "copay"),
    (r"pre[\s-]?existing", "preexisting"),
    (r"pre[\s-]?authori[sz]ation", "preauthorization"),
    (r"day[\s-]?care", "daycare"),
    (r"intensive\s+care(?:\s+unit)?", "icu"),
    (r"non[\s-]?payable", "nonpayable"),
    (r"sum\s+insured", "suminsured"),
    (r"medical\s+practitioners?", "doctor"),
    (r"child\s?birth", "childbirth"),
    (r"out[\s-]?patient", "opd"),
)

# Everyday words and the words insurers use for the same thing.
_SYNONYMS: tuple[tuple[str, ...], ...] = (
    ("room", "accommodation", "boarding", "lodging"),
    ("consumable", "glove", "mask", "disposable", "nonpayable", "syringe", "gauze"),
    ("waiting", "wait", "cooling"),
    ("preexisting", "ped"),
    ("icu", "iccu", "iccu", "intensive"),
    ("dental", "tooth", "teeth", "dentistry"),
    ("maternity", "pregnancy", "pregnant", "childbirth", "delivery", "caesarean", "cesarean"),
    ("ambulance",),
    ("preauthorization", "cashless", "intimation", "intimate", "notify", "inform", "notification"),
    ("cosmetic", "plastic", "aesthetic"),
    ("suminsured", "coverage"),
    ("medicine", "pharmacy", "drug", "medication"),
    ("test", "diagnostic", "scan", "investigation"),
    ("doctor", "surgeon", "consultant", "physician", "anaesthetist"),
    ("excluded", "exclusion", "nonpayable"),
    ("deluxe", "suite", "category"),
    ("spectacle", "glass", "lens", "refractive", "lasik"),
    ("infertility", "ivf", "sterility"),
    ("obesity", "bariatric", "weight"),
    ("ayush", "ayurveda", "ayurvedic", "homeopathy", "homeopathic", "unani", "siddha", "yoga"),
    ("replacement", "replace"),
    ("knee", "joint"),
    ("accident", "accidental"),
    ("diabetes", "diabetic"),
    ("heart", "cardiac"),
    ("kidney", "renal", "urinary"),
    ("cancel", "cancellation", "refund"),
    ("renew", "renewal", "renewability"),
    ("complaint", "grievance", "ombudsman"),
    ("document", "documentation"),
    ("newborn", "infant", "baby"),
)

_STOPWORDS = frozenset(
    ["a", "an", "the", "is", "are", "was", "be", "been", "am", "do", "doe", "did", "can", "will", "would", "could", "should", "shall", "may", "might", "must", "it", "this", "that", "these", "those", "and", "or", "if", "with", "by", "under", "about", "of", "for", "in", "on", "to", "from", "at", "as", "what", "how", "much", "many", "long", "when", "where", "which", "who", "whom", "why", "any", "some", "all", "i", "we", "me", "my", "our", "us", "you", "your", "they", "their", "its", "he", "she", "his", "her", "policy", "insurance", "insurer", "plan", "cover", "covered", "covering", "pay", "paid", "payable", "claim", "claimed", "reimburse", "reimbursed", "reimbursement", "hospital", "hospitalisation", "hospitalization", "hospitalised", "hospitalized", "max", "maximum", "limit", "limited", "amount", "per", "day", "there", "please", "tell", "give", "show", "explain", "mean", "know", "need", "get", "got", "have", "has", "having", "happen", "happens", "happened", "take", "taken", "taking", "allowed", "eligible", "expense", "expens", "charge", "charg", "benefit", "treatment", "cost", "detail", "details", "much", "money", "rupee", "rs", "inr", "admitted", "not", "no", "yes", "also", "only", "upto", "up", "into", "than", "then", "them"]
)


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokens(text: str) -> list[str]:
    lowered = text.lower()
    for pattern, word in _PHRASES:
        lowered = re.sub(rf"\b{pattern}\b", word, lowered)
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", lowered)]


_GROUPS: dict[str, frozenset[str]] = {}
for _group in _SYNONYMS:
    _stemmed = frozenset(_stem(word) for word in _group)
    for _word in _stemmed:
        _GROUPS[_word] = _GROUPS.get(_word, frozenset()) | _stemmed


def synonyms(term: str) -> frozenset[str]:
    return _GROUPS.get(term, frozenset()) | {term}


def content_terms(question: str) -> list[str]:
    """The words that say what is being asked about."""
    found: list[str] = []
    for word in tokens(question):
        if word not in _STOPWORDS and len(word) > 1 and word not in found:
            found.append(word)
    return found


@dataclass(frozen=True)
class Passage:
    text: str
    heading: str
    page: int
    line_start: int
    line_end: int


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float  # 0 to 1


class PolicySearch:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.passages = list(passages)
        self._words = [tokens(f"{p.heading} {p.text}") for p in self.passages]
        self._sets = [frozenset(words) for words in self._words]
        self._vocabulary = frozenset().union(*self._sets) if self._sets else frozenset()
        if self.passages:
            self._bm25 = BM25Okapi([words or ["-"] for words in self._words])
            self._vectorizer = TfidfVectorizer(analyzer=lambda words: words)
            self._matrix = self._vectorizer.fit_transform([w or ["-"] for w in self._words])

    def search(self, question: str, top_k: int = 4) -> list[Hit]:
        terms = content_terms(question)
        if not terms or not self.passages:
            return []
        # Something the document never mentions cannot be answered from it.
        if any(not (synonyms(term) & self._vocabulary) for term in terms):
            return []
        query = [word for term in terms for word in synonyms(term)]
        wants_meaning = re.search(r"\bmean|\bdefin", question, re.IGNORECASE) is not None
        bm25 = self._bm25.get_scores(query)
        cosine = (self._matrix @ self._vectorizer.transform([query]).T).toarray().ravel()
        top_bm25 = max(float(bm25.max()), 1e-9)
        needed = len(terms) if len(terms) <= 2 else len(terms) - 1

        hits: list[Hit] = []
        for index, words in enumerate(self._sets):
            # A dictionary entry names a thing without saying whether it is covered.
            text = self.passages[index].text
            if not wants_meaning and re.search(r"^.{0,90}?\b(?:means|mean)\b", text):
                continue
            matched = sum(1 for term in terms if synonyms(term) & words)
            if matched < needed:
                continue
            exact = sum(1 for term in terms if term in words) / len(terms)
            score = (
                0.4 * max(0.0, float(bm25[index])) / top_bm25
                + 0.25 * float(cosine[index])
                + 0.25 * matched / len(terms)
                + 0.1 * exact
            )
            hits.append(Hit(self.passages[index], round(min(1.0, score), 3)))
        hits.sort(key=lambda hit: -hit.score)
        return hits[:top_k]
