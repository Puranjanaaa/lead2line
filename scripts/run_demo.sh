#!/usr/bin/env bash
# End-to-end demo: mock Dataverse + scoring API, one sync cycle, printed result.
#
# Usage: ./scripts/run_demo.sh
set -euo pipefail
cd "$(dirname "$0")/.."

export CHURN_DATAVERSE_BASE_URL="http://127.0.0.1:8001"
export CHURN_USE_MOCK_AUTH="true"

if [ ! -f "models/churn_model.joblib" ]; then
  echo "==> No trained model found, training on synthetic data..."
  uv run python scripts/train.py
fi

echo "==> Starting mock Dataverse on :8001"
uv run uvicorn mock_dataverse.server:app --port 8001 --log-level warning &
MOCK_PID=$!

echo "==> Starting scoring API on :8000"
uv run uvicorn churn_retention.api.main:app --port 8000 --log-level warning &
API_PID=$!

cleanup() {
  echo "==> Stopping demo services"
  kill "$MOCK_PID" "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "==> Waiting for services to be ready"
for i in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:8000/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "==> GET /health"
curl -s "http://127.0.0.1:8000/health" | python3 -m json.tool

echo "==> POST /sync/run  (pull recently-changed contacts from mock Dataverse, score, write back, open retention tasks)"
curl -s -X POST "http://127.0.0.1:8000/sync/run" | python3 -m json.tool

echo "==> GET /api/data/v9.2/tasks  (retention tasks the sync just created in the mock Dataverse store)"
curl -s -H "Authorization: Bearer mock-dataverse-access-token" \
  "http://127.0.0.1:8001/api/data/v9.2/tasks" | python3 -m json.tool
