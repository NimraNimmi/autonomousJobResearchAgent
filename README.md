# 🤖 Autonomous Job Research Agent

A production-grade AI pipeline that researches companies, discovers jobs, scores opportunities against your profile, and saves everything into a growing Excel database — all autonomously.

> **No emails are ever sent.** Outreach is generated and stored in Excel only, for your manual review.

---

## Architecture

```
Query Input
    │
    ▼
┌─────────────┐
│ Search Node │  ← Serper.dev / DuckDuckGo (multi-query strategy)
└──────┬──────┘
       │ discovered URLs
       ▼
┌──────────────────┐
│ Company Research │  ← Playwright scrape + LLM extraction
│      Node        │    (name, size, funding, AI?, remote?)
└────────┬─────────┘
         │ CompanyIntelligence[]
         ▼
┌──────────────────┐
│  Job Scraper     │  ← Playwright visits careers pages
│      Node        │    Discovers + scrapes full job descriptions
└────────┬─────────┘
         │ JobListing[]
         ▼
┌──────────────────┐
│  Scoring Node    │  ← LLM scores each job 0-100
│                  │    based on backend/AI/remote fit
└────────┬─────────┘
         │ scored JobListing[]
         ▼
┌──────────────────┐
│ Outreach Node    │  ← LLM generates personalized email draft
│                  │    STORED ONLY — never sent
└────────┬─────────┘
         │ final JobListing[]
         ▼
┌──────────────────┐
│  Excel Save      │  ← Append-only, deduplicated
│      Node        │    Grows over time as your job intelligence DB
└──────────────────┘
         │
         ▼
    jobs.xlsx ✅
```

---

## Quick Start

### 1. Setup

```bash
git clone <your-repo>
cd job_agent
chmod +x setup.sh
./setup.sh
```

### 2. Configure API Keys

```bash
cp .env.example .env
# Edit .env:
OPENAI_API_KEY=sk-...
# or
ANTHROPIC_API_KEY=sk-ant-...
SERPER_API_KEY=...   # optional but recommended
```

### 3. Run a Search (CLI)

```bash
source venv/bin/activate

# Basic search
python run.py "Find AI startups hiring Backend Engineers"

# Remote jobs
python run.py "Remote Python FastAPI jobs" --max-companies 15 --max-jobs 3

# Check your database stats
python run.py --stats
```

### 4. Or use the API

```bash
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000/docs** for the interactive Swagger UI.

---

## Project Structure

```
job_agent/
├── main.py                    # FastAPI application
├── run.py                     # CLI runner
├── requirements.txt
├── setup.sh
├── .env.example
│
├── config/
│   └── settings.py            # Pydantic settings (env-based)
│
├── models/
│   └── schemas.py             # JobListing, CompanyIntelligence, AgentState
│
├── agents/
│   ├── pipeline.py            # LangGraph graph builder + runner
│   ├── company_agent.py       # Company research (LLM)
│   ├── job_scraper_agent.py   # Job discovery + scraping
│   ├── scoring_agent.py       # Fit scoring 0-100 (LLM)
│   └── outreach_agent.py      # Outreach generation (LLM, stored only)
│
├── search/
│   └── web_search.py          # Serper.dev + DuckDuckGo fallback
│
├── scrapers/
│   └── playwright_scraper.py  # Async Playwright browser scraper
│
├── excel/
│   └── excel_manager.py       # Append-only, dedup, styled Excel
│
├── services/
│   ├── llm_service.py         # OpenAI / Anthropic unified interface
│   └── logger.py              # Loguru setup
│
├── logs/
│   └── research.log           # Structured logs, rotated daily
│
└── output/
    └── jobs.xlsx              # Your growing job intelligence database
