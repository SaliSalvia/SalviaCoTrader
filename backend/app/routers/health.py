"""System health & provider telemetry endpoint.

Public callers (no Authorization header) get only liveness fields: status,
version, disk free space, process start time and the check timestamp. Detailed
telemetry (storage report, provider errors, stop-loss lot ids) needs a valid
Bearer token. When an Authorization header is sent with a wrong token the
endpoint answers 401 so the app can show the real token-mismatch error.
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, HTTPException, Request

from ..config import get_settings
from ..db import get_disk_free_gb, get_storage_report, list_active_lots, list_provider_health
from ..schemas import HealthProviderDto, StopLossHealthDto, SystemHealthDto
from ..utils import utc_now_iso

router = APIRouter(tags=["system"])

_DEFAULT_PROVIDERS = ("tsetmc", "brsapi", "codal", "commodities", "news_search", "ai_engine")
_VALID_STATUSES = {"CONNECTED", "DELAYED", "RATE_LIMITED", "FAILED"}
# Captured once when this process loads the module. The post-deploy workflow waits for
# this value to change before running the smoke test, so it never tests the old process.
_PROCESS_STARTED_AT_UTC = utc_now_iso()

_PUBLIC_DETAIL_NOTE = "جزئیات سلامت سرویس‌ها فقط با توکن معتبر سرور نمایش داده می‌شود."


def _stop_loss_health() -> StopLossHealthDto:
    lots = list_active_lots()
    uncovered_ids = [int(lot["id"]) for lot in lots if lot.get("stop_loss_rial") is None]
    covered = len(lots) - len(uncovered_ids)
    if not lots:
        message = "هنوز لات فعالی ثبت نشده است."
    elif uncovered_ids:
        message = f"{len(uncovered_ids)} لات فعال بدون حد ضرر است (stop_loss_rial ثبت نشده)."
    else:
        message = "همه لات‌های فعال حد ضرر ذخیره‌شده دارند."
    return StopLossHealthDto(
        active_lots=len(lots),
        covered_lots=covered,
        uncovered_lots=len(uncovered_ids),
        uncovered_lot_ids=uncovered_ids,
        message_fa=message,
    )


def _public_health(settings) -> SystemHealthDto:
    return SystemHealthDto(
        status="ok",
        disk_free_gb=get_disk_free_gb(),
        version=settings.app_version,
        detail_visible=False,
        stop_loss=StopLossHealthDto(message_fa=_PUBLIC_DETAIL_NOTE),
        process_started_at_utc=_PROCESS_STARTED_AT_UTC,
        checked_at_utc=utc_now_iso(),
    )


@router.get("/system/health", response_model=SystemHealthDto)
async def get_system_health(request: Request) -> SystemHealthDto:
    settings = get_settings()
    expected_token = settings.api_access_token or ""
    auth_header = request.headers.get("authorization")

    if auth_header is not None:
        token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
        if expected_token and (not token or not hmac.compare_digest(token, expected_token)):
            raise HTTPException(status_code=401, detail="Unauthorized")
        # Dev mode without a configured token is fully open; any header is accepted there.
    elif expected_token:
        # Anonymous liveness probe: never expose storage, provider errors or lot ids.
        return _public_health(settings)

    rows = list_provider_health()
    by_id = {row["provider_id"]: row for row in rows}

    providers = []
    for pid in _DEFAULT_PROVIDERS:
        row = by_id.pop(pid, None)
        if row:
            status = row.get("status") if row.get("status") in _VALID_STATUSES else "DELAYED"
            providers.append(
                HealthProviderDto(
                    provider_id=pid,
                    status=status,
                    latency_ms=row.get("latency_ms"),
                    daily_quota_used=int(row.get("daily_quota_used") or 0),
                    last_error=row.get("last_error"),
                )
            )
        else:
            providers.append(
                HealthProviderDto(
                    provider_id=pid,
                    status="DELAYED",
                    latency_ms=None,
                    daily_quota_used=0,
                    last_error=None,
                )
            )

    # Include any additional recorded providers (e.g., gemini_worker, domestic_ai)
    for pid, row in sorted(by_id.items()):
        status = row.get("status") if row.get("status") in _VALID_STATUSES else "DELAYED"
        providers.append(
            HealthProviderDto(
                provider_id=pid,
                status=status,
                latency_ms=row.get("latency_ms"),
                daily_quota_used=int(row.get("daily_quota_used") or 0),
                last_error=row.get("last_error"),
            )
        )

    return SystemHealthDto(
        status="ok",
        disk_free_gb=get_disk_free_gb(),
        storage=get_storage_report(),
        providers=providers,
        stop_loss=_stop_loss_health(),
        version=settings.app_version,
        detail_visible=True,
        process_started_at_utc=_PROCESS_STARTED_AT_UTC,
        checked_at_utc=utc_now_iso(),
    )
