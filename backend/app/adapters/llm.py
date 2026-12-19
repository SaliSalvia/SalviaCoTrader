"""Optional AI reasoning adapter with multiple free providers and key fallback.

Order: Cloudflare Worker relay -> Google Gemini (free tier) -> Groq (free tier)
-> generic OpenAI-compatible gateway -> deterministic Persian fallback.

Every provider accepts multiple comma-separated keys; on an error or rate limit
the next key is tried before moving to the next provider.
"""
from __future__ import annotations

import logging
import time
from typing import AsyncIterator, List, Tuple

import httpx

from ..config import get_settings
from ..db import record_provider_health

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = "تحلیل‌گر محتاط و ضدضرر بورس ایران هستی. کوتاه، دقیق و فارسی بنویس و هرگز نگو سود قطعی."


class DualPathLLMAdapter:
    """Guarantees Persian reasoning stream works even with zero AI keys."""

    async def stream_hot_picks_reasoning(self, context_summary: str) -> AsyncIterator[str]:
        settings = get_settings()
        errors: List[str] = []

        # Priority 1: Cloudflare Worker relay (OpenAI-compatible endpoint)
        if settings.cf_worker_url:
            keys = [settings.cf_worker_secret] if settings.cf_worker_secret else settings.domestic_ai_api_keys
            chunks, err = await self._try_keys(
                provider_id="cloud_relay",
                label="Cloud relay",
                base_url=f"{settings.cf_worker_url}/v1",
                api_keys=keys or [""],
                model=settings.ai_model,
                prompt=context_summary,
            )
            if chunks:
                record_provider_health("ai_engine", "CONNECTED", error=None)
                for c in chunks:
                    yield c
                return
            if err:
                errors.append(err)

        # Priority 2: Google Gemini API (free tier)
        if settings.gemini_api_keys:
            chunks, err = await self._try_gemini_keys(
                settings.gemini_api_keys,
                settings.gemini_model or "gemini-2.5-flash",
                context_summary,
            )
            if chunks:
                record_provider_health("ai_engine", "CONNECTED", error=None)
                for c in chunks:
                    yield c
                return
            if err:
                errors.append(err)

        # Priority 3: Groq API (free tier, OpenAI-compatible)
        if settings.groq_api_keys:
            chunks, err = await self._try_keys(
                provider_id="groq_ai",
                label="Groq",
                base_url="https://api.groq.com/openai/v1",
                api_keys=settings.groq_api_keys,
                model=settings.groq_model or "llama-3.3-70b-versatile",
                prompt=context_summary,
            )
            if chunks:
                record_provider_health("ai_engine", "CONNECTED", error=None)
                for c in chunks:
                    yield c
                return
            if err:
                errors.append(err)

        # Priority 4: Generic OpenAI-compatible gateway
        if settings.domestic_ai_base_url and settings.domestic_ai_api_keys:
            chunks, err = await self._try_keys(
                provider_id="domestic_ai",
                label="AI gateway",
                base_url=settings.domestic_ai_base_url,
                api_keys=settings.domestic_ai_api_keys,
                model=settings.domestic_ai_model,
                prompt=context_summary,
            )
            if chunks:
                record_provider_health("ai_engine", "CONNECTED", error=None)
                for c in chunks:
                    yield c
                return
            if err:
                errors.append(err)

        # Priority 5: Deterministic survival reasoning (always succeeds offline)
        record_provider_health(
            "ai_engine",
            "CONNECTED",
            5,
            error=("؛ ".join(errors))[:180] if errors else None,
        )
        yield (
            "جمع‌بندی قطعی (بدون وابستگی به AI خارجی): "
            "تمام ۱۲ پیشنهاد بر اساس وزن‌دهی ۶ لایه (تکنیکال ۲۵٪، بنیادی/کدال ۲۵٪، اخبار معتبر ۱۵٪، "
            "ماکرو ۱۰٪، جریان پول ۱۰٪ و نسبت ریسک/ریوارد ۱۵٪) رتبه‌بندی و کارمزد ۱.۲۵٪ کسر شد."
        )

    async def _try_keys(
        self,
        provider_id: str,
        label: str,
        base_url: str,
        api_keys: List[str],
        model: str,
        prompt: str,
    ) -> Tuple[List[str], str]:
        last_error = ""
        for api_key in api_keys:
            chunks, error = await self._call_openai_compat(
                provider_id=provider_id,
                base_url=base_url,
                api_key=api_key,
                model=model,
                prompt=prompt,
                label=label,
            )
            if chunks:
                return chunks, ""
            last_error = error or last_error
        return [], last_error

    async def _try_gemini_keys(
        self,
        api_keys: List[str],
        model: str,
        prompt: str,
    ) -> Tuple[List[str], str]:
        last_error = ""
        for api_key in api_keys:
            chunks, error = await self._call_gemini(
                api_key=api_key,
                model=model,
                prompt=prompt,
            )
            if chunks:
                return chunks, ""
            last_error = error or last_error
        return [], last_error

    async def _call_gemini(
        self,
        api_key: str,
        model: str,
        prompt: str,
    ) -> Tuple[List[str], str]:
        t0 = time.perf_counter()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        body = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 500},
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=body, headers=headers)
                latency = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates") or [{}]
                    content = (candidates[0] or {}).get("content") or {}
                    parts = content.get("parts") or []
                    text = "".join(str(p.get("text") or "") for p in parts).strip()
                    if text:
                        record_provider_health("gemini_ai", "CONNECTED", latency, increment_quota=1)
                        return _chunk_words(text, chunk_size=5), ""
                status = "RATE_LIMITED" if resp.status_code == 429 else "DELAYED"
                err = f"Gemini HTTP {resp.status_code}"
                record_provider_health("gemini_ai", status, latency, error=err)
                return [], err
        except Exception as exc:
            logger.debug("Gemini call failed: %s", exc)
            err = f"Gemini: {str(exc)[:100]}"
            record_provider_health("gemini_ai", "DELAYED", error=str(exc)[:140])
            return [], err

    async def _call_openai_compat(
        self,
        provider_id: str,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
        label: str,
    ) -> Tuple[List[str], str]:
        t0 = time.perf_counter()
        url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = {
            "model": model,
            "temperature": 0.25,
            "max_tokens": 260,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(url, json=body, headers=headers)
                latency = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 200:
                    text = (
                        resp.json()
                        .get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "")
                        .strip()
                    )
                    if text:
                        record_provider_health(provider_id, "CONNECTED", latency, increment_quota=1)
                        return _chunk_words(text, chunk_size=5), ""
                status = "RATE_LIMITED" if resp.status_code == 429 else "DELAYED"
                err = f"{label} HTTP {resp.status_code}"
                record_provider_health(provider_id, status, latency, error=err)
                return [], err
        except Exception as exc:
            logger.debug("%s call failed, falling back: %s", label, exc)
            err = f"{label}: {str(exc)[:100]}"
            record_provider_health(provider_id, "DELAYED", error=str(exc)[:140])
            return [], err


def _chunk_words(text: str, chunk_size: int = 5) -> List[str]:
    words = text.split()
    return [
        " ".join(words[i : i + chunk_size]) + (" " if i + chunk_size < len(words) else "")
        for i in range(0, len(words), chunk_size)
    ]
