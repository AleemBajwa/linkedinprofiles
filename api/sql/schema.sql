CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS profiles (
    row_id BIGSERIAL PRIMARY KEY,
    id TEXT,
    full_name TEXT,
    first_name TEXT,
    last_name TEXT,
    gender TEXT,
    linkedin_url TEXT,
    linkedin_username TEXT,
    linkedin_id TEXT,
    facebook_url TEXT,
    facebook_username TEXT,
    facebook_id TEXT,
    industry TEXT,
    job_title TEXT,
    job_title_role TEXT,
    job_title_levels TEXT,
    job_company_id TEXT,
    job_company_name TEXT,
    job_company_website TEXT,
    job_company_size TEXT,
    job_company_founded TEXT,
    job_company_industry TEXT,
    job_company_linkedin_url TEXT,
    job_company_linkedin_id TEXT,
    job_company_facebook_url TEXT,
    job_company_twitter_url TEXT,
    job_company_location_name TEXT,
    job_company_location_locality TEXT,
    job_company_location_metro TEXT,
    job_company_location_region TEXT,
    job_company_location_geo TEXT,
    job_company_location_country TEXT,
    job_company_location_continent TEXT,
    job_last_updated TEXT,
    job_start_date TEXT,
    location_name TEXT,
    location_locality TEXT,
    location_metro TEXT,
    location_region TEXT,
    location_country TEXT,
    location_continent TEXT,
    location_geo TEXT,
    location_last_updated TEXT,
    linkedin_connections TEXT,
    inferred_salary TEXT,
    inferred_years_experience TEXT,
    summary TEXT,
    phone_numbers TEXT,
    emails TEXT,
    interests TEXT,
    skills TEXT,
    location_names TEXT,
    regions TEXT,
    countries TEXT,
    street_addresses TEXT,
    experience TEXT,
    education TEXT,
    profiles TEXT,
    certifications TEXT,
    languages TEXT,
    version_status TEXT,
    work_email TEXT,
    job_company_location_street_address TEXT,
    job_company_location_postal_code TEXT,
    job_summary TEXT,
    location_street_address TEXT,
    location_postal_code TEXT,
    middle_initial TEXT,
    middle_name TEXT,
    birth_year TEXT,
    birth_date TEXT,
    twitter_url TEXT,
    twitter_username TEXT,
    github_url TEXT,
    github_username TEXT,
    mobile_phone TEXT,
    location_address_line_2 TEXT,
    job_title_sub_role TEXT,
    job_company_location_address_line_2 TEXT,
    source_file TEXT NOT NULL DEFAULT '',
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_profiles_id ON profiles (id);
CREATE INDEX IF NOT EXISTS idx_profiles_full_name ON profiles (full_name);
CREATE INDEX IF NOT EXISTS idx_profiles_full_name_lower ON profiles ((LOWER(full_name)));
CREATE INDEX IF NOT EXISTS idx_profiles_job_title_lower ON profiles ((LOWER(job_title)));
CREATE INDEX IF NOT EXISTS idx_profiles_country_prefix ON profiles ((LEFT(LOWER(location_country), 100)));
CREATE INDEX IF NOT EXISTS idx_profiles_industry_prefix ON profiles ((LEFT(LOWER(industry), 120)));
CREATE INDEX IF NOT EXISTS idx_profiles_company_prefix ON profiles ((LEFT(LOWER(job_company_name), 140)));
CREATE INDEX IF NOT EXISTS idx_profiles_linkedin_id ON profiles (linkedin_id);

CREATE TABLE IF NOT EXISTS analytics_cache (
    cache_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS profiles_search_cache (
    row_id BIGINT PRIMARY KEY,
    source_file TEXT NOT NULL DEFAULT '',
    full_name TEXT,
    search_text TEXT NOT NULL,
    industry_text TEXT NOT NULL,
    country_text TEXT NOT NULL,
    role_text TEXT NOT NULL,
    skills_text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_full_name ON profiles_search_cache (full_name);
CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_search_trgm ON profiles_search_cache USING GIN (search_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_industry_trgm ON profiles_search_cache USING GIN (industry_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_country_trgm ON profiles_search_cache USING GIN (country_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_role_trgm ON profiles_search_cache USING GIN (role_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_profiles_search_cache_skills_trgm ON profiles_search_cache USING GIN (skills_text gin_trgm_ops);