```

---

## Excel Columns

| Column | Description |
|--------|-------------|
| `company_name` | Official company name |
| `company_website` | Main website URL |
| `linkedin_company` | LinkedIn company page |
| `job_title` | Full job title |
| `job_url` | Direct link to job listing |
| `location` | City / country |
| `remote_status` | Remote / Hybrid / Onsite / Unknown |
| `salary` | Salary range if found |
| `tech_stack` | Detected technologies |
| `job_description` | **Full raw job description text** |
| `requirements` | Extracted requirements section |
| `company_size` | 1-10 / 11-50 / 51-200 / 201-500 / 500+ |
| `industry` | Primary industry |
| `hiring_manager` | Name if discoverable |
| `contact_email` | HR/jobs email if found |
| `fit_score` | **0-100** fit score (green ≥70, yellow ≥40, red <40) |
| `fit_reason` | LLM explanation of the score |
| `generated_outreach_subject` | Draft email subject (not sent) |
| `generated_outreach_email` | Draft email body (not sent) |
| `date_found` | Timestamp |

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/research` | Run full pipeline (synchronous) |
| `POST` | `/api/research/background` | Run pipeline as background task |
| `GET` | `/api/research/status/{run_id}` | Poll background run status |
| `GET` | `/api/jobs` | List jobs (paginated, filterable) |
| `GET` | `/api/jobs/stats` | Aggregated stats |
| `GET` | `/api/jobs/export` | Download jobs.xlsx |
| `GET` | `/api/status` | System health |
| `GET` | `/api/logs` | Recent log lines |

### Example API Calls

```bash
# Run research
curl -X POST http://localhost:8000/api/research \
  -H "Content-Type: application/json" \
  -d '{"query": "Find AI startups hiring Backend Engineers", "max_companies": 10}'

# Get high-fit remote jobs
curl "http://localhost:8000/api/jobs?min_score=70&remote_only=true"

# Stats
curl http://localhost:8000/api/jobs/stats

# Download Excel
curl -o jobs.xlsx http://localhost:8000/api/jobs/export
```

---

## Fit Scoring Breakdown

The LLM scores each job on five dimensions:

| Dimension | Max Points | What it checks |
|-----------|-----------|----------------|
| Backend relevance | 30 | Python, FastAPI, Node.js, APIs, distributed systems |
| AI/LLM relevance | 25 | LangChain, RAG, OpenAI, Claude, AI Agents |
| Startup fit | 15 | Early-stage, growth, product-focused |
| Remote fit | 15 | Remote-first, fully remote, work from anywhere |
| Stack overlap | 15 | PostgreSQL, Redis, AWS, Docker, Kubernetes |

---

## Key Design Decisions

### Append-Only Excel
The file is **never replaced or truncated**. Every run reads existing rows first, checks dedup keys, and only appends genuinely new jobs. Your database grows safely across hundreds of runs.

### Deduplication Logic
1. Primary key: `job_url` (normalized, lowercased, trailing-slash stripped)
2. Fallback: `company_name + job_title` (for jobs without stable URLs)
3. If duplicate detected → skip silently, log the skip

### Full Job Descriptions
The entire job description text is stored. No summaries. This lets you search locally, run your own analysis, or feed raw text to other tools.

### LLM Provider Flexibility
Switch between OpenAI and Anthropic via `LLM_PROVIDER` in `.env`. No code changes needed.

### Resumable
If the script crashes mid-run, the next run continues from scratch but skips any jobs already in the Excel file due to deduplication.

---

## Environment Variables

```env
# Required (pick one)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...

# Recommended
SERPER_API_KEY=...          # Google Search via Serper.dev (2500 free/month)

# Optional tuning
LLM_PROVIDER=openai         # or "anthropic"
OPENAI_MODEL=gpt-4o
ANTHROPIC_MODEL=claude-sonnet-4-20250514
PLAYWRIGHT_HEADLESS=true
MAX_CONCURRENT_SCRAPERS=3
DELAY_BETWEEN_REQUESTS_SECONDS=2
```

---

## Limitations & Notes

- **Rate limits**: The pipeline respects delays between requests. Very large searches (50+ companies) may take 10-30 minutes.
- **ATS paywalls**: Some ATS platforms (Workday enterprise, some Taleo instances) block scrapers. The pipeline logs failures and continues.
- **Salary data**: Only extracted when explicitly shown on the job page (many companies hide this).
- **Hiring manager contact**: Only found when publicly listed on the page — not inferred.
#   a u t o n o m o u s J o b R e s e a r c h A g e n t  
 