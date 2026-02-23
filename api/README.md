# Profile Intelligence API

FastAPI backend for profile search and analytics with:
- PostgreSQL-backed full dataset processing (no request-time CSV scans)
- AI query parsing and profile summarization (Groq)
- Dataset overview and market insights endpoints

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Copy env template and set your rotated key:

```bash
cp .env.example .env
```

4. Configure PostgreSQL in `.env`:

```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/profile_intelligence
PROFILES_TABLE=profiles
```

5. Load all CSV data into PostgreSQL:

```bash
python scripts/load_profiles_to_postgres.py --reset
```

This load step now also builds search helper cache (with trigram indexes) and precomputes analytics cache so
`/api/insights/dataset-overview` and `/api/insights/market` can return instantly on page load.

If data is already loaded and you only want to refresh cached analytics:

```bash
python scripts/refresh_analytics_cache.py
```

6. Run the server:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Endpoints

- `GET /health`
- `GET /api/insights/dataset-overview`
- `GET /api/insights/market`
- `GET /api/profiles/search`
- `GET /api/ai/test-groq`
- `POST /api/ai/parse-query`
- `POST /api/ai/query-to-filters`
- `POST /api/ai/summarize-profile`

## Parser tests

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## Quick tests

```bash
curl http://127.0.0.1:8000/health
```

```bash
curl "http://127.0.0.1:8000/api/profiles/search?role=managing%20director&limit=20"
```

```bash
curl -X POST http://127.0.0.1:8000/api/ai/query-to-filters \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"Find principal data engineers in Germany with Spark and AWS\"}"
```
