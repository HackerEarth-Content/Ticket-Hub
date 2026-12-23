import asyncio
import json
from datetime import UTC, datetime

from advisory_pipeline import llm
from advisory_pipeline.engine import (
    NEEDS_AI,
    classify,
    more_urgent,
    primary_id,
)
from advisory_pipeline.parsers import Item, parse_feed, parse_kev, parse_nvd
from core.config import settings


def item(**kw):
    base = dict(source_id="x", guid="g", title="t", url=None, published=None)
    return Item(**{**base, **kw})


def test_hard_signals_set_priority():
    assert classify(item(kev=True)).priority == "P0"
    assert classify(item(cvss=9.8)).priority == "P0"
    assert classify(item(severity="critical")).priority == "P0"
    assert classify(item(cvss=7.5)).priority == "P1"
    assert (
        classify(item(cvss=5.0), epss=0.2).priority == "P1"
    )  # EPSS lifts a middling score
    assert classify(item(cvss=5.0), epss=0.01) is None


def test_firehose_feeds_flag_only_on_kev_or_epss():
    assert classify(item(cvss=9.8), require_epss=True) is None
    assert classify(item(severity="critical"), epss=0.01, require_epss=True) is None
    assert classify(item(cvss=5.0), epss=0.3, require_epss=True).priority == "P1"
    assert classify(item(kev=True), require_epss=True).priority == "P0"


def test_unscored_goes_to_ai_and_epss_alone_does_not_skip_it():
    assert classify(item()) == NEEDS_AI
    assert classify(item(), epss=0.01) == NEEDS_AI


def test_dedupe_key_and_escalation():
    assert primary_id(item(cve_ids=["CVE-2026-1"])) == "CVE-2026-1"
    assert primary_id(item(cve_ids=["CVE-1", "CVE-2"])) == "x:g"
    assert primary_id(item()) == "x:g"
    assert more_urgent("P0", "P1") and not more_urgent("P1", "P0")


def test_parse_rss_and_atom():
    rss = "<rss><channel><item><title>CVE-2026-1234 bad</title><link>http://a</link><guid>1</guid><pubDate>Mon, 16 Nov 2026 10:00:00 -0500</pubDate><description>&lt;b&gt;hi&lt;/b&gt;</description></item></channel></rss>"
    (r,) = parse_feed("s", rss)
    assert r.cve_ids == ["CVE-2026-1234"] and r.url == "http://a" and r.summary == "hi"
    assert r.published == datetime(2026, 11, 16, 15, 0, tzinfo=UTC)
    atom = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><id>i</id><link rel="alternate" href="http://b"/><updated>2026-11-16T10:00:00Z</updated></entry></feed>'
    (a,) = parse_feed("s", atom)
    assert a.url == "http://b" and a.guid == "i" and a.published.year == 2026


def test_parse_kev_and_nvd():
    (k,) = parse_kev(
        json.dumps(
            {
                "vulnerabilities": [
                    {
                        "cveID": "CVE-2026-9",
                        "vulnerabilityName": "Foo RCE",
                        "dateAdded": "2026-11-16",
                    }
                ]
            }
        )
    )
    assert k.kev and k.cve_ids == ["CVE-2026-9"]
    nvd = {
        "vulnerabilities": [
            {
                "cve": {
                    "id": "CVE-2026-7",
                    "published": "2026-11-16T10:00:00.000",
                    "descriptions": [{"lang": "en", "value": "d"}],
                    "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.1}}]},
                }
            }
        ]
    }
    assert parse_nvd(json.dumps(nvd))[0].cvss == 9.1


def test_llm_without_key_reports_failure_so_items_are_retried_later():
    settings.OPENAI_API_KEY = ""
    assert asyncio.run(llm.classify_items([item()])) == ({}, {0})
    assert asyncio.run(llm.classify_items([])) == ({}, set())


def test_llm_retries_five_times_then_gives_up(monkeypatch):
    calls = []

    class Boom:
        class chat:
            class completions:
                @staticmethod
                async def create(**_):
                    calls.append(1)
                    raise RuntimeError("429")

    async def no_sleep(_):
        pass

    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm, "AsyncOpenAI", lambda **_: Boom)
    settings.OPENAI_API_KEY = "k"
    assert asyncio.run(llm.classify_items([item()])) == ({}, {0})
    assert len(calls) == 5


