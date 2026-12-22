"""Romanised Telugu (Tenglish) detection and retrieval query expansion.

Translates/normalizes Telugu words written in the English (Latin) alphabet into
canonical English + Telugu electricity-distribution equivalents strictly for
embedding lookup and lexical reranking.

Notes:
- Leaves pure English queries untouched.
- Never modifies stored documents or the original `question` returned in the API.
- Applies lightweight phonetic normalization (e.g. `th->t`, `dh->d`, `aa->a`,
  `ee->i`, `oo->u`, doubled consonants) so common spelling variants like
  `takkuva`/`thakkuva`/`takuva` or `vaste`/`vasthe`/`osthe` all match reliably.
"""

from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple

_TELUGU_CHAR_RE = re.compile(r"[\u0C00-\u0C7F]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:-[A-Za-z0-9]+)*")


def _phonetic_key(word: str) -> str:
    """Normalize common Romanised Telugu spelling variations for fuzzy matching."""
    w = word.lower().strip()
    if len(w) <= 2:
        return w
    # Protect hyphenated asset IDs like t-04, f-12
    if "-" in w:
        return w
    replacements = [
        ("ph", "f"),
        ("th", "t"),
        ("dh", "d"),
        ("bh", "b"),
        ("kh", "k"),
        ("gh", "g"),
        ("chh", "ch"),
        ("sh", "s"),
        ("aa", "a"),
        ("ee", "i"),
        ("oo", "u"),
        ("ou", "au"),
        ("ow", "au"),
        ("yy", "y"),
        ("vv", "v"),
        ("kk", "k"),
        ("tt", "t"),
        ("dd", "d"),
        ("pp", "p"),
        ("ll", "l"),
        ("nn", "n"),
        ("mm", "m"),
        ("rr", "r"),
        ("ss", "s"),
    ]
    for src, dst in replacements:
        w = w.replace(src, dst)
    # Common trailing vowel variants in Tenglish
    if w.endswith("ie"):
        w = w[:-2] + "i"
    return w


