FROM python:3.11-slim AS base

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY mock_dataverse ./mock_dataverse
COPY scripts ./scripts

RUN uv pip install --system .

# Baked in at build time so the image is runnable standalone; in a real
# deployment the model would instead be pulled from a model registry/blob
# store at container start, versioned independently of the app image.
RUN python scripts/train.py

EXPOSE 8000

CMD ["uvicorn", "churn_retention.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
