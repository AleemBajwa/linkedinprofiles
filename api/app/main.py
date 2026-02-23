import csv
import io
import json
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from groq import APIConnectionError, APIStatusError
from openpyxl import Workbook

from app.config import get_settings
from app.groq_service import GroqService
from app.query_parser import parse_query_with_confidence
from app.sql_repository import (
    EXPORT_COLUMNS,
    export_profiles_stream,
    get_dataset_overview,
    get_filter_options,
    get_market_insights,
    get_profile_by_id,
    search_profiles_sql,
)
from app.schemas import (
    ChatRequest,
    ChatResponse,
    DatasetOverviewResponse,
    FilterOptionsResponse,
    GroqConnectionResponse,
    MarketInsightsResponse,
    ParseQueryRequest,
    ParseQueryResponse,
    ProfilesSearchResponse,
    ProfileSummaryRequest,
    ProfileSummaryResponse,
    QueryToFiltersRequest,
    QueryToFiltersResponse,
)

settings = get_settings()
app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@app.get("/api/insights/dataset-overview", response_model=DatasetOverviewResponse)
def dataset_overview() -> DatasetOverviewResponse:
    try:
        return DatasetOverviewResponse(**get_dataset_overview(settings))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to compute dataset overview: {exc}") from exc


@app.get("/api/insights/market", response_model=MarketInsightsResponse)
def market_insights(
    industry: str | None = None,
    country: str | None = None,
    role: str | None = None,
    skill: str | None = None,
    q: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    salary_band: str | None = None,
) -> MarketInsightsResponse:
    try:
        result = get_market_insights(
            settings,
            industry=industry,
            country=country,
            role=role,
            skill=skill,
            query=q,
            city=city,
            seniority=seniority,
            salary_band=salary_band,
        )
        return MarketInsightsResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to compute market insights: {exc}") from exc


@app.get("/api/filters/options", response_model=FilterOptionsResponse)
def filter_options() -> FilterOptionsResponse:
    try:
        return FilterOptionsResponse(**get_filter_options(settings))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to load filter options: {exc}") from exc


@app.get("/api/profiles/search", response_model=ProfilesSearchResponse)
def profiles_search(
    q: str | None = None,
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
) -> ProfilesSearchResponse:
    try:
        limit = max(1, min(limit, 200))
        offset = max(0, offset)
        result = search_profiles_sql(
            settings=settings,
            query=q,
            industry=industry,
            country=country,
            role=role,
            skill=skill,
            name=name,
            email=email,
            phone=phone,
            gender=gender,
            city=city,
            seniority=seniority,
            salary_band=salary_band,
            offset=offset,
            limit=limit,
        )
        return ProfilesSearchResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to search profiles: {exc}") from exc


@app.get("/api/profiles/{profile_id}")
def profile_by_id(profile_id: str):
    """Fetch full profile data by id (all CSV fields)."""
    try:
        row = get_profile_by_id(settings, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Profile not found")
        return row
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to fetch profile: {exc}") from exc


def _cell_value(val) -> str:
    """Convert a profile cell value to string for CSV/Excel export."""
    if val is None:
        return ""
    if isinstance(val, list):
        return "|".join(str(x) for x in val) if val else ""
    if isinstance(val, dict):
        return json.dumps(val, default=str)
    return str(val)


@app.get("/api/profiles/export")
def profiles_export(
    format: str = "csv",
    q: str | None = None,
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
):
    """Export full profile data for current search filters. Supports format=csv (streaming) or format=xlsx."""
    fmt = (format or "csv").lower().strip()
    if fmt not in ("csv", "xlsx"):
        raise HTTPException(status_code=400, detail="format must be 'csv' or 'xlsx'")

    def csv_stream():
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)
        for row in export_profiles_stream(
            settings=settings,
            query=q,
            industry=industry,
            country=country,
            role=role,
            skill=skill,
            name=name,
            email=email,
            phone=phone,
            gender=gender,
            city=city,
            seniority=seniority,
            salary_band=salary_band,
        ):
            out = {k: _cell_value(row.get(k)) for k in EXPORT_COLUMNS}
            writer.writerow(out)
            chunk = buf.getvalue()
            yield chunk
            buf.seek(0)
            buf.truncate(0)

    if fmt == "csv":
        filename = f"profiles_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return StreamingResponse(
            csv_stream(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # Excel: build in memory (may be slow for 100k+ rows)
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Profiles", 0)
    ws.append(EXPORT_COLUMNS)
    count = 0
    for row in export_profiles_stream(
        settings=settings,
        query=q,
        industry=industry,
        country=country,
        role=role,
        skill=skill,
        name=name,
        email=email,
        phone=phone,
        gender=gender,
        city=city,
        seniority=seniority,
        salary_band=salary_band,
    ):
        ws.append([_cell_value(row.get(k)) for k in EXPORT_COLUMNS])
        count += 1
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"profiles_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _get_service() -> GroqService:
    if (not settings.groq_api_key) or settings.groq_api_key.startswith("replace_with_"):
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured. Add it to api/.env.",
        )
    return GroqService(settings)


