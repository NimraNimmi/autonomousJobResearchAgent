from pydantic_settings import BaseSettings
from pydantic import Field
from pathlib import Path


class Settings(BaseSettings):
    # LLM Provider selection
    llm_provider: str = Field(default="groq", env="LLM_PROVIDER")

    # Groq (free tier — https://console.groq.com)
    groq_api_key: str = Field(default="", env="GROQ_API_KEY")
    groq_model: str = Field(default="llama-3.3-70b-versatile", env="GROQ_MODEL")

    # HuggingFace (free tier — https://huggingface.co)
    hf_token: str = Field(default="", env="HF_TOKEN")
    hf_model: str = Field(default="mistralai/Mistral-7B-Instruct-v0.3", env="HF_MODEL")

    # Ollama (local — https://ollama.com)
    ollama_base_url: str = Field(default="http://localhost:11434", env="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="llama3.2", env="OLLAMA_MODEL")

    # Output
    excel_output_path: str = Field(default="output/jobs.xlsx", env="EXCEL_OUTPUT_PATH")
    log_path: str = Field(default="logs/research.log", env="LOG_PATH")

    # Scraping
    playwright_headless: bool = Field(default=True, env="PLAYWRIGHT_HEADLESS")
    scrape_timeout_seconds: int = Field(default=30, env="SCRAPE_TIMEOUT_SECONDS")
    delay_between_requests_seconds: float = Field(default=2.0, env="DELAY_BETWEEN_REQUESTS_SECONDS")
    max_retries: int = Field(default=3, env="MAX_RETRIES")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def ensure_directories(self):
        Path(self.excel_output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)

    @property
    def active_provider_name(self) -> str:
        return self.llm_provider.lower()


settings = Settings()
settings.ensure_directories()