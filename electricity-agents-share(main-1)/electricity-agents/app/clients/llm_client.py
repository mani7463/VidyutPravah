"""Optional LLM client for executive narrative synthesis.

Zero external LLM SDKs required; defaults to LLM_PROVIDER=none so all agents run
deterministically with structured outputs and ML predictions even without API keys.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class LLMClient:
    """Thin async REST client supporting Ollama (Qwen 2.5), OpenAI-compatible, Gemini, and Anthropic."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def is_enabled(self) -> bool:
        if self.settings.llm_provider == "ollama":
            return True
        return self.settings.llm_provider != "none" and bool(self.settings.llm_api_key.strip())

    async def summarize_run(self, structured_context: dict[str, Any]) -> str | None:
        """Generate a concise operator summary from structured agent findings, or return None."""
        if not self.is_enabled:
            return None

        system_prompt = (
            "You are a power distribution grid operations copilot. "
            "Summarize the multi-agent findings, ML risk scores, detected conflicts, "
            "and pending human approvals in 3 concise, factual sentences. "
            "Never invent asset IDs or numbers not present in the JSON. "
            "Never recommend automatic switching or accuse consumers of theft."
        )
        user_prompt = f"Structured run output:\n{structured_context}"

        try:
            provider = self.settings.llm_provider
            if provider == "ollama":
                return await self._call_ollama(system_prompt, user_prompt)
            if provider == "openai":
                return await self._call_openai(system_prompt, user_prompt)
            if provider == "gemini":
                return await self._call_gemini(system_prompt, user_prompt)
            if provider == "anthropic":
                return await self._call_anthropic(system_prompt, user_prompt)
        except Exception as exc:
            logger.warning("LLM summary failed (%s); using deterministic summary.", exc)
        return None

    async def _call_ollama(self, system_prompt: str, user_prompt: str) -> str | None:
        base_url = (self.settings.llm_base_url or "http://127.0.0.1:11434").rstrip("/")
        model = self.settings.llm_model or "qwen2.5:7b"
        body = {
            "model": model,
            "stream": False,
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(f"{base_url}/api/chat", json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["message"]["content"].strip()

    async def _call_openai(self, system_prompt: str, user_prompt: str) -> str | None:
        base_url = (self.settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        model = self.settings.llm_model or "gpt-4o-mini"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()

    async def _call_gemini(self, system_prompt: str, user_prompt: str) -> str | None:
        model = self.settings.llm_model or "gemini-2.0-flash"
        base_url = (
            self.settings.llm_base_url or "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/")
        url = f"{base_url}/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(url, params={"key": self.settings.llm_api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> str | None:
        base_url = (self.settings.llm_base_url or "https://api.anthropic.com/v1").rstrip("/")
        model = self.settings.llm_model or "claude-3-5-sonnet-latest"
        headers = {
            "x-api-key": self.settings.llm_api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        body = {
            "model": model,
            "max_tokens": 300,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(f"{base_url}/messages", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["content"][0]["text"].strip()
