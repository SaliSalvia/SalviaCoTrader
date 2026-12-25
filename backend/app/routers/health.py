"""System health & provider telemetry endpoint."""
from __future__ import annotations

from fastapi import APIRouter

from ..config import get_settings
from ..db import (
    get_db_file_size_mb,
    get_dir_size_mb,
    get_disk_free_gb,
    list_active_lots,
    list_local_backups,
    list_provider_health,
)
from ..schemas import HealthProviderDto, StopLossHealthDto, SystemHealthDto
from ..utils import utc_now_iso

router = APIRouter(tags=["system"])

_DEFAULT_PROVIDERS = ("tsetmc", "brsapi", "codal", "commodities", "news_search", "ai_engine")
_VALID_STATUSES = {"CONNECTED", "DELAYED", "RATE_LIMITED", "FAILED"}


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


@router.get("/system/health", response_model=SystemHealthDto)
async def get_system_health() -> SystemHealthDto:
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

    # Phase 3 disk report (Runflare 2.9 GB budget): db + rotated backups footprint
    settings = get_settings()
    backups = list_local_backups(settings.backup_dir)
    return SystemHealthDto(
        status="ok",
        disk_free_gb=get_disk_free_gb(),
        db_size_mb=get_db_file_size_mb(),
        backups_size_mb=get_dir_size_mb(settings.backup_dir),
        local_backup_files=[str(b["name"]) for b in backups],
        providers=providers,
        stop_loss=_stop_loss_health(),
        checked_at_utc=utc_now_iso(),
    )