# Multi-word Romanised Telugu phrases -> (canonical English terms, Telugu terms)
_PHRASE_MAP: List[Tuple[str, str]] = [
    ("takkuva voltage", "low voltage తక్కువ వోల్టేజ్"),
    ("low voltage vaste", "low voltage complaint power outage verification తక్కువ వోల్టేజ్"),
    ("voltage takkuva", "low voltage తక్కువ వోల్టేజ్"),
    ("current poindi", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("current poyindi", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("current ledu", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("current ravatledu", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("power poindi", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("power poyindi", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("vidyut poindi", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("vidyut ledu", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("vidyut antarayam", "power outage supply interruption విద్యుత్ అంతరాయం"),
    ("vidyut punarudharana", "power restoration supply restored field verification విద్యుత్ పునరుద్ధరణ"),
    ("power vachindi", "power restoration supply restored field verification"),
    ("current vachindi", "power restoration supply restored field verification"),
    ("load ekkuva", "high load overload loading alert"),
    ("overload ayite", "overload alert investigation procedure maintenance"),
    ("overload vaste", "overload alert investigation procedure maintenance"),
    ("ekkuva load", "high load overload alert"),
    ("malli malli", "repeated recurring multiple"),
    ("em cheyali", "procedure steps action investigation guidelines"),
    ("emi cheyali", "procedure steps action investigation guidelines"),
    ("ela cheyali", "procedure steps how to verification guidelines"),
    ("cheppavacha", "confirm conclude declare verify"),
    ("nirdharinchavacha", "confirm conclude outage verification"),
    ("nirdharana", "verification confirmation authorised"),
    ("field lo check", "field verification inspection on-site crew"),
    ("field check", "field verification inspection on-site crew"),
    ("maramatu panulu", "maintenance work scheduled maintenance procedures"),
    ("line tegindi", "downed line safety hazard emergency priority"),
    ("line cut", "power outage supply interruption feeder"),
    ("sparking vastundi", "sparking safety hazard emergency priority"),
    ("poga vastundi", "smoke overheating safety hazard emergency priority"),
    ("chala mandi", "multiple consumers clustered complaints"),
    ("endaro consumers", "multiple consumers clustered complaints"),
    ("consumer ki em cheppali", "consumer communication guidelines advisory message"),
    ("consumer ki", "consumer communication advisory"),
    ("evari dagara", "escalation authority lead operations"),
    ("evariki cheppali", "escalation notify operations lead"),
    ("sayantram", "evening peak demand summer"),
    ("vesavi kalam", "summer peak demand"),
    ("enda kalam", "summer peak demand"),
]

# Single Romanised Telugu tokens -> canonical English + Telugu equivalents
_WORD_MAP: Dict[str, str] = {
    # Electrical / distribution nouns
    "vidyut": "electricity power supply విద్యుత్",
    "vidyuttu": "electricity power supply విద్యుత్",
    "current": "power electricity supply",
    "karent": "power electricity supply",
    "firyadu": "complaint report ఫిర్యాదు",
    "firyaadu": "complaint report ఫిర్యాదు",
    "phiryadu": "complaint report ఫిర్యాదు",
    "complaint": "complaint report ఫిర్యాదు",
    "samasya": "issue fault problem",
    "antarayam": "outage interruption అంతరాయం",
    "outage": "outage interruption",
    "punarudharana": "restoration restored పునరుద్ధరణ",
    "punaruddarana": "restoration restored పునరుద్ధరణ",
    "maramatu": "maintenance repair inspection",
    "marammatu": "maintenance repair inspection",
    "maramathu": "maintenance repair inspection",
    "taniki": "inspection verification check",
    "thaniki": "inspection verification check",
    "tanikhi": "inspection verification check",
    "parishilana": "review inspection investigation పరిశీలన",
    "pariharam": "resolution mitigation procedure",
    "hecharika": "alert warning notice",
    "adhikari": "authorised personnel officer",
    "adhikarulu": "authorised personnel operations team",
    "sibbandi": "field crew personnel staff",
    "viniyogadarulu": "consumers customers వినియోగదారులు",
    "viniyogadarudu": "consumer customer వినియోగదారుడు",
    "kalam": "season period",
    "vesavi": "summer peak",
    "enda": "summer heat",
    "sayantram": "evening peak",
    "raatri": "night evening",
    "suraksha": "safety protective equipment",
    "pramadam": "hazard emergency safety",
    "poga": "smoke overheating",
    "tegindi": "downed broken line",
    "kalindi": "burnt overheating fault",
    "veligindi": "sparking overheating",
    "konaledu": "not resolved",
    "nirdharana": "verification confirmation",
    "pramanam": "standard limit threshold",
    "parimiti": "operating limit threshold band",
    "sambandham": "related mapping correlation",
    "karanam": "cause root cause",
    "vivaralu": "details readings telemetry",
    "samacharam": "information update communication",
    "margadarsakam": "guideline procedure మార్గదర్శకం",
    "margadarshakam": "guideline procedure మార్గదర్శకం",
    "niyamalu": "rules guidelines escalation",
    "padhati": "procedure process steps",
    "paddhati": "procedure process steps",
    "pranalika": "plan scheduling maintenance",
    "praadhanyata": "priority prioritisation",
    "pradhanyata": "priority prioritisation",
    # Qualifiers / verbs / connectors strongly signaling Tenglish
    "takkuva": "low reduced తక్కువ",
    "thakkuva": "low reduced తక్కువ",
    "takuva": "low reduced తక్కువ",
    "ekkuva": "high overload excess",
    "yekkuva": "high overload excess",
    "ekuva": "high overload excess",
    "malli": "repeated recurring",
    "marala": "repeated recurring",
    "chala": "multiple high severe",
    "baaga": "high severe",
    "vaste": "occurs reported triggered",
    "vasthe": "occurs reported triggered",
    "osthe": "occurs reported triggered",
    "oste": "occurs reported triggered",
    "vacchindi": "occurred restored",
    "vachindi": "occurred restored",
    "ochindi": "occurred restored",
    "ayite": "if when condition",
    "aithe": "if when condition",
    "ayithe": "if when condition",
    "ayte": "if when condition",
    "poindi": "outage lost interruption",
    "poyindi": "outage lost interruption",
    "poyindhi": "outage lost interruption",
    "poindhi": "outage lost interruption",
    "cheyali": "procedure steps action should do",
    "cheyyali": "procedure steps action should do",
    "cheyala": "should do required verification",
    "cheyyala": "should do required verification",
    "cheppali": "communicate inform advisory tell",
    "cheppavacha": "can claim conclude confirm",
    "cheppakudadu": "do not claim must not tell",
    "teliyajeyali": "communicate notify inform",
    "nirdharinchali": "verify confirm",
    "nirdharinchakudadu": "do not conclude without verification",
    "nirdharinchavacha": "can confirm conclude outage",
    "chudali": "inspect check review",
    "choodali": "inspect check review",
    "parishkarinchali": "resolve handle",
    "pampali": "dispatch send escalate",
    "tisukovali": "take action follow",
    "teesukovali": "take action follow",
    "pattukovali": "check measure",
    "kolavali": "measure readings voltage current",
    "vachaya": "reported arrived",
    "jarigindi": "occurred happened",
    "jarigindha": "occurred happened",
    "jariginda": "occurred happened",
    "undha": "is there available",
    "unda": "is there available",
    "undi": "present active",
    "ledu": "no not missing",
    "lekapothe": "otherwise without",
    "lekunda": "without",
    "tarvata": "after following",
    "taruvatha": "after following",
    "mundu": "before prior pre-dispatch",
    "ventane": "immediately urgent priority",
    "anukoni": "assuming concluding",
    "kadu": "not false",
    "kaadu": "not false",
    "ani": "",
    "leka": "or",
    "mariyu": "and",
    "gurinchi": "about regarding",
    "kosam": "for",
    "lo": "in",
    "ki": "to",
    "ku": "to",
    "nundi": "from",
    "nunchi": "from",
    "enti": "what",
    "emi": "what",
    "em": "what",
    "ela": "how",
    "enduku": "why",
    "epudu": "when",
    "appudu": "then when",
    "evaru": "who authority",
    "evariki": "whom escalate",
    "ekkada": "where location",
    "manam": "we",
    "nenu": "i",
    "vallu": "they crew",
    "maa": "our",
    "maaku": "us",
    "oka": "one single",
    "rendu": "two",
    "chudandi": "check review",
    "ivvali": "give provide advisory",
    "avuthundi": "happening occurring",
    "avutundi": "happening occurring",
    "avvachu": "may reach possible",
    "ravatledu": "not coming outage",
    "ratledu": "not coming outage",
    "velagatledu": "no power outage",
    "thagginchali": "reduce balance load",
    "penchali": "increase escalate",
    "aagipoyindi": "tripped stopped outage",
    "agipoyindi": "tripped stopped outage",
    "pelindi": "fault tripped failure",
    "madipoindi": "burnt overheating failure",
}

# Build phonetically indexed lookup tables once at module load
_PHONETIC_WORD_MAP: Dict[str, str] = {}
for _k, _v in _WORD_MAP.items():
    _PHONETIC_WORD_MAP[_k] = _v
    _PHONETIC_WORD_MAP[_phonetic_key(_k)] = _v

_PHONETIC_PHRASE_MAP: List[Tuple[List[str], str, str]] = [
    ([_phonetic_key(tok) for tok in phrase.split()], phrase, expansion)
    for phrase, expansion in _PHRASE_MAP
]

# High-signal Romanised Telugu markers used to avoid false positives on pure English
_ROMANISED_MARKERS: Set[str] = {
    _phonetic_key(k)
    for k in {
        "takkuva", "thakkuva", "ekkuva", "yekkuva", "vaste", "vasthe", "osthe",
        "ayite", "aithe", "ayithe", "poindi", "poyindi", "poyindhi", "vidyut",
        "firyadu", "phiryadu", "cheyali", "cheyyali", "cheyala", "cheppavacha",
        "cheppali", "nirdharinchavacha", "nirdharinchali", "nirdharana", "chudali",
        "maramatu", "maramathu", "taniki", "thanikhi", "parishilana", "hecharika",
        "punarudharana", "antarayam", "viniyogadarulu", "adhikari", "adhikarulu",
        "sibbandi", "margadarsakam", "padhati", "paddhati", "jarigindi", "jariginda",
        "ravatledu", "ratledu", "tegindi", "aagipoyindi", "madipoindi", "malli",
        "ventane", "lekunda", "tarvata", "taruvatha", "sayantram", "vesavi",
        "enti", "emi", "ela", "enduku", "evariki", "avuthundi", "avvachu",
        "kadu", "kaadu", "ledu", "undi", "unda", "undha", "ani", "leka",
        "gurinchi", "kosam", "em", "teliyajeyali", "samasya", "samacharam",
        "pariharam", "parimiti", "niyamalu", "praadhanyata", "pradhanyata",
    }
}


def detect_query_language(text: str) -> str:
    """Classify query as 'telugu', 'romanised_telugu', 'mixed_telugu_english', or 'english'."""
    if not text:
        return "english"
    has_telugu_script = bool(_TELUGU_CHAR_RE.search(text))
    latin_tokens = [t.lower() for t in _LATIN_WORD_RE.findall(text)]
    phonetic_tokens = {_phonetic_key(t) for t in latin_tokens}
    romanised_hits = phonetic_tokens & _ROMANISED_MARKERS

    if has_telugu_script and latin_tokens:
        return "mixed_telugu_english"
    if has_telugu_script:
        return "telugu"
    if romanised_hits:
        return "romanised_telugu"
    return "english"


def expand_romanised_telugu_query(question: str) -> Tuple[str, Dict[str, object]]:
    """Expand Romanised Telugu (Tenglish) terms into canonical English + Telugu terms.

    Returns:
        `(expanded_query, info_dict)` where `expanded_query` equals `question`
        unchanged when no Romanised Telugu terms are detected.
    """
    language = detect_query_language(question)
    raw_tokens = [t.lower() for t in _LATIN_WORD_RE.findall(question)]
    norm_tokens = [_phonetic_key(t) for t in raw_tokens]

    # Only run Tenglish expansion when Romanised Telugu is detected
    if language not in {"romanised_telugu", "mixed_telugu_english"}:
        return question, {
            "language": language,
            "expanded": False,
            "matched_terms": [],
            "added_terms": [],
        }

    matched_terms: List[str] = []
    added_tokens: List[str] = []
    existing_lower: Set[str] = set(raw_tokens)

    def _add_expansion(source_label: str, expansion_text: str) -> None:
        if source_label not in matched_terms:
            matched_terms.append(source_label)
        for tok in expansion_text.split():
            tok_lower = tok.lower()
            if tok_lower not in existing_lower and tok_lower not in added_tokens:
                added_tokens.append(tok)
                existing_lower.add(tok_lower)

    # 1. Multi-word phrase matching (handles e.g. "takkuva voltage", "current poindi")
    n = len(norm_tokens)
    for phrase_keys, orig_phrase, expansion in _PHRASE_MAP_MATCH_VIEW():
        plen = len(phrase_keys)
        if plen > n:
            continue
        for i in range(n - plen + 1):
            if norm_tokens[i : i + plen] == phrase_keys:
                _add_expansion(orig_phrase, expansion)
                break

    # 2. Single-token matching with phonetic fallback
    for raw, norm in zip(raw_tokens, norm_tokens):
        if raw in _WORD_MAP:
            exp = _WORD_MAP[raw]
        elif norm in _PHONETIC_WORD_MAP:
            exp = _PHONETIC_WORD_MAP[norm]
        else:
            continue
        if exp:
            _add_expansion(raw, exp)

    if not added_tokens:
        return question, {
            "language": language,
            "expanded": False,
            "matched_terms": matched_terms,
            "added_terms": [],
        }

    # Combine original query + mapped English/Telugu retrieval terms
    # Limit expansion length so original technical IDs (T-04, F-12, 108%) stay prominent
    added_slice = added_tokens[:32]
    expanded_query = f"{question.strip()} {' '.join(added_slice)}"
    return expanded_query, {
        "language": language,
        "expanded": True,
        "matched_terms": matched_terms,
        "added_terms": added_slice,
    }


def _PHRASE_MAP_MATCH_VIEW() -> List[Tuple[List[str], str, str]]:
    return _PHONETIC_PHRASE_MAP
