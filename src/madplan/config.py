"""Settings from environment variables (or a .env file loaded by your process manager)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    # How to reach handle-mcp: "url" (hosted), "stdio" (start it ourselves) or "demo".
    store_mode: str = "demo"
    handle_mcp_url: str | None = None
    handle_mcp_token: str | None = None
    handle_mcp_command: str = "uvx handle-mcp@1.19.0"
    # The service that logs in to the stores (deploy/store_login.py). Empty: no login in the app.
    store_login_url: str | None = None
    # handle-mcp without any login, for the other households (offers and public prices only).
    # Empty: no other households can be invited, except in demo mode.
    guest_mcp_url: str | None = None
    # The service that uses the other households' own, locked logins (deploy/guest_stores.py).
    # Empty: they cannot log in to stores, and shop from the list.
    guest_store_url: str | None = None
    # A proxy with a Danish address, for BilkaToGo's and REMA 1000's ingredient lists. Empty: direct.
    store_proxy: str | None = None
    # Where the profile and plans are saved.
    data_dir: Path = field(default_factory=lambda: Path("data"))
    # Where the nightly backups of what the households have saved are put. None: no backups.
    backup_dir: Path | None = None
    # Token the app sends as "Authorization: Bearer ...". Empty: no check (only for local use).
    api_token: str | None = None
    cors_origins: list[str] = field(default_factory=list)
    # The app's address, e.g. https://madplan.example.dk. Passkeys are tied to it. Empty: taken
    # from the request (Host and X-Forwarded-Proto from the proxy).
    public_url: str | None = None
    # Optional AI suggestions (ai.py). Empty key: off. Never shown, logged or sent to the app.
    ai_key: str | None = field(default=None, repr=False)
    ai_model: str | None = None
    ai_monthly_usd: float = 1.0

    @classmethod
    def from_env(cls) -> Settings:
        url = os.environ.get("HANDLE_MCP_URL") or None
        mode = os.environ.get("MADPLAN_STORE_MODE") or ("url" if url else "demo")
        origins = [o.strip() for o in os.environ.get("MADPLAN_CORS_ORIGINS", "").split(",")]
        return cls(
            store_mode=mode,
            handle_mcp_url=url,
            handle_mcp_token=os.environ.get("HANDLE_MCP_TOKEN") or None,
            handle_mcp_command=os.environ.get("HANDLE_MCP_COMMAND", "uvx handle-mcp@1.19.0"),
            store_login_url=os.environ.get("STORE_LOGIN_URL") or None,
            guest_mcp_url=os.environ.get("HANDLE_MCP_GUEST_URL") or None,
            guest_store_url=os.environ.get("GUEST_STORES_URL") or None,
            store_proxy=os.environ.get("STORE_PROXY") or None,
            data_dir=Path(os.environ.get("MADPLAN_DATA_DIR", "data")),
            backup_dir=Path(d) if (d := os.environ.get("MADPLAN_BACKUP_DIR")) else None,
            api_token=os.environ.get("MADPLAN_API_TOKEN") or None,
            cors_origins=[o for o in origins if o],
            public_url=os.environ.get("MADPLAN_PUBLIC_URL") or None,
            ai_key=(os.environ.get("ANTHROPIC_API_KEY") or "").strip() or None,
            ai_model=os.environ.get("MADPLAN_AI_MODEL") or None,
            ai_monthly_usd=float(os.environ.get("MADPLAN_AI_MONTHLY_USD") or 1),
        )
