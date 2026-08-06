"""FastAPI app emulating the slice of the Dataverse Web API this project integrates with.

Not a general Dataverse emulator -- it implements exactly the endpoints, headers
and error shapes `churn_retention.integration.dataverse_client` depends on, so
that client can be exercised in tests and locally without a real D365 tenant:

- POST   /token                          (stand-in for the Azure AD v2.0 token endpoint)
- GET    /api/data/v9.2/contacts          ($filter, $select, $top)
- GET    /api/data/v9.2/contacts({id})
- PATCH  /api/data/v9.2/contacts({id})    (If-Match optimistic concurrency)
- POST   /api/data/v9.2/tasks             (returns OData-EntityId header, no body)
- GET    /api/data/v9.2/tasks             (test/inspection helper, not part of the real contract)
- Header `X-Force-Throttle: 1` on any request forces one 429 with Retry-After,
  to exercise the client's retry/backoff path deterministically in tests.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response

from mock_dataverse.seed import seed_contacts

app = FastAPI(title="Mock Dataverse", version="v9.2")

_FAKE_TOKEN = "mock-dataverse-access-token"  # noqa: S105 -- test double, not a real secret

_state: dict[str, Any] = {
    "contacts": seed_contacts(),
    "tasks": {},
}


def reset_state(n: int = 60, seed: int = 7) -> None:
    """Used by tests to get a fresh, deterministic store per test."""
    _state["contacts"] = seed_contacts(n=n, seed=seed)
    _state["tasks"] = {}


def _require_auth(authorization: str | None) -> None:
    if authorization != f"Bearer {_FAKE_TOKEN}":
        raise HTTPException(status_code=401, detail="Missing or invalid bearer token")


def _maybe_throttle(x_force_throttle: str | None) -> None:
    if x_force_throttle == "1":
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": "1"},
        )


@app.post("/token")
def issue_token() -> dict:
    """Stand-in for POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token."""
    return {"access_token": _FAKE_TOKEN, "token_type": "Bearer", "expires_in": 3600}


def _parse_modifiedon_gt(filter_expr: str | None) -> str | None:
    """Support the one $filter shape the sync job actually sends: `modifiedon gt <iso>`."""
    if not filter_expr:
        return None
    parts = filter_expr.split(" gt ")
    if len(parts) == 2 and "modifiedon" in parts[0]:
        return parts[1].strip("'\"")
    return None


@app.get("/api/data/{version}/contacts")
def list_contacts(
    version: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_force_throttle: str | None = Header(default=None),
    filter: str | None = None,  # noqa: A002 -- OData query param name
    select: str | None = None,
    top: int | None = None,
) -> dict:
    _require_auth(authorization)
    _maybe_throttle(x_force_throttle)

    # FastAPI can't bind `$filter`/`$select`/`$top` as Python identifiers directly.
    query = request.query_params
    filter = filter if filter is not None else query.get("$filter")
    select = select if select is not None else query.get("$select")
    top = top if top is not None else (int(query["$top"]) if "$top" in query else None)

    contacts = list(_state["contacts"].values())

    modified_since = _parse_modifiedon_gt(filter)
    if modified_since:
        contacts = [c for c in contacts if c["modifiedon"] > modified_since]

    if select:
        wanted = set(select.split(","))
        contacts = [{k: v for k, v in c.items() if k in wanted} for c in contacts]

    if top is not None:
        contacts = contacts[:top]

    return {"@odata.context": "$metadata#contacts", "value": contacts}


@app.get("/api/data/{version}/contacts({contact_id})")
def get_contact(
    version: str,
    contact_id: str,
    authorization: str | None = Header(default=None),
    x_force_throttle: str | None = Header(default=None),
) -> Response:
    _require_auth(authorization)
    _maybe_throttle(x_force_throttle)

    contact = _state["contacts"].get(contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="contact not found")

    from fastapi.responses import JSONResponse

    body = {**contact, "@odata.etag": f'W/"{hash(str(contact)) & 0xFFFFFFFF}"'}
    return JSONResponse(content=body)


@app.patch("/api/data/{version}/contacts({contact_id})")
def patch_contact(
    version: str,
    contact_id: str,
    body: dict,
    authorization: str | None = Header(default=None),
    x_force_throttle: str | None = Header(default=None),
    if_match: str | None = Header(default=None),
) -> Response:
    _require_auth(authorization)
    _maybe_throttle(x_force_throttle)

    contact = _state["contacts"].get(contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="contact not found")

    if if_match is not None:
        current_etag = f'W/"{hash(str(contact)) & 0xFFFFFFFF}"'
        if if_match not in (current_etag, "*"):
            raise HTTPException(status_code=412, detail="Precondition failed: contact was modified")

    contact.update(body)
    contact["modifiedon"] = datetime.now(UTC).isoformat()
    return Response(status_code=204)


@app.post("/api/data/{version}/tasks")
def create_task(
    version: str,
    body: dict,
    response: Response,
    authorization: str | None = Header(default=None),
    x_force_throttle: str | None = Header(default=None),
) -> Response:
    _require_auth(authorization)
    _maybe_throttle(x_force_throttle)

    task_id = str(uuid.uuid4())
    _state["tasks"][task_id] = {
        "activityid": task_id,
        "createdon": datetime.now(UTC).isoformat(),
        **body,
    }
    response.headers["OData-EntityId"] = (
        f"{{base}}/api/data/{version}/tasks({task_id})"
    )
    response.status_code = 204
    return response


@app.get("/api/data/{version}/tasks")
def list_tasks(
    version: str,
    authorization: str | None = Header(default=None),
) -> dict:
    """Inspection helper for tests -- not part of the real Dataverse contract."""
    _require_auth(authorization)
    return {"value": list(_state["tasks"].values())}
