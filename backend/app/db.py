"""SQLite WAL database layer with schema from System Design Document v2.1.

All SQL queries are strictly parameterized to prevent SQL injection.
Includes automated 60-day news cleanup and compressed SQLite backup support.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .config import get_settings
from .utils import normalize_ticker_key, utc_now, utc_now_iso

_DB_LOCK = threading.RLock()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS portfolio_lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ins_code TEXT NOT NULL,
    ticker TEXT NOT NULL,
    company_name TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    buy_price_rial INTEGER NOT NULL,
    fee_paid_rial INTEGER NOT NULL DEFAULT 0,
    buy_date_utc TEXT NOT NULL,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS instruments_cache (
    ins_code TEXT PRIMARY KEY,
    isin TEXT,
    ticker TEXT NOT NULL,
    ticker_norm TEXT NOT NULL,
    company_name TEXT NOT NULL,
    market_type TEXT NOT NULL,
    sector_name TEXT,
    sector_pe REAL,
    base_volume INTEGER,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_instruments_ticker_norm ON instruments_cache(ticker_norm);

CREATE TABLE IF NOT EXISTS news_clusters (
    id TEXT PRIMARY KEY,
    ins_code TEXT,
    cluster_hash TEXT NOT NULL,
    title_fa TEXT NOT NULL,
    summary_fa TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    source_tier TEXT NOT NULL,
    impact_direction TEXT NOT NULL,
    impact_horizon TEXT NOT NULL,
    corroboration_count INTEGER NOT NULL DEFAULT 1,
    published_at_utc TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_news_ins_code ON news_clusters(ins_code);
CREATE INDEX IF NOT EXISTS idx_news_cluster_hash ON news_clusters(cluster_hash);

CREATE TABLE IF NOT EXISTS analysis_cache (
    cache_key TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    market_regime TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recommendation_ledger (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    ins_code TEXT NOT NULL,
    ticker TEXT NOT NULL,
    role TEXT NOT NULL,
    action_code TEXT NOT NULL,
    confluence_score INTEGER NOT NULL,
    price_at_rec_rial INTEGER NOT NULL,
    stop_loss_rial INTEGER,
    target_rial INTEGER,
    index_at_rec REAL,
    eval_5d_return_pct REAL,
    eval_20d_return_pct REAL,
    eval_60d_return_pct REAL,
    benchmark_20d_pct REAL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_created_at ON recommendation_ledger(created_at DESC);

CREATE TABLE IF NOT EXISTS provider_health (
    provider_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    latency_ms INTEGER,
    daily_quota_used INTEGER NOT NULL DEFAULT 0,
    last_success_utc TEXT,
    last_error TEXT
);
"""


