"""Settings for the HubSpot dashboard extraction pipeline."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # HubSpot private-app token
    HUBSPOT_SERVICE_KEY: str

    DATABASE_URL: str
    DATABASE_URL_READONLY: str = ""

    OPENAI_API_KEY: str = ""

    # HubSpot search API allows up to 200 results per page
    TICKET_PAGE_SIZE: int = 200

    # Wootric NPS. Left blank means the NPS sync no-ops (see
    # wootric_pipeline.pipeline.run_incremental) rather than failing startup.
    WOOTRIC_CLIENT_ID: str = ""
    WOOTRIC_CLIENT_SECRET: str = ""
    WOOTRIC_API_BASE: str = "https://api.wootric.com"

    # Redash (VPN-only). Empty key = run_query raises RedashError instead of failing startup.
    REDASH_API_KEY: str = ""
    REDASH_BASE_URL: str = "https://he-metrics.hackerearth.com"

    # Refund auto-review (refund_pipeline). Off = dry run: decisions are computed and logged
    # but nothing is written to HubSpot. Flip on only after reviewing the dry-run output.
    REFUND_AUTOMATION_ENABLED: bool = False
    REFUND_AMOUNT_LIMIT: float = 400.0  # USD; refunds above this are sent back to Open

    # Security advisories (advisory_pipeline). Model/Slack settings are optional: without
    # OPENAI_API_KEY unscored news items are skipped; without the webhook (or with the flag off)
    # flagged advisories only show on the dashboard and nothing is posted.
    ADVISORY_POLLING_ENABLED: bool = True
    ADVISORY_LLM_MODEL: str = "gpt-4o-mini"
    ADVISORY_LLM_DAILY_CALLS: int = 200
    ADVISORY_SLACK_ENABLED: bool = False
    ADVISORY_SLACK_WEBHOOK_URL: str = ""
    # Alternative to the webhook: a bot token (xoxb-...) plus the channel ID it posts to. The bot must be in the channel.
    ADVISORY_SLACK_BOT_TOKEN: str = ""
    ADVISORY_SLACK_CHANNEL_ID: str = ""
    # Raw Slack mention text prepended to P0 posts, e.g. "<@U123> <@U456>".
    ADVISORY_SLACK_MENTIONS: str = ""
    # Extra mention for KEV entries (registry: ITOps is paged directly), e.g. "<@U789>".
    ADVISORY_SLACK_KEV_MENTIONS: str = ""
    NVD_API_KEY: str = ""
    GITHUB_TOKEN: str = ""

    # Auth (Google OAuth)
    USER_SECRET: str
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    FRONTEND_URL: str
    API_BASE_URL: str
    ENVIRONMENT: str
    # Comma-separated Google account emails allowed to sign in. Empty means
    # anyone with a Google account can sign in (current/dev behavior).
    ALLOWED_EMAILS: str = ""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="allow"
    )


settings = Settings()
