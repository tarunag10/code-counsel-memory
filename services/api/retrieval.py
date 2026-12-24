"""Auditable concept matching, evaluated only after document authorisation."""
from collections import Counter
import math
import unicodedata

# Retrieval hints, never equivalences for deciding whether a term applies.
GROUPS = (
    ("liability", "damages", "responsabilidade", "مسؤولية", "दायित्व"),
    ("limit", "cap", "ceiling", "limite", "حد", "सीमा"),
    ("consent", "permission", "authorisation", "authorization", "consentimento", "موافقة", "सहमति"),
    ("termination", "cancellation", "rescisão", "إنهاء", "समाप्ति"),
    ("renewal", "extension", "renovação", "تجديد", "नवीनीकरण"),
    ("confidentiality", "secrecy", "confidencialidade", "سرية", "गोपनीयता"),
    ("supplier", "vendor", "fornecedor", "مورد", "आपूर्तिकर्ता"),
    ("agreement", "contract", "contrato", "عقد", "अनुबंध"),
    ("exception", "waiver", "exceção", "استثناء", "अपवाद"),
    ("insurance", "cover", "seguro", "تأمين", "बीमा"),
)
CONCEPT = {word: group[0] for group in GROUPS for word in group}
NEGATIVE = {"no","not","never","without","não","لا","नहीं"}


def tokens(text):
    # Keep combining marks inside Indic and Arabic words.
    return "".join(c if unicodedata.category(c)[0] in "LNM" else " "
                   for c in unicodedata.normalize("NFC", text.casefold())).split()


def rank(query, question, outcome, rationale):
    """Blend phrase, exact-token and concept-vector similarity, not legal entailment."""
    words = set(tokens(query))
    if not words:
        return 0
    fields = [question, outcome, rationale]
    scores = Counter()
    for weight, field in zip((3, 2, 1), fields):
        for word in set(tokens(field)):
            scores[word] += weight
    if not words.intersection(NEGATIVE).issubset(scores):
        return 0
    if any(any(c.isdigit() for c in w) and w not in scores for w in words):
        return 0
    q = {CONCEPT.get(word, word) for word in words}
    indexed = Counter()
    for word, weight in scores.items():
        indexed[CONCEPT.get(word, word)] += weight
    hits = q.intersection(indexed)
    if len(hits) < math.ceil(len(q)*0.7):
        return 0
    cosine = sum(indexed[k] for k in hits) / math.sqrt(len(q)*sum(x*x for x in indexed.values()))
    phrase = any(query.casefold() in field.casefold() for field in fields)
    return 10*int(phrase) + sum(scores[k] for k in words)/len(words) + cosine
