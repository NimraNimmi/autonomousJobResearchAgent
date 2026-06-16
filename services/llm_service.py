"""
FREE LLM Service — Three completely free options:

1. GROQ      — Free tier, Llama 3.3 70B, fastest option
               Sign up: https://console.groq.com (no CC needed)
               Free limits: 14,400 requests/day, 500k tokens/day

2. HUGGINGFACE — Free Inference API, Mistral 7B etc
               Sign up: https://huggingface.co
               Free limits: rate limited but sufficient for job search

3. OLLAMA    — Runs 100% locally on your machine, zero cost, zero internet
               Install: https://ollama.com
               Then: ollama pull llama3.2
               No limits whatsoever

Switch via .env: LLM_PROVIDER=groq | huggingface | ollama
"""
from __future__ import annotations

import json
import re
from typing import Optional
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import settings
from services.logger import log


class FreeLLMService:
    def __init__(self):
        self.provider = settings.active_provider_name
        self._client = None
        self._init_client()

    def _init_client(self):
        if self.provider == "groq":
            self._init_groq()
        elif self.provider == "huggingface":
            self._init_huggingface()
        elif self.provider == "ollama":
            self._init_ollama()
        else:
            log.warning("Unknown provider '{}', defaulting to groq", self.provider)
            self.provider = "groq"
            self._init_groq()

    def _init_groq(self):
        try:
            from groq import AsyncGroq
            self._client = AsyncGroq(api_key=settings.groq_api_key)
            self.model = settings.groq_model
            log.info("✅ LLM: Groq FREE tier / {}", self.model)
        except ImportError:
            log.error("groq package not installed. Run: pip install groq")
            raise

    def _init_huggingface(self):
        # HuggingFace uses httpx directly — no heavyweight SDK needed
        import httpx
        self._hf_token = settings.hf_token
        self.model = settings.hf_model
        self._hf_url = f"https://api-inference.huggingface.co/models/{self.model}"
        log.info("✅ LLM: HuggingFace FREE API / {}", self.model)

    def _init_ollama(self):
        # Ollama runs locally — pure HTTP, no API key
        import httpx
        self._ollama_url = f"{settings.ollama_base_url}/api/chat"
        self.model = settings.ollama_model
        log.info("✅ LLM: Ollama LOCAL / {} (100% free, no internet needed)", self.model)

    # ─── PUBLIC INTERFACE ────────────────────────────────────────────────────

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1500,
        temperature: float = 0.3,
    ) -> str:
        """Returns LLM completion as plain text string."""
        if self.provider == "groq":
            return await self._groq_complete(system_prompt, user_prompt, max_tokens, temperature)
        elif self.provider == "huggingface":
            return await self._hf_complete(system_prompt, user_prompt, max_tokens)
        elif self.provider == "ollama":
            return await self._ollama_complete(system_prompt, user_prompt, max_tokens, temperature)
        return ""

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1500,
    ) -> dict:
        """Returns parsed JSON dict from LLM."""
        json_system = (
            system_prompt
            + "\n\nCRITICAL INSTRUCTION: Your ENTIRE response must be ONLY a valid JSON object. "
            "No explanation, no markdown, no code fences. Start with { and end with }."
        )
        raw = await self.complete(json_system, user_prompt, max_tokens=max_tokens, temperature=0.1)
        return self._safe_parse_json(raw)

    # ─── GROQ IMPLEMENTATION ─────────────────────────────────────────────────

    async def _groq_complete(
        self, system: str, user: str, max_tokens: int, temperature: float
    ) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            log.error("Groq error: {}", e)
            raise

    # ─── HUGGINGFACE IMPLEMENTATION ──────────────────────────────────────────

    async def _hf_complete(self, system: str, user: str, max_tokens: int) -> str:
        import httpx

        # Format as instruction for HF models
        prompt = f"<s>[INST] {system}\n\n{user} [/INST]"

        headers = {"Content-Type": "application/json"}
        if self._hf_token and self._hf_token != "hf_your_token_here":
            headers["Authorization"] = f"Bearer {self._hf_token}"

        payload = {
            "inputs": prompt,
            "parameters": {
                "max_new_tokens": max_tokens,
                "temperature": 0.3,
                "return_full_text": False,
            },
        }

        async with httpx.AsyncClient(timeout=60) as client:
            try:
                resp = await client.post(self._hf_url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()

                if isinstance(data, list) and data:
                    return data[0].get("generated_text", "").strip()
                elif isinstance(data, dict):
                    if "error" in data:
                        # Model loading — wait and retry
                        estimated = data.get("estimated_time", 20)
                        log.info("HF model loading, waiting {}s...", estimated)
                        import asyncio
                        await asyncio.sleep(min(estimated, 30))
                        raise Exception("Model loading, retry")
                return ""
            except Exception as e:
                log.error("HuggingFace error: {}", e)
                raise

    # ─── OLLAMA IMPLEMENTATION ───────────────────────────────────────────────

    async def _ollama_complete(
        self, system: str, user: str, max_tokens: int, temperature: float
    ) -> str:
        import httpx

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
            },
        }

        async with httpx.AsyncClient(timeout=120) as client:
            try:
                resp = await client.post(self._ollama_url, json=payload)
                resp.raise_for_status()
                data = resp.json()
                return data.get("message", {}).get("content", "").strip()
            except httpx.ConnectError:
                log.error(
                    "Ollama not running! Start it with: ollama serve\n"
                    "Then pull a model: ollama pull llama3.2"
                )
                raise
            except Exception as e:
                log.error("Ollama error: {}", e)
                raise

    # ─── JSON PARSER ─────────────────────────────────────────────────────────

    @staticmethod
    def _safe_parse_json(raw: str) -> dict:
        """Robustly extract JSON from LLM output."""
        if not raw:
            return {}

        # Strip markdown fences
        raw = raw.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        raw = raw.strip()

        # Try direct parse
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        # Try extracting first JSON object
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        log.warning("Could not parse JSON from LLM output: {}...", raw[:150])
        return {}


# Singleton
llm_service = FreeLLMService()