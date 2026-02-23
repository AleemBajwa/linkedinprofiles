# Creates GitHub repo (opens browser) and pushes
$repoName = "linkedinprofiles"
$createUrl = "https://github.com/new?name=$repoName&description=LinkedIn+profiles+dashboard+with+chatbot"

Write-Host "Opening GitHub to create the repository..." -ForegroundColor Cyan
Start-Process $createUrl

Write-Host "`n1. Sign in to GitHub if prompted" -ForegroundColor Yellow
Write-Host "2. Click 'Create repository' (leave README unchecked)" -ForegroundColor Yellow
Write-Host "3. Come back here and press Enter when done..." -ForegroundColor Yellow
Read-Host

Write-Host "`nPushing to origin main..." -ForegroundColor Cyan
Push-Location $PSScriptRoot
try {
    git push -u origin main
    Write-Host "`nDone! Your project is on GitHub." -ForegroundColor Green
    Write-Host "Next: Import at https://vercel.com/new (set Root Directory to 'web')" -ForegroundColor Cyan
} catch {
    Write-Host "Push failed. Ensure the repo exists and you're logged in." -ForegroundColor Red
} finally {
    Pop-Location
}