@app.get("/api/ai/test-groq", response_model=GroqConnectionResponse)
def test_groq() -> GroqConnectionResponse:
    try:
        model, content = _get_service().ping()
        return GroqConnectionResponse(
            status="connected",
            model=model,
            message_preview=content[:200],
        )
    except APIConnectionError as exc:
        raise HTTPException(status_code=502, detail=f"Groq connection error: {exc}") from exc
    except APIStatusError as exc:
        raise HTTPException(
            status_code=exc.status_code or 502,
            detail=f"Groq API status error: {exc}",
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc


@app.post("/api/ai/summarize-profile", response_model=ProfileSummaryResponse)
def summarize_profile(payload: ProfileSummaryRequest) -> ProfileSummaryResponse:
    try:
        summary = _get_service().summarize_profile(payload.profile)
        return ProfileSummaryResponse(summary=summary)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to summarize profile: {exc}") from exc


@app.post("/api/ai/query-to-filters", response_model=QueryToFiltersResponse)
def query_to_filters(payload: QueryToFiltersRequest) -> QueryToFiltersResponse:
    try:
        parsed = _get_service().query_to_filters(payload.query)
        return QueryToFiltersResponse(parsed_filters=parsed)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail=f"Model returned invalid JSON: {exc}") from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to parse query: {exc}") from exc


@app.post("/api/ai/parse-query", response_model=ParseQueryResponse)
def parse_query(payload: ParseQueryRequest) -> ParseQueryResponse:
    try:
        service: GroqService | None = None
        try:
            service = _get_service()
        except HTTPException:
            service = None
        result = parse_query_with_confidence(payload.query, service)
        return ParseQueryResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to parse query: {exc}") from exc


CHAT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_dataset_overview",
            "description": "Get high-level dataset statistics: total profiles, files scanned, completeness, contactability, coverage rates, top industries/countries/seniority. Use for questions about corpus size, data quality, or overall metrics.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_market_insights",
            "description": "Get market insights with optional filters. Returns top industries, countries, roles, skills, seniority mix, salary benchmarks, skill clusters. Use for questions about distribution, top N, salary by segment, industry/country breakdown. Pass filters when user specifies constraints (e.g. industry=Tech, country=Germany).",
            "parameters": {
                "type": "object",
                "properties": {
                    "industry": {"type": "string", "description": "Filter by industry (e.g. Information Technology)"},
                    "country": {"type": "string", "description": "Filter by country (e.g. Germany)"},
                    "role": {"type": "string", "description": "Filter by job role (e.g. Data Engineer)"},
                    "skill": {"type": "string", "description": "Filter by skill (e.g. Python)"},
                    "city": {"type": "string", "description": "Filter by city (e.g. Berlin)"},
                    "seniority": {"type": "string", "description": "Filter by seniority (e.g. Manager)"},
                    "salary_band": {"type": "string", "description": "Filter by salary band"},
                    "q": {"type": "string", "description": "Free-text keyword search"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_profiles",
            "description": "Search profiles with filters. Returns total count and a sample of matching profiles. Use for count questions (how many X in Y) or when user wants to find specific people. Pass filters from the user's question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "q": {"type": "string", "description": "Free-text keyword search"},
                    "industry": {"type": "string", "description": "Filter by industry"},
                    "country": {"type": "string", "description": "Filter by country"},
                    "role": {"type": "string", "description": "Filter by job role (e.g. Data Engineer)"},
                    "skill": {"type": "string", "description": "Filter by skill"},
                    "city": {"type": "string", "description": "Filter by city (e.g. Berlin)"},
                    "seniority": {"type": "string", "description": "Filter by seniority"},
                    "salary_band": {"type": "string", "description": "Filter by salary band"},
                },
                "required": [],
            },
        },
    },
]


