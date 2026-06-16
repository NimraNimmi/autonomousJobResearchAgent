"""Company Research Agent — Robust version with fallback."""
from __future__ import annotations

import asyncio
from typing import List
from urllib.parse import urlparse

from models.schemas import CompanyIntelligence, AgentState
from scrapers.playwright_scraper import scraper
from services.llm_service import llm_service
from services.logger import log


SYSTEM_PROMPT = """You are a company intelligence analyst.
Extract structured information about companies from the provided text.
Return ONLY valid JSON. No explanation, no markdown."""

EXTRACT_PROMPT = """Analyze this company and return JSON:

Company Name: {name}
Website: {website}
Search Snippet: {snippet}
Homepage Text: {homepage_text}

Return EXACTLY this JSON structure:
{{
  "name": "official company name",
  "website": "https://website.com",
  "linkedin_url": "",
  "size": "1-10 or 11-50 or 51-200 or 201-500 or 500+ or unknown",
  "industry": "main industry (e.g. AI, Fintech, SaaS, Healthcare)",
  "mission": "one sentence about what the company does",
  "funding_stage": "seed or series-a or series-b or public or bootstrapped or unknown",
  "is_startup": true or false,
  "is_ai_company": true or false,
  "is_remote_friendly": true or false,
  "careers_page_url": "https://careers.website.com or empty string",
  "hiring_manager": "",
  "contact_email": ""
}}"""


class CompanyResearchAgent:
    async def research_batch(self, search_results: List[dict], state: AgentState) -> AgentState:
        log.info("Company research: {} candidates", len(search_results))
        companies = []

        for i, result in enumerate(search_results):
            url = result.get("url", "")
            if not url:
                continue

            log.info("  [{}/{}] Researching: {}", i + 1, len(search_results), url[:60])

            try:
                company = await self._research_one(result)
                if company and company.name:
                    companies.append(company)
                    log.info("  ✓ {} | AI={} | Remote={} | Careers={}",
                             company.name,
                             company.is_ai_company,
                             company.is_remote_friendly,
                             "yes" if company.careers_page_url else "no")
                else:
                    # Even if LLM failed, create a basic entry from URL so scraping can proceed
                    basic = self._basic_company_from_url(url, result)
                    companies.append(basic)
                    log.info("  ~ {} (basic fallback — LLM returned empty)", basic.name)

            except Exception as e:
                log.warning("  ✗ Research error for {}: {}", url[:50], e)
                # Still add a basic entry so job scraping isn't skipped
                basic = self._basic_company_from_url(url, result)
                companies.append(basic)
                state.errors.append(f"company research {url[:40]}: {e}")

            await asyncio.sleep(1.0)

        log.info("Company research done: {} companies found", len(companies))
        state.discovered_companies = companies
        return state

    async def _research_one(self, result: dict) -> CompanyIntelligence | None:
        url = result.get("url", "")
        snippet = result.get("snippet", "")[:300]

        # Try to scrape homepage — but don't let it block everything
        homepage_text = ""
        try:
            data = await asyncio.wait_for(
                scraper.scrape_company_homepage(url),
                timeout=20.0
            )
            homepage_text = data.get("raw_text", "")[:1500]
        except asyncio.TimeoutError:
            log.debug("  Homepage timeout: {}", url[:50])
        except Exception as e:
            log.debug("  Homepage scrape skipped: {}", e)

        guessed_name = self._guess_name(result.get("title", ""), url)

        prompt = EXTRACT_PROMPT.format(
            name=guessed_name,
            website=url,
            snippet=snippet,
            homepage_text=homepage_text or "(not available)",
        )

        try:
            data = await asyncio.wait_for(
                llm_service.complete_json(SYSTEM_PROMPT, prompt, max_tokens=600),
                timeout=30.0
            )
        except asyncio.TimeoutError:
            log.warning("  LLM timeout for {}", guessed_name)
            return None

        if not data or not isinstance(data, dict):
            return None

        return CompanyIntelligence(
            name=str(data.get("name") or guessed_name),
            website=str(data.get("website") or url),
            linkedin_url=str(data.get("linkedin_url") or ""),
            size=str(data.get("size") or "unknown"),
            industry=str(data.get("industry") or "Technology"),
            mission=str(data.get("mission") or ""),
            funding_stage=str(data.get("funding_stage") or "unknown"),
            is_startup=bool(data.get("is_startup", True)),
            is_ai_company=bool(data.get("is_ai_company", False)),
            is_remote_friendly=bool(data.get("is_remote_friendly", False)),
            careers_page_url=str(data.get("careers_page_url") or ""),
            hiring_manager=str(data.get("hiring_manager") or ""),
            contact_email=str(data.get("contact_email") or ""),
        )

    def _basic_company_from_url(self, url: str, result: dict) -> CompanyIntelligence:
        """
        Fallback: build a minimal CompanyIntelligence from URL alone.
        This ensures job scraping still runs even when LLM fails.
        """
        name = self._guess_name(result.get("title", ""), url)
        domain = urlparse(url).netloc.lower().replace("www.", "")

        # Guess careers page
        base = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
        careers_url = base + "/careers"

        # Guess if AI company from snippet/title
        text = f"{result.get('title','')} {result.get('snippet','')}".lower()
        is_ai = any(kw in text for kw in ["ai", "llm", "machine learning", "artificial intelligence",
                                           "gpt", "generative", "ml ", "nlp"])
        is_remote = any(kw in text for kw in ["remote", "distributed", "work from anywhere"])

        return CompanyIntelligence(
            name=name,
            website=url,
            linkedin_url="",
            size="unknown",
            industry="AI" if is_ai else "Technology",
            mission="",
            funding_stage="unknown",
            is_startup=True,
            is_ai_company=is_ai,
            is_remote_friendly=is_remote,
            careers_page_url=careers_url,
            hiring_manager="",
            contact_email="",
        )

    @staticmethod
    def _guess_name(title: str, url: str) -> str:
        if title:
            # "Acme AI - Backend Engineer - LinkedIn" → "Acme AI"
            for sep in [" - ", " | ", " – ", " — "]:
                if sep in title:
                    part = title.split(sep)[0].strip()
                    if 2 < len(part) < 50:
                        return part
            if len(title) < 50:
                return title.strip()
        domain = urlparse(url).netloc.lower()
        domain = domain.replace("www.", "").replace("careers.", "").replace("jobs.", "")
        return domain.split(".")[0].replace("-", " ").title()


company_research_agent = CompanyResearchAgent()