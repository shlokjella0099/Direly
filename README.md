# DIRELY

> **Tagline:** Detect the regression. Diagnose the likely cause. Verify the fix.

DIRELY is an intelligent developer tool for detecting, diagnosing, and verifying AI-agent regressions. It compares agent versions, detects performance regressions, clusters similar errors, identifies changed components (tool schemas, prompts) that explain failures with supporting evidence, and verifies fixes by replaying identical test cases.

---

## 🚀 The 12 DIRELY Features

1. **Version and Performance Comparison:** Compare pass rates, latency deltas, token usage, and costs between baseline and candidate versions.
2. **Failure Pattern Detection:** Deterministic clustering of unhandled errors and tool failures with normalized signatures.
3. **Evidence-Based Culprit Finder:** Automatically identifies breaking tool schema changes (e.g. `order_id` → `orderId`) and system prompt mutations, ranking culprits with confidence scores and linking supporting event IDs.
4. **Flaky Failure Detection:** Detects non-deterministic test cases that flip between pass and fail on the same version.
5. **Impact & Blast-Radius Analysis:** Measures test suite footprint, affected tool domains, and assigns severity ratings (`CRITICAL`, `HIGH`, `MODERATE`, `LOW`).
6. **Regression Replay:** Re-executes the exact failing test cases from a regressed version against a fix candidate.
7. **Fix Verification:** Verifies whether all previously failing cases pass after the fix is applied.
8. **Evidence-Based Release Verdict:** Clear CI/CD decision gate: `GO`, `NO_GO`, or `REVIEW_REQUIRED` with reasons.
9. **MongoDB-Powered History & Reliability:** Real MongoDB Atlas storage across `projects`, `versions`, `runs`, `events`, and `findings` with unique indexing on `eventId`.
10. **Live Diagnosis Dashboard:** Interactive dark-mode React + Vite frontend for inspecting regressions and replaying fixes in real time.
11. **Sensitive-Data Protection & Redaction:** Automatically scrubs API keys, bearer tokens, passwords, and PII from event payloads and stack traces.
12. **Plain-English Diagnosis:** Translates complex telemetry and diffs into an executive briefing and actionable recommendation.

---

## 🛠 Tech Stack

- **Frontend:** React + Vite + Lucide Icons
- **Backend:** Python 3.13 / 3.14 + FastAPI + Pydantic v2
- **Database:** MongoDB Atlas (or local MongoDB 7.0 via PyMongo)
- **Engine:** Deterministic Python statistical & structural correlation engine

---

## 📦 Database Collections & Indexes

| Collection | Key Fields | Indexes |
|---|---|---|
| `events` | `eventId`, `runId`, `versionId`, `testCaseId`, `type`, `status`, `timestamp`, `inputPayload`, `outputPayload`, `error` | **`eventId` (Unique)**, `runId`, `versionId`, `testCaseId`, `type`, `status`, `timestamp` |
| `runs` | `runId`, `versionId`, `projectId`, `testCaseId`, `status`, `latencyMs`, `tokensUsed`, `cost`, `errorMessage` | **`runId` (Unique)**, `versionId`, `projectId`, `status`, `startedAt` |
| `versions` | `versionId`, `projectId`, `name`, `commitSha`, `agentConfig`, `createdAt` | **`versionId` (Unique)**, `projectId`, `createdAt` |
| `findings` | `findingId`, `versionId`, `baseVersionId`, `verdict`, `topCulprit`, `createdAt` | `versionId`, `baseVersionId`, `createdAt` |
| `projects` | `projectId`, `name`, `description`, `createdAt` | **`projectId` (Unique)** |

---

## 📡 API Contract (End-to-End Endpoints)

### 1. `GET /health`
Returns system status and MongoDB Atlas connection details.
```json
{
  "status": "ok",
  "service": "DIRELY",
  "tagline": "Detect the regression. Diagnose the likely cause. Verify the fix.",
  "version": "1.0.0",
  "database": {
    "status": "connected",
    "mode": "mongodb-atlas/direct",
    "database_name": "direly",
    "collections": ["projects", "versions", "runs", "events", "findings"]
  }
}
```

### 2. `POST /api/runs`
Ingests an agent execution run and its granular event traces. Redacts sensitive parameters and prevents duplicate `eventId` insertions.
```json
{
  "run": {
    "runId": "run_test_101",
    "versionId": "version-b",
    "testCaseId": "order-scenario-101",
    "status": "FAILED",
    "latencyMs": 850.0,
    "tokensUsed": 490,
    "errorMessage": "Missing required parameter 'orderId'"
  },
  "events": [
    {
      "eventId": "ev_b_order_101_tool",
      "runId": "run_test_101",
      "versionId": "version-b",
      "testCaseId": "order-scenario-101",
      "type": "tool_call",
      "name": "order_details",
      "status": "FAILURE",
      "inputPayload": { "order_id": "ord_8001", "auth_token": "[REDACTED]" },
      "error": {
        "type": "SchemaValidationError",
        "message": "Missing required parameter 'orderId'. Unexpected argument 'order_id' received."
      }
    }
  ]
}
```

### 3. `GET /api/versions`
Lists all registered agent versions with calculated pass rates and latency aggregates.

### 4. `GET /api/compare?baseVersion=A&targetVersion=B`
Executes complete regression analysis:
- Calculates pass rate delta, latency delta, token delta
- Clusters failure patterns
- Ranks breaking culprits (e.g. `order_id` → `orderId`)
- Assesses blast radius and release verdict (`NO_GO` / `GO`)
- Generates plain-English developer diagnosis

### 5. `GET /api/findings?versionId=B`
Retrieves stored diagnostic findings and returns actual supporting event documents for deep inspection.

### 6. `POST /api/replay`
Reruns the failed test cases of `targetVersionId` against candidate `fixVersionId`.
```json
{
  "baseVersionId": "version-a",
  "targetVersionId": "version-b",
  "fixVersionId": "version-c"
}
```
**Response:**
```json
{
  "replayRunId": "replay_a8b9c1d2",
  "verdict": "FIX_VERIFIED",
  "replayedCasesCount": 7,
  "passedCount": 7,
  "failedCount": 0,
  "passRate": 100.0,
  "resolvedFailures": [
    "test-order-scenario-101",
    "test-order-scenario-102",
    "test-order-scenario-103",
    "test-order-scenario-104",
    "test-order-scenario-105",
    "test-order-scenario-106",
    "test-order-scenario-107"
  ],
  "message": "Fix Verified! All 7 previously failing test cases passed successfully under candidate 'version-c'."
}
```

---

## ⚡ Quick Start & Hackathon Demo

### 1. Backend Setup
```bash
# Navigate to backend and activate virtualenv
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure environment (Atlas or Local MongoDB)
cp .env.example .env

# Seed the Hackathon Demo Scenario
python demo/seed_demo.py

# Start Backend Server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend Setup
```bash
# In a separate terminal
cd frontend
npm install
npm run dev
```
Open **`http://localhost:5173`** to interact with the Live Diagnosis Dashboard.

### 3. Running Automated Tests
```bash
cd /Users/pujasvijella/Downloads/Direly
PYTHONPATH=backend ./backend/venv/bin/pytest backend/tests/test_api.py -v
```

---

## 🎬 Hackathon Review 2 Demo Script

1. **Step 1 - Detect:**
   - Select **Baseline Version (Version A)** vs **Candidate Version (Version B)**.
   - Observe **Pass Rate Drop from 100% to 30%** (-70.0% regression).
   - Banner displays **⛔ NO_GO: BLOCK RELEASE**.

2. **Step 2 - Diagnose:**
   - Review **Plain-English Diagnosis Briefing**.
   - Check **Rank #1 Culprit**: `Schema Mismatch in 'order_details' (order_id -> orderId)` (95% confidence).
   - Click any **Supporting Event ID** badge (`ev_b_test-order-scenario-101_tool`) to inspect the real event payload and redacted auth token.
   - Review the correlation disclaimer: *"Diagnostic findings reflect observed structural correlation; inspect diff to confirm root causation."*

3. **Step 3 - Verify:**
   - Click **"Verify Fix via Replay"** against **Version C**.
   - The replay engine executes all 7 previously failed scenarios under Version C's corrected schema.
   - Observe **✅ FIX_VERIFIED** verdict with 100% pass rate and all 7 resolved scenarios confirmed.
