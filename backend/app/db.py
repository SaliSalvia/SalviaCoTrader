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
from .utils import normalize_ticker_key, sanitize_error_text, utc_now, utc_now_iso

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
    stop_loss_rial INTEGER,
    high_water_mark_rial INTEGER,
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
    created_at TEXT NOT NULL,
    horizon TEXT,
    engine_version TEXT,
    target_hit INTEGER,
    stop_hit INTEGER,
    target_hit_date INTEGER,
    stop_hit_date INTEGER,
    evaluated_at TEXT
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

CREATE TABLE IF NOT EXISTS market_history (
    ins_code TEXT NOT NULL,
    d_even INTEGER NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    adjusted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ins_code, d_even)
);

CREATE TABLE IF NOT EXISTS backfill_progress (
    ins_code TEXT PRIMARY KEY,
    last_date_int INTEGER,
    bars_upserted INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flow_history (
    ins_code TEXT NOT NULL,
    d_even INTEGER NOT NULL,
    net_flow_billion_toman REAL,
    buyer_power_ratio REAL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (ins_code, d_even)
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
        _run_idempotent_migrations(conn)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def _run_idempotent_migrations(conn: sqlite3.Connection) -> None:
    """Add columns introduced in later releases to existing databases (safe to re-run)."""
    _ensure_column(conn, "portfolio_lots", "stop_loss_rial", "INTEGER")
    _ensure_column(conn, "portfolio_lots", "high_water_mark_rial", "INTEGER")
    # Phase 3 ledger columns (idempotent; existing rows keep NULL until re-evaluated)
    _ensure_column(conn, "recommendation_ledger", "horizon", "TEXT")
    _ensure_column(conn, "recommendation_ledger", "engine_version", "TEXT")
    _ensure_column(conn, "recommendation_ledger", "target_hit", "INTEGER")
    _ensure_column(conn, "recommendation_ledger", "stop_hit", "INTEGER")
    _ensure_column(conn, "recommendation_ledger", "target_hit_date", "INTEGER")
    _ensure_column(conn, "recommendation_ledger", "stop_hit_date", "INTEGER")
    _ensure_column(conn, "recommendation_ledger", "evaluated_at", "TEXT")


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
    stop_loss_rial: Optional[int] = None,
) -> Dict[str, Any]:
    now_iso = utc_now_iso()
    buy_iso = buy_date_utc or now_iso
    with db_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO portfolio_lots (
                ins_code, ticker, company_name, quantity, buy_price_rial,
                fee_paid_rial, buy_date_utc, notes, is_active, stop_loss_rial, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                ins_code,
                ticker,
                company_name,
                quantity,
                buy_price_rial,
                fee_paid_rial,
                buy_iso,
                notes,
                stop_loss_rial,
                now_iso,
            ),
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


def get_portfolio_lot(lot_id: int) -> Optional[Dict[str, Any]]:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM portfolio_lots WHERE id = ? AND is_active = 1",
            (lot_id,),
        ).fetchone()
        return dict(row) if row else None


def update_lot_stop_loss_ratchet(lot_id: int, new_stop_loss_rial: int) -> tuple[str, Optional[Dict[str, Any]]]:
    """Raise a lot's stop-loss (ratchet up only).

    Returns (status, lot): status is "ok", "not_found", or "not_increased". A NULL stop
    loss can be initialized with any positive value; afterwards only larger values pass.
    """
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM portfolio_lots WHERE id = ? AND is_active = 1",
            (lot_id,),
        ).fetchone()
        if row is None:
            return "not_found", None
        current = row["stop_loss_rial"]
        if current is not None and int(new_stop_loss_rial) <= int(current):
            return "not_increased", dict(row)
        conn.execute(
            "UPDATE portfolio_lots SET stop_loss_rial = ? WHERE id = ?",
            (int(new_stop_loss_rial), lot_id),
        )
        updated = conn.execute("SELECT * FROM portfolio_lots WHERE id = ?", (lot_id,)).fetchone()
        return "ok", dict(updated)


