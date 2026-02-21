"""
Lightweight API-key auth for external integrations.

Backwards compatible:
- If `SQLBOT_API_KEY` is unset/empty, all requests are allowed.
- If set, clients must send header `X-SQLBOT-KEY: <SQLBOT_API_KEY>`.
"""

from fastapi import Header, HTTPException, status

from backend.core.config import settings


def require_sqlbot_api_key(
    x_sqlbot_key: str | None = Header(default=None, alias="X-SQLBOT-KEY"),
) -> None:
    expected = (settings.SQLBOT_API_KEY or "").strip()
    if not expected:
        return

    provided = (x_sqlbot_key or "").strip()
    if provided != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )

