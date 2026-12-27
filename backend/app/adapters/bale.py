"""Bale Messenger Bot (tapi.bale.ai) adapter for stop-loss alerts and nightly SQLite backups."""
from __future__ import annotations

import logging
import os
from typing import Optional

import httpx

from ..config import get_settings
from ..utils import sanitize_error_text

logger = logging.getLogger(__name__)


class BaleAdapter:
    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        self._client = client

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.bale_bot_token and settings.bale_chat_id)

    async def send_message(self, text: str) -> bool:
        if not self.is_configured():
            return False
        settings = get_settings()
        url = f"https://tapi.bale.ai/bot{settings.bale_bot_token}/sendMessage"
        try:
            if self._client is not None:
                resp = await self._client.post(
                    url,
                    json={"chat_id": settings.bale_chat_id, "text": text},
                    timeout=10.0,
                )
            else:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        url,
                        json={"chat_id": settings.bale_chat_id, "text": text},
                    )
            return resp.status_code == 200
        except Exception as exc:
            logger.warning("Bale alert failed: %s", sanitize_error_text(exc, 160))
            return False

    async def send_backup_file(self, gz_path: str, caption: str) -> bool:
        if not self.is_configured() or not os.path.exists(gz_path):
            return False
        settings = get_settings()
        url = f"https://tapi.bale.ai/bot{settings.bale_bot_token}/sendDocument"
        try:
            with open(gz_path, "rb") as f:
                payload = {"chat_id": settings.bale_chat_id, "caption": caption}
                files = {"document": (os.path.basename(gz_path), f, "application/gzip")}
                if self._client is not None:
                    resp = await self._client.post(url, data=payload, files=files, timeout=30.0)
                else:
                    async with httpx.AsyncClient(timeout=30.0) as client:
                        resp = await client.post(url, data=payload, files=files)
                return resp.status_code == 200
        except Exception as exc:
            logger.warning("Bale backup upload failed: %s", sanitize_error_text(exc, 160))
            return False
