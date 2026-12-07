"""Priority rules. Hard signals (KEV, CVSS, vendor severity, EPSS) decide first and the AI can never
downgrade them; only items with no score at all are sent to the AI layer. Only P0/P1 are flagged."""

from __future__ import annotations

from dataclasses import dataclass

from advisory_pipeline.parsers import Item

EPSS_P1 = 0.10
NEEDS_AI = "needs_ai"
_RANK = {"P1": 1, "P0": 0}


@dataclass
class Decision:
    priority: str  # P0 | P1
    reason: str
    method: str  # rule | ai | source_tier


def classify(
    item: Item, epss: float | None = None, require_epss: bool = False
) -> Decision | str | None:
    """Decision when flagged, None when it's scored but not important, NEEDS_AI when unscored."""
    if item.kev:
        return Decision("P0", "In CISA KEV: exploited in the wild", "rule")
    if require_epss:
        # Ecosystem-wide firehose feeds (NVD, GitHub): severity alone says nothing about us, so only
        # an exploit-likelihood signal gets through. KEV is handled above.
        if epss is not None and epss >= EPSS_P1:
            return Decision("P1", f"EPSS {epss:.2f}: likely to be exploited", "rule")
        return None
    if item.cvss is not None and item.cvss >= 9:
        return Decision("P0", f"CVSS {item.cvss}", "rule")
    if (item.severity or "").lower() == "critical":
        return Decision("P0", "Vendor severity: critical", "rule")
    if item.cvss is not None and item.cvss >= 7:
        return Decision("P1", f"CVSS {item.cvss}", "rule")
    if (item.severity or "").lower() == "high":
        return Decision("P1", "Vendor severity: high", "rule")
    if epss is not None and epss >= EPSS_P1:
        return Decision("P1", f"EPSS {epss:.2f}: likely to be exploited", "rule")
    if item.cvss is not None or item.severity:
        return None
    return NEEDS_AI


def more_urgent(new: str, old: str) -> bool:
    return _RANK[new] < _RANK[old]


def primary_id(item: Item) -> str:
    """One CVE -> the CVE id, so every source reporting it merges into one row. Otherwise (no CVE, or a
    roundup naming several) the source-scoped guid."""
    return (
        item.cve_ids[0] if len(item.cve_ids) == 1 else f"{item.source_id}:{item.guid}"
    )
