import ast
import csv
import math
from pathlib import Path
from typing import Any


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _safe_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = ast.literal_eval(value)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except (ValueError, SyntaxError):
        return []
    return []


def _safe_float(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        return float(value)
    except ValueError:
        return 0.0


def _passes_filters(
    row: dict[str, str],
    query: str | None,
    industry: str | None,
    country: str | None,
    role: str | None,
    skill: str | None,
) -> bool:
    if query:
        haystack_parts = [
            row.get("full_name", ""),
            row.get("linkedin_username", ""),
            row.get("job_title", ""),
            row.get("job_company_name", ""),
            row.get("location_name", ""),
            row.get("summary", ""),
            row.get("skills", ""),
        ]
        haystack = " ".join(haystack_parts).lower()
        if query not in haystack:
            return False
    if industry:
        row_industry = _normalize(row.get("industry") or row.get("job_company_industry"))
        if industry not in row_industry:
            return False
    if country:
        row_country = _normalize(row.get("location_country"))
        if country not in row_country:
            return False
    if role:
        row_role = _normalize(row.get("job_title"))
        if role not in row_role:
            return False
    if skill:
        skill_values = [_normalize(item) for item in _safe_list(row.get("skills"))]
        if not any(skill in value for value in skill_values):
            return False
    return True


def _compute_relevance_score(
    row: dict[str, str],
    query: str | None,
    industry: str | None,
    country: str | None,
    role: str | None,
    skill: str | None,
) -> int:
    score = 0
    full_name = _normalize(row.get("full_name"))
    role_value = _normalize(row.get("job_title"))
    industry_value = _normalize(row.get("industry") or row.get("job_company_industry"))
    country_value = _normalize(row.get("location_country"))
    summary_value = _normalize(row.get("summary"))
    skills_value = " ".join(_safe_list(row.get("skills"))).lower()
    experience_value = _safe_float(row.get("inferred_years_experience"))

    if query:
        if query in full_name:
            score += 45
        elif query in role_value or query in summary_value or query in skills_value:
            score += 25
        else:
            score += 10
    if role and role in role_value:
        score += 20
    if country and country in country_value:
        score += 15
    if industry and industry in industry_value:
        score += 10
    if skill and skill in skills_value:
        score += 15

    # Completeness and experience add modest, data-driven differentiation.
    if row.get("linkedin_url"):
        score += 3
    if row.get("job_company_name"):
        score += 3
    if row.get("location_name"):
        score += 2
    if experience_value > 0:
        score += min(7, int(math.log1p(experience_value) * 2))

    return min(100, max(1, score))


def _score_to_confidence(score: int) -> str:
    if score >= 80:
        return "High"
    if score >= 55:
        return "Medium"
    return "Low"


def _to_profile(
    row: dict[str, str],
    query: str | None,
    industry: str | None,
    country: str | None,
    role: str | None,
    skill: str | None,
) -> dict[str, Any]:
    skills = _safe_list(row.get("skills"))[:6]
    levels = _safe_list(row.get("job_title_levels"))
    years = row.get("inferred_years_experience")
    try:
        experience_years = int(float(years)) if years else 0
    except ValueError:
        experience_years = 0

    score = _compute_relevance_score(
        row,
        query=query,
        industry=industry,
        country=country,
        role=role,
        skill=skill,
    )

    return {
        "id": row.get("id", ""),
        "name": row.get("full_name", ""),
        "role": row.get("job_title", ""),
        "company": row.get("job_company_name", ""),
        "location": row.get("location_name", ""),
        "skills": skills,
        "seniority": levels[0] if levels else "unknown",
        "experience_years": experience_years,
        "summary": row.get("summary", "")[:500],
        "relevance_score": score,
        "confidence": _score_to_confidence(score),
        "last_activity": row.get("job_last_updated") or row.get("location_last_updated") or "unknown",
    }


def search_profiles(
    query: str | None = None,
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[2]
    profiles_dir = root / "Profiles"

    page_results: list[dict[str, Any]] = []
    scanned_rows = 0
    total_matches = 0
    files_scanned = 0

    query_filter = _normalize(query)
    industry_filter = _normalize(industry)
    country_filter = _normalize(country)
    role_filter = _normalize(role)
    skill_filter = _normalize(skill)

    for file_path in sorted(profiles_dir.glob("*.csv")):
        files_scanned += 1
        with file_path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            for row in reader:
                scanned_rows += 1
                if _passes_filters(
                    row,
                    query_filter,
                    industry_filter,
                    country_filter,
                    role_filter,
                    skill_filter,
                ):
                    total_matches += 1
                    if total_matches > offset and len(page_results) < limit:
                        page_results.append(
                            _to_profile(
                                row,
                                query=query_filter,
                                industry=industry_filter,
                                country=country_filter,
                                role=role_filter,
                                skill=skill_filter,
                            )
                        )

    return {
        "profiles": page_results,
        "returned": len(page_results),
        "total_matches": total_matches,
        "offset": offset,
        "scanned_rows": scanned_rows,
        "files_scanned": files_scanned,
        "truncated": False,
    }
