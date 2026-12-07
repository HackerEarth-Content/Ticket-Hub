"""Registry of polled feeds (from the InfoSec Advisory Source Registry). `ai` = items without a hard
severity score may be classified by the LLM; sources that are too high-volume for that (NVD, MSRC) rely
on KEV/CVSS/EPSS only. Left out of v1: CISA (403 to bots), CERT-In/Atlassian/CSA (scrape), ACSC (URL
unknown), MeitY (JS-rendered), OSV (needs dependency list), email-only sources."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    tier: str  # P0 | P1 | P2 -- the registry tier, used only as the AI-unavailable fallback
    kind: str  # kev | nvd | ghsa | feed (RSS/Atom)
    url: str
    every_min: int
    ai: bool = True
    max_priority: str = "P0"  # P1 = dashboard only from this feed; KEV/AI/other feeds can still escalate the same CVE
    require_epss: bool = False  # True = firehose feed: only KEV or EPSS >= 0.10 is flagged, never severity alone


SOURCES: list[Source] = [
    Source(
        "kev",
        "CISA KEV",
        "P0",
        "kev",
        "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
        15,
        ai=False,
    ),
    Source(
        "aws",
        "AWS Security Bulletins",
        "P0",
        "feed",
        "https://aws.amazon.com/security/security-bulletins/rss/feed/",
        15,
    ),
    Source(
        "gcp",
        "Google Cloud Security Bulletins",
        "P0",
        "feed",
        "https://docs.cloud.google.com/feeds/google-cloud-security-bulletins.xml",
        15,
    ),
    Source(
        "gke",
        "GKE Security Bulletins",
        "P1",
        "feed",
        "https://docs.cloud.google.com/feeds/gke-security-bulletins.xml",
        30,
    ),
    Source(
        "ic3",
        "FBI IC3 Industry Alerts",
        "P1",
        "feed",
        "https://www.ic3.gov/CSA/RSS",
        60,
    ),
    Source(
        "msrc",
        "Microsoft Security Update Guide",
        "P1",
        "feed",
        "https://api.msrc.microsoft.com/update-guide/rss",
        30,
        ai=False,
    ),
    Source(
        "chrome",
        "Google Chrome Releases",
        "P1",
        "feed",
        "https://chromereleases.googleblog.com/feeds/posts/default",
        30,
    ),
    Source(
        "ghsa_critical",
        "GitHub Advisories (critical)",
        "P1",
        "ghsa",
        "https://api.github.com/advisories?severity=critical&per_page=50",
        60,
        ai=False,
        require_epss=True,
        max_priority="P1",
    ),
    # GitHub malware advisories (~50/day of npm/PyPI typosquats) are left out until we can match them against our
    # dependency list (OSV); flagging them without a match would just be noise.
    Source(
        "nvd",
        "NVD CVE API",
        "P2",
        "nvd",
        "https://services.nvd.nist.gov/rest/json/cves/2.0",
        120,
        ai=False,
        require_epss=True,
        max_priority="P1",
    ),
    Source(
        "certcc",
        "CERT/CC Vulnerability Notes",
        "P2",
        "feed",
        "https://www.kb.cert.org/vuls/atomfeed/",
        360,
    ),
    Source(
        "certeu",
        "CERT-EU Security Advisories",
        "P2",
        "feed",
        "https://cert.europa.eu/publications/security-advisories-rss",
        360,
    ),
    Source(
        "cis",
        "CIS / MS-ISAC Advisories",
        "P2",
        "feed",
        "https://www.cisecurity.org/feed/advisories",
        360,
    ),
    Source(
        "bleeping",
        "BleepingComputer",
        "P2",
        "feed",
        "https://www.bleepingcomputer.com/feed/",
        60,
    ),
    Source(
        "thn",
        "The Hacker News",
        "P2",
        "feed",
        "https://feeds.feedburner.com/TheHackersNews",
        60,
    ),
    Source(
        "securityweek",
        "SecurityWeek",
        "P2",
        "feed",
        "https://www.securityweek.com/feed/",
        60,
    ),
]
BY_ID = {s.id: s for s in SOURCES}
