"""
Playwright Scraper — free to use, handles JS-heavy pages.
Supports: Greenhouse, Lever, Ashby, Workday, generic career pages.
"""
from __future__ import annotations

import asyncio
import re
from typing import Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import settings
from services.logger import log


ATS_SELECTORS = {
    "greenhouse.io": {
        "job_title": "h1.app-title",
        "description": "#content",
        "location": ".location",
    },
    "lever.co": {
        "job_title": "h2",
        "description": ".section-wrapper",
        "location": ".location",
    },
    "ashbyhq.com": {
        "job_title": "h1",
        "description": "[data-testid='job-description']",
        "location": None,
    },
    "workday.com": {
        "job_title": "[data-automation-id='jobPostingHeader']",
        "description": "[data-automation-id='jobPostingDescription']",
        "location": "[data-automation-id='locations']",
    },
}


class PlaywrightScraper:
    def __init__(self):
        self._browser = None
        self._playwright = None

    async def start(self):
        from playwright.async_api import async_playwright
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=settings.playwright_headless,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"],
        )
        log.info("Playwright browser started")

    async def stop(self):
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        log.info("Playwright stopped")

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *args):
        await self.stop()

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=2, max=6))
    async def get_page_text(self, url: str) -> Tuple[str, str]:
        """Returns (html, clean_text)."""
        if not self._browser:
            raise RuntimeError("Call scraper.start() first")

        context = await self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )
        page = await context.new_page()

        try:
            await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=settings.scrape_timeout_seconds * 1000,
            )
            await asyncio.sleep(2)
            html = await page.content()
            soup = BeautifulSoup(html, "lxml")
            for tag in soup(["script", "style", "nav", "footer", "header",
                              "iframe", "noscript", "aside"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            text = re.sub(r"\n{3,}", "\n\n", text)
            return html, text
        except Exception as e:
            log.warning("Scrape failed for {}: {}", url, e)
            return "", ""
        finally:
            await context.close()

    async def scrape_job_page(self, url: str) -> dict:
        html, text = await self.get_page_text(url)
        if not html:
            return {}

        soup = BeautifulSoup(html, "lxml")
        domain = urlparse(url).netloc.lower()
        ats_data = self._try_ats_selectors(soup, domain)

        return {
            "title": ats_data.get("title") or self._extract_title(soup),
            "description": ats_data.get("description") or text,
            "location": ats_data.get("location") or self._extract_location(text),
            "salary": self._extract_salary(text),
            "tech_stack": self._extract_tech_stack(text),
            "requirements": self._extract_requirements(text),
            "remote_status": self._detect_remote(text),
        }

    async def scrape_careers_page(self, url: str) -> list[str]:
        html, _ = await self.get_page_text(url)
        if not html:
            return []

        soup = BeautifulSoup(html, "lxml")
        base_url = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
        job_urls = []
        seen = set()

        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            full_url = urljoin(base_url, href) if not href.startswith("http") else href
            if full_url not in seen and self._looks_like_job_listing(full_url, a_tag.get_text(strip=True)):
                seen.add(full_url)
                job_urls.append(full_url)

        return job_urls[:30]

    async def scrape_company_homepage(self, url: str) -> dict:
        _, text = await self.get_page_text(url)
        return {"raw_text": text[:3000]} if text else {}

    def _try_ats_selectors(self, soup, domain):
        for ats_domain, selectors in ATS_SELECTORS.items():
            if ats_domain in domain:
                result = {}
                if selectors.get("job_title"):
                    el = soup.select_one(selectors["job_title"])
                    result["title"] = el.get_text(strip=True) if el else ""
                if selectors.get("description"):
                    el = soup.select_one(selectors["description"])
                    result["description"] = el.get_text("\n", strip=True) if el else ""
                if selectors.get("location"):
                    el = soup.select_one(selectors["location"])
                    result["location"] = el.get_text(strip=True) if el else ""
                return result
        return {}

    def _extract_title(self, soup):
        for sel in ["h1", ".job-title", '[class*="title"]']:
            el = soup.select_one(sel)
            if el:
                t = el.get_text(strip=True)
                if 3 < len(t) < 100:
                    return t
        title = soup.find("title")
        return title.get_text(strip=True).split("|")[0].split("–")[0].strip() if title else ""

    def _extract_location(self, text):
        for pattern in [
            r"(?i)location[:\s]+([^\n]+)",
            r"(?i)(remote|hybrid|onsite)[^\n]*",
        ]:
            m = re.search(pattern, text)
            if m:
                return m.group(0).strip()[:100]
        return ""

    def _extract_salary(self, text):
        for pattern in [
            r"\$[\d,]+\s*(?:k|K)?(?:\s*[-–]\s*\$[\d,]+\s*(?:k|K)?)?(?:\s*/\s*(?:yr|year|mo|month))?",
            r"(?i)(?:salary|compensation)[:\s]+([^\n]+)",
        ]:
            m = re.search(pattern, text)
            if m:
                return m.group(0).strip()[:100]
        return ""

    def _extract_tech_stack(self, text):
        tech_terms = [
            "Python", "FastAPI", "Django", "Flask", "Node.js", "TypeScript",
            "JavaScript", "React", "Vue", "Go", "Rust", "Java", "Kotlin",
            "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch",
            "AWS", "GCP", "Azure", "Docker", "Kubernetes", "Terraform",
            "LangChain", "LangGraph", "OpenAI", "RAG", "LLM", "Kafka",
            "GraphQL", "REST", "gRPC", "Spark", "Airflow",
        ]
        text_lower = text.lower()
        found = [t for t in tech_terms if t.lower() in text_lower]
        return ", ".join(found)

    def _extract_requirements(self, text):
        m = re.search(
            r"(?i)(?:requirements?|qualifications?|what you.?ll need|must have)[:\s\n](.*?)(?=\n\n|\Z)",
            text, re.DOTALL
        )
        return m.group(1).strip()[:1000] if m else ""

    def _detect_remote(self, text):
        t = text.lower()
        if any(p in t for p in ["fully remote", "100% remote", "remote-first", "work from anywhere"]):
            return "Remote"
        elif "hybrid" in t:
            return "Hybrid"
        elif any(p in t for p in ["in-office", "on-site", "onsite"]):
            return "Onsite"
        elif "remote" in t:
            return "Remote-Friendly"
        return "Unknown"

    @staticmethod
    def _looks_like_job_listing(url, anchor_text):
        url_lower = url.lower()
        text_lower = anchor_text.lower()
        url_signals = ["/jobs/", "/job/", "/careers/", "greenhouse.io", "lever.co",
                       "ashbyhq.com", "workday.com", "job_id=", "req_id="]
        text_signals = ["engineer", "developer", "backend", "frontend", "software",
                        "data", "devops", "platform", "architect", "manager"]
        return any(s in url_lower for s in url_signals) or any(s in text_lower for s in text_signals)


scraper = PlaywrightScraper()