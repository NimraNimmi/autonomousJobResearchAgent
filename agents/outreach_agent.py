"""
Outreach Generation Agent
Generates personalized cold email drafts using free LLM.
STORED IN EXCEL ONLY — never sent.
"""
from __future__ import annotations

import asyncio
from typing import List

from models.schemas import AgentState, JobListing, CANDIDATE_PROFILE
from services.llm_service import llm_service
from services.logger import log


SYSTEM_PROMPT = """You are writing cold outreach emails for a senior backend engineer.
Write human, direct, concise emails. No corporate speak. No "I hope this email finds you well."
Return ONLY valid JSON."""

OUTREACH_PROMPT = """Write a cold outreach email for this job opportunity.

SENDER PROFILE:
- Senior Backend Engineer with 5+ years experience
- Core: Python, FastAPI, Node.js, TypeScript, PostgreSQL, Redis, AWS, Docker, Kubernetes
- AI specialty: LangChain, LangGraph, RAG, AI Agents, OpenAI, Claude
- Seeking: backend/AI roles at startups, prefers remote

TARGET JOB:
Company: {company_name}
Role: {job_title}
Remote: {remote_status}
Fit score: {fit_score}/100
Why it fits: {fit_reason}
Tech stack: {tech_stack}

RULES:
1. Subject: under 8 words, specific to THIS company/role
2. Email body: 3 short paragraphs (150-220 words total):
   - Who I am + what caught my attention about them specifically
   - One concrete relevant achievement (use realistic numbers)
   - Why this role/company + clear CTA
3. Tone: confident, warm, NOT desperate
4. End with: "Best, [Your Name]"
5. Do NOT mention salary, benefits, or "I was laid off"

Return EXACTLY:
{{"subject": "email subject here", "body": "full email body here"}}"""


class OutreachGenerationAgent:
    async def generate_outreach(self, state: AgentState) -> AgentState:
        """Generate outreach for all scored jobs. Store only, never send."""
        if not state.scored_jobs:
            state.final_jobs = []
            return state

        log.info("Generating outreach for {} jobs...", len(state.scored_jobs))
        final: List[JobListing] = []

        # Process 2 at a time (conservative for free tier)
        batch_size = 2
        for i in range(0, len(state.scored_jobs), batch_size):
            batch = state.scored_jobs[i: i + batch_size]
            tasks = [self._generate_one(job) for job in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for job, result in zip(batch, results):
                if isinstance(result, Exception):
                    log.warning("Outreach gen failed for '{}': {}", job.job_title, result)
                    job.generated_outreach_subject = f"{job.job_title} at {job.company_name} — Interest"
                    job.generated_outreach_email = self._fallback_email(job)
                    final.append(job)
                else:
                    final.append(result)

            await asyncio.sleep(1.5)

        state.final_jobs = final
        log.info("Outreach generation complete")
        return state

    async def _generate_one(self, job: JobListing) -> JobListing:
        # Skip LLM for very low scores — use template to save API quota
        if job.fit_score < 25:
            job.generated_outreach_subject = f"Low fit ({job.fit_score}/100) — outreach skipped"
            job.generated_outreach_email = "Fit score below threshold. Not generating outreach."
            return job

        prompt = OUTREACH_PROMPT.format(
            company_name=job.company_name,
            job_title=job.job_title,
            remote_status=job.remote_status,
            fit_score=job.fit_score,
            fit_reason=job.fit_reason[:200],
            tech_stack=job.tech_stack or "not specified",
        )

        data = await llm_service.complete_json(SYSTEM_PROMPT, prompt, max_tokens=600)

        if data and data.get("subject") and data.get("body"):
            job.generated_outreach_subject = str(data["subject"])
            job.generated_outreach_email = str(data["body"]).replace("\\n", "\n")
        else:
            job.generated_outreach_subject = f"{job.job_title} opportunity at {job.company_name}"
            job.generated_outreach_email = self._fallback_email(job)

        return job

    def _fallback_email(self, job: JobListing) -> str:
        return (
            f"Hi,\n\n"
            f"I came across the {job.job_title} role at {job.company_name} and wanted to reach out directly.\n\n"
            f"I'm a backend engineer with 5+ years building scalable APIs and distributed systems "
            f"in Python, FastAPI, and Node.js. Recently, I've been deep in AI engineering — "
            f"building production RAG pipelines and AI agents using LangChain, LangGraph, and OpenAI APIs. "
            f"I shipped a document intelligence platform that reduced manual review time by 70%.\n\n"
            f"Your work{'in ' + job.industry if job.industry else ''} aligns well with what I'm looking "
            f"for — I'd love to have a 20-minute call to learn more about this role.\n\n"
            f"Best,\n[Your Name]"
        )


outreach_generation_agent = OutreachGenerationAgent()