def test_llm_recovers_on_a_later_attempt(monkeypatch):
    calls = []

    class Msg:
        content = '{"results":[{"n":0,"title":"t","component":"AWS","priority":"P0","reason":"exploited"}]}'

    class Resp:
        choices = [type("C", (), {"message": Msg})]

    class Flaky:
        class chat:
            class completions:
                @staticmethod
                async def create(**_):
                    calls.append(1)
                    if len(calls) < 3:
                        raise RuntimeError("503")
                    return Resp

    async def no_sleep(_):
        pass

    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm, "AsyncOpenAI", lambda **_: Flaky)
    settings.OPENAI_API_KEY = "k"
    out, failed = asyncio.run(llm.classify_items([item()]))
    assert not failed and out[0].priority == "P0" and len(calls) == 3


def test_feed_with_dtd_or_entities_is_rejected():
    import pytest

    bomb = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "x">]><rss><channel><item><title>&a;</title></item></channel></rss>'
    with pytest.raises(ValueError):
        parse_feed("s", bomb)


def test_non_http_links_are_dropped():
    from advisory_pipeline.parsers import safe_url

    assert (
        safe_url("javascript:alert(1)") is None and safe_url("data:text/html,x") is None
    )
    assert safe_url(" https://a.example/x ") == "https://a.example/x"
    rss = "<rss><channel><item><title>t</title><link>javascript:alert(1)</link></item></channel></rss>"
    assert parse_feed("s", rss)[0].url is None


def test_slack_message_neutralises_feed_text_and_tags_only_p0():
    from types import SimpleNamespace as N

    from advisory_pipeline import slack

    settings.ADVISORY_SLACK_MENTIONS = "<@UOWNER>"
    base = dict(
        kev=False,
        cvss=None,
        epss=None,
        url=None,
        reason="<@UATTACKER>",
        sources=[{"name": "F"}],
        affected_tools=[],
    )
    p0 = slack.format_advisory(N(priority="P0", title="<!channel> hi", **base))
    assert "<!channel>" not in p0 and "<@UATTACKER>" not in p0 and "cc <@UOWNER>" in p0
    assert "cc" not in slack.format_advisory(N(priority="P1", title="t", **base))


def test_urls_cannot_break_out_of_a_slack_link():
    from types import SimpleNamespace as N

    from advisory_pipeline import slack
    from advisory_pipeline.parsers import safe_url

    evil = "https://a.example/x><!channel><https://b.example/y|click"
    assert safe_url(evil) is None and safe_url("https://a.example/a b") is None
    msg = slack.format_advisory(
        N(
            priority="P1",
            title="t",
            url=evil,
            kev=False,
            cvss=None,
            epss=None,
            reason=None,
            sources=[{"name": "F"}],
            affected_tools=[],
        )
    )
    assert "<!channel>" not in msg and "|click" not in msg
    assert safe_url("https://a.example/p?q=1&r=2") == "https://a.example/p?q=1&r=2"


def test_slack_message_names_affected_tools():
    from types import SimpleNamespace as N

    from advisory_pipeline import slack

    msg = slack.format_advisory(
        N(
            priority="P1",
            title="t",
            url=None,
            kev=False,
            cvss=None,
            epss=None,
            reason=None,
            sources=[{"name": "F"}],
            affected_tools=["Zoom", "<!here>"],
        )
    )
    assert "Affects our tools: Zoom, &lt;!here&gt;" in msg


def test_kev_text_carries_vendor_and_product_for_tool_matching():
    from advisory_pipeline.parsers import parse_kev
    from dashboard.it_tools import match_tools

    payload = '{"vulnerabilities":[{"cveID":"CVE-2026-1","vendorProject":"Sophos","product":"Firewall","vulnerabilityName":"Authentication Bypass","dateAdded":"2026-12-01","shortDescription":"Allows remote code execution."}]}'
    it = parse_kev(payload)[0]
    assert match_tools(
        f"{it.title} {it.summary}", [("Sophos Firewall", ["sophos firewall"])]
    ) == ["Sophos Firewall"]


def test_tool_watch_scores_only_and_builds_one_search_per_name():
    from advisory_pipeline.parsers import Item
    from advisory_pipeline.tool_watch import decide, search_terms

    assert search_terms([("A", ["x", "y"]), ("B", ["y"])]) == ["x", "y"]
    base = dict(source_id="nvd", guid="g", title="t", url=None, published=None)
    assert decide(Item(**base, cvss=9.8)).priority == "P0"
    assert (
        decide(Item(**base, cvss=7.5)) is None
    )  # High alone is not enough (Patch Tuesday noise)
    assert decide(Item(**base, cvss=7.5), (0.4, 0.97)).priority == "P1"
    assert decide(Item(**base, cvss=5.0)) is None
    assert decide(Item(**base)) is None  # unscored: wait for NVD analysis


