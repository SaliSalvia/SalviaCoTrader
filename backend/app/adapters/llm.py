"""Dual-Path AI Adapter — Phase 2: LLM is an EXPLAINER ONLY (step 4.7).

Hard guarantees:
  - The LLM receives a structured JSON payload and may only produce Persian explanatory
    text. It never returns or changes `action`, targets, stops or any number.
  - Numeric validation: every number in the LLM output must already exist in the input
    payload (digits are compared after normalizing Persian/Arabic digits and trailing
    zeros). If one number is new, the WHOLE LLM output is rejected and the deterministic
    Persian template is streamed instead.
  - With no API keys (or on any provider error) the deterministic template is used.
    No error path can change a number or an action because the final DTO is already
    built before this module is called.
"""
from __future__ import annotations

import json
import logging
import re
import time
from decimal import Decimal, InvalidOperation
from typing import Any, AsyncIterator, List, Optional

import httpx

from ..config import get_settings
from ..db import record_provider_health
from ..utils import normalize_persian, sanitize_error_text

logger = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_EXPLAIN_SYSTEM_FA = (
    "تو فقط توضیح‌دهنده فارسی داده ساختاریافته بورس هستی. حق تغییر action، هدف، حد ضرر یا هیچ عددی را نداری. "
    "هیچ عدد جدیدی نساز؛ هر عدد در متن باید عیناً در JSON ورودی آمده باشد. "
    "کوتاه، دقیق و بدون ادعای سود قطعی بنویس."
)


def _canon_number(token: str) -> str:
    try:
        return format(Decimal(token).normalize(), "f")
    except (InvalidOperation, ValueError):
        return token


def extract_numbers(text: str) -> set[str]:
    """Canonical set of numeric tokens in `text` (Persian digits normalized)."""
    normalized = normalize_persian(str(text or ""))
    return {_canon_number(m) for m in _NUMBER_RE.findall(normalized)}


def collect_numbers(payload: Any) -> set[str]:
    """Every numeric token present in the structured payload (values and strings)."""
    out: set[str] = set()
    if isinstance(payload, dict):
        for key, value in payload.items():
            out |= extract_numbers(str(key))
            out |= collect_numbers(value)
    elif isinstance(payload, (list, tuple, set)):
        for item in payload:
            out |= collect_numbers(item)
    elif isinstance(payload, bool) or payload is None:
        return out
    elif isinstance(payload, (int, float)):
        out |= extract_numbers(repr(payload))
    elif isinstance(payload, str):
        out |= extract_numbers(payload)
    return out


def validate_explanation_numbers(text: str, payload: Any) -> bool:
    """True only when every number in `text` appears verbatim in `payload`."""
    if not text or not text.strip():
        return False
    allowed = collect_numbers(payload)
    return extract_numbers(text).issubset(allowed)


def build_deterministic_explanation(payload: dict) -> str:
    """Fixed Persian explanation built only from the payload (used without/with bad LLM)."""
    regime = payload.get("regime") or {}
    picks = payload.get("picks") or []
    picks_count = int(payload.get("picks_count", len(picks)))
    blocked_count = int(payload.get("blocked_count") or 0)

    lines: List[str] = []
    title = str(regime.get("title_fa") or "وضعیت بازار").strip()
    lines.append(f"جمع‌بندی قطعی (بدون AI): {title}.")
    summary = str(regime.get("summary_fa") or "").strip()
    if summary:
        lines.append(summary)

    if picks_count == 0:
        lines.append("تعداد کاندیدای خرید: 0. پیش‌فرض سیستم صبر است؛ لیست به‌زور پر نمی‌شود.")
    else:
        lines.append(f"تعداد کاندیدای خرید: {picks_count}.")
        for idx, pick in enumerate(picks[:6], start=1):
            lines.append(
                f"{idx}) {pick.get('ticker', '')} ({pick.get('horizon', '')}) — امتیاز {pick.get('score', 0)}، "
                f"محدوده ورود {pick.get('entry_low_rial', 0)} تا {pick.get('entry_high_rial', 0)} ریال، "
                f"حد ضرر {pick.get('stop_loss_rial', 0)} ریال، هدف {pick.get('target_rial', 0)} ریال، "
                f"ریسک به ریوارد پس از کارمزد {pick.get('rr_after_fees', 0)}."
            )
            reasons = pick.get("reasons") or []
            if reasons:
                lines.append("دلیل: " + "؛ ".join(str(r) for r in reasons[:3]))
    if blocked_count > 0:
        lines.append(f"تعداد کاندیداهای ردشده با ثبت دلیل: {blocked_count}.")
    lines.append("این خروجی آزمایشی است؛ صبر و رعایت حد ضرر پیش‌فرض سیستم است.")
    return "\n".join(line for line in lines if line)


