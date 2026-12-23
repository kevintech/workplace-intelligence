from __future__ import annotations

from pathlib import Path

from wpi.nlp.topics import TopicConfig, classify_topics, load_topic_config


def _config(repo_root: Path) -> list[TopicConfig]:
    return load_topic_config(repo_root / "config" / "topics.es-gt.yaml")


def _topics(text: str, repo_root: Path) -> dict[str, object]:
    return {hit.topic: hit for hit in classify_topics(text, _config(repo_root))}


def test_loads_required_topics(repo_root: Path) -> None:
    config = _config(repo_root)
    names = {topic.name for topic in config}
    assert {
        "salario",
        "bonificaciones",
        "bono_14",
        "aguinaldo",
        "igss",
        "horas_extras",
        "ambiente_laboral",
        "jefaturas",
        "supervisores",
        "ascensos",
        "capacitacion",
        "despidos",
        "contratacion",
        "trabajo_remoto",
        "acoso_laboral",
        "beneficios",
    } <= names
    acoso = next(topic for topic in config if topic.name == "acoso_laboral")
    assert acoso.sensitive is True


def test_matches_core_topics(repo_root: Path) -> None:
    hits = _topics(
        "Recibí aguinaldo y bono 14, pero no me pagaron horas extras. "
        "También me descontaron el IGSS.",
        repo_root,
    )
    assert "aguinaldo" in hits
    assert "bono_14" in hits
    assert "horas_extras" in hits
    assert "igss" in hits


def test_accent_insensitive_matching(repo_root: Path) -> None:
    hits = _topics(
        "La bonificación y la capacitación fueron buenas; hubo discriminación laboral.",
        repo_root,
    )
    assert "bonificaciones" in hits
    assert "capacitacion" in hits
    assert "acoso_laboral" in hits


def test_empty_text_returns_no_hits(repo_root: Path) -> None:
    assert classify_topics("", _config(repo_root)) == []
    assert classify_topics("   \n  ", _config(repo_root)) == []


def test_confidence_scales_with_distinct_terms(repo_root: Path) -> None:
    single = _topics("El aguinaldo llegó tarde.", repo_root)["aguinaldo"]
    assert single.confidence == 0.6
    assert single.matched_terms == ["aguinaldo"]

    multiple = _topics("Me habló mi jefe y mi gerente de la gerencia.", repo_root)["jefaturas"]
    assert len(multiple.matched_terms) >= 2
    assert 0.6 < multiple.confidence <= 0.95
