"""
Job Scoring Agent
LLM-powered scoring with smart heuristic fallback.
Works great with Groq's free Llama 3.3 70B.
"""
from __future__ import annotations

import asyncio
from typing import List

from models.schemas import AgentState, JobListing, CANDIDATE_PROFILE
from services.llm_service import llm_service
from services.logger import log


SYSTEM_PROMPT = """You are a career advisor. Score this job opportunity for a backend engineer.
Be objective. Return ONLY valid JSON."""

SCORE_PROMPT = """Score this job for the candidate below. Return a JSON object.

CANDIDATE SKILLS: {skills}
AI/LLM SKILLS: {ai_skills}
Prefers remote: {prefers_remote}
Prefers startup: {prefers_startup}

JOB:
Title: {job_title}
Company: {company_name}
Remote: {remote_status}
Location: {location}
Tech stack: {tech_stack}
Description (excerpt):
{description}

Score on these criteria (total 100 points):
- Backend relevance (Python/FastAPI/Node.js/APIs): 30 pts
- AI/LLM relevance (LangChain/RAG/Agents/OpenAI): 25 pts
- Startup culture fit: 15 pts
- Remote work match: 15 pts
- Infrastructure stack overlap (Postgres/Redis/AWS/Docker/K8s): 15 pts

Return EXACTLY:
{{"fit_score": <number 0-100>, "fit_reason": "<2-3 sentences explaining score>"}}"""


class JobScoringAgent:
    async def score_jobs(self, state: AgentState) -> AgentState:
        if not state.scraped_jobs:
            state.scored_jobs = []
            return state

        log.info("Scoring {} jobs...", len(state.scraped_jobs))
        scored: List[JobListing] = []

        # Score 3 at a time (respect free tier rate limits)
        batch_size = 3
        for i in range(0, len(state.scraped_jobs), batch_size):
            batch = state.scraped_jobs[i: i + batch_size]
            tasks = [self._score_one(job) for job in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for job, result in zip(batch, results):
                if isinstance(result, Exception):
                    log.warning("Scoring failed for '{}', using heuristic", job.job_title)
                    job.fit_score = self._heuristic_score(job)
                    job.fit_reason = f"Heuristic score (LLM unavailable): {self._heuristic_reason(job)}"
                    scored.append(job)
                else:
                    scored.append(result)

            # Polite delay for free tier rate limits
            await asyncio.sleep(1)

        scored.sort(key=lambda j: j.fit_score, reverse=True)
        state.scored_jobs = scored

        high = sum(1 for j in scored if j.fit_score >= 70)
        mid = sum(1 for j in scored if 40 <= j.fit_score < 70)
        low = sum(1 for j in scored if j.fit_score < 40)
        log.info("Scores: High={}, Mid={}, Low={}", high, mid, low)
        return state

    async def _score_one(self, job: JobListing) -> JobListing:
        profile = CANDIDATE_PROFILE
        prompt = SCORE_PROMPT.format(
            skills=", ".join(profile["skills"]),
            ai_skills=", ".join(profile["ai_skills"]),
            prefers_remote=profile["prefers_remote"],
            prefers_startup=profile["prefers_startup"],
            job_title=job.job_title,
            company_name=job.company_name,
            remote_status=job.remote_status,
            location=job.location,
            tech_stack=job.tech_stack or "Not specified",
            description=job.job_description[:1200],
        )

        data = await llm_service.complete_json(SYSTEM_PROMPT, prompt, max_tokens=400)

        if data and "fit_score" in data:
            job.fit_score = max(0, min(100, int(data.get("fit_score", 0))))
            job.fit_reason = str(data.get("fit_reason", ""))
        else:
            job.fit_score = self._heuristic_score(job)
            job.fit_reason = f"Heuristic: {self._heuristic_reason(job)}"

        return job

    def _heuristic_score(self, job: JobListing) -> int:
        """Rule-based fallback scoring — fast and free."""
        score = 0
        text = f"{job.job_title} {job.job_description} {job.tech_stack} {job.requirements}".lower()
        profile = CANDIDATE_PROFILE

        # Backend relevance (30 pts)
        backend_kw = ["python", "fastapi", "node.js", "nodejs", "api", "backend", "rest", "microservice"]
        score += min(30, sum(5 for kw in backend_kw if kw in text))

        # AI relevance (25 pts)
        ai_kw = ["langchain", "langgraph", "rag", "openai", "llm", "ai agent", "vector", "embedding",
                 "claude", "gpt", "transformer", "ml", "machine learning"]
        score += min(25, sum(4 for kw in ai_kw if kw in text))

        # Startup fit (15 pts)
        startup_kw = ["startup", "seed", "series", "growth", "scale", "early stage"]
        if any(kw in text for kw in startup_kw):
            score += 15
        elif "enterprise" not in text and "fortune" not in text:
            score += 7

        # Remote fit (15 pts)
        if profile["prefers_remote"]:
            if job.remote_status in ["Remote", "Remote-Friendly"]:
                score += 15
            elif job.remote_status == "Hybrid":
                score += 8

        # Stack overlap (15 pts)
        stack_kw = ["postgresql", "postgres", "redis", "aws", "docker", "kubernetes", "k8s",
                    "typescript", "node"]
        score += min(15, sum(3 for kw in stack_kw if kw in text))

        return min(score, 100)

    def _heuristic_reason(self, job: JobListing) -> str:
        text = f"{job.job_title} {job.tech_stack}".lower()
        reasons = []

        if any(kw in text for kw in ["python", "fastapi", "backend"]):
            reasons.append("backend stack match")
        if any(kw in text for kw in ["llm", "ai", "openai", "langchain"]):
            reasons.append("AI/LLM relevance")
        if job.remote_status in ["Remote", "Remote-Friendly"]:
            reasons.append("remote-friendly")
        if not reasons:
            reasons.append("partial match")

        return "Detected: " + ", ".join(reasons)


job_scoring_agent = JobScoringAgent()