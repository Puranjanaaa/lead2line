"""Typed client for the slice of the Dataverse Web API this project needs.

Deliberately thin: it knows how to authenticate, page/filter contacts, patch
them with optimistic concurrency, and log a retention task -- not a general
Dataverse ORM. Retries respect the `Retry-After` header Dataverse sends on
429 (throttling) and 503 (service protection limits), rather than blind
exponential backoff, because ignoring that header is a common way to make
throttling worse under load.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from churn_retention.config import Settings
from churn_retention.data.schema import RAW_FEATURE_FIELDS, ContactRecord
from churn_retention.integration.auth import DataverseAuthClient

log = structlog.get_logger(__name__)

_CONTACT_SELECT_FIELDS = [
    "contactid",
    "fullname",
    "modifiedon",
    *RAW_FEATURE_FIELDS,
]


class DataverseThrottled(Exception):
    """Raised on a 429/503 response; carries the server-specified backoff."""

    def __init__(self, retry_after_seconds: float):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"Dataverse throttled request, retry after {retry_after_seconds}s")


class DataverseConcurrencyError(Exception):
    """Raised on a 412 -- the record was modified since it was last read."""


def _wait_respecting_retry_after(retry_state: Any) -> float:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    if isinstance(exc, DataverseThrottled):
        return exc.retry_after_seconds
    return wait_exponential(multiplier=0.5, max=8)(retry_state)


class DataverseClient:
    def __init__(
        self,
        settings: Settings,
        auth_client: DataverseAuthClient | None = None,
        http_client: httpx.Client | None = None,
    ):
        self._settings = settings
        self._auth = auth_client or DataverseAuthClient(settings)
        self._http = http_client or httpx.Client(timeout=15.0)

    def _headers(self, extra: dict | None = None) -> dict:
        headers = {
            "Authorization": f"Bearer {self._auth.get_token()}",
            "Accept": "application/json",
            "OData-MaxVersion": "4.0",
            "OData-Version": "4.0",
            "Content-Type": "application/json; charset=utf-8",
        }
        if extra:
            headers.update(extra)
        return headers

    @retry(
        retry=retry_if_exception_type((DataverseThrottled, httpx.TransportError)),
        wait=_wait_respecting_retry_after,
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _send(self, request: httpx.Request) -> httpx.Response:
        response = self._http.send(request)
        if response.status_code in (429, 503):
            retry_after = float(response.headers.get("Retry-After", "1"))
            raise DataverseThrottled(retry_after)
        if response.status_code == 412:
            raise DataverseConcurrencyError(response.text)
        response.raise_for_status()
        return response

    def get_contacts_modified_since(
        self, since: datetime, top: int = 50
    ) -> list[ContactRecord]:
        params = {
            "$select": ",".join(_CONTACT_SELECT_FIELDS),
            "$filter": f"modifiedon gt {since.isoformat()}",
            "$top": str(top),
        }
        request = self._http.build_request(
            "GET",
            f"{self._settings.dataverse_api_base}/contacts",
            params=params,
            headers=self._headers(),
        )
        response = self._send(request)
        rows = response.json()["value"]
        contacts = [ContactRecord.model_validate(row) for row in rows]
        log.info("dataverse_contacts_fetched", count=len(contacts), since=since.isoformat())
        return contacts

    def update_contact_score(
        self,
        contact_id: str,
        fields: dict[str, Any],
        etag: str | None = None,
    ) -> None:
        request = self._http.build_request(
            "PATCH",
            f"{self._settings.dataverse_api_base}/contacts({contact_id})",
            json=fields,
            headers=self._headers({"If-Match": etag} if etag else None),
        )
        self._send(request)
        log.info("dataverse_contact_updated", contact_id=contact_id, fields=list(fields))

    def create_retention_task(self, contact_id: str, subject: str, description: str) -> None:
        body = {
            "subject": subject,
            "description": description,
            "regardingobjectid_contact@odata.bind": f"/contacts({contact_id})",
        }
        request = self._http.build_request(
            "POST",
            f"{self._settings.dataverse_api_base}/tasks",
            json=body,
            headers=self._headers(),
        )
        self._send(request)
        log.info("dataverse_retention_task_created", contact_id=contact_id)