def _chunk_text(text: str, chunk_size: int = 6) -> List[str]:
    words = text.split()
    return [
        " ".join(words[i : i + chunk_size]) + (" " if i + chunk_size < len(words) else "")
        for i in range(0, len(words), chunk_size)
    ]


class DualPathLLMAdapter:
    """Explains a structured payload in Persian; never allowed to change any number/action."""

    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        self._client = client

    async def _generate(self, prompt: str) -> str:
        """Try configured providers; return the raw text or '' on any failure."""
        settings = get_settings()
        if settings.cf_worker_url and settings.gemini_api_key:
            text = await self._call_gemini_text(
                base_url=f"{settings.cf_worker_url}/gemini",
                api_key=settings.gemini_api_key,
                prompt=prompt,
                extra_headers={"X-Worker-Secret": settings.cf_worker_secret} if settings.cf_worker_secret else {},
            )
            if text:
                return text
        elif settings.gemini_api_key:
            text = await self._call_gemini_text(
                base_url="https://generativelanguage.googleapis.com",
                api_key=settings.gemini_api_key,
                prompt=prompt,
                extra_headers={},
            )
            if text:
                return text
        if settings.domestic_ai_base_url and settings.domestic_ai_api_key:
            text = await self._call_openai_text(
                base_url=settings.domestic_ai_base_url,
                api_key=settings.domestic_ai_api_key,
                model=settings.domestic_ai_model,
                prompt=prompt,
            )
            if text:
                return text
        return ""

    async def explain_stream(self, payload: dict) -> AsyncIterator[str]:
        """Stream Persian explanation text; falls back to the deterministic template."""
        prompt = (
            "داده ساختاریافته زیر را فقط به صورت توضیح فارسی کوتاه بازگو کن. "
            "هیچ عدد جدیدی نساز و هیچ action یا عددی را تغییر نده.\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        raw = ""
        try:
            raw = await self._generate(prompt)
        except Exception as exc:
            logger.debug("LLM explanation failed, using template: %s", exc)

        if raw and validate_explanation_numbers(raw, payload):
            record_provider_health("ai_engine", "CONNECTED", 10, error=None)
            for chunk in _chunk_text(raw):
                yield chunk
            return

        if raw:
            # Rejected: at least one number was not in the input payload.
            record_provider_health("ai_engine", "DELAYED", error="numeric_validation_failed")
        else:
            # No LLM answered: the deterministic Persian template is used, so the AI
            # engine is NOT reported as CONNECTED (honest health telemetry).
            record_provider_health("ai_engine", "DELAYED", error="deterministic_fallback")
        for chunk in _chunk_text(build_deterministic_explanation(payload)):
            yield chunk

    async def _call_gemini_text(
        self,
        base_url: str,
        api_key: str,
        prompt: str,
        extra_headers: dict,
    ) -> str:
        settings = get_settings()
        t0 = time.perf_counter()
        url = f"{base_url}/v1beta/models/{settings.gemini_model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": _EXPLAIN_SYSTEM_FA}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 320},
        }
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json", **extra_headers}
        try:
            if self._client is not None:
                resp = await self._client.post(url, json=body, headers=headers, timeout=12.0)
            else:
                async with httpx.AsyncClient(timeout=12.0) as client:
                    resp = await client.post(url, json=body, headers=headers)
            latency = int((time.perf_counter() - t0) * 1000)
            if resp.status_code == 200:
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text:
                    return text
            record_provider_health("ai_engine", "DELAYED", latency, error=f"Gemini HTTP {resp.status_code}")
        except Exception as exc:
            safe_error = sanitize_error_text(exc, 140)
            logger.debug("Gemini call failed, falling back: %s", safe_error)
            record_provider_health("ai_engine", "DELAYED", error=safe_error)
        return ""

    async def _call_openai_text(
        self,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
    ) -> str:
        t0 = time.perf_counter()
        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        body = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": 320,
            "messages": [
                {"role": "system", "content": _EXPLAIN_SYSTEM_FA},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            if self._client is not None:
                resp = await self._client.post(url, json=body, headers=headers, timeout=12.0)
            else:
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
                    return text
            record_provider_health("ai_engine", "DELAYED", latency, error=f"Domestic AI HTTP {resp.status_code}")
        except Exception as exc:
            safe_error = sanitize_error_text(exc, 140)
            logger.debug("Domestic AI fallback failed: %s", safe_error)
            record_provider_health("ai_engine", "DELAYED", error=safe_error)
        return ""
