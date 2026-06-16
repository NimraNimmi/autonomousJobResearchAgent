# setup.ps1 — Windows PowerShell Setup Script
# Run this in PowerShell: .\setup.ps1

Write-Host ""
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host "  Autonomous Job Research Agent — FREE VERSION Setup" -ForegroundColor Cyan
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host ""

# 1. Create virtual environment if not exists
if (-Not (Test-Path "venv")) {
    Write-Host "→ Creating virtual environment..." -ForegroundColor Yellow
    python -m venv venv
    Write-Host "  ✅ venv created" -ForegroundColor Green
} else {
    Write-Host "  ✅ venv already exists" -ForegroundColor Green
}

# 2. Activate venv
Write-Host "→ Activating virtual environment..." -ForegroundColor Yellow
& ".\venv\Scripts\Activate.ps1"

# 3. Upgrade pip
Write-Host "→ Upgrading pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip -q

# 4. Install all requirements
Write-Host "→ Installing Python packages (this takes 1-2 minutes)..." -ForegroundColor Yellow
pip install -r requirements.txt
Write-Host "  ✅ All packages installed" -ForegroundColor Green

# 5. Install Playwright Chromium browser
Write-Host "→ Installing Playwright Chromium browser..." -ForegroundColor Yellow
playwright install chromium
Write-Host "  ✅ Playwright ready" -ForegroundColor Green

# 6. Create .env file from template
if (-Not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "  ✅ .env file created" -ForegroundColor Green
} else {
    Write-Host "  ✅ .env already exists" -ForegroundColor Green
}

# 7. Create output directories
New-Item -ItemType Directory -Force -Path "output" | Out-Null
New-Item -ItemType Directory -Force -Path "logs"   | Out-Null
Write-Host "  ✅ output\ and logs\ directories ready" -ForegroundColor Green

Write-Host ""
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Green
Write-Host "  ✅ Setup Complete!" -ForegroundColor Green
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Green
Write-Host ""
Write-Host "NEXT STEP — Get your FREE Groq API key:" -ForegroundColor Yellow
Write-Host ""
Write-Host "  1. Go to: https://console.groq.com" -ForegroundColor White
Write-Host "  2. Sign up FREE (no credit card needed)" -ForegroundColor White
Write-Host "  3. Click 'API Keys' → Create new key" -ForegroundColor White
Write-Host "  4. Open .env file and set:" -ForegroundColor White
Write-Host "       GROQ_API_KEY=gsk_your_key_here" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Then run:" -ForegroundColor Yellow
Write-Host "    python run.py --check" -ForegroundColor Cyan
Write-Host "    python run.py ""Find AI startups hiring Backend Engineers""" -ForegroundColor Cyan
Write-Host ""