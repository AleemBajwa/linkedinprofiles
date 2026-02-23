import ast
import csv
import re
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any


def _safe_list(value: str) -> list[str]:
    if not value:
        return []
    raw = value.strip()
    if not raw:
        return []
    try:
        parsed = ast.literal_eval(raw)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except (ValueError, SyntaxError):
        return []
    return []


def _normalize(value: str | None) -> str:
    if not value:
        return "unknown"
    cleaned = value.strip().lower()
    return cleaned if cleaned else "unknown"


def _salary_bucket(value: str | None) -> str:
    if not value:
        return "unknown"
    match = re.search(r"\d[\d,]*", value)
    if not match:
        return "unknown"
    try:
        amount = int(match.group(0).replace(",", ""))
    except ValueError:
        return "unknown"
    if amount < 50_000:
        return "<50k"
    if amount < 100_000:
        return "50k-100k"
    if amount < 150_000:
        return "100k-150k"
    if amount < 200_000:
        return "150k-200k"
    return "200k+"


def _top(counter: Counter[str], limit: int = 10) -> list[dict[str, Any]]:
    return [{"label": label, "count": count} for label, count in counter.most_common(limit)]


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    formats = ("%Y-%m-%d", "%Y-%m", "%Y")
    for fmt in formats:
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


@lru_cache(maxsize=1)
def compute_dataset_overview(max_rows: int | None = None) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[2]
    profiles_dir = root / "Profiles"

    industry = Counter[str]()
    country = Counter[str]()
    seniority = Counter[str]()

    rows_read = 0
    files_scanned = 0
    truncated = False
    column_count = 0

    contactable_count = 0
    linkedin_count = 0
    location_count = 0
    company_count = 0
    role_count = 0
    updated_last_30d = 0
    duplicate_linkedin_id_count = 0
    seen_linkedin_ids: set[str] = set()
    now_utc = datetime.now(timezone.utc)

    for file_path in sorted(profiles_dir.glob("*.csv")):
        files_scanned += 1
        with file_path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if column_count == 0:
                column_count = len(reader.fieldnames or [])
            for row in reader:
                rows_read += 1

                if row.get("emails") or row.get("work_email") or row.get("phone_numbers") or row.get("mobile_phone"):
                    contactable_count += 1
                if row.get("linkedin_url"):
                    linkedin_count += 1
                if row.get("location_country") or row.get("location_name"):
                    location_count += 1
                if row.get("job_company_name"):
                    company_count += 1
                if row.get("job_title"):
                    role_count += 1

                linkedin_id = (row.get("linkedin_id") or "").strip()
                if linkedin_id:
                    if linkedin_id in seen_linkedin_ids:
                        duplicate_linkedin_id_count += 1
                    else:
                        seen_linkedin_ids.add(linkedin_id)

                updated_dt = _parse_date(row.get("job_last_updated"))
                if updated_dt is not None:
                    if (now_utc - updated_dt).days <= 30:
                        updated_last_30d += 1

                industry[_normalize(row.get("industry") or row.get("job_company_industry"))] += 1
                country[_normalize(row.get("location_country"))] += 1
                levels = _safe_list(row.get("job_title_levels", ""))
                if levels:
                    for level in levels:
                        seniority[_normalize(level)] += 1
                else:
                    seniority["unknown"] += 1

                if max_rows is not None and rows_read >= max_rows:
                    truncated = True
                    break
        if truncated:
            break

    denom = max(rows_read, 1)
    completeness_score = round(
        ((linkedin_count + location_count + company_count + role_count) / (4 * denom)) * 100,
        1,
    )

    return {
        "profiles_count": rows_read,
        "files_scanned": files_scanned,
        "column_count": column_count,
        "truncated": truncated,
        "completeness_score": completeness_score,
        "contactable_rate": round((contactable_count / denom) * 100, 1),
        "linkedin_coverage_rate": round((linkedin_count / denom) * 100, 1),
        "location_coverage_rate": round((location_count / denom) * 100, 1),
        "company_coverage_rate": round((company_count / denom) * 100, 1),
        "role_coverage_rate": round((role_count / denom) * 100, 1),
        "updated_last_30d": updated_last_30d,
        "duplicate_risk_rate": round((duplicate_linkedin_id_count / denom) * 100, 2),
        "top_industries": _top(industry),
        "top_countries": _top(country),
        "top_seniority": _top(seniority),
    }


@lru_cache(maxsize=1)
def compute_market_insights(max_rows: int | None = None) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[2]
    profiles_dir = root / "Profiles"

    industry = Counter[str]()
    country = Counter[str]()
    role = Counter[str]()
    skills = Counter[str]()
    seniority = Counter[str]()
    salary_bands = Counter[str]()

    rows_read = 0
    files_scanned = 0
    truncated = False

    for file_path in sorted(profiles_dir.glob("*.csv")):
        files_scanned += 1
        with file_path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            for row in reader:
                rows_read += 1

                industry[_normalize(row.get("industry") or row.get("job_company_industry"))] += 1
                country[_normalize(row.get("location_country"))] += 1
                role[_normalize(row.get("job_title"))] += 1
                salary_bands[_salary_bucket(row.get("inferred_salary"))] += 1

                levels = _safe_list(row.get("job_title_levels", ""))
                if levels:
                    for level in levels:
                        seniority[_normalize(level)] += 1
                else:
                    seniority["unknown"] += 1

                skill_items = _safe_list(row.get("skills", ""))
                for skill in skill_items:
                    skills[_normalize(skill)] += 1

                if max_rows is not None and rows_read >= max_rows:
                    truncated = True
                    break
        if truncated:
            break

    return {
        "profiles_count": rows_read,
        "files_scanned": files_scanned,
        "truncated": truncated,
        "top_industries": _top(industry),
        "top_countries": _top(country),
        "top_roles": _top(role),
        "top_skills": _top(skills),
        "seniority_mix": _top(seniority),
        "salary_bands": _top(salary_bands, limit=6),
    }
