from __future__ import annotations

import re
from typing import Any

from app.groq_service import GroqService

DEFAULT_FILTERS: dict[str, Any] = {
    "q": None,
    "role": None,
    "seniority": None,
    "skills_any": [],
    "skills_all": [],
    "locations": [],
    "industries": [],
    "years_experience_min": None,
    "years_experience_max": None,
    "salary_min": None,
    "salary_max": None,
    "keywords": [],
}

ROLE_PATTERNS: list[tuple[str, str]] = [
    (r"\bprincipal data engineers?\b", "Principal Data Engineer"),
    (r"\bdata engineers?\b", "Data Engineer"),
    (r"\blead data architects?\b", "Lead Data Architect"),
    (r"\bhpc systems? administrators?\b", "HPC System Administrator"),
    (r"\bsoftware engineers?\b", "Software Engineer"),
    (r"\bproject managers?\b", "Project Manager"),
]

SKILL_PATTERNS: list[tuple[str, str]] = [
    (r"\bspark\b", "Spark"),
    (r"\baws\b", "AWS"),
    (r"\bpython\b", "Python"),
    (r"\bjava\b", "Java"),
    (r"\bkubernetes\b", "Kubernetes"),
    (r"\bsql\b", "SQL"),
    (r"\bhpc\b", "HPC"),
    (r"\bmachine learning\b", "Machine Learning"),
    (r"\bdata visualization\b", "Data Visualization"),
]

COUNTRY_PATTERNS: list[tuple[str, str]] = [
    (r"\bgermany\b", "Germany"),
    (r"\bunited states\b|\busa\b|\bus\b", "United States"),
    (r"\bcanada\b", "Canada"),
    (r"\buk\b|\bunited kingdom\b", "United Kingdom"),
    (r"\bindia\b", "India"),
    (r"\buae\b|\bunited arab emirates\b", "United Arab Emirates"),
    (r"\bdach\b", "Germany"),
]

INDUSTRY_PATTERNS: list[tuple[str, str]] = [
    (r"\bfinance\b|\bfinancial services\b", "Financial Services"),
    (r"\bhealthcare\b|\bhospitals?\b", "Hospital & Health Care"),
    (r"\bnon[- ]?profit\b", "Non-Profit"),
    (r"\btechnology\b|\bit\b", "Information Technology and Services"),
]


def _normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _is_name_lookup(query: str) -> bool:
    text = _normalize_space(query).lower()
    if not re.fullmatch(r"[a-zA-Z\s.'-]+", text):
        return False
    words = [w for w in text.split(" ") if w]
    if len(words) == 0 or len(words) > 4:
        return False
    stop_terms = {
        "need",
        "help",
        "good",
        "talent",
        "profiles",
        "for",
        "team",
        "best",
        "candidates",
        "who",
        "is",
        "available",
        "interesting",
        "people",
        "find",
        "search",
    }
    if any(word in stop_terms for word in words):
        return False
    role_terms = {
        "engineer",
        "developer",
        "architect",
        "administrator",
        "analyst",
        "manager",
        "director",
        "scientist",
        "data",
        "hpc",
        "find",
        "with",
        "in",
    }
    return not any(word in role_terms for word in words)


def _extract_by_patterns(query: str, patterns: list[tuple[str, str]]) -> list[str]:
    out: list[str] = []
    for pattern, canonical in patterns:
        if re.search(pattern, query, flags=re.IGNORECASE):
            out.append(canonical)
    # preserve insertion order and unique values
    return list(dict.fromkeys(out))


def deterministic_parse_query(query: str) -> dict[str, Any]:
    text = _normalize_space(query)
    lower = text.lower()
    filters = dict(DEFAULT_FILTERS)
    warnings: list[str] = []

    if _is_name_lookup(text):
        filters["q"] = text
        filters["keywords"] = text.split()
        return {
            "parser_mode": "deterministic_name",
            "confidence": 0.98,
            "warnings": warnings,
            "parsed_filters": filters,
        }

    roles = _extract_by_patterns(lower, ROLE_PATTERNS)
    skills = _extract_by_patterns(lower, SKILL_PATTERNS)
    countries = _extract_by_patterns(lower, COUNTRY_PATTERNS)
    industries = _extract_by_patterns(lower, INDUSTRY_PATTERNS)

    if roles:
        filters["role"] = roles[0]
    if skills:
        filters["skills_any"] = skills
    if countries:
        filters["locations"] = countries
    if industries:
        filters["industries"] = industries

    signals = sum([1 if roles else 0, 1 if skills else 0, 1 if countries else 0, 1 if industries else 0])
    if signals >= 2:
        confidence = min(0.9, 0.5 + 0.12 * signals)
        if signals == 2:
            warnings.append("Parsed from partial deterministic signals. Review filters before use.")
        return {
            "parser_mode": "deterministic_role_location_skill",
            "confidence": confidence,
            "warnings": warnings,
            "parsed_filters": filters,
        }

    if signals == 1:
        return {
            "parser_mode": "deterministic_partial",
            "confidence": 0.52,
            "warnings": ["Low-confidence parse. Query is ambiguous."],
            "parsed_filters": filters,
        }

    return {
        "parser_mode": "deterministic_unknown",
        "confidence": 0.25,
        "warnings": ["Deterministic parser could not extract reliable filters."],
        "parsed_filters": filters,
    }


def _clamp_filters_to_query(query: str, parsed: dict[str, Any]) -> dict[str, Any]:
    lower = query.lower()
    result = dict(DEFAULT_FILTERS)
    for key, value in parsed.items():
        if key in result:
            result[key] = value

    for list_key in ("skills_any", "skills_all", "locations", "industries", "keywords"):
        values = result.get(list_key)
        if not isinstance(values, list):
            result[list_key] = []
            continue
        filtered = [str(v) for v in values if isinstance(v, str) and (v.lower() in lower or list_key == "keywords")]
        result[list_key] = filtered

    role = result.get("role")
    if isinstance(role, str) and role and role.lower() not in lower:
        result["role"] = None

    return result


def parse_query_with_confidence(query: str, groq_service: GroqService | None = None) -> dict[str, Any]:
    deterministic = deterministic_parse_query(query)
    if deterministic["confidence"] >= 0.85:
        return deterministic

    if groq_service is None:
        deterministic["warnings"] = [
            *deterministic.get("warnings", []),
            "LLM fallback unavailable. Returning deterministic parse.",
        ]
        return deterministic

    llm_raw = groq_service.query_to_filters(query)
    llm_filters = _clamp_filters_to_query(query, llm_raw)
    signals = sum(
        [
            1 if llm_filters.get("role") else 0,
            1 if llm_filters.get("skills_any") else 0,
            1 if llm_filters.get("locations") else 0,
            1 if llm_filters.get("industries") else 0,
            1 if llm_filters.get("keywords") else 0,
        ]
    )
    confidence = min(0.82, 0.38 + 0.09 * signals)
    warnings = []
    if confidence < 0.6:
        warnings.append("Low-confidence parse. Consider strict mode or refine query.")
    if not any([llm_filters.get("role"), llm_filters.get("skills_any"), llm_filters.get("locations"), llm_filters.get("industries"), llm_filters.get("keywords")]):
        warnings.append("Parser returned sparse filters; query may be too broad.")

    return {
        "parser_mode": "llm_fallback",
        "confidence": confidence,
        "warnings": warnings,
        "parsed_filters": llm_filters,
    }
