"""
FREE Web Search — Zero API keys required.
Multi-source: DuckDuckGo + RemoteOK + WeWorkRemotely

Anti-repeat strategy:
- Query rotation with time-based variations
- Multiple search angles per run
- Already-seen company domains tracked via Excel
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from datetime import datetime
from pathlib import Path
from typing import List, Set
from urllib.parse import quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import settings
from services.logger import log


# ── Query rotation templates ───────────────────────────────────────────────
# Each run picks different angles so DDG returns different results

QUERY_TEMPLATES = [
    '{role} jobs {modifier} startup',
    '{role} hiring {tech} {modifier}',
    'companies hiring {role} {tech}',
    '{tech} {role} jobs {modifier}',
    'startup {role} {tech} team',
    '{modifier} {role} engineer openings',
    'join team {role} {tech} startup',
    '{role} opportunity {tech} company',
    'software engineer {tech} {modifier} jobs',
    '{tech} backend engineer startup hiring',
]

ROLES = ['backend engineer', 'software engineer', 'API engineer', 'platform engineer']

TECH_VARIANTS = [
    'Python FastAPI', 'Node.js TypeScript', 'LangChain AI',
    'LangGraph RAG', 'Python Kubernetes', 'FastAPI PostgreSQL',
    'AI agents LLM', 'distributed systems', 'microservices Docker',
]

MODIFIERS = [
    'remote', 'fully remote', 'remote-first', 'series A', 'series B',
    'seed stage', 'YC', 'Y Combinator', 'well-funded', 'growing',
]

SITE_TARGETS = [
    'site:greenhouse.io',
    'site:lever.co',
    'site:ashbyhq.com',
    'site:jobs.ashbyhq.com',
    'site:boards.greenhouse.io',
    'site:apply.workable.com',
    'site:jobs.lever.co',
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


class FreeWebSearcher:

    def __init__(self):
        self._seen_domains: Set[str] = set()
        self._run_count = self._load_run_count()

    def _load_run_count(self) -> int:
        """Track how many times we've run to rotate queries."""
        counter_file = Path("logs/.run_counter")
        counter_file.parent.mkdir(exist_ok=True)
        try:
            count = int(counter_file.read_text().strip())
        except Exception:
            count = 0
        counter_file.write_text(str(count + 1))
        return count

    def _load_seen_domains_from_excel(self) -> Set[str]:
        """Load already-researched company domains from jobs.xlsx to skip them."""
        seen = set()
        excel_path = Path(settings.excel_output_path)
        if not excel_path.exists():
            return seen
        try:
            import pandas as pd
            df = pd.read_excel(excel_path, engine="openpyxl", dtype=str)
            for url in df.get("company_website", pd.Series()).dropna():
                domain = urlparse(str(url)).netloc.lower().replace("www.", "")
                if domain:
                    seen.add(domain)
            log.info("Skipping {} already-seen domains from Excel", len(seen))
        except Exception as e:
            log.debug("Could not load Excel for domain dedup: {}", e)
        return seen

    def _build_queries(self, base_query: str, count: int = 6) -> List[str]:
        """
        Build diverse queries for this run using rotation + randomization.
        Different every run so DDG returns fresh results.
        """
        # Seed randomness with run count so each run is different but reproducible
        rng = random.Random(self._run_count + int(time.time() / 3600))

        role = rng.choice(ROLES)
        tech = rng.choice(TECH_VARIANTS)
        modifier = rng.choice(MODIFIERS)
        site = rng.choice(SITE_TARGETS)

        # Always include the original query
        queries = [base_query]

        # Add rotated template queries
        templates = rng.sample(QUERY_TEMPLATES, min(4, len(QUERY_TEMPLATES)))
        for tmpl in templates:
            q = tmpl.format(role=role, tech=tech, modifier=modifier)
            queries.append(q)

        # Add ATS-targeted query
        queries.append(f'backend engineer python {modifier} {site}')

        # Add year-specific query for freshness
        year = datetime.now().year
        queries.append(f'{base_query} {year}')

        log.debug("Queries this run: {}", queries)
        return queries[:count]

    async def find_companies(self, query: str, max_results: int = 15) -> List[dict]:
        """
        Multi-source, multi-query search. Returns fresh results each run.
        """
        log.info("Free search: '{}'", query)

        # Load already-seen domains from Excel to avoid repeats
        seen_domains = self._load_seen_domains_from_excel()
        seen_urls: Set[str] = set()
        all_results: List[dict] = []

        # Build diverse queries for this run
        queries = self._build_queries(query, count=5)

        # Run all sources concurrently
        tasks = []
        for q in queries[:3]:
            tasks.append(self._ddg_search(q, 8))
        tasks.append(self._remoteok_search(query))
        tasks.append(self._weworkremotely_search(query))

        results_list = await asyncio.gather(*tasks, return_exceptions=True)

        for results in results_list:
            if isinstance(results, Exception):
                log.debug("Search source error: {}", results)
                continue
            for r in results:
                url = r.get("url", "")
                if not url:
                    continue

                # Skip duplicates by URL
                if url in seen_urls:
                    continue
                seen_urls.add(url)

                # Skip domains already in our Excel database
                domain = urlparse(url).netloc.lower().replace("www.", "")
                if domain in seen_domains:
                    log.debug("Skipping already-researched domain: {}", domain)
                    continue

                all_results.append(r)

        log.info("Free search: {} fresh results (skipped already-seen)", len(all_results))

        # Shuffle so we don't always process in same order
        random.shuffle(all_results)

        return all_results[:max_results * 2]

    async def find_job_listings(self, company_name: str, role: str = "backend engineer") -> List[str]:
        """Find job listing URLs for a specific company."""
        queries = [
            f'"{company_name}" {role} jobs site:greenhouse.io OR site:lever.co OR site:ashbyhq.com',
            f'"{company_name}" careers {role}',
        ]
        urls = set()
        for q in queries:
            results = await self._ddg_search(q, 5)
            for r in results:
                url = r.get("url", "")
                if url and self._looks_like_job(url):
                    urls.add(url)
            await asyncio.sleep(1)
        return list(urls)

    # ── DuckDuckGo ────────────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=8))
    async def _ddg_search(self, query: str, max_results: int = 10) -> List[dict]:
        try:
            from duckduckgo_search import AsyncDDGS
            results = []
            async with AsyncDDGS() as ddgs:
                async for r in ddgs.text(query, max_results=max_results):
                    results.append({
                        "title": r.get("title", ""),
                        "url": r.get("href", ""),
                        "snippet": r.get("body", ""),
                        "source": "duckduckgo",
                    })
            log.debug("DDG '{}' → {} results", query[:50], len(results))
            return results
        except Exception as e:
            log.debug("DDG library error: {}, trying HTML fallback", e)
            return await self._ddg_html_fallback(query, max_results)

    async def _ddg_html_fallback(self, query: str, max_results: int) -> List[dict]:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}&kl=us-en"
        try:
            async with httpx.AsyncClient(headers=HEADERS, timeout=15, follow_redirects=True) as client:
                resp = await client.get(url)
            soup = BeautifulSoup(resp.text, "lxml")
            results = []
            for result in soup.select(".result")[:max_results]:
                title_el = result.select_one(".result__a")
                snippet_el = result.select_one(".result__snippet")
                if title_el:
                    href = title_el.get("href", "")
                    real_url = self._extract_ddg_url(href)
                    if real_url:
                        results.append({
                            "title": title_el.get_text(strip=True),
                            "url": real_url,
                            "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
                            "source": "duckduckgo_html",
                        })
            return results
        except Exception as e:
            log.warning("DDG HTML fallback failed: {}", e)
            return []

    # ── RemoteOK ──────────────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=3, max=8))
    async def _remoteok_search(self, query: str) -> List[dict]:
        keywords = self._extract_keywords(query)
        try:
            async with httpx.AsyncClient(
                headers={**HEADERS, "Accept": "application/json"}, timeout=15
            ) as client:
                resp = await client.get("https://remoteok.com/api")
                if resp.status_code != 200:
                    return []
            jobs = resp.json()
            results = []
            for job in jobs[1:]:
                if not isinstance(job, dict):
                    continue
                title = job.get("position", "").lower()
                tags = " ".join(job.get("tags", [])).lower()
                if any(kw.lower() in f"{title} {tags}" for kw in keywords):
                    results.append({
                        "title": job.get("position", ""),
                        "url": job.get("url", f"https://remoteok.com/remote-jobs/{job.get('id','')}"),
                        "snippet": f"{job.get('company','')} — Remote — {', '.join(job.get('tags',[])[:5])}",
                        "company": job.get("company", ""),
                        "source": "remoteok",
                    })
            log.debug("RemoteOK → {} matching jobs", len(results))
            return results[:10]
        except Exception as e:
            log.debug("RemoteOK error: {}", e)
            return []

    # ── WeWorkRemotely ────────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=3, max=8))
    async def _weworkremotely_search(self, query: str) -> List[dict]:
        keywords = self._extract_keywords(query)
        try:
            term = "+".join(keywords[:3])
            async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
                resp = await client.get(f"https://weworkremotely.com/remote-jobs/search?term={term}")
            soup = BeautifulSoup(resp.text, "lxml")
            results = []
            for article in soup.select("article.job")[:15]:
                title_el = article.select_one(".title")
                company_el = article.select_one(".company")
                link_el = article.select_one("a[href*='/remote-jobs/']")
                if title_el and link_el:
                    href = link_el.get("href", "")
                    full_url = f"https://weworkremotely.com{href}" if href.startswith("/") else href
                    results.append({
                        "title": title_el.get_text(strip=True),
                        "url": full_url,
                        "snippet": f"{company_el.get_text(strip=True) if company_el else ''} — Remote",
                        "source": "weworkremotely",
                    })
            log.debug("WeWorkRemotely → {} jobs", len(results))
            return results
        except Exception as e:
            log.debug("WeWorkRemotely error: {}", e)
            return []

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _extract_keywords(query: str) -> List[str]:
        stop_words = {"find", "for", "hiring", "jobs", "job", "in", "at",
                      "the", "a", "an", "and", "or", "with", "using", "want"}
        words = re.findall(r'\b[A-Za-z][A-Za-z0-9.+#\-]*\b', query)
        return [w for w in words if w.lower() not in stop_words and len(w) > 2]

    @staticmethod
    def _extract_ddg_url(href: str) -> str:
        if not href:
            return ""
        if href.startswith("http") and "duckduckgo" not in href:
            return href
        match = re.search(r'uddg=([^&]+)', href)
        if match:
            from urllib.parse import unquote
            return unquote(match.group(1))
        return href if href.startswith("http") else ""

    @staticmethod
    def _looks_like_job(url: str) -> bool:
        signals = ["greenhouse.io", "lever.co", "ashbyhq.com", "workday.com",
                   "/jobs/", "/careers/", "/job/", "/openings/", "/apply/"]
        return any(s in url.lower() for s in signals)


web_searcher = FreeWebSearcher()