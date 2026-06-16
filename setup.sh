#!/bin/bash
# setup.sh — Free Version Setup
# Everything here is 100% free. No credit card needed.

set -e

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Autonomous Job Research Agent — FREE VERSION Setup"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 1. Virtual environment
if [ ! -d "venv" ]; then
    echo "→ Creating virtual environment..."
    python3 -m venv venv
fi
source venv/bin/activate

# 2. Install dependencies
echo "→ Installing Python packages..."
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo -e "  ${GREEN}✅ Python packages installed${NC}"

# 3. Playwright
echo "→ Installing Playwright Chromium (free)..."
playwright install chromium
playwright install-deps chromium 2>/dev/null || true
echo -e "  ${GREEN}✅ Playwright ready${NC}"

# 4. Create .env
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo -e "  ${GREEN}✅ .env created${NC}"
fi

# 5. Output dirs
mkdir -p output logs
echo -e "  ${GREEN}✅ Directories ready${NC}"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo -e "${GREEN}  Setup complete!${NC}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo -e "${YELLOW}  NEXT STEP — Get a free API key (choose ONE):${NC}"
echo ""
echo "  Option 1 — GROQ (Recommended, fastest, Llama 3.3 70B):"
echo "    1. Go to: https://console.groq.com"
echo "    2. Sign up FREE (no credit card)"
echo "    3. Create API key"
echo "    4. Edit .env → set GROQ_API_KEY=gsk_..."
echo "    5. Keep LLM_PROVIDER=groq"
echo ""
echo "  Option 2 — HuggingFace (Mistral 7B):"
echo "    1. Go to: https://huggingface.co"
echo "    2. Sign up FREE"
echo "    3. Go to Settings > Access Tokens > New token"
echo "    4. Edit .env → set HF_TOKEN=hf_..."
echo "    5. Change LLM_PROVIDER=huggingface"
echo ""
echo "  Option 3 — Ollama (100% local, no internet, no key):"
echo "    1. Go to: https://ollama.com → Download & install"
echo "    2. Run: ollama pull llama3.2"
echo "    3. Edit .env → set LLM_PROVIDER=ollama"
echo ""
echo "  Then verify everything works:"
echo -e "    ${GREEN}python run.py --check${NC}"
echo ""
echo "  Then start searching:"
echo -e "    ${GREEN}python run.py \"Find AI startups hiring Backend Engineers\"${NC}"
echo ""
echo "  Or start the API:"
echo -e "    ${GREEN}uvicorn main:app --reload --port 8000${NC}"
echo ""