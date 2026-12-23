from __future__ import annotations

from wpi.nlp.record_type import classify_record_type


def test_explicit_hint_wins() -> None:
    assert classify_record_type("cualquier texto", hint="survey") == "unclear"
    assert classify_record_type("cualquier texto", hint="salary_report") == "salary_report"
    assert classify_record_type("cualquier texto", hint="not_a_type") == "unclear"


def test_social_source_kind() -> None:
    assert classify_record_type("hola", source_kind="social") == "social_discussion"


def test_employee_and_former_employee_review() -> None:
    text = "Trabajé dos años en la empresa y mi experiencia fue buena."
    assert classify_record_type(text) == "employee_review"
    assert (
        classify_record_type(text, employment_status="former") == "former_employee_review"
    )
    assert (
        classify_record_type("Me despidieron sin aviso", employment_status="former")
        == "former_employee_review"
    )


def test_customer_complaint_job_ad_news_unclear() -> None:
    assert classify_record_type("Compré un producto y el servicio al cliente fue mal.") == (
        "customer_complaint"
    )
    assert classify_record_type("Buscamos cajero, enviá tu CV, vacante disponible.") == "job_ad"
    assert classify_record_type("Según el periódico, la empresa informó cambios.") == (
        "news_article"
    )
    assert classify_record_type("Hoy llovió en la ciudad.") == "unclear"
