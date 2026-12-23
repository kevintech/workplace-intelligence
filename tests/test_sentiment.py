from __future__ import annotations

from wpi.nlp.sentiment import (
    NEGATIVE_TERMS,
    POSITIVE_TERMS,
    score_sentiment,
    sentence_sentiment,
)


def test_lexicons_are_substantial() -> None:
    assert len(POSITIVE_TERMS) >= 50
    assert len(NEGATIVE_TERMS) >= 50


def test_positive_and_negative_scores() -> None:
    assert score_sentiment("Excelente ambiente y muy buen equipo, recomendable.") > 0.3
    assert score_sentiment("Pésimo ambiente, explotación y acoso constante.") < -0.3
    assert score_sentiment("") == 0.0
    assert score_sentiment("texto sin palabras del léxico") == 0.0


def test_negation_flips_polarity() -> None:
    assert score_sentiment("No es bueno trabajar aquí.") < 0
    assert score_sentiment("Es bueno trabajar aquí.") > 0
    assert score_sentiment("Nunca fue malo el horario.") > 0


def test_intensifier_increases_magnitude() -> None:
    plain = score_sentiment("es bueno")
    intense = score_sentiment("es muy bueno")
    assert intense > plain > 0
    assert abs(score_sentiment("muy malo")) > abs(score_sentiment("malo"))


def test_scores_are_bounded() -> None:
    text = " ".join(["excelente bueno recomendable maravilloso"] * 50)
    assert -1.0 <= score_sentiment(text) <= 1.0
    assert score_sentiment(text) == 1.0
    negative = " ".join(["pésimo explotación acoso abuso"] * 50)
    assert score_sentiment(negative) == -1.0


def test_sentence_sentiment_targets_sentence() -> None:
    text = "El pago fue puntual. El ambiente es pésimo y hostil."
    assert sentence_sentiment(text, "puntual") > 0
    assert sentence_sentiment(text, "pésimo") < 0
    # Fallback to whole-text score when the term is absent.
    assert sentence_sentiment("Es muy bueno.", "inexistente") > 0
