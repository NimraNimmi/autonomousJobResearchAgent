"""
FastAPI Application — Free Version
All endpoints same as paid version, zero API cost.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from config.settings import settings
from models.schemas import SearchRequest, SearchResponse, AgentState
from agents.pipeline import pipeline
from excel.excel_manager import excel_manager
from scrapers.playwright_scraper import scraper
from services.logger import log

import pandas as pd


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting Job Research Agent (FREE VERSION)...")
    log.info("LLM Provider: {}", settings.llm_provider.upper())
    await scraper.start()
    yield
    await scraper.stop()
    log.info("Shutdown complete.")


app = FastAPI(
    title="Autonomous Job Research Agent — Free Version",
    description=(
        "AI-powered job research using 100% free tools.\n\n"
        "**LLM Options (all free):**\n"
        "- **Groq** — Llama 3.3 70B, fastest (recommended)\n"
        "- **HuggingFace** — Mistral 7B (free inference API)\n"
        "- **Ollama** — Local models, 100% offline\n\n"
        "**Search:** DuckDuckGo + RemoteOK + WeWorkRemotely (no API keys)\n\n"
        "No emails are ever sent. Outreach stored in Excel only."
    ),
    version="2.0.0-free",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_active_runs: dict[str, dict] = {}


@app.get("/", tags=["Health"])
async def root():
    return {
        "service": "Autonomous Job Research Agent",
        "version": "2.0.0-free",
        "llm_provider": settings.llm_provider,
        "llm_model": (
            settings.groq_model if settings.llm_provider == "groq"
            else settings.hf_model if settings.llm_provider == "huggingface"
            else settings.ollama_model
        ),
        "cost": "FREE — zero API costs",
        "docs": "/docs",
    }


@app.get("/api/status", tags=["Health"])
async def status():
    return {
        "status": "healthy",
        "llm_provider": settings.llm_provider,
        "excel": excel_manager.get_stats(),
        "active_runs": len(_active_runs),
    }


@app.post("/api/research", response_model=SearchResponse, tags=["Research"])
async def run_research(request: SearchRequest):
    """
    Run the full autonomous job research pipeline.

    **Free sources used:**
    - DuckDuckGo search (no key needed)
    - RemoteOK free API
    - WeWorkRemotely scraping
    - Playwright for job page scraping
    - Groq/HuggingFace/Ollama for AI analysis
    """
    log.info("Research request: '{}'", request.query)
    start = time.time()

    try:
        state: AgentState = await pipeline.run(
            query=request.query,
            max_companies=request.max_companies,
            max_jobs_per_company=request.max_jobs_per_company,
        )

        return SearchResponse(
            status="complete",
            query=request.query,
            jobs_found=len(state.final_jobs),
            jobs_saved=state.jobs_saved,
            duplicates_skipped=state.duplicates_skipped,
            excel_path=str(excel_manager.path),
            errors=state.errors,
            duration_seconds=round(time.time() - start, 2),
            llm_provider=settings.llm_provider,
        )
    except Exception as e:
        log.error("Research error: {}", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/research/background", tags=["Research"])
async def run_background(request: SearchRequest, background_tasks: BackgroundTasks):
    """Start research as background task. Poll /api/research/status/{run_id}."""
    run_id = f"run_{int(time.time())}"
    _active_runs[run_id] = {
        "status": "running",
        "query": request.query,
        "started": time.time(),
    }

    async def _run():
        try:
            state = await pipeline.run(
                query=request.query,
                max_companies=request.max_companies,
                max_jobs_per_company=request.max_jobs_per_company,
            )
            _active_runs[run_id].update({
                "status": "complete",
                "jobs_saved": state.jobs_saved,
                "duplicates_skipped": state.duplicates_skipped,
                "errors": state.errors,
                "duration_seconds": round(time.time() - _active_runs[run_id]["started"], 2),
            })
        except Exception as e:
            _active_runs[run_id].update({"status": "failed", "error": str(e)})

    background_tasks.add_task(_run)
    return {"run_id": run_id, "status": "started", "query": request.query}


@app.get("/api/research/status/{run_id}", tags=["Research"])
async def get_run_status(run_id: str):
    if run_id not in _active_runs:
        raise HTTPException(status_code=404, detail="Run not found")
    return _active_runs[run_id]


@app.get("/api/jobs", tags=["Jobs"])
async def list_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    min_score: int = Query(default=0, ge=0, le=100),
    remote_only: bool = Query(default=False),
    company: Optional[str] = Query(default=None),
):
    """List saved jobs with filtering and pagination."""
    if not excel_manager.path.exists():
        return {"jobs": [], "total": 0, "page": page, "page_size": page_size}

    try:
        df = pd.read_excel(excel_manager.path, engine="openpyxl", dtype=str)
        df["fit_score"] = pd.to_numeric(df.get("fit_score", 0), errors="coerce").fillna(0).astype(int)

        if min_score > 0:
            df = df[df["fit_score"] >= min_score]
        if remote_only:
            df = df[df["remote_status"].str.contains("Remote", case=False, na=False)]
        if company:
            df = df[df["company_name"].str.contains(company, case=False, na=False)]

        total = len(df)
        df = df.sort_values("fit_score", ascending=False)
        page_df = df.iloc[(page - 1) * page_size: page * page_size]

        return {
            "jobs": page_df.to_dict(orient="records"),
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/jobs/stats", tags=["Jobs"])
async def job_stats():
    """Aggregated stats about your job database."""
    if not excel_manager.path.exists():
        return {"message": "No data yet. Run /api/research first."}
    try:
        df = pd.read_excel(excel_manager.path, engine="openpyxl", dtype=str)
        df["fit_score"] = pd.to_numeric(df.get("fit_score", 0), errors="coerce").fillna(0)
        return {
            "total_jobs": len(df),
            "unique_companies": int(df["company_name"].nunique()),
            "avg_fit_score": round(float(df["fit_score"].mean()), 1),
            "high_fit_70plus": int((df["fit_score"] >= 70).sum()),
            "medium_fit_40_70": int(((df["fit_score"] >= 40) & (df["fit_score"] < 70)).sum()),
            "low_fit_under_40": int((df["fit_score"] < 40).sum()),
            "remote_jobs": int(df["remote_status"].str.contains("Remote", case=False, na=False).sum()),
            "top_companies": df["company_name"].value_counts().head(10).to_dict(),
            "top_industries": df["industry"].value_counts().head(10).to_dict(),
            "remote_breakdown": df["remote_status"].value_counts().to_dict(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/jobs/export", tags=["Jobs"])
async def export_excel():
    """Download the jobs.xlsx database."""
    if not excel_manager.path.exists():
        raise HTTPException(status_code=404, detail="No jobs.xlsx yet. Run /api/research first.")
    return FileResponse(
        path=str(excel_manager.path),
        filename="jobs.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.delete("/api/jobs/clear", tags=["Jobs"])
async def clear_jobs(confirm: bool = Query(default=False)):
    """⚠️ Delete all job data. Pass ?confirm=true."""
    if not confirm:
        raise HTTPException(status_code=400, detail="Pass ?confirm=true to delete all data.")
    if excel_manager.path.exists():
        excel_manager.path.unlink()
        return {"message": "Deleted. Fresh start on next run."}
    return {"message": "Nothing to delete."}


@app.get("/api/logs", tags=["Health"])
async def get_logs(lines: int = Query(default=50, ge=1, le=500)):
    """Return last N lines from research.log."""
    log_path = Path(settings.log_path)
    if not log_path.exists():
        return {"logs": [], "message": "Log not created yet"}
    with open(log_path, "r", encoding="utf-8") as f:
        all_lines = f.readlines()
    return {"total_lines": len(all_lines), "logs": all_lines[-lines:]}