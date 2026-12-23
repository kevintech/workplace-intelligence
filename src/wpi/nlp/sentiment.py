"""Deterministic Spanish lexicon sentiment scoring (no external models)."""

from __future__ import annotations

import math
import re
import unicodedata

POSITIVE_TERMS: dict[str, float] = {
    "bueno": 1.0,
    "buena": 1.0,
    "buenos": 1.0,
    "buenas": 1.0,
    "buen": 1.0,
    "excelente": 1.4,
    "excelentes": 1.4,
    "recomendable": 1.2,
    "recomendado": 1.2,
    "recomiendo": 1.2,
    "agradable": 1.2,
    "justo": 1.0,
    "justa": 1.0,
    "puntual": 1.0,
    "puntualidad": 1.0,
    "puntuales": 1.0,
    "aprendi": 1.0,
    "aprendizaje": 1.1,
    "crecimiento": 1.1,
    "desarrollo": 1.0,
    "estable": 1.1,
    "estabilidad": 1.1,
    "flexible": 1.0,
    "respetuoso": 1.2,
    "respetuosa": 1.2,
    "respeto": 1.1,
    "amable": 1.1,
    "amables": 1.1,
    "profesional": 1.1,
    "profesionales": 1.1,
    "organizado": 1.0,
    "organizada": 1.0,
    "limpio": 1.0,
    "limpia": 1.0,
    "seguro": 1.0,
    "segura": 1.0,
    "confiable": 1.2,
    "confianza": 1.1,
    "honesto": 1.2,
    "honesta": 1.2,
    "transparente": 1.2,
    "claro": 0.8,
    "clara": 0.8,
    "positivo": 1.0,
    "positiva": 1.0,
    "apoyo": 1.0,
    "apoyan": 1.0,
    "apoyaron": 1.0,
    "colaborador": 1.0,
    "colaboradora": 1.0,
    "colaborativo": 1.0,
    "compañerismo": 1.1,
    "inclusivo": 1.1,
    "inclusiva": 1.1,
    "motivador": 1.1,
    "motivadora": 1.1,
    "motivacion": 1.0,
    "capacitacion": 1.0,
    "oportunidad": 1.0,
    "oportunidades": 1.0,
    "beneficio": 1.0,
    "beneficios": 1.0,
    "eficiente": 1.0,
    "eficaz": 1.0,
    "calidad": 1.0,
    "contento": 1.0,
    "contenta": 1.0,
    "feliz": 1.2,
    "satisfecho": 1.1,
    "satisfecha": 1.1,
    "gusto": 0.9,
    "gusta": 0.9,
    "tranquilo": 1.0,
    "tranquila": 1.0,
    "comodo": 1.0,
    "comoda": 1.0,
    "responsable": 1.0,
    "compromiso": 1.0,
}

NEGATIVE_TERMS: dict[str, float] = {
    "malo": -1.0,
    "mala": -1.0,
    "malos": -1.0,
    "malas": -1.0,
    "mal": -1.0,
    "pesimo": -1.4,
    "pesima": -1.4,
    "pesimos": -1.4,
    "pesimas": -1.4,
    "explotacion": -1.4,
    "explotador": -1.3,
    "explotadora": -1.3,
    "explotados": -1.3,
    "abuso": -1.3,
    "abusos": -1.3,
    "abusivo": -1.3,
    "abusiva": -1.3,
    "estres": -1.1,
    "estresante": -1.2,
    "burnout": -1.3,
    "rotacion": -1.0,
    "injusto": -1.2,
    "injusta": -1.2,
    "injusticia": -1.2,
    "retraso": -1.0,
    "retrasos": -1.0,
    "sucio": -1.1,
    "sucia": -1.1,
    "inseguro": -1.1,
    "insegura": -1.1,
    "acoso": -1.5,
    "hostigamiento": -1.4,
    "discriminacion": -1.4,
    "favoritismo": -1.2,
    "nepotismo": -1.2,
    "desorganizado": -1.0,
    "desorganizada": -1.0,
    "desordenado": -1.0,
    "desordenada": -1.0,
    "precario": -1.2,
    "precaria": -1.2,
    "bajo": -0.8,
    "baja": -0.8,
    "bajos": -0.8,
    "bajas": -0.8,
    "triste": -1.0,
    "decepcion": -1.1,
    "decepcionado": -1.1,
    "decepcionada": -1.1,
    "desmotivado": -1.1,
    "desmotivada": -1.1,
    "desmotivacion": -1.1,
    "toxico": -1.3,
    "toxica": -1.3,
    "hostil": -1.2,
    "grosero": -1.1,
    "grosera": -1.1,
    "irrespetuoso": -1.2,
    "irrespetuosa": -1.2,
    "humillacion": -1.3,
    "humillante": -1.3,
    "gritos": -1.1,
    "gritan": -1.1,
    "corrupto": -1.3,
    "corrupta": -1.3,
    "mentira": -1.1,
    "mentiras": -1.1,
    "fraude": -1.4,
    "robo": -1.3,
    "amenaza": -1.3,
    "amenazas": -1.3,
    "miedo": -1.1,
    "insoportable": -1.3,
    "horrible": -1.3,
    "terrible": -1.3,
    "deprimente": -1.2,
    "tristeza": -1.0,
    "cansado": -0.9,
    "cansada": -0.9,
    "agotado": -1.1,
    "agotada": -1.1,
    "agotamiento": -1.1,
    "maltrato": -1.3,
    "maltratos": -1.3,
    "negligencia": -1.2,
    "improvisado": -0.9,
    "caotico": -1.2,
    "caotica": -1.2,
}

NEGATIONS = {"no", "nunca", "jamas", "tampoco", "ni", "sin"}
INTENSIFIERS = {
    "muy": 1.5,
    "super": 1.6,
    "bastante": 1.3,
    "demasiado": 1.5,
    "poco": 0.6,
}

_TOKEN_RE = re.compile(r"[a-z]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(_fold(text))


def score_sentiment(text: str) -> float:
    """Score Spanish text sentiment in ``[-1, 1]``; returns ``0.0`` without lexicon hits."""

    if not text or not text.strip():
        return 0.0
    tokens = _tokens(text)
    if not tokens:
        return 0.0
    total = 0.0
    hits = 0
    for index, token in enumerate(tokens):
        weight = POSITIVE_TERMS.get(token)
        if weight is None:
            weight = NEGATIVE_TERMS.get(token)
        if weight is None:
            continue
        polarity = weight
        window_start = max(0, index - 3)
        previous = tokens[window_start:index]
        if any(word in NEGATIONS for word in previous):
            polarity = -polarity
        if index > 0 and tokens[index - 1] in INTENSIFIERS:
            polarity *= INTENSIFIERS[tokens[index - 1]]
        total += polarity
        hits += 1
    if hits == 0:
        return 0.0
    score = total / (1.0 + math.log(1.0 + hits))
    return max(-1.0, min(1.0, score))


def sentence_sentiment(text: str, term: str) -> float:
    """Sentiment of the sentence containing ``term``; falls back to whole-text sentiment."""

    if not text or not text.strip():
        return 0.0
    folded_term = _fold(term).strip()
    if not folded_term:
        return score_sentiment(text)
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        if folded_term in _fold(sentence):
            return score_sentiment(sentence)
    return score_sentiment(text)