def _execute_tool(name: str, arguments: dict) -> str:
    """Execute a tool and return JSON string of the result."""
    args = arguments or {}
    if name == "get_dataset_overview":
        result = get_dataset_overview(settings)
        return json.dumps(result, default=str)
    if name == "get_market_insights":
        result = get_market_insights(
            settings,
            industry=args.get("industry"),
            country=args.get("country"),
            role=args.get("role"),
            skill=args.get("skill"),
            query=args.get("q"),
            city=args.get("city"),
            seniority=args.get("seniority"),
            salary_band=args.get("salary_band"),
        )
        return json.dumps(result, default=str)
    if name == "search_profiles":
        result = search_profiles_sql(
            settings,
            query=args.get("q"),
            industry=args.get("industry"),
            country=args.get("country"),
            role=args.get("role"),
            skill=args.get("skill"),
            city=args.get("city"),
            seniority=args.get("seniority"),
            salary_band=args.get("salary_band"),
            offset=0,
            limit=10,
        )
        # Return summary: count + sample, not full profile payload
        summary = {
            "total_matches": result["total_matches"],
            "returned": result["returned"],
            "scanned_rows": result["scanned_rows"],
            "sample_names": [p.get("name") for p in result["profiles"][:5]],
        }
        return json.dumps(summary, default=str)
    return json.dumps({"error": f"Unknown tool: {name}"})


@app.post("/api/ai/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    """Chat with the data assistant. Uses Groq tool calling to query real API data."""
    try:
        groq = _get_service()
    except HTTPException:
        raise

    messages = [{"role": m.role, "content": m.content} for m in payload.messages]
    system = (
        "You are a data assistant for a LinkedIn profiles corpus. Answer questions using the provided tools. "
        "Only use numbers and facts returned by tools—never invent data. Be concise. "
        "When the user asks about counts, distributions, top N, or salaries, call the appropriate tool first."
    )
    if messages[0]["role"] != "system":
        messages.insert(0, {"role": "system", "content": system})

    tool_calls_used = 0
    max_iterations = 5

    for _ in range(max_iterations):
        resp = groq.chat_with_tools(messages, CHAT_TOOLS)

        if resp["tool_calls"]:
            tool_calls_used += len(resp["tool_calls"])
            assistant_msg = {
                "role": "assistant",
                "content": resp["content"] or None,
                "tool_calls": [
                    {"id": tc["id"], "type": "function", "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                    for tc in resp["tool_calls"]
                ],
            }
            messages.append(assistant_msg)

            for tc in resp["tool_calls"]:
                try:
                    args = json.loads(tc["arguments"]) if tc["arguments"] else {}
                except json.JSONDecodeError:
                    args = {}
                result = _execute_tool(tc["name"], args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "name": tc["name"],
                    "content": result,
                })
        else:
            return ChatResponse(
                content=(resp["content"] or "I couldn't generate a response.").strip(),
                tool_calls_used=tool_calls_used,
            )

    return ChatResponse(
        content="I hit the iteration limit. Please try a simpler question.",
        tool_calls_used=tool_calls_used,
    )
