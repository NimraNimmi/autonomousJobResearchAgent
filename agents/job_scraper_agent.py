"""Job Scraper Agent — discovers and scrapes job listings."""
from __future__ import annotations

import asyncio
from typing import List

from models.schemas import AgentState, JobListing, CompanyIntelligence
from scrapers.playwright_scraper import scraper
from search.web_search import web_searcher
from services.logger import log


class JobScraperAgent:
    async def scrape_jobs(self, state: AgentState) -> AgentState:
        all_jobs: List[JobListing] = []

        for company in state.discovered_companies:
            log.info("Scraping: {}", company.name)
            try:
                jobs = await self._scrape_company_jobs(company, state.max_jobs_per_company)
                all_jobs.extend(jobs)
                log.info("  → {} jobs", len(jobs))
            except Exception as e:
                log.error("Scrape error {}: {}", company.name, e)
                state.errors.append(f"scrape {company.name}: {e}")
            await asyncio.sleep(1.5)

        state.scraped_jobs = all_jobs
        log.info("Total jobs scraped: {}", len(all_jobs))
        return state

    async def _scrape_company_jobs(self, company: CompanyIntelligence, max_jobs: int) -> List[JobListing]:
        job_urls = await self._discover_job_urls(company)
        if not job_urls:
            return []

        jobs = []
        for url in job_urls[:max_jobs]:
            try:
                job = await self._scrape_single_job(url, company)
                if job and job.job_title:
                    jobs.append(job)
                await asyncio.sleep(1)
            except Exception as e:
                log.warning("Failed {}: {}", url, e)

        return jobs

    async def _discover_job_urls(self, company: CompanyIntelligence) -> List[str]:
        urls = set()

        # 1. Known careers page
        if company.careers_page_url:
            try:
                found = await scraper.scrape_careers_page(company.careers_page_url)
                urls.update(found)
            except Exception:
                pass

        # 2. Common career paths
        if company.website:
            for path in ["/careers", "/jobs", "/join-us", "/work-with-us"]:
                try:
                    careers_url = company.website.rstrip("/") + path
                    found = await scraper.scrape_careers_page(careers_url)
                    if found:
                        urls.update(found)
                        break
                    await asyncio.sleep(0.5)
                except Exception:
                    pass

        # 3. Search for job listings
        if len(urls) < 2:
            try:
                found = await web_searcher.find_job_listings(company.name)
                urls.update(found)
            except Exception:
                pass

        return list(urls)[:20]

    async def _scrape_single_job(self, url: str, company: CompanyIntelligence) -> JobListing | None:
        raw = await scraper.scrape_job_page(url)
        if not raw:
            return None

        job = JobListing(
            company_name=company.name,
            company_website=company.website,
            linkedin_company=company.linkedin_url,
            job_title=raw.get("title") or "",
            job_url=url,
            location=raw.get("location") or "",
            remote_status=raw.get("remote_status") or "",
            salary=raw.get("salary") or "",
            tech_stack=raw.get("tech_stack") or "",
            job_description=raw.get("description") or "",
            requirements=raw.get("requirements") or "",
            company_size=company.size,
            industry=company.industry,
            hiring_manager=company.hiring_manager,
            contact_email=company.contact_email,
        )

        if not job.remote_status and company.is_remote_friendly:
            job.remote_status = "Remote-Friendly"

        return job


job_scraper_agent = JobScraperAgent()