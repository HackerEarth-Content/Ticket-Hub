"""Turn each feed's payload into `Item`s. Pure functions -- no I/O -- so they're unit-testable."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape

_CVE_RE = re.compile(r"CVE-\d{4}-\d{4,}", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass
class Item:
    source_id: str
    guid: str
    title: str
    url: str | None
    published: datetime | None
    summary: str = ""
    cve_ids: list[str] = field(default_factory=list)
    cvss: float | None = None
    severity: str | None = None  # vendor label: critical | high | medium | low
    kev: bool = False


def safe_url(url: str | None) -> str | None:
    """Feed links are untrusted: only plain http(s) survives (blocks javascript:/data: links and characters
    that could break out of an href or a Slack <url|text> link)."""
    u = (url or "").strip()
    if (
        not u.lower().startswith(("http://", "https://"))
        or any(c in u for c in "<>| \"'\\")
        or any(ord(c) < 32 for c in u)
    ):
        return None
    return u


def find_cves(*texts: str) -> list[str]:
    return sorted({m.upper() for t in texts for m in _CVE_RE.findall(t or "")})


def clean(text: str | None, limit: int = 800) -> str:
    return unescape(_TAG_RE.sub(" ", text or "")).strip()[:limit]


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _text(el: ET.Element, *names: str) -> str:
    for n in names:
        found = el.find(n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def parse_feed(source_id: str, payload: str) -> list[Item]:
    """RSS 2.0 or Atom."""
    # Feeds are untrusted third-party XML. Legit RSS/Atom never needs a DTD, so refuse any that declares
    # one rather than rely on expat's defaults (blocks XXE and entity-expansion bombs without a new dep).
    if "<!DOCTYPE" in payload.upper() or "<!ENTITY" in payload.upper():
        raise ValueError("feed declares a DTD/entity; refusing to parse")
    root = ET.fromstring(payload)
    items: list[Item] = []
    for e in list(root.iter("item")) + list(root.iter(f"{_ATOM}entry")):
        title = clean(_text(e, "title", f"{_ATOM}title"), 300)
        link = _text(e, "link")
        if not link:
            a = e.find(f"{_ATOM}link[@rel='alternate']")
            if a is None:  # an childless Element is falsy, so no `or`
                a = e.find(f"{_ATOM}link")
            link = (a.get("href") if a is not None else "") or ""
        summary = clean(
            _text(
                e,
                "description",
                f"{_ATOM}summary",
                f"{_ATOM}content",
                "{http://purl.org/rss/1.0/modules/content/}encoded",
            )
        )
        guid = _text(e, "guid", f"{_ATOM}id") or link or title
        pub = parse_date(_text(e, "pubDate", f"{_ATOM}published", f"{_ATOM}updated"))
        items.append(
            Item(
                source_id,
                guid,
                title,
                safe_url(link),
                pub,
                summary,
                find_cves(title, summary),
            )
        )
    return items


def parse_kev(payload: str) -> list[Item]:
    out = []
    for v in json.loads(payload).get("vulnerabilities", []):
        cve = v["cveID"]
        out.append(
            Item(
                "kev",
                cve,
                f"{cve}: {v.get('vulnerabilityName', '')}".strip(": "),
                f"https://nvd.nist.gov/vuln/detail/{cve}",
                parse_date(v.get("dateAdded")),
                clean(
                    f"{v.get('vendorProject', '')} {v.get('product', '')}. "
                    f"{v.get('shortDescription', '')}"
                ),
                [cve],
                kev=True,
            )
        )
    return out


def parse_nvd(payload: str) -> list[Item]:
    out = []
    for v in json.loads(payload).get("vulnerabilities", []):
        c = v["cve"]
        cvss = None
        for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            if c.get("metrics", {}).get(key):
                cvss = c["metrics"][key][0]["cvssData"]["baseScore"]
                break
        desc = next(
            (d["value"] for d in c.get("descriptions", []) if d.get("lang") == "en"), ""
        )
        out.append(
            Item(
                "nvd",
                c["id"],
                f"{c['id']}: {clean(desc, 120)}",
                f"https://nvd.nist.gov/vuln/detail/{c['id']}",
                parse_date(c.get("published")),
                clean(desc),
                [c["id"]],
                cvss,
            )
        )
    return out


def parse_ghsa(source_id: str, payload: str) -> list[Item]:
    out = []
    for a in json.loads(payload):
        cve = [a["cve_id"]] if a.get("cve_id") else []
        score = ((a.get("cvss") or {}).get("score")) or None
        out.append(
            Item(
                source_id,
                a["ghsa_id"],
                f"{a['ghsa_id']}: {clean(a.get('summary'), 200)}",
                safe_url(a.get("html_url")),
                parse_date(a.get("published_at")),
                clean(a.get("description")),
                cve,
                score,
                a.get("severity"),
            )
        )
    return out
