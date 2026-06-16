from __future__ import annotations
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class CompanyIntelligence(BaseModel):
    name: str = ""
    website: str = ""
    linkedin_url: str = ""
    size: str = ""
    industry: str = ""
    mission: str = ""
    funding_stage: str = ""
    is_startup: bool = False
    is_ai_company: bool = False
    is_remote_friendly: bool = False
    careers_page_url: str = ""
    hiring_manager: str = ""
    contact_email: str = ""


class JobListing(BaseModel):
    company_name: str = ""
    company_website: str = ""
    linkedin_company: str = ""
    job_title: str = ""
    job_url: str = ""
    location: str = ""
    remote_status: str = ""
    salary: str = ""
    tech_stack: str = ""
    job_description: str = ""
    requirements: str = ""
    company_size: str = ""
    industry: str = ""
    hiring_manager: str = ""
    contact_email: str = ""
    fit_score: int = 0
    fit_reason: str = ""
    generated_outreach_subject: str = ""
    generated_outreach_email: str = ""
    date_found: str = Field(
        default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    def dedup_key(self) -> str:
        if self.job_url and self.job_url.strip():
            return self.job_url.strip().lower().rstrip("/")
        return f"{self.company_name.strip().lower()}|{self.job_title.strip().lower()}"


class SearchRequest(BaseModel):
    query: str = Field(..., description="Job search query")
    max_companies: int = Field(default=10, ge=1, le=50)
    max_jobs_per_company: int = Field(default=5, ge=1, le=20)

    class Config:
        json_schema_extra = {
            "example": {
                "query": "Find AI startups hiring Backend Engineers",
                "max_companies": 10,
                "max_jobs_per_company": 5,
            }
        }


class SearchResponse(BaseModel):
    status: str
    query: str
    jobs_found: int
    jobs_saved: int
    duplicates_skipped: int
    excel_path: str
    errors: List[str] = []
    duration_seconds: float = 0.0
    llm_provider: str = ""


class AgentState(BaseModel):
    query: str = ""
    max_companies: int = 10
    max_jobs_per_company: int = 5
    discovered_companies: List[CompanyIntelligence] = []
    raw_job_urls: List[str] = []
    search_results_cache: List[dict] = []
    scraped_jobs: List[JobListing] = []
    scored_jobs: List[JobListing] = []
    final_jobs: List[JobListing] = []
    jobs_saved: int = 0
    duplicates_skipped: int = 0
    errors: List[str] = []
    current_step: str = "start"
    is_complete: bool = False

    class Config:
        arbitrary_types_allowed = True


# Your profile — edit this to match your actual skills
CANDIDATE_PROFILE = {
    "name": "Backend Engineer",
    "skills": [
        "Python", "FastAPI", "Node.js", "TypeScript",
        "PostgreSQL", "Redis", "AWS", "Docker", "Kubernetes",
        "AI Agents", "LangChain", "LangGraph", "RAG",
        "OpenAI", "Claude", "SaaS Platforms",
        "Backend Engineering", "Distributed Systems",
    ],
    "preferred_roles": [
        "Backend Engineer", "Software Engineer", "API Engineer",
        "AI Engineer", "Full Stack Engineer", "Platform Engineer",
    ],
    "preferred_stack": ["Python", "FastAPI", "Node.js", "TypeScript",
                        "PostgreSQL", "Redis", "AWS", "Docker", "Kubernetes"],
    "ai_skills": ["AI Agents", "LangChain", "LangGraph", "RAG", "OpenAI", "Claude"],
    "prefers_remote": True,
    "prefers_startup": True,
}