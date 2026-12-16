"""
Deterministic key-concept extraction for cross-paper analysis.

No LLM call: concepts are recurring multi-word phrases (bigrams/trigrams without
stopwords) and recurring acronyms. This keeps the knowledge graph fast, free and
reproducible, and gives the comparison agent a grounded overlap signal.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List

STOPWORDS = frozenset("""
a about above after again against all also although am an and any are as at be because been
before being below between both but by can could did do does doing done down during each
either et etc few for from further had has have having he her here hers him his how however
i if in into is it its itself just may me might more most much must my no nor not now of off
often on once one only or other our ours out over own per same she should since so some such
than that the their theirs them then there these they this those though through thus to too
two under until up upon us use used uses using very via was we well were what when where
whether which while who whom why will with within without would yet you your al fig figure
table section eq equation paper work approach method results result show shows shown propose
proposed based new first second third different given large small high low many several each
however therefore respectively order case cases number set sets example examples see also note preprint arxiv journal conference proceedings vol pp university
""".split())

# Upper-case tokens that are not meaningful concepts
ACRONYM_STOPLIST = frozenset({
    "THE", "AND", "FOR", "WITH", "FIG", "TABLE", "II", "III", "IV", "VI", "VII", "VIII", "IX",
    "XI", "XII", "PDF", "URL", "DOI", "ID", "EQ", "AL", "IEEE", "ACM", "ARXIV", "OK", "NA", "VS", "IO", "PP", "VOL",
})

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*[A-Za-z0-9]|[A-Za-z]")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}s?\b")
_SENTENCE_SPLIT_RE = re.compile(r"[.;:!?()\[\]\n]")


@dataclass
class Concept:
    key: str      # normalised form used for matching across papers
    label: str    # most frequent surface form, for display
    count: int
    kind: str     # "phrase" | "acronym"

    def to_dict(self) -> Dict:
        return {"key": self.key, "label": self.label, "count": self.count, "kind": self.kind}


def _singular(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def normalize(phrase: str) -> str:
    return " ".join(_singular(t) for t in phrase.lower().split())


def extract_concepts(text: str, top_k: int = 30, min_count: int = 2) -> List[Concept]:
    """Returns up to ``top_k`` recurring concepts in ``text``, strongest first."""
    if not text:
        return []

    counts: Counter = Counter()
    surface: Dict[str, Counter] = {}
    kinds: Dict[str, str] = {}

    def add(key: str, label: str, kind: str):
        counts[key] += 1
        surface.setdefault(key, Counter())[label] += 1
        kinds.setdefault(key, kind)

    # 1. Phrases: n-grams inside sentence fragments that contain no stopword
    for fragment in _SENTENCE_SPLIT_RE.split(text):
        words = _WORD_RE.findall(fragment)
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                lowered = [w.lower() for w in gram]
                if any(w in STOPWORDS or len(w) < 3 or w.isdigit() for w in lowered):
                    continue
                if all(w.isupper() for w in gram):
                    continue  # all-caps runs are usually headings, not concepts
                label = " ".join(gram)
                add(normalize(label), label, "phrase")

    # 2. Acronyms
    for match in _ACRONYM_RE.findall(text):
        base = match[:-1] if match.endswith("s") and match[:-1].isupper() else match
        if base in ACRONYM_STOPLIST or len(base) < 2 or base.isdigit():
            continue
        add(base.lower(), base, "acronym")

    scored = []
    for key, count in counts.items():
        if count < min_count:
            continue
        kind = kinds[key]
        length_bonus = 1.0 + 0.5 * (len(key.split()) - 1)
        score = count * (1.2 if kind == "acronym" else length_bonus)
        scored.append((score, key))
    scored.sort(key=lambda x: (-x[0], x[1]))

    concepts: List[Concept] = []
    taken_words: List[str] = []
    for _, key in scored:
        # Drop a bigram that is fully contained in an already-kept trigram with similar weight
        if any(key != t and f" {key} " in f" {t} " for t in taken_words):
            continue
        label = surface[key].most_common(1)[0][0]
        concepts.append(Concept(key=key, label=label, count=counts[key], kind=kinds[key]))
        taken_words.append(key)
        if len(concepts) >= top_k:
            break
    return concepts


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)
