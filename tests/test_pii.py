from __future__ import annotations

from wpi.nlp.pii import PiiFinding, scrub_pii


def _kinds(findings: list[PiiFinding]) -> set[str]:
    return {finding.kind for finding in findings}


def test_email_and_phone_scrubbed() -> None:
    text = "Escribime a juan.perez@example.com o llamá al +502 5555-1234."
    scrubbed, findings = scrub_pii(text)
    assert "juan.perez@example.com" not in scrubbed
    assert "5555-1234" not in scrubbed
    assert "[EMAIL]" in scrubbed
    assert "[TELÉFONO]" in scrubbed
    assert {"email", "phone"} <= _kinds(findings)


def test_local_phone_with_dash_and_502_without_plus() -> None:
    for phone in ("1234-5678", "502 12345678"):
        scrubbed, findings = scrub_pii(f"Llamar al {phone} hoy")
        assert phone not in scrubbed
        assert "[TELÉFONO]" in scrubbed
        assert "phone" in _kinds(findings)


def test_handle_and_url_scrubbed() -> None:
    text = "Mi usuario es @juan_perez y dejé mi caso en https://quejas.example.com/caso."
    scrubbed, findings = scrub_pii(text)
    assert "@juan_perez" not in scrubbed
    assert "https://quejas.example.com/caso" not in scrubbed
    assert "[USUARIO]" in scrubbed
    assert "[URL]" in scrubbed
    assert {"handle", "url"} <= _kinds(findings)


def test_name_intro_scrubbed() -> None:
    cases = [
        ("Me llamo Juan Pérez y trabajo aquí.", "Juan Pérez"),
        ("Mi jefe Carlos Ruiz fue exigente.", "Carlos Ruiz"),
        ("Hablé con Ana María López en RRHH.", "Ana María López"),
    ]
    for text, name in cases:
        scrubbed, findings = scrub_pii(text)
        assert name not in scrubbed
        assert "[NOMBRE]" in scrubbed
        assert "name_intro" in _kinds(findings)


def test_nit_or_dpi_scrubbed_in_context() -> None:
    scrubbed, findings = scrub_pii("Ingresá tu NIT 12345678-9 en el formulario.")
    assert "12345678-9" not in scrubbed
    assert "[ID]" in scrubbed
    assert "nit_or_dpi" in _kinds(findings)


def test_clean_text_unchanged() -> None:
    text = "El ambiente laboral es bueno y el horario respeta la ley."
    scrubbed, findings = scrub_pii(text)
    assert scrubbed == text
    assert findings == []
