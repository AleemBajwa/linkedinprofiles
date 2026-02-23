from __future__ import annotations

import argparse
import csv
from pathlib import Path

import psycopg
from psycopg.sql import Identifier, SQL

from app.config import get_settings
from app.sql_repository import refresh_analytics_cache

COLUMNS = [
    "id",
    "full_name",
    "first_name",
    "last_name",
    "gender",
    "linkedin_url",
    "linkedin_username",
    "linkedin_id",
    "facebook_url",
    "facebook_username",
    "facebook_id",
    "industry",
    "job_title",
    "job_title_role",
    "job_title_levels",
    "job_company_id",
    "job_company_name",
    "job_company_website",
    "job_company_size",
    "job_company_founded",
    "job_company_industry",
    "job_company_linkedin_url",
    "job_company_linkedin_id",
    "job_company_facebook_url",
    "job_company_twitter_url",
    "job_company_location_name",
    "job_company_location_locality",
    "job_company_location_metro",
    "job_company_location_region",
    "job_company_location_geo",
    "job_company_location_country",
    "job_company_location_continent",
    "job_last_updated",
    "job_start_date",
    "location_name",
    "location_locality",
    "location_metro",
    "location_region",
    "location_country",
    "location_continent",
    "location_geo",
    "location_last_updated",
    "linkedin_connections",
    "inferred_salary",
    "inferred_years_experience",
    "summary",
    "phone_numbers",
    "emails",
    "interests",
    "skills",
    "location_names",
    "regions",
    "countries",
    "street_addresses",
    "experience",
    "education",
    "profiles",
    "certifications",
    "languages",
    "version_status",
    "work_email",
    "job_company_location_street_address",
    "job_company_location_postal_code",
    "job_summary",
    "location_street_address",
    "location_postal_code",
    "middle_initial",
    "middle_name",
    "birth_year",
    "birth_date",
    "twitter_url",
    "twitter_username",
    "github_url",
    "github_username",
    "mobile_phone",
    "location_address_line_2",
    "job_title_sub_role",
    "job_company_location_address_line_2",
]

SAFE_INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_profiles_id ON profiles (id)",
    "CREATE INDEX IF NOT EXISTS idx_profiles_full_name ON profiles (full_name)",
    "CREATE INDEX IF NOT EXISTS idx_profiles_full_name_lower ON profiles ((LOWER(full_name)))",
    "CREATE INDEX IF NOT EXISTS idx_profiles_job_title_lower ON profiles ((LOWER(job_title)))",
    "CREATE INDEX IF NOT EXISTS idx_profiles_country_prefix ON profiles ((LEFT(LOWER(location_country), 100)))",
    "CREATE INDEX IF NOT EXISTS idx_profiles_industry_prefix ON profiles ((LEFT(LOWER(industry), 120)))",
    "CREATE INDEX IF NOT EXISTS idx_profiles_company_prefix ON profiles ((LEFT(LOWER(job_company_name), 140)))",
    "CREATE INDEX IF NOT EXISTS idx_profiles_linkedin_id ON profiles (linkedin_id)",
]

DROP_INDEX_SQL = [
    "DROP INDEX IF EXISTS idx_profiles_country_lower",
    "DROP INDEX IF EXISTS idx_profiles_industry_lower",
    "DROP INDEX IF EXISTS idx_profiles_company_lower",
]


def _column_sql(columns: list[str]) -> SQL:
    return SQL(", ").join(Identifier(col) for col in columns)


def load_profiles(reset: bool, profiles_dir: Path) -> None:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required in api/.env")

    api_root = Path(__file__).resolve().parents[1]
    schema_path = api_root / "sql" / "schema.sql"
    if not schema_path.exists():
        raise RuntimeError(f"Schema file missing: {schema_path}")
    if not profiles_dir.exists():
        raise RuntimeError(f"Profiles directory not found: {profiles_dir}")

    files = sorted(profiles_dir.glob("*.csv"))
    if not files:
        raise RuntimeError(f"No CSV files found in {profiles_dir}")

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(schema_path.read_text(encoding="utf-8"))
            for stmt in DROP_INDEX_SQL:
                cur.execute(stmt)
            if reset:
                cur.execute(SQL("TRUNCATE TABLE {}").format(Identifier(settings.profiles_table)))
            cur.execute(
                SQL("CREATE TEMP TABLE tmp_profiles (LIKE {} INCLUDING DEFAULTS)").format(
                    Identifier(settings.profiles_table)
                )
            )
            conn.commit()

        total_loaded = 0
        copy_sql = SQL("COPY tmp_profiles ({}) FROM STDIN WITH (FORMAT csv)").format(_column_sql(COLUMNS))
        insert_sql = SQL(
            "INSERT INTO {} ({}, source_file) SELECT {}, %s FROM tmp_profiles"
        ).format(
            Identifier(settings.profiles_table),
            _column_sql(COLUMNS),
            _column_sql(COLUMNS),
        )

        for idx, file_path in enumerate(files, start=1):
            with conn.cursor() as cur:
                cur.execute("TRUNCATE tmp_profiles")
                with cur.copy(copy_sql) as copy:
                    writer = csv.writer(copy, lineterminator="\n")
                    with file_path.open("r", encoding="utf-8-sig", newline="") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            values = [row.get(col) or "" for col in COLUMNS]
                            writer.writerow(values)
                cur.execute(insert_sql, (file_path.name,))
                cur.execute("SELECT COUNT(*) FROM tmp_profiles")
                file_rows = int(cur.fetchone()[0])
                total_loaded += file_rows
                conn.commit()
            print(f"[{idx}/{len(files)}] loaded {file_rows:,} rows from {file_path.name}")

        with conn.cursor() as cur:
            for stmt in SAFE_INDEX_SQL:
                cur.execute(stmt)
            conn.commit()

    print("Refreshing analytics cache (one-time heavy precompute)...")
    refresh_analytics_cache(settings)
    print(f"Completed. Loaded {total_loaded:,} rows from {len(files)} files into table '{settings.profiles_table}'.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load profile CSVs into PostgreSQL.")
    parser.add_argument("--reset", action="store_true", help="Truncate table before load.")
    parser.add_argument(
        "--profiles-dir",
        default=str(Path(__file__).resolve().parents[2] / "Profiles"),
        help="Path to folder containing profile CSV files.",
    )
    args = parser.parse_args()
    load_profiles(reset=args.reset, profiles_dir=Path(args.profiles_dir))


if __name__ == "__main__":
    main()
