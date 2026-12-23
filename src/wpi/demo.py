"""Deterministic synthetic demo rows for local POC runs.

Every generated body is prefixed with ``[SINTÉTICO] `` and the rows carry
synthetic consent/provenance metadata so they can never be mistaken for real
workplace reviews.  The generator is fully deterministic: the same companies
and ``per_company`` value always produce the exact same rows.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

DEMO_CONSENT = "DATOS SINTÉTICOS DE DEMOSTRACIÓN: no corresponden a personas reales"
DEMO_PROVENANCE = "seed-demo local sintético"
SYNTHETIC_PREFIX = "[SINTÉTICO] "

GT_DEPARTMENTS: tuple[str, ...] = (
    "Alta Verapaz",
    "Baja Verapaz",
    "Chimaltenango",
    "Chiquimula",
    "El Progreso",
    "Escuintla",
    "Guatemala",
    "Huehuetenango",
    "Izabal",
    "Jalapa",
    "Jutiapa",
    "Petén",
    "Quetzaltenango",
    "Quiché",
    "Retalhuleu",
    "Sacatepéquez",
    "San Marcos",
    "Santa Rosa",
    "Sololá",
    "Suchitepéquez",
    "Totonicapán",
    "Zacapa",
)


@dataclass(frozen=True)
class _Template:
    body: str
    pros: str
    cons: str
    rating: str
    recommends: str
    employment_status: str
    job_title: str


# Eight rotating templates cover all topics in config/topics.es-gt.yaml:
# salario, prestaciones, igss, aguinaldo, bono_14, horas_extras, turnos,
# ambiente_laboral, jefaturas, supervisores, ascensos, capacitacion,
# beneficios, trabajo_remoto and comisiones, with positive/mixed/negative tones.
_TEMPLATES: tuple[_Template, ...] = (
    _Template(
        body=(
            "En {company} Guatemala el ambiente laboral fue muy bueno: el salario se pagó "
            "puntual, las prestaciones de ley y el IGSS estuvieron al día, y el aguinaldo y "
            "el bono 14 llegaron completos. Las jefaturas y los supervisores fueron "
            "respetuosos."
        ),
        pros="Salario puntual, prestaciones y ambiente respetuoso",
        cons="Ninguno",
        rating="5",
        recommends="si",
        employment_status="current",
        job_title="Analista administrativo",
    ),
    _Template(
        body=(
            "Recomiendo trabajar en {company} Guatemala: tuve oportunidades de ascenso, "
            "capacitación constante y beneficios como seguro médico, vales y comedor. El "
            "trabajo remoto híbrido fue flexible y el esquema de turnos fue estable."
        ),
        pros="Ascensos, capacitación y beneficios",
        cons="Ninguno",
        rating="4.5",
        recommends="si",
        employment_status="former",
        job_title="Coordinadora de operaciones",
    ),
    _Template(
        body=(
            "En {company} Guatemala el pago de comisiones fue claro y las horas extras "
            "fueron bien pagadas; la capacitación y la supervisión hicieron que el "
            "ambiente de trabajo fuera excelente."
        ),
        pros="Comisiones claras y horas extras pagadas",
        cons="Ninguno",
        rating="5",
        recommends="si",
        employment_status="current",
        job_title="Ejecutivo comercial",
    ),
    _Template(
        body=(
            "En {company} Guatemala el salario y los beneficios son buenos y el pago es "
            "puntual, aunque los turnos rotativos son pesados y las horas extras a veces "
            "tienen retraso. El ambiente laboral es regular y la jefatura a veces es "
            "injusta."
        ),
        pros="Salario puntual y beneficios",
        cons="Turnos pesados y retrasos en horas extras",
        rating="3",
        recommends="no",
        employment_status="former",
        job_title="Supervisor de turno",
    ),
    _Template(
        body=(
            "El trabajo remoto y la modalidad híbrida en {company} Guatemala son una "
            "experiencia agradable y la capacitación es buena, pero el salario es bajo y "
            "los beneficios no compensan las horas extras."
        ),
        pros="Trabajo remoto flexible y buena capacitación",
        cons="Salario bajo y horas extras no compensadas",
        rating="2.5",
        recommends="no",
        employment_status="current",
        job_title="Desarrollador",
    ),
    _Template(
        body=(
            "En {company} Guatemala el aguinaldo, el bono 14 y el IGSS se pagan puntual y "
            "las prestaciones están bien, aunque la comisión es baja y el esquema de turnos "
            "es desorganizado."
        ),
        pros="Aguinaldo, bono 14 e IGSS al día",
        cons="Comisión baja y turnos desorganizados",
        rating="3.5",
        recommends="si",
        employment_status="former",
        job_title="Técnica de nómina",
    ),
    _Template(
        body=(
            "En {company} Guatemala el salario es bajo y las horas extras no se pagan; los "
            "turnos rotativos generan agotamiento y el ambiente laboral es pésimo. La "
            "jefatura es injusta y la supervisión es grosera."
        ),
        pros="Ninguno",
        cons="Salario bajo, horas extras sin pago y mal ambiente",
        rating="1",
        recommends="no",
        employment_status="former",
        job_title="Agente de servicio",
    ),
    _Template(
        body=(
            "En {company} Guatemala la comisión es precaria, los beneficios son malos y no "
            "hay ascensos ni capacitación; el trabajo remoto es caótico. Las prestaciones "
            "son malas, el IGSS tiene retrasos y el aguinaldo y el bono 14 llegan tarde; la "
            "jefatura es grosera."
        ),
        pros="Ninguno",
        cons="Beneficios malos, sin ascensos y prestaciones deficientes",
        rating="1.5",
        recommends="no",
        employment_status="current",
        job_title="Vendedor",
    ),
)


def _selector(seed: str) -> int:
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)


def _company_name(company: dict[str, str]) -> str:
    return (
        company.get("display_name")
        or company.get("name")
        or company.get("slug")
        or "Empresa sintética"
    )


def _company_slug(company: dict[str, str]) -> str:
    return company.get("slug") or "empresa-sintetica"


def _department(company: dict[str, str], selector: int, index: int) -> str:
    if index == 0:
        hq = company.get("hq_department")
        if hq and hq in GT_DEPARTMENTS:
            return hq
    return GT_DEPARTMENTS[(selector + index * 3) % len(GT_DEPARTMENTS)]


def _row(
    *,
    body: str,
    source_record_id: str,
    title: str,
    pros: str,
    cons: str,
    rating: str,
    published_at: str,
    department: str,
    job_title: str,
    employment_status: str,
    recommends: str,
    company_hint: str,
) -> dict[str, str]:
    return {
        "body": f"{SYNTHETIC_PREFIX}{body}",
        "source_record_id": source_record_id,
        "url": "",
        "title": title,
        "pros": pros,
        "cons": cons,
        "rating": rating,
        "rating_scale": "1-5",
        "published_at": published_at,
        "department": department,
        "job_title": job_title,
        "employment_status": employment_status,
        "recommends": recommends,
        "company_hint": company_hint,
        "record_type_hint": "employee_review",
        "consent_basis": DEMO_CONSENT,
        "provenance": DEMO_PROVENANCE,
    }


def _published_date(selector: int, index: int) -> str:
    year = 2024 + ((selector + index) % 3)
    month = 1 + ((selector * 3 + index * 5) % 12)
    day = 1 + ((selector + index * 7) % 28)
    return f"{year:04d}-{month:02d}-{day:02d}"


def generate_demo_rows(
    companies: list[dict[str, str]],
    per_company: int = 8,
) -> list[dict[str, str]]:
    """Generate deterministic synthetic Guatemala workplace review rows.

    Returns CSV-ready dictionaries for ``companies * per_company`` rows plus
    six special demonstration rows (2 with PII, 2 sensitive allegations, and
    2 with identical body text to exercise dedupe).
    """

    rows: list[dict[str, str]] = []
    for company in companies:
        name = _company_name(company)
        slug = _company_slug(company)
        selector = _selector(slug)
        for index in range(max(per_company, 0)):
            template = _TEMPLATES[(selector + index) % len(_TEMPLATES)]
            body = template.body.format(company=name)
            if index >= len(_TEMPLATES):
                body = f"{body} (registro sintético adicional {index + 1})"
            rows.append(
                _row(
                    body=body,
                    source_record_id=f"demo-{slug}-{index + 1:02d}",
                    title=f"Reseña sintética de {name} ({index + 1})",
                    pros=template.pros,
                    cons=template.cons,
                    rating=template.rating,
                    published_at=_published_date(selector, index),
                    department=_department(company, selector, index),
                    job_title=template.job_title,
                    employment_status=template.employment_status,
                    recommends=template.recommends,
                    company_hint=name,
                )
            )

    primary = companies[0] if companies else {}
    primary_name = _company_name(primary)
    primary_department = _department(primary, _selector(_company_slug(primary)), 0)

    # PII demonstration row 1: email + phone 5555-1234.
    rows.append(
        _row(
            body=(
                "Reseña sintética con datos de contacto: escribe a ana.lopez@example.com "
                f"o llama al 5555-1234. En {primary_name} Guatemala el ambiente laboral "
                "fue bueno y el salario fue puntual."
            ),
            source_record_id="demo-pii-email-phone",
            title="Reseña sintética con correo y teléfono",
            pros="Buen ambiente",
            cons="Ninguno",
            rating="4",
            published_at="2025-04-10",
            department=primary_department,
            job_title="Analista",
            employment_status="current",
            recommends="si",
            company_hint=primary_name,
        )
    )

    # PII demonstration row 2: @usuario handle + "me llamo Juan Pérez".
    rows.append(
        _row(
            body=(
                f"Hola, me llamo Juan Pérez y trabajo en {primary_name} Guatemala; mi "
                "usuario es @usuario. El salario y las prestaciones fueron buenos."
            ),
            source_record_id="demo-pii-handle-name",
            title="Reseña sintética con usuario y nombre",
            pros="Salario y prestaciones buenos",
            cons="Ninguno",
            rating="4.5",
            published_at="2025-09-18",
            department=primary_department,
            job_title="Contadora",
            employment_status="current",
            recommends="si",
            company_hint=primary_name,
        )
    )

    # Sensitive allegation demonstration rows (quarantined by validation).
    rows.append(
        _row(
            body=(
                f"En {primary_name} Guatemala reporté acoso laboral y hostigamiento por "
                "parte de mi jefatura; el ambiente laboral fue pésimo."
            ),
            source_record_id="demo-sensitive-acoso",
            title="Caso sintético de acoso laboral",
            pros="Ninguno",
            cons="Acoso laboral",
            rating="1",
            published_at="2026-02-11",
            department=primary_department,
            job_title="Auxiliar",
            employment_status="former",
            recommends="no",
            company_hint=primary_name,
        )
    )
    rows.append(
        _row(
            body=(
                f"En {primary_name} Guatemala sufrí discriminación y maltrato de mi "
                "supervisora; el salario y las prestaciones no compensaron el daño."
            ),
            source_record_id="demo-sensitive-discriminacion",
            title="Caso sintético de discriminación",
            pros="Ninguno",
            cons="Discriminación y maltrato",
            rating="1",
            published_at="2026-05-22",
            department=primary_department,
            job_title="Asistente",
            employment_status="former",
            recommends="no",
            company_hint=primary_name,
        )
    )

    # Duplicate demonstration pair: identical body text, different source_record_id.
    duplicate_body = (
        f"Reseña sintética duplicada: en {primary_name} Guatemala el ambiente laboral "
        "fue bueno, el salario puntual y las prestaciones de ley cumplieron."
    )
    for duplicate_index in (1, 2):
        rows.append(
            _row(
                body=duplicate_body,
                source_record_id=f"demo-duplicate-{duplicate_index}",
                title="Reseña sintética duplicada",
                pros="Buen ambiente y salario puntual",
                cons="Ninguno",
                rating="4",
                published_at="2024-08-14",
                department=primary_department,
                job_title="Auxiliar contable",
                employment_status="current",
                recommends="si",
                company_hint=primary_name,
            )
        )

    return rows
