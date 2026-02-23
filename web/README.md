## Profile Intelligence Pro (Next.js)

Premium `Discover` dashboard implemented in Next.js App Router and wired to FastAPI AI endpoints.

## Prerequisites

- Backend running on `http://127.0.0.1:8000` (`api` folder)
- Groq key configured in `api/.env`

## Setup

1. Install dependencies:

```bash
npm install
```

2. Configure frontend env:

```bash
cp .env.local.example .env.local
```

3. Start the app:

```bash
npm run dev
```

Open `http://localhost:3000`.

## Connected AI Features

- Parse natural-language talent query via `POST /api/ai/query-to-filters`
- Generate match rationale via `POST /api/ai/summarize-profile`

## Next Pages To Build

- `Talent Graph`
- `Market Insights`
- `Dedupe Studio`
- `Pipelines`
