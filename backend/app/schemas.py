"""Pydantic schemas aligned 1:1 with Android DTOs and the Phase 2 signal contract.

Phase 2 contract (step 4.1): every signal — single-symbol analysis and Hot Pick cards —
is represented by the single `SignalContract` model below so UI and ledger read the same
fields:

    symbol, ins_code, action, horizon, data_date,
    entry_zone_rial[2], stop_loss_rial, target_rial, rr_after_fees, position_pct,
    reasons[] (max 3, Persian, from data), blockers[] (code + Persian message),
    status, sample_size=null, hit_rate=null, expectancy=null, engine_version

`action` is one of BUY_CANDIDATE | HOLD | EXIT_ALERT | WAIT | NO_DATA.
Until Phase 3 completes, sample_size / hit_rate / expectancy stay null and status stays
"EXPERIMENTAL" (the UI shows the «آزمایشی» label for every signal).
Horizons are SHORT (3-10 trading days) and MEDIUM (15-45 trading days) only; the
hourly horizon was removed in Phase 2 (no real hourly data exists).
"""
from __future__ import annotations

from typing import Annotated, List, Literal, Optional
from pydantic import BaseModel, Field, StringConstraints

ENGINE_VERSION = "2.3.0"

# Safe identifier for upstream TSETMC URLs (letters, digits, underscore, hyphen only).
InsCodeStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]
ShortTextStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]

