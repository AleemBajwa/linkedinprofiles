# Vercel Deployment

## Prerequisites

- GitHub account (or GitLab / Bitbucket)
- Vercel account (vercel.com)
- API deployed somewhere (Railway, Render, Fly.io, etc.) — the frontend calls it via `NEXT_PUBLIC_API_BASE_URL`

## 1. Push to GitHub

**Option A – Use the script (easiest)**

```powershell
cd d:\linkedinprofiles
.\push-to-github.ps1
```

This opens GitHub to create the repo; after you create it, the script pushes your code.

**Option B – Manual**

1. Create a new repository at **https://github.com/new**  
   - Name: `linkedinprofiles`  
   - Leave “Add a README” **unchecked**

2. Push:

```powershell
cd d:\linkedinprofiles
git remote add origin https://github.com/YOUR_USERNAME/linkedinprofiles.git
git push -u origin main
```

## 2. Deploy on Vercel

1. Go to [vercel.com](https://vercel.com) → **Add New** → **Project**
2. Import your GitHub repository
3. **Root Directory**: Set to `web` (the Next.js app lives in `web/`)
4. **Environment Variables** (Settings → Environment Variables):
   - `NEXT_PUBLIC_API_BASE_URL` = `https://your-api-url.com` (your deployed API base URL, no trailing slash)
5. Click **Deploy**

## 3. API Deployment (required for full functionality)

The Python API (`api/`) must be deployed separately. Options:

- **Railway** / **Render** / **Fly.io**: Deploy the `api` folder as a Python/FastAPI app
- Set `DATABASE_URL` and `GROQ_API_KEY` in the API’s environment
- After deployment, set `NEXT_PUBLIC_API_BASE_URL` in Vercel to the API URL

## Note

`Profiles/` (CSV data) is gitignored. Load profile data into your production database separately; do not push it to the repo.
