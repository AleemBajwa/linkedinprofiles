from __future__ import annotations

import csv
import io
import re
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.sql import SQL, Identifier

from app.config import Settings

PROFILE_COLUMNS_COUNT = 78
VALID_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
CACHE_TABLE_NAME = "analytics_cache"
SEARCH_CACHE_TABLE_NAME = "profiles_search_cache"
DATASET_OVERVIEW_CACHE_KEY = "dataset_overview_v3"
MARKET_INSIGHTS_CACHE_KEY = "market_insights_v4"
DEFAULT_PROFILES_CACHE_KEY = "default_profiles_page_0_60"
FILTER_OPTIONS_CACHE_KEY = "filter_options_v2"


def _validate_identifier(name: str) -> str:
    if not VALID_IDENTIFIER_RE.match(name):
        raise ValueError(f"Invalid SQL identifier: {name}")
    return name


def _table_sql(table_name: str) -> SQL:
    return SQL("{}.{}").format(Identifier("public"), Identifier(_validate_identifier(table_name)))


def _cache_table_sql() -> SQL:
    return SQL("{}.{}").format(Identifier("public"), Identifier(CACHE_TABLE_NAME))


def _search_cache_table_sql() -> SQL:
    return SQL("{}.{}").format(Identifier("public"), Identifier(SEARCH_CACHE_TABLE_NAME))


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


@contextmanager
def _connect(settings: Settings):
    if not settings.database_url:
        raise ValueError("DATABASE_URL is not configured.")
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


