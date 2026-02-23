from typing import Any

from pydantic import BaseModel, Field


class CountItem(BaseModel):
    label: str
    count: int


class GroqConnectionResponse(BaseModel):
    status: str
    model: str
    message_preview: str


class ProfileSummaryRequest(BaseModel):
    profile: dict[str, Any] = Field(
        ...,
        description="Profile payload (single record) from your unified dataset.",
    )


class ProfileSummaryResponse(BaseModel):
    summary: str


class QueryToFiltersRequest(BaseModel):
    query: str = Field(..., min_length=3, description="Natural-language search query.")


class ParseQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, description="Natural-language search query.")


class QueryToFiltersResponse(BaseModel):
    parsed_filters: dict[str, Any]


class ParseQueryResponse(BaseModel):
    parser_mode: str
    confidence: float
    warnings: list[str]
    parsed_filters: dict[str, Any]


class SalaryBenchmark(BaseModel):
    segment: str
    segment_value: str
    avg_salary: float
    profile_count: int


class IndustryCountryItem(BaseModel):
    industry: str
    country: str
    count: int


class SkillClusterItem(BaseModel):
    cluster: str
    count: int
    top_skills: list[str]


class ContactabilitySegment(BaseModel):
    segment: str
    segment_value: str
    total: int
    contactable: int
    rate_pct: float


class MarketInsightsResponse(BaseModel):
    profiles_count: int
    files_scanned: int
    truncated: bool
    top_industries: list[CountItem]
    top_countries: list[CountItem]
    top_roles: list[CountItem]
    top_skills: list[CountItem]
    seniority_mix: list[CountItem]
    salary_bands: list[CountItem]
    salary_benchmarks: list[SalaryBenchmark] = []
    top_employers: list[CountItem] = []
    industry_country_matrix: list[IndustryCountryItem] = []
    skill_clusters: list[SkillClusterItem] = []
    updated_last_30d_by_industry: list[CountItem] = []
    contactability_by_industry: list[ContactabilitySegment] = []
    contactability_by_role: list[ContactabilitySegment] = []
    active_filters: dict = {}


class DatasetOverviewResponse(BaseModel):
    profiles_count: int
    files_scanned: int
    column_count: int
    truncated: bool
    completeness_score: float
    contactable_rate: float
    linkedin_coverage_rate: float
    location_coverage_rate: float
    company_coverage_rate: float
    role_coverage_rate: float
    updated_last_30d: int
    duplicate_risk_rate: float
    top_industries: list[CountItem]
    top_countries: list[CountItem]
    top_seniority: list[CountItem]
    top_cities: list[CountItem]
    gender_distribution: list[CountItem]


class ProfileListItem(BaseModel):
    id: str
    name: str
    role: str
    company: str
    location: str
    skills: list[str]
    seniority: str
    experience_years: int
    summary: str
    relevance_score: int
    confidence: str
    last_activity: str


class ProfilesSearchResponse(BaseModel):
    profiles: list[ProfileListItem]
    returned: int
    total_matches: int
    offset: int
    scanned_rows: int
    files_scanned: int
    truncated: bool


class FilterOptionsResponse(BaseModel):
    countries: list[CountItem]
    industries: list[CountItem]
    roles: list[CountItem]
    skills: list[CountItem]
    seniorities: list[CountItem]
    cities: list[CountItem]
    genders: list[CountItem]
    salary_bands: list[CountItem]


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant" | "system"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Conversation history. Last message must be from user.",
    )


class ChatResponse(BaseModel):
    content: str
    tool_calls_used: int = 0
