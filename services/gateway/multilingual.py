"""Telugu and Hindi questions about an English policy: find the English terms they ask about.

Offline and dictionary-based. Words that are neither a known insurance term nor an ordinary
question word are reported as unknown, so the chatbot can refuse instead of answering a
different question from the one that was asked.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from services.model_service.audit_schemas import AppealLanguageCode

_TELUGU = re.compile(r"[\u0c00-\u0c7f]")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_INDIC = "\u0900-\u097f\u0c00-\u0c7f"
# danda and double danda are punctuation, not parts of a word
_PUNCTUATION = str.maketrans({"\u0964": " ", "\u0965": " "})


def script_of(text: str) -> AppealLanguageCode | None:
    """`te` or `hi` when the text is written in that script."""
    telugu, hindi = len(_TELUGU.findall(text)), len(_DEVANAGARI.findall(text))
    if not telugu and not hindi:
        return None
    return "te" if telugu >= hindi else "hi"


def _normalise(text: str) -> str:
    """Fold the spelling differences people actually type: nukta, joiners, chandrabindu."""
    folded = unicodedata.normalize("NFD", text.translate(_PUNCTUATION))
    for mark in ("\u093c", "\u200c", "\u200d"):
        folded = folded.replace(mark, "")
    return folded.replace("\u0901", "\u0902")


# (English term, spellings). Longer phrases come first. A spelling also matches its suffixed
# forms, so "సర్జరీ" covers "సర్జరీకి".
_TERMS: tuple[tuple[str, str], ...] = (
    ("room rent", "రూమ్ రెంట్|రూం రెంట్|గది అద్దె|రూమ్ అద్దె|గది కిరాయి|रूम रेंट|कमरे का किराया|कमरे के किराए|कमरा किराया|कमरे का भाड़ा"),
    ("pre-existing disease waiting period", "ముందే ఉన్న|ముందస్తు వ్యాధ|पहले से मौजूद|पहले से बीमारी|पहले की बीमारी"),
    ("waiting period", "వెయిటింగ్ పీరియడ్|వెయిటింగ్|నిరీక్షణ కాలం|వేచి ఉండే|प्रतीक्षा अवधि|प्रतीक्षा|वेटिंग पीरियड|वेटिंग|इंतज़ार"),
    ("grace period", "గ్రేస్ పీరియడ్|ग्रेस पीरियड"),
    ("knee replacement", "మోకాలి మార్పిడి|మోకాలు మార్పిడి|घुटना बदल|घुटने बदल|घुटने का प्रत्यारोपण"),
    ("joint replacement", "కీళ్ల మార్పిడి|కీళ్ళ మార్పిడి|जोड़ बदल|जोड़ प्रत्यारोपण"),
    ("sum insured", "సమ్ ఇన్ష్యూర్డ్|సమ్ ఇన్సూర్డ్|సమ్ అష్యూర్డ్|బీమా మొత్తం|सम इंश्योर्ड|सम एश्योर्ड|बीमा राशि|बीमित राशि"),
    ("co-pay", "కో-పే|కో పే|కోపే|సహ చెల్లింపు|को-पे|को पे|कोपे|सह-भुगतान|सह भुगतान"),
    ("icu", "ఐసీయూ|ఐసియు|ఐ.సి.యు|आईसीयू|आई.सी.यू|गहन चिकित्सा"),
    ("deluxe", "డీలక్స్|डीलक्स"),
    ("room category", "రూమ్|రూం|గది|कमरा|कमरे|रूम"),
    ("consumables", "కన్జ్యూమబుల్|కన్స్యూమబుల్|డిస్పోజబుల్|గ్లోవ్స్|గ్లవ్స్|చేతి తొడుగు|మాస్క్|कंज़्यूमेबल|कंज्यूमेबल|डिस्पोज़ेबल|उपभोग्य|दस्ताने|ग्लव्स|मास्क"),
    ("medicines", "మందు|ఔషధ|దవా|दवा|औषधि"),
    ("dental", "డెంటల్|దంత|పళ్ల|పళ్ళ|डेंटल|दांत|दाँत|दंत"),
    ("maternity", "మెటర్నిటీ|ప్రసవ|ప్రసూతి|డెలివరీ|గర్భ|కాన్పు|मैटरनिटी|मातृत्व|प्रसव|प्रसूति|डिलीवरी|गर्भ"),
    ("ambulance", "అంబులెన్స్|अम्बुलेंस|एम्बुलेंस|एंबुलेंस"),
    ("discharge", "డిశ్చార్జ్|డిశ్చార్జి|डिस्चार्ज"),
    ("cashless", "క్యాష్‌లెస్|క్యాష్ లెస్|నగదు రహిత|कैशलेस"),
    ("pre-authorisation", "ప్రీ ఆథరైజేషన్|ముందస్తు అనుమతి|प्री-ऑथराइजेशन|पूर्व अनुमति"),
    ("cataract", "కంటి శుక్ల|శుక్ల|క్యాటరాక్ట్|मोतियाबिंद|कैटरेक्ट"),
    ("hernia", "హెర్నియా|हर्निया"),
    ("gallstone", "పిత్తాశయ|पित्त की पथरी"),
    ("kidney", "కిడ్నీ|మూత్రపిండ|किडनी|गुर्द"),
    ("heart", "గుండె|हृदय|दिल"),
    ("cancer", "క్యాన్సర్|कैंसर"),
    ("diabetes", "మధుమేహ|షుగర్|डायबिटीज|मधुमेह|शुगर"),
    ("accident", "ప్రమాద|యాక్సిడెంట్|दुर्घटना|एक्सीडेंट"),
    ("newborn", "నవజాత|नवजात"),
    ("ayurveda", "ఆయుష్|ఆయుర్వేద|आयुष|आयुर्वेद"),
    ("opd", "ఓపీడీ|ओपीडी"),
    ("day care", "డే కేర్|డే-కేర్|डे केयर|डे-केयर"),
    ("tests", "పరీక్ష|టెస్ట్|టెస్టు|जांच|टेस्ट"),
    ("surgery", "సర్జరీ|శస్త్రచికిత్స|ఆపరేషన్|सर्जरी|ऑपरेशन|शल्य"),
    ("renewal", "రెన్యువల్|పునరుద్ధరణ|रिन्यू|नवीनीकरण"),
    ("cancel", "రద్దు|रद्द"),
    ("complaint", "ఫిర్యాదు|शिकायत"),
    ("summary", "సమ్మరీ|सारांश|समरी"),
    ("documents", "పత్రాలు|డాక్యుమెంట్|दस्तावेज़|कागज"),
    ("cosmetic", "కాస్మెటిక్|कॉस्मेटिक"),
    ("infertility", "సంతానలేమి|बांझपन"),
    ("obesity", "స్థూలకాయ|मोटापा"),
    ("spectacles", "కళ్లద్దాల|కళ్ళద్దాల|चश्मा|चश्मे"),
    ("pre-hospitalisation", "ఆసుపత్రికి ముందు|अस्पताल से पहले"),
    ("post-hospitalisation", "డిశ్చార్జ్ తర్వాత|डिस्चार्ज के बाद|अस्पताल के बाद"),
)

# Ordinary words of a question, which say nothing about what is being asked for.
_FILLER = """
ఎంత ఎంతవరకు ఎన్ని ఏమిటి ఏంటి ఏది ఏమైనా ఎలా ఎప్పుడు ఎక్కడ ఉందా ఉంది ఉన్నాయా ఉన్న ఉంటుంది ఉంటుందా
ఉంటే కవర్ అవుతుంది అవుతుందా వర్తిస్తుంది వర్తిస్తుందా వర్తించే బీమా పాలసీ లిమిట్ పరిమితి రోజు రోజుకు
రోజులు నెల నెలలు సంవత్సరం సంవత్సరాలు పీరియడ్ కాలం నా నాకు మా మాకు నేను మేము ఈ ఆ దీనికి దానికి దీని
కోసం గురించి చెప్పండి చెప్పు ఇస్తారా ఇస్తుంది చెల్లిస్తారా చెల్లిస్తుంది చెల్లిస్తుందా చెల్లించాలి
కట్టాలి ఖర్చు ఖర్చులు ఛార్జీ ఛార్జీలు మొత్తం లో కి కు వరకు గరిష్ట గరిష్ఠ ఎక్కువ తక్కువ కంటే మరియు
లేదా చికిత్స ఆసుపత్రి హాస్పిటల్ పొందవచ్చా వస్తుందా లభిస్తుందా పడుతుందా అయితే కాదా తీసుకుంటే
ఖరీదైన ప్రకారం రేటు అద్దె ముందు తర్వాత
क्या कितना कितनी कितने कौन कैसे कब कहां है हैं हो होता होती होगा होगी मेरा मेरी मेरे मुझे हमारा यह वह
इस उस का की के को में से पर तक लिए बारे बताइए बताओ बताएं बताएँ पॉलिसी बीमा कवर कवरेज शामिल मिलेगा
मिलता मिलती मिलेगी देगी देता देती देंगे सीमा लिमिट रोज़ प्रतिदिन दिन महीने साल अवधि पीरियड खर्च
खर्चा चार्ज रकम राशि इलाज अस्पताल हॉस्पिटल अधिकतम ज़्यादा कम और या भी नहीं न कुछ कोई सकता सकते सकती
करता करती करेगी करेगा लगता लगेगा देना पड़ेगा मैं हम भर्ती लागू अगर तो तब महंगा लेने लूं एक किराया
पहले बाद कर हूं हूँ चाहिए ज़रूरी जरूरत
కావాలా కావాలి అవసరం అవసరమా ఇవ్వాలా చేయవచ్చా చేసుకోవచ్చా
"""
_FILLER_WORDS = frozenset(_normalise(_FILLER).split())
# Telugu and Hindi add endings to words, so a long enough filler word also covers its forms.
_FILLER_STEMS = tuple(word for word in _FILLER_WORDS if len(word) >= 5)

def _stem(spelling: str) -> str:
    """Without a final virama, so endings can attach: మాస్క్ also matches మాస్కులకు."""
    return _normalise(spelling).rstrip("\u094d\u0c4d")


_TERM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (
        english,
        re.compile(
            rf"(?<![{_INDIC}])(?:{'|'.join(re.escape(_stem(s)) for s in spellings.split('|'))})"
            rf"[{_INDIC}]*"
        ),
    )
    for english, spellings in _TERMS
)


@dataclass(frozen=True)
class EnglishQuery:
    text: str  # the English terms asked about, plus any English words already typed
    unknown: tuple[str, ...]  # Telugu or Hindi words that could not be understood


def to_english(question: str) -> EnglishQuery:
    remaining = _normalise(question)
    terms: list[tuple[int, str]] = []
    for english, pattern in _TERM_PATTERNS:
        for match in pattern.finditer(remaining):
            terms.append((match.start(), english))
        # Blank out in place, so positions stay comparable and nothing matches twice.
        remaining = pattern.sub(lambda m: " " * len(m.group(0)), remaining)
    latin = [(m.start(), m.group(0)) for m in re.finditer(r"[A-Za-z][A-Za-z0-9-]*", remaining)]
    unknown = tuple(
        word
        for word in re.findall(rf"[{_INDIC}]+", remaining)
        if word not in _FILLER_WORDS and not word.startswith(_FILLER_STEMS)
    )
    ordered = dict.fromkeys(word for _, word in sorted([*terms, *latin]))
    return EnglishQuery(" ".join(ordered), unknown)