NewsTier = Literal["OFFICIAL_CODAL", "CREDIBLE_MEDIA", "UNVERIFIED_RUMOR", "CONTRADICTED"]
ImpactDir = Literal["POSITIVE", "NEGATIVE", "NEUTRAL"]
MarketType = Literal["BOURSE", "FARABOURSE", "ETF", "FUND"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
SafetyBadge = Literal["STRONG_CONVERGENCE", "CAUTION_BEST_AVAILABLE"]
ProviderStatus = Literal["CONNECTED", "DELAYED", "RATE_LIMITED", "FAILED"]
BuyerAction = Literal["BUY_CANDIDATE", "WAIT", "NO_DATA"]
HolderAction = Literal["HOLD", "EXIT_ALERT"]
SignalAction = Literal["BUY_CANDIDATE", "HOLD", "EXIT_ALERT", "WAIT", "NO_DATA"]
SignalHorizon = Literal["SHORT", "MEDIUM"]


class Blocker(BaseModel):
    """Machine-readable rejection/wait reason with a Persian explanation."""

    code: str
    message_fa: str


class SignalContract(BaseModel):
    """The single Phase 2 signal contract shared by analysis, Hot Picks and ledger."""

    symbol: str
    ins_code: str
    action: SignalAction
    horizon: SignalHorizon = "SHORT"
    data_date: Optional[int] = None
    entry_zone_rial: List[int] = Field(default_factory=lambda: [0, 0])
    stop_loss_rial: Optional[int] = None
    target_rial: Optional[int] = None
    rr_after_fees: Optional[float] = None
    position_pct: float = 0.0
    reasons: List[str] = Field(default_factory=list, max_length=3)
    blockers: List[Blocker] = Field(default_factory=list)
    status: str = "EXPERIMENTAL"
    sample_size: Optional[int] = None
    hit_rate: Optional[float] = None
    expectancy: Optional[float] = None
    engine_version: str = ENGINE_VERSION
    data_source: str = "tsetmc"


class CodalEvidence(BaseModel):
    summary: str
    codal_url: str = "https://codal.ir"


class NewsRumorItem(BaseModel):
    title: str
    tier: NewsTier
    impact: ImpactDir
    url: str = "https://codal.ir"
    corroboration_count: int = 1


class EvidenceBundle(BaseModel):
    technical_summary: str
    orderbook_flow_summary: str
    fundamental_codal: CodalEvidence
    news_and_rumors: List[NewsRumorItem] = Field(default_factory=list)
    invalidation_and_risk: str


class HealthProviderDto(BaseModel):
    provider_id: str
    status: ProviderStatus
    latency_ms: Optional[int] = None
    daily_quota_used: int = 0
    last_error: Optional[str] = None


class StopLossHealthDto(BaseModel):
    active_lots: int = 0
    covered_lots: int = 0
    uncovered_lots: int = 0
    uncovered_lot_ids: List[int] = Field(default_factory=list)
    message_fa: str = ""


class SystemHealthDto(BaseModel):
    status: str = "ok"
    disk_free_gb: float = 0.0
    # Phase 3 disk budget report: disk free/total/used %, db size, row counts, local backups.
    # Empty for anonymous callers; detailed telemetry needs a valid Bearer token.
    storage: dict = Field(default_factory=dict)
    providers: List[HealthProviderDto] = Field(default_factory=list)
    stop_loss: StopLossHealthDto = Field(default_factory=StopLossHealthDto)
    # Backend release version (matches app versionName for a release).
    version: str = ""
    # True only when the detailed telemetry in this response is visible (authenticated).
    detail_visible: bool = False
    # Time this server process started (UTC ISO-8601); changes on every deploy/restart.
    process_started_at_utc: str = ""
    checked_at_utc: str


class AddPortfolioLotRequest(BaseModel):
    ins_code: InsCodeStr
    ticker: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    company_name: ShortTextStr
    quantity: int = Field(..., gt=0, le=10_000_000_000)
    buy_price_rial: int = Field(..., gt=0, le=10_000_000_000)
    notes: Optional[str] = Field(default=None, max_length=400)


class PortfolioLotDto(BaseModel):
    id: int
    ins_code: str
    ticker: str
    company_name: str
    quantity: int
    buy_price_rial: int
    fee_paid_rial: int
    buy_date_utc: str
    notes: Optional[str] = None
    stop_loss_rial: Optional[int] = None
    high_water_mark_rial: Optional[int] = None
    stop_loss_status: Literal["set", "unavailable"] = "unavailable"


class SetStopLossRequest(BaseModel):
    stop_loss_rial: int = Field(..., gt=0, le=10_000_000_000)


class PortfolioHoldingDto(BaseModel):
    ins_code: str
    ticker: str
    company_name: str
    quantity: int
    avg_buy_price_rial: int
    current_price_rial: int
    current_value_rial: int
    break_even_price_rial: int
    net_pnl_rial: int
    net_pnl_pct: float
    paid_fees_rial: int
    action_code: Optional[HolderAction] = None
    averaging_down_locked: bool = False
    price_available: bool = True
    price_unavailable_reason_fa: Optional[str] = None
    evidence: EvidenceBundle


class PortfolioSummaryResponse(BaseModel):
    total_value_rial: int
    total_invested_rial: int
    total_net_pnl_rial: int
    total_net_pnl_pct: float
    weekly_commissions_paid_rial: int
    unpriced_holdings_count: int = 0
    generated_at_utc: str = ""
    holdings: List[PortfolioHoldingDto] = Field(default_factory=list)
    lots: List[PortfolioLotDto] = Field(default_factory=list)


class InstrumentSearchItem(BaseModel):
    ins_code: str
    isin: Optional[str] = None
    ticker: str
    company_name: str
    market_type: MarketType
    sector_name: Optional[str] = None
    current_price_rial: Optional[int] = None
    close_price_rial: Optional[int] = None
    daily_change_pct: Optional[float] = None
    data_date: Optional[int] = None


class CandleDto(BaseModel):
    date_int: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class CandlesResponse(BaseModel):
    ins_code: str
    data_date: Optional[int] = None
    count: int = 0
    adjusted: bool = False
    source: str = "market_history"
    candles: List[CandleDto] = Field(default_factory=list)


class Metrics3D(BaseModel):
    data_quality_pct: int = Field(..., ge=0, le=100)
    confluence_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    risk_per_trade_pct: float = 1.0


class BuyerCard(BaseModel):
    action_code: BuyerAction
    entry_zone_rial: List[int]
    step1_pct: int
    step2_pct: int
    stop_loss_rial: int
    target_rial: int
    net_expected_profit_pct: float
    risk_reward_ratio: float
    suggested_position_pct: float
    rationale_fa: str
    guardrail_note_fa: Optional[str] = None
    evidence: EvidenceBundle


class HolderCard(BaseModel):
    is_owned: bool
    quantity: int
    avg_buy_price_rial: int
    break_even_price_rial: int
    net_pnl_rial: int
    net_pnl_pct: float
    action_code: HolderAction
    trailing_stop_rial: int
    averaging_down_locked: bool
    averaging_down_warning_fa: Optional[str] = None
    rationale_fa: str
    evidence: EvidenceBundle


class SymbolAnalysisResponse(BaseModel):
    ins_code: str
    ticker: str
    company_name: str
    market_type: MarketType
    current_price_rial: int
    last_price_rial: int = 0
    close_price_rial: int = 0
    data_date: Optional[int] = None
    daily_change_pct: float
    metrics_3d: Metrics3D
    buyer_card: BuyerCard
    holder_card: HolderCard
    signal: SignalContract
    score_breakdown: dict
    technical_indicators: dict
    generated_at_utc: str
    data_sources: List[str] = Field(default_factory=list)


class HotPickCardDto(BaseModel):
    rank: int
    ins_code: str
    ticker: str
    company_name: str
    current_price_rial: int
    data_date: Optional[int] = None
    confluence_score: int
    safety_badge: SafetyBadge
    entry_zone_rial: List[int]
    target_rial: int
    net_expected_profit_pct: float
    stop_loss_rial: int
    risk_reward_ratio: float
    action_label_fa: str
    short_reason_fa: str
    evidence: EvidenceBundle
    signal: SignalContract


class MarketRegimeDto(BaseModel):
    """Two-condition market regime (step 4.6).

    BULLISH (buying allowed) requires BOTH: TEDPIX above its EMA50 computed from
    market_history AND breadth (share of positive active symbols) > 35%.
    Any violation -> BEARISH_DEFENSIVE (zero buy picks). If index history is missing,
    only breadth is used and `index_data_available=False` is reported explicitly.
    """

    state: Literal["BULLISH", "BEARISH_DEFENSIVE"] = "BEARISH_DEFENSIVE"
    title_fa: str
    summary_fa: str
    breadth_green_pct: float = 0.0
    index_above_ema50: Optional[bool] = None
    index_data_available: bool = False


class HotPicksHorizonsDto(BaseModel):
    short_term_days: List[HotPickCardDto] = Field(default_factory=list)
    medium_term_45d: List[HotPickCardDto] = Field(default_factory=list)


class HotPicksFinalResultDto(BaseModel):
    percent: int = 100
    generated_at_utc: str
    market_regime: MarketRegimeDto
    horizons: HotPicksHorizonsDto
    # Audit list of evaluated candidates that did not become BUY_CANDIDATE (WAIT/NO_DATA
    # with blockers). Never rendered as cards; not used to fill the buy list.
    blocked_candidates: List[SignalContract] = Field(default_factory=list)


class LedgerRecordDto(BaseModel):
    id: str
    source_type: str
    ins_code: str
    ticker: str
    role: str
    action_code: str
    confluence_score: int
    price_at_rec_rial: int
    stop_loss_rial: Optional[int] = None
    target_rial: Optional[int] = None
    eval_5d_return_pct: Optional[float] = None
    eval_20d_return_pct: Optional[float] = None
    eval_60d_return_pct: Optional[float] = None
    benchmark_20d_pct: Optional[float] = None
    created_at: str
    # Phase 3 columns (idempotent migration in db.py; NULL until evaluated)
    horizon: Optional[str] = None
    engine_version: Optional[str] = None
    target_hit: Optional[int] = None
    stop_hit: Optional[int] = None
    target_hit_date: Optional[int] = None
    stop_hit_date: Optional[int] = None
    evaluated_at: Optional[str] = None


class LedgerActionBreakdown(BaseModel):
    """Per-action_code statistics. BUY_CANDIDATE is reported separately from WAIT/NO_DATA."""

    action_code: str
    total: int = 0
    evaluated: int = 0
    win_rate_pct: float = 0.0
    avg_5d_return_pct: float = 0.0
    avg_20d_return_pct: float = 0.0
    avg_60d_return_pct: float = 0.0
    median_20d_return_pct: float = 0.0
    target_hit_pct: float = 0.0
    stop_hit_pct: float = 0.0


class LedgerPerformanceResponse(BaseModel):
    """Ledger statistics.

    Phase 3: the top-level win rate / averages cover ONLY `BUY_CANDIDATE` rows, so WAIT and
    NO_DATA records never pollute the win rate. `by_action` separates every action_code.
    All numbers come from real `market_history` closes and never from fabricated values.
    """

    total_recommendations: int
    evaluated_count: int
    win_rate_pct: float
    avg_5d_return_pct: float
    avg_20d_return_pct: float
    avg_60d_return_pct: float
    median_5d_return_pct: float = 0.0
    median_20d_return_pct: float = 0.0
    median_60d_return_pct: float = 0.0
    tedpix_20d_benchmark_pct: float
    alpha_vs_index_pct: float
    all_records_count: int = 0
    experimental_label: bool = True
    by_action: List[LedgerActionBreakdown] = Field(default_factory=list)
    records: List[LedgerRecordDto] = Field(default_factory=list)
