"""A minimal stand-in for a Dynamics 365 Dataverse environment's Web API.

Implements just enough of the real contract (OData response shape, ETag
concurrency, bearer-token auth, 429 throttling) that `churn_retention.integration`
code written against it is genuinely production-shaped -- see
docs/going_live.md for exactly what changes to point it at a real tenant.
"""
