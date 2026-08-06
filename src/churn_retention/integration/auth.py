"""OAuth2 client-credentials auth against Azure AD for a Dataverse application user.

Against a real tenant this targets `login.microsoftonline.com` with scope
`{environment}/.default`, per Microsoft's documented server-to-server flow for
a Dataverse application user (see docs/going_live.md for the app registration
+ security role steps). Against the mock server it hits its `/token` stand-in
instead -- same client code, different `use_mock_auth` setting.
"""

from __future__ import annotations

import time

import httpx
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from churn_retention.config import Settings

log = structlog.get_logger(__name__)


class DataverseAuthClient:
    def __init__(self, settings: Settings, http_client: httpx.Client | None = None):
        self._settings = settings
        self._http = http_client or httpx.Client(timeout=10.0)
        self._token: str | None = None
        self._expires_at: float = 0.0

    def get_token(self) -> str:
        # 60s safety margin so a token doesn't expire mid-request.
        if self._token and time.monotonic() < self._expires_at - 60:
            return self._token
        return self._fetch_token()

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        wait=wait_exponential(multiplier=0.5, max=5),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def _fetch_token(self) -> str:
        settings = self._settings
        if settings.use_mock_auth:
            response = self._http.post(f"{settings.dataverse_base_url}/token")
        else:
            token_url = (
                f"https://login.microsoftonline.com/{settings.azure_tenant_id}"
                "/oauth2/v2.0/token"
            )
            response = self._http.post(
                token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": settings.azure_client_id,
                    "client_secret": settings.azure_client_secret,
                    "scope": f"{settings.dataverse_base_url}/.default",
                },
            )
        response.raise_for_status()
        payload = response.json()

        self._token = payload["access_token"]
        self._expires_at = time.monotonic() + int(payload.get("expires_in", 3600))
        log.info("dataverse_token_acquired", mock=settings.use_mock_auth)
        return self._token