def test_slack_post_uses_bot_token_and_reports_slack_errors(monkeypatch):
    import asyncio

    import httpx

    from advisory_pipeline import slack
    from core.config import settings

    for k, v in dict(
        ADVISORY_SLACK_ENABLED=True,
        ADVISORY_SLACK_BOT_TOKEN="xoxb-t",
        ADVISORY_SLACK_CHANNEL_ID="C1",
        ADVISORY_SLACK_WEBHOOK_URL="",
    ).items():
        monkeypatch.setattr(settings, k, v)
    seen = {}

    def handler(request):
        seen["auth"], seen["body"] = request.headers["authorization"], request.read()
        return httpx.Response(200, json=seen.get("reply"))

    real = httpx.AsyncClient
    monkeypatch.setattr(
        slack.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    )
    monkeypatch.setattr(slack, "_ATTEMPTS", 1)
    assert slack.enabled()
    seen["reply"] = {"ok": True}
    assert asyncio.run(slack.post("hi")) is True
    assert seen["auth"] == "Bearer xoxb-t" and b'"C1"' in seen["body"]
    seen["reply"] = {"ok": False, "error": "not_in_channel"}
    assert (
        asyncio.run(slack.post("hi")) is False
    )  # HTTP 200 but Slack refused: not reported as sent


def test_slack_failure_logs_never_contain_the_webhook_url(monkeypatch):
    import asyncio

    import httpx

    from advisory_pipeline import slack
    from core.config import settings

    secret = "https://hooks.slack.com/services/T000/B000/SECRETSECRET"
    for k, v in dict(
        ADVISORY_SLACK_ENABLED=True,
        ADVISORY_SLACK_WEBHOOK_URL=secret,
        ADVISORY_SLACK_BOT_TOKEN="",
        ADVISORY_SLACK_CHANNEL_ID="",
    ).items():
        monkeypatch.setattr(settings, k, v)
    real = httpx.AsyncClient
    monkeypatch.setattr(
        slack.httpx,
        "AsyncClient",
        lambda **kw: real(
            transport=httpx.MockTransport(lambda r: httpx.Response(404)), **kw
        ),
    )
    monkeypatch.setattr(slack, "_ATTEMPTS", 1)
    logged = []
    monkeypatch.setattr(
        slack.logger, "warning", lambda *a, **kw: logged.append((a, kw))
    )
    assert asyncio.run(slack.post("hi")) is False
    assert (
        logged
        and "SECRETSECRET" not in repr(logged)
        and logged[0][1]["why"] == "http_404"
    )


def test_llm_rejects_swapped_verdicts_and_unlisted_components(monkeypatch):
    async def fake(*_):
        v = dict(priority="P0", reason="r")
        return [
            dict(v, n=0, title="Linux flaw", component="Linux"),  # belongs to item 1
            dict(v, n=1, title="Linux flaw", component="Linux"),
            dict(v, n=2, title="Other breach", component="none"),
        ]

    monkeypatch.setattr(llm, "_call", fake)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "k")
    items = [item(title=t) for t in ("Acronis flaw", "Linux flaw", "Other breach")]
    out, failed = asyncio.run(llm.classify_items(items))
    assert list(out) == [1] and out[1].reason == "Linux: r"
    assert failed == {0}  # item 0 got no trustworthy answer, so it is retried
    asyncio.run(llm.classify_items(items))
    assert not asyncio.run(llm.classify_items(items))[1]  # third miss: give up


def test_scored_items_need_something_of_ours(monkeypatch):
    from advisory_pipeline import job
    from advisory_pipeline.sources import BY_ID

    async def no_epss(*_):
        return {}

    monkeypatch.setattr(job, "fetch_epss", no_epss)
    items = [
        item(title="Foo router RCE", kev=True),
        item(title="Django RCE", kev=True),
        item(title="Sophos Firewall bypass", kev=True),
    ]
    flagged, _ = asyncio.run(
        job._score(None, BY_ID["kev"], items, [("Sophos", ["sophos firewall"])])
    )
    assert [d.reason.split(":")[0] for _, d, _ in flagged] == ["Django", "Sophos"]


def test_weekly_summary_due_from_monday_nine_ist():
    from types import SimpleNamespace as N

    from advisory_pipeline import weekly

    def at(day, hour):
        return datetime(2026, 12, day, hour, tzinfo=weekly.IST)

    assert weekly.due_week(at(23, 12)) is None  # before the first one
    assert weekly.due_week(at(28, 8)) is None
    monday = weekly.due_week(at(28, 9))
    assert monday == weekly.due_week(at(30, 1)) == at(28, 0).date()  # catch-up
    assert "No advisories" in weekly.format_summary(monday, [], [])
    a = N(priority="P0", title="<!channel>", url=None, reason=None, status="open")
    msg = weekly.format_summary(monday, [a], [])
    assert (
        "21 Dec to 27 Dec" in msg and "1 P0 · 0 P1" in msg and "<!channel>" not in msg
    )