def _ensure_cache_table(conn: psycopg.Connection) -> None:
    cache_table = _cache_table_sql()
    query = SQL(
        """
        CREATE TABLE IF NOT EXISTS {cache_table} (
            cache_key TEXT PRIMARY KEY,
            payload JSONB NOT NULL,
            refreshed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    ).format(cache_table=cache_table)
    with conn.cursor() as cur:
        cur.execute(query)


def _get_cached_payload(conn: psycopg.Connection, cache_key: str) -> dict[str, Any] | None:
    _ensure_cache_table(conn)
    cache_table = _cache_table_sql()
    query = SQL("SELECT payload FROM {cache_table} WHERE cache_key = %s").format(cache_table=cache_table)
    with conn.cursor() as cur:
        cur.execute(query, (cache_key,))
        row = cur.fetchone()
    if not row:
        return None
    payload = row.get("payload")
    return payload if isinstance(payload, dict) else None


def _upsert_cached_payload(conn: psycopg.Connection, cache_key: str, payload: dict[str, Any]) -> None:
    _ensure_cache_table(conn)
    cache_table = _cache_table_sql()
    query = SQL(
        """
        INSERT INTO {cache_table} (cache_key, payload, refreshed_at)
        VALUES (%s, %s::jsonb, NOW())
        ON CONFLICT (cache_key)
        DO UPDATE SET payload = EXCLUDED.payload, refreshed_at = NOW()
        """
    ).format(cache_table=cache_table)
    with conn.cursor() as cur:
        cur.execute(query, (cache_key, psycopg.types.json.Jsonb(payload)))


def _refresh_search_cache_in_connection(conn: psycopg.Connection, table_name: str) -> None:
    profiles_table = _table_sql(table_name)
    search_cache_table = _search_cache_table_sql()
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        cur.execute(
            SQL(
                """
                CREATE TABLE IF NOT EXISTS {search_cache_table} (
                    row_id BIGINT PRIMARY KEY,
                    source_file TEXT NOT NULL DEFAULT '',
                    full_name TEXT,
                    search_text TEXT NOT NULL,
                    industry_text TEXT NOT NULL,
                    country_text TEXT NOT NULL,
                    role_text TEXT NOT NULL,
                    skills_text TEXT NOT NULL
                )
                """
            ).format(search_cache_table=search_cache_table)
        )
        # Rebuild indexes after bulk load; maintaining trigram indexes during INSERT is much slower.
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_full_name")
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_search_trgm")
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_industry_trgm")
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_country_trgm")
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_role_trgm")
        cur.execute("DROP INDEX IF EXISTS idx_profiles_search_cache_skills_trgm")
        cur.execute(SQL("TRUNCATE TABLE {search_cache_table}").format(search_cache_table=search_cache_table))
        cur.execute(
            SQL(
                """
                INSERT INTO {search_cache_table} (
                    row_id,
                    source_file,
                    full_name,
                    search_text,
                    industry_text,
                    country_text,
                    role_text,
                    skills_text
                )
                SELECT
                    row_id,
                    COALESCE(source_file, ''),
                    full_name,
                    LOWER(CONCAT_WS(
                        ' ',
                        COALESCE(full_name, ''),
                        COALESCE(linkedin_username, ''),
                        COALESCE(job_title, ''),
                        COALESCE(job_company_name, ''),
                        COALESCE(location_name, ''),
                        COALESCE(summary, ''),
                        COALESCE(skills, '')
                    )),
                    LOWER(COALESCE(industry, job_company_industry, '')),
                    LOWER(COALESCE(location_country, '')),
                    LOWER(COALESCE(job_title, '')),
                    LOWER(COALESCE(skills, ''))
                FROM {profiles_table}
                """
            ).format(search_cache_table=search_cache_table, profiles_table=profiles_table)
        )
        cur.execute(
            SQL(
                "CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_full_name ON {search_cache_table} (full_name)"
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(
            SQL(
                """
                CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_search_trgm
                ON {search_cache_table} USING GIN (search_text gin_trgm_ops)
                """
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(
            SQL(
                """
                CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_industry_trgm
                ON {search_cache_table} USING GIN (industry_text gin_trgm_ops)
                """
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(
            SQL(
                """
                CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_country_trgm
                ON {search_cache_table} USING GIN (country_text gin_trgm_ops)
                """
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(
            SQL(
                """
                CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_role_trgm
                ON {search_cache_table} USING GIN (role_text gin_trgm_ops)
                """
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(
            SQL(
                """
                CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_skills_trgm
                ON {search_cache_table} USING GIN (skills_text gin_trgm_ops)
                """
            ).format(search_cache_table=search_cache_table)
        )
        cur.execute(SQL("ANALYZE {search_cache_table}").format(search_cache_table=search_cache_table))


def refresh_search_cache(settings: Settings) -> None:
    with _connect(settings) as conn:
        _refresh_search_cache_in_connection(conn, settings.profiles_table)
        conn.commit()


# Filter out dates, numbers, malformed arrays, and cross-category noise
# Use regex; escape { } for Python format and avoid % for psycopg params
_LABEL_FILTER_BASE = (
    "label !~ '^[0-9]{{4}}-[0-9]{{2}}' AND label !~ '^[0-9]+$' "
    "AND label !~ '\\[' AND label !~ '\\]'"
)
_LABEL_FILTER_COUNTRY = _LABEL_FILTER_BASE + " AND LOWER(label) NOT IN ('north america','0')"
_LABEL_FILTER_INDUSTRY = _LABEL_FILTER_BASE + " AND LOWER(label) NOT IN ('united states','0')"
_LABEL_FILTER_SENIORITY = (
    _LABEL_FILTER_BASE
    + " AND LOWER(label) NOT IN ('operations','engineering','sales','0')"
)


def _fetch_top_counts(
    conn: psycopg.Connection,
    table_name: str,
    label_expr_sql: str,
    limit: int = 10,
    label_filter: str = _LABEL_FILTER_BASE,
) -> list[dict[str, Any]]:
    table = _table_sql(table_name)
    query = SQL(
        """
        SELECT label, count
        FROM (
            SELECT {label_expr} AS label, COUNT(*)::int AS count
            FROM {table}
            GROUP BY 1
        ) grouped
        WHERE """ + label_filter + """
        ORDER BY count DESC, label ASC
        LIMIT %s
        """
    ).format(label_expr=SQL(label_expr_sql), table=table)
    with conn.cursor() as cur:
        cur.execute(query, (limit,))
        rows = cur.fetchall()
    return [{"label": row["label"] or "unknown", "count": row["count"]} for row in rows]


def _fetch_split_list_counts(
    conn: psycopg.Connection,
    table_name: str,
    column_name: str,
    limit: int = 10,
    label_filter: str = _LABEL_FILTER_BASE,
) -> list[dict[str, Any]]:
    table = _table_sql(table_name)
    column = Identifier(column_name)
    query = SQL(
        """
        SELECT label, COUNT(*)::int AS count
        FROM (
            SELECT LOWER(NULLIF(TRIM(BOTH ' ' FROM REPLACE(REPLACE(item, '''', ''), '\"', '')), '')) AS label
            FROM {table},
                 LATERAL REGEXP_SPLIT_TO_TABLE(TRIM(BOTH '[]' FROM COALESCE({column}, '')), ',') AS item
            WHERE NULLIF(TRIM(BOTH '[]' FROM COALESCE({column}, '')), '') IS NOT NULL
        ) split_values
        WHERE label IS NOT NULL AND """ + label_filter + """
        GROUP BY label
        ORDER BY count DESC, label ASC
        LIMIT %s
        """
    ).format(table=table, column=column)
    with conn.cursor() as cur:
        cur.execute(query, (limit,))
        rows = cur.fetchall()
    return [{"label": row["label"] or "unknown", "count": row["count"]} for row in rows]


def _coerce_count_items(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "unknown")
        try:
            count = int(item.get("count") or 0)
        except (TypeError, ValueError):
            count = 0
        normalized.append({"label": label, "count": count})
    return normalized


def _date_parse_expression() -> str:
    return """
    CASE
        WHEN job_last_updated ~ '^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]$' THEN job_last_updated::date
        WHEN job_last_updated ~ '^[0-9][0-9][0-9][0-9]-[0-9][0-9]$' THEN (job_last_updated || '-01')::date
        WHEN job_last_updated ~ '^[0-9][0-9][0-9][0-9]$' THEN (job_last_updated || '-01-01')::date
        ELSE NULL
    END
    """


def _compute_dataset_overview(settings: Settings) -> dict[str, Any]:
    table = _table_sql(settings.profiles_table)
    date_expr = _date_parse_expression()
    query = SQL(
        """
        SELECT
            COUNT(*)::int AS profiles_count,
            COUNT(DISTINCT source_file)::int AS files_scanned,
            %s::int AS column_count,
            FALSE AS truncated,
            ROUND((
                (
                    COUNT(*) FILTER (WHERE NULLIF(TRIM(linkedin_url), '') IS NOT NULL) +
                    COUNT(*) FILTER (WHERE NULLIF(TRIM(location_name), '') IS NOT NULL) +
                    COUNT(*) FILTER (WHERE NULLIF(TRIM(job_company_name), '') IS NOT NULL) +
                    COUNT(*) FILTER (WHERE NULLIF(TRIM(job_title), '') IS NOT NULL)
                )::numeric / NULLIF((COUNT(*) * 4), 0)
            ) * 100, 1) AS completeness_score,
            ROUND((
                COUNT(*) FILTER (
                    WHERE
                        NULLIF(TRIM(work_email), '') IS NOT NULL OR
                        NULLIF(TRIM(emails), '') IS NOT NULL OR
                        NULLIF(TRIM(phone_numbers), '') IS NOT NULL OR
                        NULLIF(TRIM(mobile_phone), '') IS NOT NULL
                )::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 1) AS contactable_rate,
            ROUND((
                COUNT(*) FILTER (WHERE NULLIF(TRIM(linkedin_url), '') IS NOT NULL)::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 1) AS linkedin_coverage_rate,
            ROUND((
                COUNT(*) FILTER (
                    WHERE NULLIF(TRIM(location_country), '') IS NOT NULL OR NULLIF(TRIM(location_name), '') IS NOT NULL
                )::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 1) AS location_coverage_rate,
            ROUND((
                COUNT(*) FILTER (WHERE NULLIF(TRIM(job_company_name), '') IS NOT NULL)::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 1) AS company_coverage_rate,
            ROUND((
                COUNT(*) FILTER (WHERE NULLIF(TRIM(job_title), '') IS NOT NULL)::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 1) AS role_coverage_rate,
            COUNT(*) FILTER (WHERE ({date_expr}) >= (CURRENT_DATE - INTERVAL '30 days'))::int AS updated_last_30d,
            ROUND((
                (
                    COUNT(*) FILTER (WHERE NULLIF(TRIM(linkedin_id), '') IS NOT NULL) -
                    COUNT(DISTINCT NULLIF(TRIM(linkedin_id), ''))
                )::numeric / NULLIF(COUNT(*), 0)
            ) * 100, 2) AS duplicate_risk_rate
        FROM {table}
        """
    ).format(table=table, date_expr=SQL(date_expr))
    with _connect(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (PROFILE_COLUMNS_COUNT,))
            row = cur.fetchone()
        top_industries = _fetch_top_counts(
            conn,
            settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(COALESCE(industry, job_company_industry))), ''), 'unknown')",
            label_filter=_LABEL_FILTER_INDUSTRY,
        )
        top_countries = _fetch_top_counts(
            conn,
            settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(location_country)), ''), 'unknown')",
            label_filter=_LABEL_FILTER_COUNTRY,
        )
        # Use split-list logic (same as Market Insights) so we get senior, manager, etc. from job_title_levels
        top_seniority = _fetch_split_list_counts(
            conn, settings.profiles_table, "job_title_levels",
            limit=10, label_filter=_LABEL_FILTER_SENIORITY,
        )
        top_cities = _fetch_top_counts(
            conn,
            settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(location_locality)), ''), NULLIF(LOWER(TRIM(NULLIF(SPLIT_PART(COALESCE(location_name,''), ',', 1), ''))), ''), 'unknown')",
            limit=15,
            label_filter="label != 'unknown' AND label !~ '^[0-9]'",
        )
        gender_distribution = _fetch_top_counts(
            conn,
            settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(gender)), ''), 'unknown')",
            limit=10,
            label_filter="label != 'unknown' AND LOWER(label) NOT IN ('0', 'n/a')",
        )

    return {
        "profiles_count": row["profiles_count"],
        "files_scanned": row["files_scanned"],
        "column_count": row["column_count"],
        "truncated": False,
        "completeness_score": float(row["completeness_score"] or 0.0),
        "contactable_rate": float(row["contactable_rate"] or 0.0),
        "linkedin_coverage_rate": float(row["linkedin_coverage_rate"] or 0.0),
        "location_coverage_rate": float(row["location_coverage_rate"] or 0.0),
        "company_coverage_rate": float(row["company_coverage_rate"] or 0.0),
        "role_coverage_rate": float(row["role_coverage_rate"] or 0.0),
        "updated_last_30d": row["updated_last_30d"],
        "duplicate_risk_rate": float(row["duplicate_risk_rate"] or 0.0),
        "top_industries": top_industries,
        "top_countries": top_countries,
        "top_seniority": top_seniority,
        "top_cities": top_cities,
        "gender_distribution": gender_distribution,
    }


def _build_profile_filter_where(
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    query: str | None = None,
    name: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
    prefix: str = "",
) -> tuple[list[str], list[Any]]:
    """Build WHERE parts and params for profile filters. prefix is table alias e.g. 'p.'."""
    parts: list[str] = []
    params: list[Any] = []
    i = _normalize_text(industry)
    c = _normalize_text(country)
    r = _normalize_text(role)
    s = _normalize_text(skill)
    q = _normalize_text(query)
    nm = _normalize_text(name)
    city_norm = _normalize_text(city)
    sen = _normalize_text(seniority)
    sal = _normalize_text(salary_band)
    p = prefix

    if i:
        parts.append(f"(LOWER(TRIM(COALESCE({p}industry, {p}job_company_industry))) LIKE %s)")
        params.append(f"%{i}%")
    if c:
        parts.append(f"LOWER(TRIM(COALESCE({p}location_country,''))) LIKE %s")
        params.append(f"%{c}%")
    if r:
        parts.append(f"LOWER(TRIM(COALESCE({p}job_title,''))) LIKE %s")
        params.append(f"%{r}%")
    if s:
        parts.append(f"LOWER(COALESCE({p}skills,'')) LIKE %s")
        params.append(f"%{s}%")
    if q:
        parts.append(
            f"(LOWER(COALESCE({p}job_title,'')) || ' ' || LOWER(COALESCE({p}summary,'')) || ' ' || LOWER(COALESCE({p}skills,''))) LIKE %s"
        )
        params.append(f"%{q}%")
    if nm:
        parts.append(f"{p}full_name ILIKE %s")
        params.append(f"%{nm}%")
    if city_norm:
        parts.append(
            f"(LOWER(TRIM(COALESCE({p}location_locality,''))) LIKE %s OR LOWER(TRIM(COALESCE({p}location_name,''))) LIKE %s)"
        )
        params.extend([f"%{city_norm}%", f"%{city_norm}%"])
    if sen:
        parts.append(f"LOWER(TRIM(BOTH '[]' FROM COALESCE({p}job_title_levels,''))) LIKE %s")
        params.append(f"%{sen}%")
    if sal:
        if sal == "<50k":
            parts.append(
                "(NULLIF(REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 50000)"
            )
        elif sal == "50k-100k":
            parts.append(
                "(NULLIF(REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 50000 AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 100000)"
            )
        elif sal == "100k-150k":
            parts.append(
                "(NULLIF(REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 100000 AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 150000)"
            )
        elif sal == "150k-200k":
            parts.append(
                "(NULLIF(REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 150000 AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 200000)"
            )
        elif sal == "200k+":
            parts.append(
                "(NULLIF(REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL AND REPLACE(SUBSTRING(COALESCE(" + p + "inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 200000)"
            )
    return parts, params


def _compute_market_insights(
    settings: Settings,
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    query: str | None = None,
    name: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
) -> dict[str, Any]:
    table = _table_sql(settings.profiles_table)
    filter_parts, filter_params = _build_profile_filter_where(
        industry=industry, country=country, role=role, skill=skill, query=query,
        name=name, city=city, seniority=seniority, salary_band=salary_band, prefix="",
    )
    date_expr = _date_parse_expression()
    base_select = SQL(
        """
        SELECT
            source_file,
            COALESCE(NULLIF(LOWER(TRIM(COALESCE(industry, job_company_industry))), ''), 'unknown') AS industry_label,
            COALESCE(NULLIF(LOWER(TRIM(location_country)), ''), 'unknown') AS country_label,
            COALESCE(NULLIF(LOWER(TRIM(job_title)), ''), 'unknown') AS role_label,
            COALESCE(NULLIF(LOWER(TRIM(job_company_name)), ''), 'unknown') AS company_label,
            TRIM(BOTH '[]' FROM COALESCE(skills, '')) AS skills_raw,
            TRIM(BOTH '[]' FROM COALESCE(job_title_levels, '')) AS seniority_raw,
            CASE
                WHEN NULLIF(REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL
                THEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint
                ELSE NULL
            END AS salary_num,
            CASE
                WHEN NULLIF(REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL THEN
                    CASE
                        WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 50000 THEN '<50k'
                        WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 100000 THEN '50k-100k'
                        WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 150000 THEN '100k-150k'
                        WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 200000 THEN '150k-200k'
                        ELSE '200k+'
                    END
                ELSE 'unknown'
            END AS salary_band,
            (NULLIF(TRIM(work_email), '') IS NOT NULL OR NULLIF(TRIM(emails), '') IS NOT NULL OR
             NULLIF(TRIM(phone_numbers), '') IS NOT NULL OR NULLIF(TRIM(mobile_phone), '') IS NOT NULL) AS has_contact,
            ("""
        + date_expr
        + """) >= (CURRENT_DATE - INTERVAL '30 days') AS updated_30d
        FROM {table}
        """
    ).format(table=table)
    if filter_parts:
        base_select = base_select + SQL(" WHERE ") + SQL(" AND ").join(SQL(p) for p in filter_parts)
    base_cte = SQL("WITH base AS MATERIALIZED (") + base_select + SQL(") ")

    query_main = base_cte + SQL(
        """
        SELECT
            (SELECT COUNT(*)::int FROM base) AS profiles_count,
            (SELECT COUNT(DISTINCT source_file)::int FROM base) AS files_scanned,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT industry_label AS label, COUNT(*)::int AS count
                    FROM base
                    GROUP BY 1
                    HAVING industry_label !~ '^[0-9]{{4}}-[0-9]{{2}}' AND industry_label !~ '^[0-9]+$'
                        AND industry_label !~ '\\[' AND industry_label !~ '\\]'
                        AND LOWER(industry_label) NOT IN ('united states','0')
                    ORDER BY count DESC, label ASC
                    LIMIT 10
                ) ranked
            ), '[]'::jsonb) AS top_industries,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT country_label AS label, COUNT(*)::int AS count
                    FROM base
                    GROUP BY 1
                    HAVING country_label !~ '^[0-9]{{4}}-[0-9]{{2}}' AND country_label !~ '^[0-9]+$'
                        AND country_label !~ '\\[' AND country_label !~ '\\]'
                        AND LOWER(country_label) NOT IN ('north america','0')
                    ORDER BY count DESC, label ASC
                    LIMIT 10
                ) ranked
            ), '[]'::jsonb) AS top_countries,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT role_label AS label, COUNT(*)::int AS count
                    FROM base
                    GROUP BY 1
                    ORDER BY count DESC, label ASC
                    LIMIT 10
                ) ranked
            ), '[]'::jsonb) AS top_roles,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT label, COUNT(*)::int AS count
                    FROM (
                        SELECT LOWER(NULLIF(TRIM(BOTH ' ' FROM REPLACE(REPLACE(item, '''', ''), '\"', '')), '')) AS label
                        FROM base,
                             LATERAL REGEXP_SPLIT_TO_TABLE(skills_raw, ',') AS item
                        WHERE NULLIF(skills_raw, '') IS NOT NULL
                    ) split_values
                    WHERE label IS NOT NULL
                    GROUP BY label
                    ORDER BY count DESC, label ASC
                    LIMIT 10
                ) ranked
            ), '[]'::jsonb) AS top_skills,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT label, COUNT(*)::int AS count
                    FROM (
                        SELECT 'unknown' AS label
                        FROM base
                        WHERE NULLIF(seniority_raw, '') IS NULL
                        UNION ALL
                        SELECT LOWER(NULLIF(TRIM(BOTH ' ' FROM REPLACE(REPLACE(item, '''', ''), '\"', '')), '')) AS label
                        FROM base,
                             LATERAL REGEXP_SPLIT_TO_TABLE(seniority_raw, ',') AS item
                        WHERE NULLIF(seniority_raw, '') IS NOT NULL
                    ) seniority_values
                    WHERE label IS NOT NULL
                        AND label !~ '^[0-9]{{4}}-[0-9]{{2}}' AND label !~ '^[0-9]+$'
                        AND label NOT LIKE '%%[%%' AND label NOT LIKE '%%]%%'
                        AND LOWER(label) NOT IN ('operations','engineering','sales','0')
                    GROUP BY label
                    ORDER BY count DESC, label ASC
                    LIMIT 10
                ) ranked
            ), '[]'::jsonb) AS seniority_mix,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_object('label', label, 'count', count))
                FROM (
                    SELECT salary_band AS label, COUNT(*)::int AS count
                    FROM base
                    GROUP BY 1
                    ORDER BY count DESC, label ASC
                    LIMIT 6
                ) ranked
            ), '[]'::jsonb) AS salary_bands
        """
    )

    with _connect(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(query_main, filter_params)
            base = cur.fetchone()

    result = {
        "profiles_count": base["profiles_count"],
        "files_scanned": base["files_scanned"],
        "truncated": False,
        "top_industries": _coerce_count_items(base["top_industries"]),
        "top_countries": _coerce_count_items(base["top_countries"]),
        "top_roles": _coerce_count_items(base["top_roles"]),
        "top_skills": _coerce_count_items(base["top_skills"]),
        "seniority_mix": _coerce_count_items(base["seniority_mix"]),
        "salary_bands": _coerce_count_items(base["salary_bands"]),
        "salary_benchmarks": [],
        "top_employers": [],
        "industry_country_matrix": [],
        "skill_clusters": [],
        "updated_last_30d_by_industry": [],
        "contactability_by_industry": [],
        "contactability_by_role": [],
        "active_filters": {
            k: v
            for k, v in [
                ("industry", industry),
                ("country", country),
                ("role", role),
                ("skill", skill),
                ("query", query),
                ("city", city),
                ("seniority", seniority),
                ("salary_band", salary_band),
            ]
            if v
        },
    }

    # Second query: extended metrics (salary benchmarks, top employers, cross-tab, trends, contactability)
    query_ext = base_cte + SQL(
        """
        SELECT
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('segment','industry','segment_value',sub.industry_label,'avg_salary',sub.avg_sal,'profile_count',sub.profile_count)), '[]'::jsonb)
             FROM (SELECT industry_label, ROUND(AVG(salary_num)::numeric,0) AS avg_sal, COUNT(*)::int AS profile_count
                   FROM base WHERE salary_num IS NOT NULL GROUP BY industry_label HAVING COUNT(*)>=5 ORDER BY AVG(salary_num) DESC LIMIT 5) sub) AS salary_by_industry,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('segment','role','segment_value',sub.role_label,'avg_salary',sub.avg_sal,'profile_count',sub.profile_count)), '[]'::jsonb)
             FROM (SELECT role_label, ROUND(AVG(salary_num)::numeric,0) AS avg_sal, COUNT(*)::int AS profile_count
                   FROM base WHERE salary_num IS NOT NULL AND role_label!='unknown' GROUP BY role_label HAVING COUNT(*)>=5 ORDER BY AVG(salary_num) DESC LIMIT 5) sub) AS salary_by_role,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('label',company_label,'count',cnt)), '[]'::jsonb)
             FROM (SELECT company_label, COUNT(*)::int AS cnt FROM base WHERE company_label!='unknown' GROUP BY company_label ORDER BY cnt DESC LIMIT 10) x) AS top_employers,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('industry',industry_label,'country',country_label,'count',cnt)), '[]'::jsonb)
             FROM (SELECT industry_label, country_label, COUNT(*)::int AS cnt FROM base WHERE industry_label!='unknown' AND country_label!='unknown' GROUP BY industry_label, country_label ORDER BY cnt DESC LIMIT 15) x) AS industry_country,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('label',industry_label,'count',cnt)), '[]'::jsonb)
             FROM (SELECT industry_label, COUNT(*)::int AS cnt FROM base WHERE updated_30d=TRUE AND industry_label!='unknown' GROUP BY industry_label ORDER BY cnt DESC LIMIT 8) x) AS updated_30d_industry,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('segment','industry','segment_value',industry_label,'total',total,'contactable',contactable,'rate_pct',rate_pct)), '[]'::jsonb)
             FROM (SELECT industry_label, COUNT(*)::int AS total, COUNT(*) FILTER (WHERE has_contact)::int AS contactable, ROUND(100.0*COUNT(*) FILTER (WHERE has_contact)/NULLIF(COUNT(*),0),1) AS rate_pct FROM base WHERE industry_label!='unknown' GROUP BY industry_label HAVING COUNT(*)>=10 ORDER BY rate_pct DESC NULLS LAST LIMIT 8) x) AS contact_industry,
            (SELECT COALESCE(jsonb_agg(jsonb_build_object('segment','role','segment_value',role_label,'total',total,'contactable',contactable,'rate_pct',rate_pct)), '[]'::jsonb)
             FROM (SELECT role_label, COUNT(*)::int AS total, COUNT(*) FILTER (WHERE has_contact)::int AS contactable, ROUND(100.0*COUNT(*) FILTER (WHERE has_contact)/NULLIF(COUNT(*),0),1) AS rate_pct FROM base WHERE role_label!='unknown' GROUP BY role_label HAVING COUNT(*)>=10 ORDER BY rate_pct DESC NULLS LAST LIMIT 8) x) AS contact_role
        """
    )
    with _connect(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(query_ext, filter_params)
            ext = cur.fetchone()

    def _salary_bench(lst: Any) -> list[dict[str, Any]]:
        if not isinstance(lst, list):
            return []
        return [
            {"segment": x.get("segment", ""), "segment_value": x.get("segment_value", ""), "avg_salary": float(x.get("avg_salary") or 0), "profile_count": int(x.get("profile_count") or 0)}
            for x in lst
        ]

    if ext:
        result["salary_benchmarks"] = _salary_bench(ext.get("salary_by_industry") or []) + _salary_bench(ext.get("salary_by_role") or [])
        result["top_employers"] = _coerce_count_items(ext.get("top_employers"))
        result["industry_country_matrix"] = [
            {"industry": x["industry"], "country": x["country"], "count": x["count"]}
            for x in (ext.get("industry_country") or [])
        ]
        result["updated_last_30d_by_industry"] = _coerce_count_items(ext.get("updated_30d_industry"))
        result["contactability_by_industry"] = [
            {"segment": "industry", "segment_value": x.get("segment_value", ""), "total": int(x.get("total") or 0), "contactable": int(x.get("contactable") or 0), "rate_pct": float(x.get("rate_pct") or 0)}
            for x in (ext.get("contact_industry") or [])
        ]
        result["contactability_by_role"] = [
            {"segment": "role", "segment_value": x.get("segment_value", ""), "total": int(x.get("total") or 0), "contactable": int(x.get("contactable") or 0), "rate_pct": float(x.get("rate_pct") or 0)}
            for x in (ext.get("contact_role") or [])
        ]

    # Skill clusters: aggregate skills by keyword groups (Python-side for flexibility)
    with _connect(settings) as conn:
        cluster_query = base_cte + SQL(
            """
            SELECT skills_raw FROM base WHERE NULLIF(TRIM(skills_raw),'') IS NOT NULL LIMIT 5000
            """
        )
        with conn.cursor() as cur:
            cur.execute(cluster_query, filter_params)
            skill_rows = cur.fetchall()
    skill_counts: dict[str, int] = {}
    cluster_keywords: dict[str, list[str]] = {
        "Data & Analytics": ["data", "analytics", "sql", "python", "machine learning", "etl", "bi", "tableau", "power bi"],
        "Software Development": ["software", "developer", "programming", "java", "javascript", "react", "api", "aws", "cloud"],
        "Leadership & Management": ["management", "leadership", "project", "team", "strategy", "director", "manager"],
        "Sales & Marketing": ["sales", "marketing", "business development", "account", "customer"],
        "Finance & Accounting": ["finance", "accounting", "financial", "cpa", "budget", "treasury"],
        "Operations & Supply Chain": ["operations", "supply chain", "logistics", "procurement", "inventory"],
        "Engineering & Technical": ["engineer", "technical", "design", "architecture", "infrastructure"],
    }
    for row in skill_rows or []:
        raw = (row.get("skills_raw") or "").lower()
        for skill in re.findall(r"['\"]?([a-z0-9\s\+\#\-\.]+)['\"]?", raw):
            skill = skill.strip().strip("'\"")
            if len(skill) < 2:
                continue
            for cluster, keywords in cluster_keywords.items():
                if any(kw in skill for kw in keywords):
                    skill_counts[cluster] = skill_counts.get(cluster, 0) + 1
                    break
    result["skill_clusters"] = [
        {"cluster": k, "count": v, "top_skills": []}
        for k, v in sorted(skill_counts.items(), key=lambda x: -x[1])[:8]
    ]

    return result


def get_dataset_overview(settings: Settings) -> dict[str, Any]:
    with _connect(settings) as conn:
        cached = _get_cached_payload(conn, DATASET_OVERVIEW_CACHE_KEY)
        if cached:
            return cached
    overview = _compute_dataset_overview(settings)
    with _connect(settings) as conn:
        _upsert_cached_payload(conn, DATASET_OVERVIEW_CACHE_KEY, overview)
        conn.commit()
    return overview


def get_market_insights(
    settings: Settings,
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    query: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
) -> dict[str, Any]:
    has_filters = any([industry, country, role, skill, query, city, seniority, salary_band])
    if not has_filters:
        with _connect(settings) as conn:
            cached = _get_cached_payload(conn, MARKET_INSIGHTS_CACHE_KEY)
            if cached:
                return cached
    insights = _compute_market_insights(
        settings,
        industry=industry,
        country=country,
        role=role,
        skill=skill,
        query=query,
        city=city,
        seniority=seniority,
        salary_band=salary_band,
    )
    if not has_filters:
        with _connect(settings) as conn:
            _upsert_cached_payload(conn, MARKET_INSIGHTS_CACHE_KEY, insights)
            conn.commit()
    return insights


def get_filter_options(settings: Settings) -> dict[str, Any]:
    with _connect(settings) as conn:
        cached = _get_cached_payload(conn, FILTER_OPTIONS_CACHE_KEY)
        if cached:
            return cached

    # Use permissive filters so we always return options (exclude only obvious noise)
    _filter_perm = "label IS NOT NULL AND label != '' AND LOWER(label) NOT IN ('0', 'n/a', 'none', 'null')"
    with _connect(settings) as conn:
        countries = _fetch_top_counts(
            conn, settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(location_country)), ''), 'unknown')",
            limit=80, label_filter=_filter_perm + " AND LOWER(label) NOT IN ('north america', 'unknown')",
        )
        industries = _fetch_top_counts(
            conn, settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(COALESCE(industry, job_company_industry))), ''), 'unknown')",
            limit=80, label_filter=_filter_perm + " AND LOWER(label) NOT IN ('united states', 'unknown')",
        )
        roles = _fetch_top_counts(
            conn, settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(job_title)), ''), 'unknown')",
            limit=80, label_filter=_filter_perm + " AND LOWER(label) != 'unknown'",
        )
        skills = _fetch_split_list_counts(
            conn, settings.profiles_table, "skills", limit=80,
            label_filter=_filter_perm + " AND label !~ '^[0-9]+$'",
        )
        seniorities = _fetch_split_list_counts(
            conn, settings.profiles_table, "job_title_levels",
            limit=20, label_filter=_filter_perm + " AND LOWER(label) NOT IN ('operations', 'engineering', 'sales')",
        )
        cities = _fetch_top_counts(
            conn, settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(location_locality)), ''), NULLIF(LOWER(TRIM(NULLIF(SPLIT_PART(COALESCE(location_name,''), ',', 1), ''))), ''), 'unknown')",
            limit=80, label_filter=_filter_perm + " AND LOWER(label) != 'unknown'",
        )
        genders = _fetch_top_counts(
            conn, settings.profiles_table,
            "COALESCE(NULLIF(LOWER(TRIM(gender)), ''), 'unknown')",
            limit=10, label_filter=_filter_perm + " AND LOWER(label) != 'unknown'",
        )
        table = _table_sql(settings.profiles_table)
        salary_query = SQL(
            """
            SELECT label, count
            FROM (
                SELECT
                    CASE
                        WHEN NULLIF(REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', ''), '') IS NOT NULL THEN
                            CASE
                                WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 50000 THEN '<50k'
                                WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 100000 THEN '50k-100k'
                                WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 150000 THEN '100k-150k'
                                WHEN REPLACE(SUBSTRING(COALESCE(inferred_salary, '') FROM '[0-9][0-9,]*'), ',', '')::bigint < 200000 THEN '150k-200k'
                                ELSE '200k+'
                            END
                        ELSE 'unknown'
                    END AS label,
                    COUNT(*)::int AS count
                FROM {table}
                GROUP BY 1
            ) grouped
            WHERE label != 'unknown'
            ORDER BY count DESC, label ASC
            LIMIT 6
            """
        ).format(table=table)
        with conn.cursor() as cur:
            cur.execute(salary_query)
            salary_rows = cur.fetchall()
        salary_bands = [{"label": r["label"] or "unknown", "count": r["count"]} for r in salary_rows]

    result = {
        "countries": countries,
        "industries": industries,
        "roles": roles,
        "skills": skills,
        "seniorities": seniorities,
        "cities": cities,
        "genders": genders,
        "salary_bands": salary_bands,
    }
    with _connect(settings) as conn:
        _upsert_cached_payload(conn, FILTER_OPTIONS_CACHE_KEY, result)
        conn.commit()
    return result


def refresh_analytics_cache(settings: Settings) -> dict[str, Any]:
    with _connect(settings) as conn:
        _refresh_search_cache_in_connection(conn, settings.profiles_table)
        conn.commit()
    overview = _compute_dataset_overview(settings)
    insights = _compute_market_insights(settings)
    filter_options = get_filter_options(settings)  # also caches itself
    # Pre-warm default profiles page so first load is instant
    default_profiles = search_profiles_sql(settings, offset=0, limit=60)
    with _connect(settings) as conn:
        _upsert_cached_payload(conn, DATASET_OVERVIEW_CACHE_KEY, overview)
        _upsert_cached_payload(conn, MARKET_INSIGHTS_CACHE_KEY, insights)
        _upsert_cached_payload(conn, DEFAULT_PROFILES_CACHE_KEY, default_profiles)
        conn.commit()
    return {"dataset_overview": overview, "market_insights": insights, "filter_options": filter_options}


def search_profiles_sql(
    settings: Settings,
    query: str | None = None,
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    gender: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    table = _table_sql(settings.profiles_table)
    q = _normalize_text(query)
    i = _normalize_text(industry)
    c = _normalize_text(country)
    r = _normalize_text(role)
    s = _normalize_text(skill)
    nm = _normalize_text(name)
    em = _normalize_text(email)
    ph = _normalize_text(phone)
    g = _normalize_text(gender)
    city_norm = _normalize_text(city)
    sen = _normalize_text(seniority)
    sal = _normalize_text(salary_band)

    has_search = bool(q or i or c or r or s)
    has_profile_filter = bool(nm or em or ph or g or city_norm or sen or sal)

    # Fast path: default "Recommended results" page is cached for instant load
    if not has_search and not has_profile_filter and offset == 0 and limit == 60:
        with _connect(settings) as conn:
            cached = _get_cached_payload(conn, DEFAULT_PROFILES_CACHE_KEY)
            if cached:
                return cached

    where_sql_parts: list[str] = []
    params: list[Any] = []
    use_search_cache = False
    search_table = _search_cache_table_sql()

    if q:
        where_sql_parts.append("sc.search_text LIKE %s")
        params.append(f"%{q}%")
        use_search_cache = True
    if i:
        where_sql_parts.append("sc.industry_text LIKE %s")
        params.append(f"%{i}%")
        use_search_cache = True
    if c:
        where_sql_parts.append("sc.country_text LIKE %s")
        params.append(f"%{c}%")
        use_search_cache = True
    if r:
        where_sql_parts.append("sc.role_text LIKE %s")
        params.append(f"%{r}%")
        use_search_cache = True
    if s:
        where_sql_parts.append("sc.skills_text LIKE %s")
        params.append(f"%{s}%")
        use_search_cache = True

    # Profile-level filters (apply to profiles table; use "p." when joined via search_cache)
    profile_where_parts: list[str] = []
    if nm:
        profile_where_parts.append("full_name ILIKE %s")
        params.append(f"%{nm}%")
    if em:
        profile_where_parts.append("(work_email ILIKE %s OR emails ILIKE %s)")
        params.extend([f"%{em}%", f"%{em}%"])
    if ph:
        profile_where_parts.append("(phone_numbers ILIKE %s OR mobile_phone ILIKE %s)")
        params.extend([f"%{ph}%", f"%{ph}%"])
    if g:
        profile_where_parts.append("LOWER(TRIM(COALESCE(gender,''))) LIKE %s")
        params.append(f"%{g}%")
    if city_norm:
        profile_where_parts.append("(LOWER(TRIM(COALESCE(location_locality,''))) LIKE %s OR LOWER(TRIM(COALESCE(location_name,''))) LIKE %s)")
        params.extend([f"%{city_norm}%", f"%{city_norm}%"])
    if sen:
        profile_where_parts.append("LOWER(TRIM(BOTH '[]' FROM COALESCE(job_title_levels,''))) LIKE %s")
        params.append(f"%{sen}%")
    if sal:
        if sal == "<50k":
            profile_where_parts.append("(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 50000)")
        elif sal == "50k-100k":
            profile_where_parts.append("(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 50000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 100000)")
        elif sal == "100k-150k":
            profile_where_parts.append("(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 100000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 150000)")
        elif sal == "150k-200k":
            profile_where_parts.append("(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 150000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 200000)")
        elif sal == "200k+":
            profile_where_parts.append("(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 200000)")

    all_where_parts = list(where_sql_parts)
    profile_prefix = "p." if use_search_cache else ""
    for part in profile_where_parts:
        all_where_parts.append(profile_prefix + part)

    where_clause = SQL(" WHERE ") + SQL(" AND ").join(SQL(part) for part in all_where_parts) if all_where_parts else SQL("")

    base_select_query = (
        SQL(
            """
        SELECT
            id,
            full_name AS name,
            job_title AS role,
            job_company_name AS company,
            location_name AS location,
            CASE
                WHEN NULLIF(TRIM(skills), '') IS NULL OR TRIM(skills) = '[]' THEN ARRAY[]::text[]
                ELSE ARRAY(
                    SELECT TRIM(BOTH ' ' FROM REPLACE(REPLACE(item, '''', ''), '\"', ''))
                    FROM UNNEST(string_to_array(TRIM(BOTH '[]' FROM skills), ',')) AS item
                    WHERE NULLIF(TRIM(item), '') IS NOT NULL
                    LIMIT 6
                )
            END AS skills,
            CASE
                WHEN NULLIF(TRIM(job_title_levels), '') IS NULL OR TRIM(job_title_levels) = '[]' THEN 'unknown'
                ELSE COALESCE(
                    NULLIF(TRIM(BOTH ' ' FROM split_part(REPLACE(REPLACE(TRIM(BOTH '[]' FROM job_title_levels), '''', ''), '\"', ''), ',', 1)), ''),
                    'unknown'
                )
            END AS seniority,
            CASE
                WHEN inferred_years_experience ~ '^\\d+(\\.\\d+)?$'
                    THEN inferred_years_experience::numeric::int
                ELSE 0
            END AS experience_years,
            COALESCE(summary, '') AS summary,
            COALESCE(skills, '') AS raw_skills,
            COALESCE(NULLIF(job_last_updated, ''), NULLIF(location_last_updated, ''), 'unknown') AS last_activity
        FROM {table}
        """
        ).format(table=table)
        + where_clause
        + SQL(" ORDER BY full_name ASC OFFSET %s LIMIT %s")
    )

    with _connect(settings) as conn:
        if use_search_cache:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass(%s) AS regclass", (f"public.{SEARCH_CACHE_TABLE_NAME}",))
                regclass_row = cur.fetchone()
                if not regclass_row or not regclass_row.get("regclass"):
                    _refresh_search_cache_in_connection(conn, settings.profiles_table)
                    conn.commit()

        if use_search_cache:
            total_query = (
                SQL(
                    """
                    SELECT
                        COUNT(*)::int AS total_matches,
                        COUNT(*)::int AS scanned_rows,
                        COUNT(DISTINCT sc.source_file)::int AS files_scanned
                    FROM {search_table} sc
                    """
                ).format(search_table=search_table)
                + where_clause
            )
            page_query = (
                SQL(
                    """
                    SELECT
                        p.id,
                        p.full_name AS name,
                        p.job_title AS role,
                        p.job_company_name AS company,
                        p.location_name AS location,
                        CASE
                            WHEN NULLIF(TRIM(p.skills), '') IS NULL OR TRIM(p.skills) = '[]' THEN ARRAY[]::text[]
                            ELSE ARRAY(
                                SELECT TRIM(BOTH ' ' FROM REPLACE(REPLACE(item, '''', ''), '\"', ''))
                                FROM UNNEST(string_to_array(TRIM(BOTH '[]' FROM p.skills), ',')) AS item
                                WHERE NULLIF(TRIM(item), '') IS NOT NULL
                                LIMIT 6
                            )
                        END AS skills,
                        CASE
                            WHEN NULLIF(TRIM(p.job_title_levels), '') IS NULL OR TRIM(p.job_title_levels) = '[]' THEN 'unknown'
                            ELSE COALESCE(
                                NULLIF(TRIM(BOTH ' ' FROM split_part(REPLACE(REPLACE(TRIM(BOTH '[]' FROM p.job_title_levels), '''', ''), '\"', ''), ',', 1)), ''),
                                'unknown'
                            )
                        END AS seniority,
                        CASE
                            WHEN p.inferred_years_experience ~ '^\\d+(\\.\\d+)?$'
                                THEN p.inferred_years_experience::numeric::int
                            ELSE 0
                        END AS experience_years,
                        COALESCE(p.summary, '') AS summary,
                        COALESCE(p.skills, '') AS raw_skills,
                        COALESCE(NULLIF(p.job_last_updated, ''), NULLIF(p.location_last_updated, ''), 'unknown') AS last_activity
                    FROM {search_table} sc
                    JOIN {profiles_table} p ON p.row_id = sc.row_id
                    """
                ).format(search_table=search_table, profiles_table=table)
                + where_clause
                + SQL(" ORDER BY p.full_name ASC OFFSET %s LIMIT %s")
            )
        else:
            total_query = (
                SQL(
                    "SELECT COUNT(*)::int AS total_matches, COUNT(*)::int AS scanned_rows, COUNT(DISTINCT source_file)::int AS files_scanned FROM {}"
                ).format(table)
                + where_clause
            )
            page_query = base_select_query

        with conn.cursor() as cur:
            if all_where_parts:
                cur.execute(total_query, params)
                meta = cur.fetchone()
            else:
                overview = _get_cached_payload(conn, DATASET_OVERVIEW_CACHE_KEY)
                if overview:
                    total_profiles = int(overview.get("profiles_count") or 0)
                    files_scanned = int(overview.get("files_scanned") or 0)
                    meta = {
                        "total_matches": total_profiles,
                        "scanned_rows": total_profiles,
                        "files_scanned": files_scanned,
                    }
                else:
                    cur.execute(total_query, params)
                    meta = cur.fetchone()

            page_params = [*params, offset, limit]
            cur.execute(page_query, page_params)
            rows = cur.fetchall()

    def compute_score(row: dict[str, Any]) -> int:
        score = 10
        haystack_name = (row.get("name") or "").lower()
        haystack_role = (row.get("role") or "").lower()
        haystack_location = (row.get("location") or "").lower()
        haystack_company = (row.get("company") or "").lower()
        haystack_summary = (row.get("summary") or "").lower()
        haystack_skills = (row.get("raw_skills") or "").lower()
        if q:
            if q in haystack_name:
                score += 45
            elif q in haystack_role or q in haystack_summary or q in haystack_skills:
                score += 25
            else:
                score += 8
        if r and r in haystack_role:
            score += 20
        if c and c in haystack_location:
            score += 12
        if i and (i in haystack_company or i in haystack_summary):
            score += 8
        if s and s in haystack_skills:
            score += 15
        exp = row.get("experience_years") or 0
        if isinstance(exp, int):
            score += min(7, max(0, exp // 4))
        return max(1, min(100, score))

    def confidence_from_score(score: int) -> str:
        if score >= 80:
            return "High"
        if score >= 55:
            return "Medium"
        return "Low"

    profiles = []
    for row in rows:
        relevance_score = compute_score(row)
        profiles.append(
            {
                "id": row["id"] or "",
                "name": row["name"] or "",
                "role": row["role"] or "",
                "company": row["company"] or "",
                "location": row["location"] or "",
                "skills": row["skills"] or [],
                "seniority": row["seniority"] or "unknown",
                "experience_years": row["experience_years"] or 0,
                "summary": row["summary"] or "",
                "relevance_score": relevance_score,
                "confidence": confidence_from_score(relevance_score),
                "last_activity": row["last_activity"] or "unknown",
            }
        )

    profiles.sort(key=lambda item: (-item["relevance_score"], item["name"]))

    result = {
        "profiles": profiles,
        "returned": len(profiles),
        "total_matches": meta["total_matches"],
        "offset": offset,
        "scanned_rows": meta["scanned_rows"],
        "files_scanned": meta["files_scanned"],
        "truncated": False,
    }

    # Cache default page for instant subsequent loads
    if not has_search and not has_profile_filter and offset == 0 and limit == 60:
        with _connect(settings) as conn:
            _upsert_cached_payload(conn, DEFAULT_PROFILES_CACHE_KEY, result)
            conn.commit()

    return result


# Profile columns for full export (matches CSV schema, excludes row_id/loaded_at)
EXPORT_COLUMNS = [
    "id", "full_name", "first_name", "last_name", "gender", "linkedin_url", "linkedin_username", "linkedin_id",
    "facebook_url", "facebook_username", "facebook_id", "industry", "job_title", "job_title_role", "job_title_levels",
    "job_company_id", "job_company_name", "job_company_website", "job_company_size", "job_company_founded",
    "job_company_industry", "job_company_linkedin_url", "job_company_linkedin_id", "job_company_facebook_url",
    "job_company_twitter_url", "job_company_location_name", "job_company_location_locality", "job_company_location_metro",
    "job_company_location_region", "job_company_location_geo", "job_company_location_country",
    "job_company_location_continent", "job_last_updated", "job_start_date", "location_name", "location_locality",
    "location_metro", "location_region", "location_country", "location_continent", "location_geo",
    "location_last_updated", "linkedin_connections", "inferred_salary", "inferred_years_experience", "summary",
    "phone_numbers", "emails", "interests", "skills", "location_names", "regions", "countries", "street_addresses",
    "experience", "education", "profiles", "certifications", "languages", "version_status", "work_email",
    "job_company_location_street_address", "job_company_location_postal_code", "job_summary",
    "location_street_address", "location_postal_code", "middle_initial", "middle_name", "birth_year", "birth_date",
    "twitter_url", "twitter_username", "github_url", "github_username", "mobile_phone", "location_address_line_2",
    "job_title_sub_role", "job_company_location_address_line_2", "source_file",
]


def export_profiles_stream(
    settings: Settings,
    query: str | None = None,
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    gender: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Stream full profile rows matching the same filters as search. Yields dicts with all export columns."""
    table = _table_sql(settings.profiles_table)
    q = _normalize_text(query)
    i = _normalize_text(industry)
    c = _normalize_text(country)
    r = _normalize_text(role)
    s = _normalize_text(skill)
    nm = _normalize_text(name)
    em = _normalize_text(email)
    ph = _normalize_text(phone)
    g = _normalize_text(gender)
    city_norm = _normalize_text(city)
    sen = _normalize_text(seniority)
    sal = _normalize_text(salary_band)

    where_sql_parts: list[str] = []
    params: list[Any] = []
    use_search_cache = False
    search_table = _search_cache_table_sql()

    if q:
        where_sql_parts.append("sc.search_text LIKE %s")
        params.append(f"%{q}%")
        use_search_cache = True
    if i:
        where_sql_parts.append("sc.industry_text LIKE %s")
        params.append(f"%{i}%")
        use_search_cache = True
    if c:
        where_sql_parts.append("sc.country_text LIKE %s")
        params.append(f"%{c}%")
        use_search_cache = True
    if r:
        where_sql_parts.append("sc.role_text LIKE %s")
        params.append(f"%{r}%")
        use_search_cache = True
    if s:
        where_sql_parts.append("sc.skills_text LIKE %s")
        params.append(f"%{s}%")
        use_search_cache = True

    profile_where_parts: list[str] = []
    if nm:
        profile_where_parts.append("full_name ILIKE %s")
        params.append(f"%{nm}%")
    if em:
        profile_where_parts.append("(work_email ILIKE %s OR emails ILIKE %s)")
        params.extend([f"%{em}%", f"%{em}%"])
    if ph:
        profile_where_parts.append("(phone_numbers ILIKE %s OR mobile_phone ILIKE %s)")
        params.extend([f"%{ph}%", f"%{ph}%"])
    if g:
        profile_where_parts.append("LOWER(TRIM(COALESCE(gender,''))) LIKE %s")
        params.append(f"%{g}%")
    if city_norm:
        profile_where_parts.append(
            "(LOWER(TRIM(COALESCE(location_locality,''))) LIKE %s OR LOWER(TRIM(COALESCE(location_name,''))) LIKE %s)"
        )
        params.extend([f"%{city_norm}%", f"%{city_norm}%"])
    if sen:
        profile_where_parts.append("LOWER(TRIM(BOTH '[]' FROM COALESCE(job_title_levels,''))) LIKE %s")
        params.append(f"%{sen}%")
    if sal:
        if sal == "<50k":
            profile_where_parts.append(
                "(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 50000)"
            )
        elif sal == "50k-100k":
            profile_where_parts.append(
                "(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 50000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 100000)"
            )
        elif sal == "100k-150k":
            profile_where_parts.append(
                "(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 100000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 150000)"
            )
        elif sal == "150k-200k":
            profile_where_parts.append(
                "(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 150000 AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint < 200000)"
            )
        elif sal == "200k+":
            profile_where_parts.append(
                "(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*') <> '' AND REPLACE(SUBSTRING(COALESCE(inferred_salary,'') FROM '[0-9][0-9,]*'), ',', '')::bigint >= 200000)"
            )

    all_where_parts = list(where_sql_parts)
    profile_prefix = "p." if use_search_cache else ""
    for part in profile_where_parts:
        all_where_parts.append(profile_prefix + part)

    where_clause = (
        SQL(" WHERE ") + SQL(" AND ").join(SQL(part) for part in all_where_parts) if all_where_parts else SQL("")
    )
    col_list = SQL(", ").join(Identifier(col) for col in EXPORT_COLUMNS)
    col_list_p = SQL(", ").join(SQL("{}.{}").format(Identifier("p"), Identifier(col)) for col in EXPORT_COLUMNS)

    with _connect(settings) as conn:
        if use_search_cache:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass(%s) AS regclass", (f"public.{SEARCH_CACHE_TABLE_NAME}",))
                regclass_row = cur.fetchone()
                if not regclass_row or not regclass_row.get("regclass"):
                    _refresh_search_cache_in_connection(conn, settings.profiles_table)
                    conn.commit()

        if use_search_cache:
            export_query = (
                SQL("SELECT {cols} FROM {search_table} sc JOIN {profiles_table} p ON p.row_id = sc.row_id").format(
                    cols=col_list_p,
                    search_table=search_table,
                    profiles_table=table,
                )
                + where_clause
                + SQL(" ORDER BY p.full_name ASC")
            )
        else:
            export_query = (
                SQL("SELECT {cols} FROM {table}").format(cols=col_list, table=table)
                + where_clause
                + SQL(" ORDER BY full_name ASC")
            )

        with conn.cursor(name="export_cursor") as cur:
            cur.itersize = 1000
            cur.execute(export_query, params)
            for row in cur:
                yield dict(row)


def get_profile_by_id(settings: Settings, profile_id: str) -> dict[str, Any] | None:
    """Fetch full profile row by id. Returns None if not found."""
    if not profile_id or not str(profile_id).strip():
        return None
    table = _table_sql(settings.profiles_table)
    col_list = SQL(", ").join(Identifier(col) for col in EXPORT_COLUMNS)
    query = SQL("SELECT {cols} FROM {table} WHERE id = %s LIMIT 1").format(cols=col_list, table=table)
    with _connect(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (str(profile_id).strip(),))
            row = cur.fetchone()
    return dict(row) if row else None
