"""Anti-duplicate rumor clustering & Codal cross-verification engine (Phase 2: veto/evidence only).

Phase 2 rule (step 4.5): news and rumors carry NO numeric score — they are excluded from
the confluence formula because they cannot be backtested. Their only roles are:
  - evidence items shown to the user (`VerifiedNewsReport.items`), and
  - a veto: when only unverified rumors exist (`has_unverified_only=True`) the
    deterministic filter refuses to emit BUY_CANDIDATE.

Hard Guardrail #5 still holds:
  - 10 copies of the same rumor = 1 cluster with tier UNVERIFIED_RUMOR.
  - Rumors contradicting an official Codal denial are flagged CONTRADICTED.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence

from ..adapters.codal import CodalDisclosure
from ..adapters.news import RawNewsItem
from ..schemas import NewsRumorItem
from ..utils import jaccard_similarity, normalize_persian, stable_hash, tokenize_fa

_POSITIVE_KEYWORDS = ("رشد", "سود", "افزایش", "قرارداد", "صادرات", "تایید", "رکورد", "بهبود", "توزیع")
_NEGATIVE_KEYWORDS = ("زیان", "تکذیب", "افت", "تعلیق", "توقف", "ریزش", "جریمه", "ممنوع", "کاهش")
_RUMOR_KEYWORDS = ("شنیده", "شایعه", "گفته میشود", "احتمال", "بلوک", "تجدید ارزیابی")


@dataclass
class VerifiedNewsReport:
    items: List[NewsRumorItem]
    has_unverified_only: bool


def _estimate_impact(title: str) -> str:
    t = normalize_persian(title)
    pos = sum(1 for k in _POSITIVE_KEYWORDS if k in t)
    neg = sum(1 for k in _NEGATIVE_KEYWORDS if k in t)
    if neg > pos:
        return "NEGATIVE"
    if pos > neg:
        return "POSITIVE"
    return "NEUTRAL"


def verify_and_cluster_news(
    raw_items: Sequence[RawNewsItem],
    codal_disclosures: Sequence[CodalDisclosure],
) -> VerifiedNewsReport:
    """Cluster near-duplicate headlines and cross-check against official Codal notices.

    The result contains only evidence items; there is no news score by design.
    """
    clusters: List[dict] = []

    for raw in raw_items:
        tokens = tokenize_fa(raw.title)
        if not tokens:
            continue
        matched_cluster = None
        for c in clusters:
            if jaccard_similarity(tokens, c["tokens"]) >= 0.55:
                matched_cluster = c
                break
        if matched_cluster is not None:
            matched_cluster["count"] += 1
            matched_cluster["tokens"] |= tokens
            if raw.is_credible_media:
                matched_cluster["is_credible"] = True
        else:
            clusters.append(
                {
                    "id": stable_hash(normalize_persian(raw.title)),
                    "title": raw.title,
                    "url": raw.url,
                    "tokens": tokens,
                    "count": 1,
                    "is_credible": raw.is_credible_media,
                }
            )

    denial_tokens = set()
    for d in codal_disclosures:
        if d.category == "DENIAL":
            denial_tokens |= tokenize_fa(d.title)

    verified_items: List[NewsRumorItem] = []

    # Add up to 2 recent official Codal disclosures first
    for d in codal_disclosures[:2]:
        verified_items.append(
            NewsRumorItem(
                title=d.title,
                tier="OFFICIAL_CODAL",
                impact=d.sentiment if d.sentiment in ("POSITIVE", "NEGATIVE", "NEUTRAL") else "NEUTRAL",
                url=d.url,
                corroboration_count=1,
            )
        )

    credible_seen = any(d.sentiment in ("POSITIVE", "NEGATIVE") for d in codal_disclosures[:3])
    for c in clusters[:4]:
        t_norm = normalize_persian(c["title"])
        impact = _estimate_impact(c["title"])
        contradicted = bool(denial_tokens) and jaccard_similarity(c["tokens"], denial_tokens) >= 0.25
        looks_like_rumor = any(k in t_norm for k in _RUMOR_KEYWORDS) or not c["is_credible"]

        if contradicted:
            tier = "CONTRADICTED"
            impact = "NEUTRAL"
        elif looks_like_rumor:
            tier = "UNVERIFIED_RUMOR"
        else:
            tier = "CREDIBLE_MEDIA"
            credible_seen = True

        verified_items.append(
            NewsRumorItem(
                title=c["title"],
                tier=tier,
                impact=impact,
                url=c["url"],
                corroboration_count=int(c["count"]),
            )
        )

    return VerifiedNewsReport(
        items=verified_items,
        has_unverified_only=(not credible_seen and len(verified_items) > 0),
    )
