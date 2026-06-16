"""
LangGraph Pipeline — Free Version
Nodes: Search → Company Research → Job Scraping → Scoring → Outreach → Excel Save
"""
from __future__ import annotations

import time
from langgraph.graph import StateGraph, END

from models.schemas import AgentState
from agents.company_agent import company_research_agent
from agents.job_scraper_agent import job_scraper_agent
from agents.scoring_agent import job_scoring_agent
from agents.outreach_agent import outreach_generation_agent
from excel.excel_manager import excel_manager
from search.web_search import web_searcher
from scrapers.playwright_scraper import scraper
from services.logger import log


# ─── HELPER: LangGraph returns AddableValuesDict — convert it back safely ────

def _to_state(raw) -> AgentState:
    """
    LangGraph's ainvoke() returns an AddableValuesDict, not AgentState.
    This converts it back safely.
    """
    if isinstance(raw, AgentState):
        return raw
    if isinstance(raw, dict):
        return AgentState(**{k: v for k, v in raw.items() if k in AgentState.model_fields})
    return AgentState()


# ─── NODE FUNCTIONS ───────────────────────────────────────────────────────────

async def search_node(state: AgentState) -> AgentState:
    log.info("━━━ [1/6] SEARCH ━━━ '{}'", state.query)
    state.current_step = "search"
    try:
        results = await web_searcher.find_companies(state.query, state.max_companies)
        state.raw_job_urls = [r.get("url", "") for r in results if r.get("url")]
        state.search_results_cache = results
        log.info("Search: {} URLs found", len(state.raw_job_urls))
    except Exception as e:
        log.error("Search failed: {}", e)
        state.errors.append(f"search: {e}")
    return state


async def company_node(state: AgentState) -> AgentState:
    log.info("━━━ [2/6] COMPANY RESEARCH ━━━ {} candidates", len(state.raw_job_urls))
    state.current_step = "company_research"
    try:
        results = state.search_results_cache if state.search_results_cache else [
            {"url": u, "title": "", "snippet": ""} for u in state.raw_job_urls
        ]
        state = await company_research_agent.research_batch(results, state)
    except Exception as e:
        log.error("Company node failed: {}", e)
        state.errors.append(f"company_research: {e}")
    return state


async def scrape_node(state: AgentState) -> AgentState:
    log.info("━━━ [3/6] JOB SCRAPING ━━━ {} companies", len(state.discovered_companies))
    state.current_step = "scraping"
    try:
        state = await job_scraper_agent.scrape_jobs(state)
    except Exception as e:
        log.error("Scrape node failed: {}", e)
        state.errors.append(f"scraping: {e}")
    return state


async def score_node(state: AgentState) -> AgentState:
    log.info("━━━ [4/6] SCORING ━━━ {} jobs", len(state.scraped_jobs))
    state.current_step = "scoring"
    try:
        state = await job_scoring_agent.score_jobs(state)
    except Exception as e:
        log.error("Score node failed: {}", e)
        state.errors.append(f"scoring: {e}")
    return state


async def outreach_node(state: AgentState) -> AgentState:
    log.info("━━━ [5/6] OUTREACH GENERATION ━━━ {} jobs", len(state.scored_jobs))
    state.current_step = "outreach"
    try:
        state = await outreach_generation_agent.generate_outreach(state)
    except Exception as e:
        log.error("Outreach node failed: {}", e)
        state.errors.append(f"outreach: {e}")
        state.final_jobs = state.scored_jobs
    return state


async def save_node(state: AgentState) -> AgentState:
    log.info("━━━ [6/6] SAVING TO EXCEL ━━━ {} jobs", len(state.final_jobs))
    state.current_step = "saving"
    try:
        saved, skipped = excel_manager.append_jobs(state.final_jobs)
        state.jobs_saved = saved
        state.duplicates_skipped = skipped
    except Exception as e:
        log.error("Save failed: {}", e)
        state.errors.append(f"excel_save: {e}")
    state.is_complete = True
    state.current_step = "complete"
    return state


# ─── ROUTING ─────────────────────────────────────────────────────────────────

def route_after_search(state: AgentState) -> str:
    return "company_research" if state.raw_job_urls else END

def route_after_company(state: AgentState) -> str:
    return "scrape_jobs" if state.discovered_companies else END

def route_after_scrape(state: AgentState) -> str:
    return "score_jobs" if state.scraped_jobs else "save_to_excel"


# ─── BUILD GRAPH ─────────────────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("search", search_node)
    graph.add_node("company_research", company_node)
    graph.add_node("scrape_jobs", scrape_node)
    graph.add_node("score_jobs", score_node)
    graph.add_node("generate_outreach", outreach_node)
    graph.add_node("save_to_excel", save_node)

    graph.set_entry_point("search")

    graph.add_conditional_edges("search", route_after_search,
                                {"company_research": "company_research", END: END})
    graph.add_conditional_edges("company_research", route_after_company,
                                {"scrape_jobs": "scrape_jobs", END: END})
    graph.add_conditional_edges("scrape_jobs", route_after_scrape,
                                {"score_jobs": "score_jobs", "save_to_excel": "save_to_excel"})
    graph.add_edge("score_jobs", "generate_outreach")
    graph.add_edge("generate_outreach", "save_to_excel")
    graph.add_edge("save_to_excel", END)

    return graph.compile()


# ─── PIPELINE RUNNER ─────────────────────────────────────────────────────────

class JobResearchPipeline:
    def __init__(self):
        self.graph = build_graph()
        self._browser_started = False

    async def run(self, query: str, max_companies: int = 10, max_jobs_per_company: int = 5) -> AgentState:
        start = time.time()

        log.info("=" * 55)
        log.info("AUTONOMOUS JOB RESEARCH AGENT — FREE VERSION")
        log.info("Query: {}", query)
        log.info("=" * 55)

        if not self._browser_started:
            await scraper.start()
            self._browser_started = True

        initial_state = AgentState(
            query=query,
            max_companies=max_companies,
            max_jobs_per_company=max_jobs_per_company,
        )

        try:
            raw_result = await self.graph.ainvoke(initial_state)

            # LangGraph returns AddableValuesDict — convert back to AgentState
            final_state = _to_state(raw_result)

            elapsed = time.time() - start
            log.info("=" * 55)
            log.info("COMPLETE in {:.1f}s | Saved: {} | Skipped: {}",
                     elapsed, final_state.jobs_saved, final_state.duplicates_skipped)
            if final_state.errors:
                log.warning("{} errors: {}", len(final_state.errors), final_state.errors)
            log.info("=" * 55)
            return final_state

        except Exception as e:
            log.error("Pipeline crashed: {}", e)
            initial_state.errors.append(str(e))
            initial_state.is_complete = True
            return initial_state

    async def shutdown(self):
        if self._browser_started:
            await scraper.stop()
            self._browser_started = False


pipeline = JobResearchPipeline()