def _resolve_db_path() -> str:
    path = Path(get_settings().db_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return str(path)
    except OSError:
        fallback = Path("./data/bourse.db").resolve()
        fallback.parent.mkdir(parents=True, exist_ok=True)
        return str(fallback)


_ACTIVE_DB_PATH: Optional[str] = None


def get_db_path() -> str:
    global _ACTIVE_DB_PATH
    if _ACTIVE_DB_PATH is None:
        _ACTIVE_DB_PATH = _resolve_db_path()
    return _ACTIVE_DB_PATH


def set_db_path_for_tests(path: str) -> None:
    global _ACTIVE_DB_PATH
    _ACTIVE_DB_PATH = path
    init_db()


@contextmanager
def db_conn() -> Iterator[sqlite3.Connection]:
    with _DB_LOCK:
        conn = sqlite3.connect(get_db_path(), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    with db_conn() as conn:
        conn.executescript(SCHEMA_SQL)


# ---------------- Portfolio Lots ----------------

def insert_portfolio_lot(
    ins_code: str,
    ticker: str,
    company_name: str,
    quantity: int,
    buy_price_rial: int,
    fee_paid_rial: int,
    notes: Optional[str] = None,
    buy_date_utc: Optional[str] = None,
) -> Dict[str, Any]:
    now_iso = utc_now_iso()
    buy_iso = buy_date_utc or now_iso
    with db_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO portfolio_lots (
                ins_code, ticker, company_name, quantity, buy_price_rial,
                fee_paid_rial, buy_date_utc, notes, is_active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (ins_code, ticker, company_name, quantity, buy_price_rial, fee_paid_rial, buy_iso, notes, now_iso),
        )
        lot_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM portfolio_lots WHERE id = ?", (lot_id,)).fetchone()
        return dict(row)


def list_active_lots(ins_code: Optional[str] = None) -> List[Dict[str, Any]]:
    with db_conn() as conn:
        if ins_code:
            rows = conn.execute(
                "SELECT * FROM portfolio_lots WHERE is_active = 1 AND ins_code = ? ORDER BY buy_date_utc DESC",
                (ins_code,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM portfolio_lots WHERE is_active = 1 ORDER BY buy_date_utc DESC"
            ).fetchall()
        return [dict(r) for r in rows]


def soft_delete_lot(lot_id: int) -> bool:
    with db_conn() as conn:
        cur = conn.execute(
            "UPDATE portfolio_lots SET is_active = 0 WHERE id = ? AND is_active = 1",
            (lot_id,),
        )
        return cur.rowcount > 0


# ---------------- Instruments Cache ----------------

def upsert_instruments(items: List[Dict[str, Any]]) -> None:
    if not items:
        return
    now_iso = utc_now_iso()
    with db_conn() as conn:
        conn.executemany(
            """
            INSERT INTO instruments_cache (
                ins_code, isin, ticker, ticker_norm, company_name,
                market_type, sector_name, sector_pe, base_volume, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ins_code) DO UPDATE SET
                isin = COALESCE(excluded.isin, instruments_cache.isin),
                ticker = excluded.ticker,
                ticker_norm = excluded.ticker_norm,
                company_name = excluded.company_name,
                market_type = excluded.market_type,
                sector_name = COALESCE(excluded.sector_name, instruments_cache.sector_name),
                sector_pe = COALESCE(excluded.sector_pe, instruments_cache.sector_pe),
                base_volume = COALESCE(excluded.base_volume, instruments_cache.base_volume),
                updated_at = excluded.updated_at
            """,
            [
                (
                    str(it["ins_code"]),
                    it.get("isin"),
                    str(it["ticker"]),
                    normalize_ticker_key(str(it["ticker"])),
                    str(it.get("company_name") or it["ticker"]),
                    str(it.get("market_type") or "BOURSE"),
                    it.get("sector_name"),
                    it.get("sector_pe"),
                    it.get("base_volume"),
                    now_iso,
                )
                for it in items
                if it.get("ins_code") and it.get("ticker")
            ],
        )


def search_instruments_db(query: str, limit: int = 25) -> List[Dict[str, Any]]:
    norm = normalize_ticker_key(query)
    with db_conn() as conn:
        if not norm:
            rows = conn.execute(
                "SELECT * FROM instruments_cache ORDER BY ticker ASC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            like_pattern = f"%{norm}%"
            rows = conn.execute(
                """
                SELECT * FROM instruments_cache
                WHERE ticker_norm LIKE ? OR company_name LIKE ? OR sector_name LIKE ?
                ORDER BY
                    CASE WHEN ticker_norm = ? THEN 0
                         WHEN ticker_norm LIKE ? THEN 1
                         ELSE 2 END,
                    ticker ASC
                LIMIT ?
                """,
                (like_pattern, f"%{query.strip()}%", f"%{query.strip()}%", norm, f"{norm}%", limit),
            ).fetchall()
        return [dict(r) for r in rows]


def get_instrument_db(ins_code: str) -> Optional[Dict[str, Any]]:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM instruments_cache WHERE ins_code = ?",
            (ins_code,),
        ).fetchone()
        return dict(row) if row else None


# ---------------- Analysis Cache ----------------

def get_cached_analysis(cache_key: str) -> Optional[Dict[str, Any]]:
    now_iso = utc_now_iso()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT payload_json, expires_at FROM analysis_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row or row["expires_at"] <= now_iso:
            return None
        try:
            return json.loads(row["payload_json"])
        except json.JSONDecodeError:
            return None


def set_cached_analysis(
    cache_key: str,
    payload: Dict[str, Any],
    market_regime: str,
    ttl_seconds: int,
) -> None:
    now = utc_now()
    expires = now + timedelta(seconds=ttl_seconds)
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO analysis_cache (cache_key, payload_json, market_regime, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                market_regime = excluded.market_regime,
                created_at = excluded.created_at,
                expires_at = excluded.expires_at
            """,
            (
                cache_key,
                json.dumps(payload, ensure_ascii=False),
                market_regime,
                now.isoformat().replace("+00:00", "Z"),
                expires.isoformat().replace("+00:00", "Z"),
            ),
        )


# ---------------- News Clusters ----------------

def save_news_cluster(cluster: Dict[str, Any]) -> None:
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO news_clusters (
                id, ins_code, cluster_hash, title_fa, summary_fa, source_name,
                source_url, source_tier, impact_direction, impact_horizon,
                corroboration_count, published_at_utc, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                source_tier = excluded.source_tier,
                corroboration_count = MAX(news_clusters.corroboration_count, excluded.corroboration_count)
            """,
            (
                cluster["id"],
                cluster.get("ins_code"),
                cluster["cluster_hash"],
                cluster["title_fa"],
                cluster.get("summary_fa", cluster["title_fa"]),
                cluster.get("source_name", "RSS"),
                cluster.get("source_url", "https://codal.ir"),
                cluster["source_tier"],
                cluster["impact_direction"],
                cluster.get("impact_horizon", "SHORT_TERM"),
                int(cluster.get("corroboration_count", 1)),
                cluster.get("published_at_utc", utc_now_iso()),
                utc_now_iso(),
            ),
        )


def purge_old_news_and_cache(retention_days: int = 60) -> int:
    cutoff = (utc_now() - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    now_iso = utc_now_iso()
    with db_conn() as conn:
        cur1 = conn.execute("DELETE FROM news_clusters WHERE created_at < ?", (cutoff,))
        conn.execute("DELETE FROM analysis_cache WHERE expires_at < ?", (now_iso,))
        return cur1.rowcount


# ---------------- Recommendation Ledger ----------------

def insert_ledger_entry(entry: Dict[str, Any]) -> None:
    with db_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO recommendation_ledger (
                id, source_type, ins_code, ticker, role, action_code,
                confluence_score, price_at_rec_rial, stop_loss_rial,
                target_rial, index_at_rec, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry["id"],
                entry["source_type"],
                entry["ins_code"],
                entry["ticker"],
                entry["role"],
                entry["action_code"],
                int(entry["confluence_score"]),
                int(entry["price_at_rec_rial"]),
                entry.get("stop_loss_rial"),
                entry.get("target_rial"),
                entry.get("index_at_rec"),
                entry.get("created_at", utc_now_iso()),
            ),
        )


def list_ledger_entries(limit: int = 60) -> List[Dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM recommendation_ledger ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def update_ledger_eval(
    entry_id: str,
    eval_5d: Optional[float] = None,
    eval_20d: Optional[float] = None,
    eval_60d: Optional[float] = None,
    benchmark_20d: Optional[float] = None,
) -> None:
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE recommendation_ledger SET
                eval_5d_return_pct = COALESCE(?, eval_5d_return_pct),
                eval_20d_return_pct = COALESCE(?, eval_20d_return_pct),
                eval_60d_return_pct = COALESCE(?, eval_60d_return_pct),
                benchmark_20d_pct = COALESCE(?, benchmark_20d_pct)
            WHERE id = ?
            """,
            (eval_5d, eval_20d, eval_60d, benchmark_20d, entry_id),
        )


# ---------------- Provider Health ----------------

def record_provider_health(
    provider_id: str,
    status: str,
    latency_ms: Optional[int] = None,
    increment_quota: int = 0,
    error: Optional[str] = None,
) -> None:
    now_iso = utc_now_iso()
    with db_conn() as conn:
        existing = conn.execute(
            "SELECT daily_quota_used, last_success_utc FROM provider_health WHERE provider_id = ?",
            (provider_id,),
        ).fetchone()
        quota = (existing["daily_quota_used"] if existing else 0) + increment_quota
        last_ok = now_iso if status in ("CONNECTED", "DELAYED") else (existing["last_success_utc"] if existing else None)
        conn.execute(
            """
            INSERT INTO provider_health (
                provider_id, status, latency_ms, daily_quota_used, last_success_utc, last_error
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider_id) DO UPDATE SET
                status = excluded.status,
                latency_ms = excluded.latency_ms,
                daily_quota_used = excluded.daily_quota_used,
                last_success_utc = excluded.last_success_utc,
                last_error = excluded.last_error
            """,
            (provider_id, status, latency_ms, quota, last_ok, error),
        )


def list_provider_health() -> List[Dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM provider_health ORDER BY provider_id ASC").fetchall()
        return [dict(r) for r in rows]


def get_disk_free_gb() -> float:
    target = Path(get_db_path()).parent
    try:
        usage = shutil.disk_usage(str(target))
        return round(usage.free / (1024 ** 3), 2)
    except OSError:
        return 0.0


def create_compressed_backup() -> str:
    """Create a consistent SQLite WAL snapshot compressed with gzip."""
    src_path = get_db_path()
    stamp = utc_now().strftime("%Y%m%d_%H%M%S")
    tmp_dir = Path(tempfile.gettempdir())
    snapshot_path = tmp_dir / f"bourse_snapshot_{stamp}.db"
    gz_path = tmp_dir / f"bourse_backup_{stamp}.db.gz"
    with _DB_LOCK:
        src = sqlite3.connect(src_path, timeout=15.0)
        dst = sqlite3.connect(str(snapshot_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    with open(snapshot_path, "rb") as f_in, gzip.open(gz_path, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    try:
        os.remove(snapshot_path)
    except OSError:
        pass
    return str(gz_path)