def update_lot_high_water_mark(lot_id: int, price_rial: int) -> Optional[int]:
    """Update high-water mark monotonically (never decreases)."""
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE portfolio_lots
            SET high_water_mark_rial = CASE
                WHEN high_water_mark_rial IS NULL OR high_water_mark_rial < ? THEN ?
                ELSE high_water_mark_rial
            END
            WHERE id = ? AND is_active = 1
            """,
            (int(price_rial), int(price_rial), lot_id),
        )
        row = conn.execute(
            "SELECT high_water_mark_rial FROM portfolio_lots WHERE id = ?",
            (lot_id,),
        ).fetchone()
        return int(row["high_water_mark_rial"]) if row and row["high_water_mark_rial"] is not None else None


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
                target_rial, index_at_rec, created_at, horizon, engine_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                entry.get("horizon"),
                entry.get("engine_version"),
            ),
        )


def list_ledger_entries(limit: int = 60) -> List[Dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM recommendation_ledger ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_all_ledger_entries() -> List[Dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM recommendation_ledger ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def list_unfinished_ledger_entries() -> List[Dict[str, Any]]:
    """Every ledger entry that still misses at least one evaluation horizon (no LIMIT)."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM recommendation_ledger
            WHERE eval_5d_return_pct IS NULL
               OR eval_20d_return_pct IS NULL
               OR eval_60d_return_pct IS NULL
               OR benchmark_20d_pct IS NULL
               OR evaluated_at IS NULL
            ORDER BY created_at ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def update_ledger_eval(
    entry_id: str,
    eval_5d: Optional[float] = None,
    eval_20d: Optional[float] = None,
    eval_60d: Optional[float] = None,
    benchmark_20d: Optional[float] = None,
    target_hit: Optional[int] = None,
    stop_hit: Optional[int] = None,
    target_hit_date: Optional[int] = None,
    stop_hit_date: Optional[int] = None,
    evaluated_at: Optional[str] = None,
) -> None:
    """Fill evaluation fields once (COALESCE). Re-running the job never overwrites or corrupts."""
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE recommendation_ledger SET
                eval_5d_return_pct = COALESCE(?, eval_5d_return_pct),
                eval_20d_return_pct = COALESCE(?, eval_20d_return_pct),
                eval_60d_return_pct = COALESCE(?, eval_60d_return_pct),
                benchmark_20d_pct = COALESCE(?, benchmark_20d_pct),
                target_hit = COALESCE(?, target_hit),
                stop_hit = COALESCE(?, stop_hit),
                target_hit_date = COALESCE(?, target_hit_date),
                stop_hit_date = COALESCE(?, stop_hit_date),
                evaluated_at = COALESCE(?, evaluated_at)
            WHERE id = ?
            """,
            (
                eval_5d,
                eval_20d,
                eval_60d,
                benchmark_20d,
                target_hit,
                stop_hit,
                target_hit_date,
                stop_hit_date,
                evaluated_at,
                entry_id,
            ),
        )


# ---------------- Market History ----------------

def upsert_market_history_rows(
    ins_code: str,
    rows: List[Dict[str, Any]],
    adjusted: int = 0,
) -> int:
    """Insert or refresh daily candles. Existing adjusted rows keep prices and their flag."""
    if not rows:
        return 0
    payload = []
    for r in rows:
        d_even = int(r["date_int"])
        close = float(r["close"])
        if d_even <= 0 or close <= 0:
            continue
        payload.append(
            (
                ins_code,
                d_even,
                float(r.get("open") or close),
                float(r.get("high") or close),
                float(r.get("low") or close),
                close,
                float(r.get("volume") or 0.0),
                int(adjusted),
            )
        )
    if not payload:
        return 0
    with db_conn() as conn:
        conn.executemany(
            """
            INSERT INTO market_history (ins_code, d_even, open, high, low, close, volume, adjusted)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ins_code, d_even) DO UPDATE SET
                open = CASE WHEN market_history.adjusted = 1 THEN market_history.open ELSE excluded.open END,
                high = CASE WHEN market_history.adjusted = 1 THEN market_history.high ELSE excluded.high END,
                low = CASE WHEN market_history.adjusted = 1 THEN market_history.low ELSE excluded.low END,
                close = CASE WHEN market_history.adjusted = 1 THEN market_history.close ELSE excluded.close END,
                volume = excluded.volume
            """,
            payload,
        )
    return len(payload)


def list_market_history(
    ins_code: str,
    limit: Optional[int] = None,
    before_d_even: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Chronological (oldest -> newest) daily candles from the server history table."""
    with db_conn() as conn:
        clauses = ["ins_code = ?"]
        params: List[Any] = [ins_code]
        if before_d_even is not None:
            clauses.append("d_even < ?")
            params.append(int(before_d_even))
        where = " AND ".join(clauses)
        if limit is not None:
            rows = conn.execute(
                f"""
                SELECT * FROM (
                    SELECT * FROM market_history WHERE {where} ORDER BY d_even DESC LIMIT ?
                ) ORDER BY d_even ASC
                """,
                (*params, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM market_history WHERE {where} ORDER BY d_even ASC",
                params,
            ).fetchall()
        return [dict(r) for r in rows]


def list_market_history_after(
    ins_code: str,
    after_d_even: int,
    limit: int,
) -> List[Dict[str, Any]]:
    """First `limit` candles strictly after `after_d_even`, chronological."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM market_history
            WHERE ins_code = ? AND d_even > ?
            ORDER BY d_even ASC LIMIT ?
            """,
            (ins_code, int(after_d_even), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def apply_history_adjustment(ins_code: str, before_d_even: int, factor: float) -> int:
    """Scale pre-ex-date candles by `factor` and flag them adjusted=1 (idempotent)."""
    if factor <= 0:
        return 0
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM market_history WHERE ins_code = ? AND d_even < ? AND adjusted = 0",
            (ins_code, int(before_d_even)),
        ).fetchall()
        for row in rows:
            conn.execute(
                """
                UPDATE market_history
                SET open = ?, high = ?, low = ?, close = ?, adjusted = 1
                WHERE ins_code = ? AND d_even = ?
                """,
                (
                    round(float(row["open"] or 0.0) * factor, 4),
                    round(float(row["high"] or 0.0) * factor, 4),
                    round(float(row["low"] or 0.0) * factor, 4),
                    round(float(row["close"] or 0.0) * factor, 4),
                    ins_code,
                    int(row["d_even"]),
                ),
            )
        return len(rows)


def get_close_on_or_before(ins_code: str, d_even: int) -> Optional[float]:
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT close FROM market_history
            WHERE ins_code = ? AND d_even <= ?
            ORDER BY d_even DESC LIMIT 1
            """,
            (ins_code, int(d_even)),
        ).fetchone()
        return float(row["close"]) if row and row["close"] is not None else None


def get_latest_market_history_date() -> Optional[int]:
    with db_conn() as conn:
        row = conn.execute("SELECT MAX(d_even) AS max_d FROM market_history").fetchone()
        if row is None or row["max_d"] is None:
            return None
        return int(row["max_d"])


def get_recent_trading_dates(limit: int = 5) -> List[int]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT d_even FROM market_history ORDER BY d_even DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [int(r["d_even"]) for r in rows]


def get_recent_volume_rows(per_symbol_rows: int = 21) -> Dict[str, List[tuple[int, float]]]:
    """Per-symbol newest-first (d_even, volume) rows for the 20-day volume ratio."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT ins_code, d_even, volume FROM (
                SELECT ins_code, d_even, volume,
                       ROW_NUMBER() OVER (PARTITION BY ins_code ORDER BY d_even DESC) AS rn
                FROM market_history
                WHERE volume > 0
            ) WHERE rn <= ?
            ORDER BY ins_code ASC, d_even DESC
            """,
            (int(per_symbol_rows),),
        ).fetchall()
    result: Dict[str, List[tuple[int, float]]] = {}
    for r in rows:
        result.setdefault(str(r["ins_code"]), []).append((int(r["d_even"]), float(r["volume"])))
    return result


def get_instruments_with_history_gaps(recent_dates: List[int]) -> List[str]:
    """Symbols missing at least one of the most recent global trading dates."""
    if not recent_dates:
        return []
    placeholders = ",".join("?" for _ in recent_dates)
    with db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT i.ins_code AS ins_code, COUNT(DISTINCT h.d_even) AS covered
            FROM instruments_cache i
            LEFT JOIN market_history h
              ON h.ins_code = i.ins_code AND h.d_even IN ({placeholders})
            GROUP BY i.ins_code
            HAVING covered < ?
            ORDER BY i.ins_code ASC
            """,
            (*recent_dates, len(recent_dates)),
        ).fetchall()
        return [str(r["ins_code"]) for r in rows]


def mark_backfill_progress(ins_code: str, last_date_int: Optional[int], bars_upserted: int) -> None:
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO backfill_progress (ins_code, last_date_int, bars_upserted, completed_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(ins_code) DO UPDATE SET
                last_date_int = excluded.last_date_int,
                bars_upserted = excluded.bars_upserted,
                completed_at = excluded.completed_at
            """,
            (ins_code, last_date_int, int(bars_upserted), utc_now_iso()),
        )


def list_completed_backfill_codes() -> set[str]:
    with db_conn() as conn:
        rows = conn.execute("SELECT ins_code FROM backfill_progress").fetchall()
        return {str(r["ins_code"]) for r in rows}


def list_all_instrument_codes() -> List[str]:
    with db_conn() as conn:
        rows = conn.execute("SELECT ins_code FROM instruments_cache ORDER BY ins_code ASC").fetchall()
        return [str(r["ins_code"]) for r in rows]


# ---------------- Real Money Flow History (Phase 2 flow trend) ----------------

def upsert_flow_history(
    ins_code: str,
    d_even: int,
    net_flow_billion_toman: Optional[float],
    buyer_power_ratio: Optional[float] = None,
) -> None:
    """Store one real (حقیقی) net-flow observation per symbol/trading day."""
    if not ins_code or int(d_even) <= 0 or net_flow_billion_toman is None:
        return
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO flow_history (ins_code, d_even, net_flow_billion_toman, buyer_power_ratio, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(ins_code, d_even) DO UPDATE SET
                net_flow_billion_toman = excluded.net_flow_billion_toman,
                buyer_power_ratio = excluded.buyer_power_ratio,
                recorded_at = excluded.recorded_at
            """,
            (str(ins_code), int(d_even), float(net_flow_billion_toman), buyer_power_ratio, utc_now_iso()),
        )


def list_flow_history(
    ins_code: str,
    limit: int = 6,
    before_d_even: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Chronological (oldest -> newest) stored daily real-money flow rows."""
    with db_conn() as conn:
        if before_d_even is not None:
            rows = conn.execute(
                "SELECT * FROM flow_history WHERE ins_code = ? AND d_even < ? ORDER BY d_even DESC LIMIT ?",
                (str(ins_code), int(before_d_even), int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM flow_history WHERE ins_code = ? ORDER BY d_even DESC LIMIT ?",
                (str(ins_code), int(limit)),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]


def get_recent_trading_dates_from_history(limit: int = 7) -> List[int]:
    """Alias kept explicit for callers that build Codal freshness cutoffs."""
    return get_recent_trading_dates(limit=limit)


def delete_all_analysis_cache() -> int:
    with db_conn() as conn:
        cur = conn.execute("DELETE FROM analysis_cache")
        return cur.rowcount


# ---------------- Provider Health ----------------

def record_provider_health(
    provider_id: str,
    status: str,
    latency_ms: Optional[int] = None,
    increment_quota: int = 0,
    error: Optional[str] = None,
) -> None:
    now_iso = utc_now_iso()
    # Defense in depth: never persist API keys / bot tokens / full query strings.
    safe_error = sanitize_error_text(error) if error else None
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
            (provider_id, status, latency_ms, quota, last_ok, safe_error),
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


def get_storage_report() -> Dict[str, Any]:
    """Disk/database budget report for the health endpoint (real numbers, never estimated)."""
    db_path = Path(get_db_path())
    try:
        usage = shutil.disk_usage(str(db_path.parent))
        disk = {
            "disk_free_gb": round(usage.free / (1024 ** 3), 2),
            "disk_total_gb": round(usage.total / (1024 ** 3), 2),
            "disk_used_pct": round((usage.used / float(usage.total)) * 100.0, 1) if usage.total else 0.0,
        }
    except OSError:
        disk = {"disk_free_gb": 0.0, "disk_total_gb": 0.0, "disk_used_pct": 0.0}
    db_size_bytes = 0
    try:
        db_size_bytes = sum(p.stat().st_size for p in (db_path, Path(str(db_path) + "-wal")) if p.exists())
    except OSError:
        pass
    counts: Dict[str, int] = {}
    try:
        with db_conn() as conn:
            counts["market_history_rows"] = int(conn.execute("SELECT COUNT(*) FROM market_history").fetchone()[0])
            counts["symbols_with_history"] = int(
                conn.execute("SELECT COUNT(DISTINCT ins_code) FROM market_history").fetchone()[0]
            )
            counts["ledger_rows"] = int(conn.execute("SELECT COUNT(*) FROM recommendation_ledger").fetchone()[0])
            counts["news_clusters"] = int(conn.execute("SELECT COUNT(*) FROM news_clusters").fetchone()[0])
    except sqlite3.Error:
        pass
    backup_dir = _backup_dir(create=False)
    backup_files = list(backup_dir.glob("bourse_backup_*.db.gz")) if backup_dir.is_dir() else []
    backups_bytes = 0
    for bf in backup_files:
        try:
            backups_bytes += bf.stat().st_size
        except OSError:
            continue
    return {
        **disk,
        "db_size_mb": round(db_size_bytes / (1024 ** 2), 2),
        "db_size_kb": round(db_size_bytes / 1024.0, 1),
        "local_backup_count": len(backup_files),
        "backups_size_mb": round(backups_bytes / (1024 ** 2), 2),
        "backups_size_kb": round(backups_bytes / 1024.0, 1),
        **counts,
    }


def _backup_dir(create: bool = True) -> Path:
    """Resolve the local backup folder: BACKUP_DIR (/data/backups on Runflare), else
    `<db_dir>/backups`, else the OS temp folder. Never fails on read-only test setups."""
    configured = get_settings().backup_dir
    candidates: List[Path] = [Path(configured)] if configured else [Path("/data/backups")]
    db_dir = Path(get_db_path()).parent
    if db_dir != Path("/data"):
        candidates.append(db_dir / "backups")
    if create:
        for cand in candidates:
            try:
                cand.mkdir(parents=True, exist_ok=True)
                probe = cand / ".write_probe"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
                return cand
            except OSError:
                continue
        return Path(tempfile.gettempdir())
    for cand in candidates:
        if cand.is_dir():
            return cand
    return Path(tempfile.gettempdir())


def prune_local_backups(max_keep: int = 3, directory: Optional[str] = None) -> int:
    """Delete oldest local gzip backups so at most `max_keep` remain. Returns deleted count."""
    keep = max(0, int(max_keep))
    target_dir = Path(directory) if directory else _backup_dir(create=False)
    if not target_dir.is_dir():
        return 0
    files = sorted(
        target_dir.glob("bourse_backup_*.db.gz"),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    deleted = 0
    for old in files[keep:]:
        try:
            old.unlink()
            deleted += 1
        except OSError:
            continue
    return deleted


def create_compressed_backup() -> str:
    """Create a consistent SQLite WAL snapshot compressed with gzip in BACKUP_DIR."""
    src_path = get_db_path()
    stamp = utc_now().strftime("%Y%m%d_%H%M%S_%f")
    tmp_dir = _backup_dir(create=True)
    snapshot_path = tmp_dir / f"bourse_snapshot_{stamp}.db"
    gz_path = tmp_dir / f"bourse_backup_{stamp}.db.gz"
    try:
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
    finally:
        try:
            if snapshot_path.exists():
                os.remove(snapshot_path)
        except OSError:
            pass
    return str(gz_path)
