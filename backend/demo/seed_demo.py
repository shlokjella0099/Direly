import os
import sys
from pathlib import Path
from datetime import datetime, timezone

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.database import db_manager, get_db
from app.models import RunModel, EventModel
from app.engine.redaction import redact_sensitive_data

def seed_demo_data():
    """
    Populates MongoDB with the exact Hackathon Demo scenario:
    - Version A: Stable Order Support Agent (100% pass rate, tool expects 'order_id')
    - Version B: Regressed Order Support Agent (30% pass rate, schema expects 'orderId' but agent transmits 'order_id')
    - Version C: Fix Candidate (Ready for replay verification)
    """
    print("Connecting to database...")
    db_manager.connect()
    db = get_db()

    print(f"Database status: {db_manager.get_status()}")

    # Clear previous demo data
    print("Clearing previous demo records...")
    db.projects.delete_many({"projectId": "order-support-service"})
    db.versions.delete_many({"projectId": "order-support-service"})
    db.runs.delete_many({"projectId": "order-support-service"})
    db.events.delete_many({"versionId": {"$in": ["version-a", "version-b", "version-c"]}})
    db.findings.delete_many({"versionId": {"$in": ["version-a", "version-b", "version-c"]}})

    # 1. Project metadata
    project_doc = {
        "projectId": "order-support-service",
        "name": "Order Support AI Assistant",
        "description": "Production customer service conversational agent handling tracking, returns, and FAQs.",
        "createdAt": datetime.now(timezone.utc).isoformat()
    }
    db.projects.insert_one(project_doc)

    # 2. Version A (Stable Baseline)
    version_a_doc = {
        "versionId": "version-a",
        "projectId": "order-support-service",
        "name": "Version A (v1.0 - Stable Baseline)",
        "commitSha": "a8f3b91",
        "description": "Stable release with matching tool schema order_id.",
        "createdAt": "2026-10-09T10:00:00Z",
        "agentConfig": {
            "modelName": "gemini-1.5-pro",
            "temperature": 0.2,
            "systemPrompt": "You are a customer order assistant. To retrieve order information, always call order_details with parameter order_id.",
            "toolSchemas": [
                {
                    "name": "order_details",
                    "description": "Retrieve shipping status, item list, and fulfillment state for an order.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "order_id": {"type": "string", "description": "Unique order identifier"}
                        },
                        "required": ["order_id"]
                    }
                }
            ]
        }
    }
    db.versions.insert_one(version_a_doc)

    # 3. Version B (Regressed)
    # Breaking change: schema renamed parameter to orderId, agent caller not updated
    version_b_doc = {
        "versionId": "version-b",
        "projectId": "order-support-service",
        "name": "Version B (v1.1 - Schema Refactor Regression)",
        "commitSha": "c4d7e22",
        "description": "Refactored tool schema to camelCase orderId, but agent prompt/call still sends snake_case order_id.",
        "createdAt": "2026-10-10T09:30:00Z",
        "agentConfig": {
            "modelName": "gemini-1.5-pro",
            "temperature": 0.2,
            "systemPrompt": "You are a customer order assistant. To retrieve order information, call order_details with parameter order_id.", # Mismatch!
            "toolSchemas": [
                {
                    "name": "order_details",
                    "description": "Retrieve shipping status, item list, and fulfillment state for an order.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "orderId": {"type": "string", "description": "Unique order identifier"}
                        },
                        "required": ["orderId"]
                    }
                }
            ]
        }
    }
    db.versions.insert_one(version_b_doc)

    # 4. Version C (Fix Candidate)
    version_c_doc = {
        "versionId": "version-c",
        "projectId": "order-support-service",
        "name": "Version C (v1.2 - Verified Fix)",
        "commitSha": "f9012a8",
        "description": "Resolved tool schema mismatch by aligning agent caller and prompt to orderId.",
        "createdAt": "2026-10-10T14:00:00Z",
        "agentConfig": {
            "modelName": "gemini-1.5-pro",
            "temperature": 0.2,
            "systemPrompt": "You are a customer order assistant. To retrieve order information, always call order_details with parameter orderId.",
            "toolSchemas": [
                {
                    "name": "order_details",
                    "description": "Retrieve shipping status, item list, and fulfillment state for an order.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "orderId": {"type": "string", "description": "Unique order identifier"}
                        },
                        "required": ["orderId"]
                    }
                }
            ]
        }
    }
    db.versions.insert_one(version_c_doc)

    # 5. Populate Test Runs and Events for Version A (10/10 Passed)
    print("Seeding Version A runs and events (10 passed)...")
    for i in range(1, 11):
        test_id = f"test-order-scenario-{100 + i}"
        run_id = f"run_a_{test_id}"
        event_id = f"ev_a_{test_id}_tool"

        run_data = {
            "runId": run_id,
            "versionId": "version-a",
            "projectId": "order-support-service",
            "testCaseId": test_id,
            "status": "PASSED",
            "latencyMs": 420.0 + (i * 15),
            "tokensUsed": 310 + (i * 8),
            "cost": 0.0035,
            "errorMessage": None,
            "startedAt": f"2026-10-09T10:0{i}:00Z",
            "metadata": {"category": "order_management" if i <= 7 else "general_faq"}
        }
        db.runs.insert_one(run_data)

        if i <= 7:
            event_data = {
                "eventId": event_id,
                "runId": run_id,
                "versionId": "version-a",
                "testCaseId": test_id,
                "type": "tool_call",
                "name": "order_details",
                "status": "SUCCESS",
                "inputPayload": {"order_id": f"ord_{8000 + i}"},
                "outputPayload": {"status": "DELIVERED", "tracking": f"TRK-{99000 + i}"},
                "error": None,
                "latencyMs": 145.0,
                "tokensUsed": 110,
                "timestamp": f"2026-10-09T10:0{i}:05Z"
            }
            db.events.insert_one(event_data)

    # 6. Populate Test Runs and Events for Version B (3 Passed, 7 Failed due to schema mismatch)
    print("Seeding Version B runs and events (7 failed, 3 passed)...")
    for i in range(1, 11):
        test_id = f"test-order-scenario-{100 + i}"
        run_id = f"run_b_{test_id}"
        event_id = f"ev_b_{test_id}_tool"

        if i <= 7:
            # FAILED: Tool parameter mismatch
            run_data = {
                "runId": run_id,
                "versionId": "version-b",
                "projectId": "order-support-service",
                "testCaseId": test_id,
                "status": "FAILED",
                "latencyMs": 850.0 + (i * 20),
                "tokensUsed": 490 + (i * 10),
                "cost": 0.0062,
                "errorMessage": "SchemaValidationError: Missing required parameter 'orderId'. Unexpected argument 'order_id' received by tool 'order_details'.",
                "startedAt": f"2026-10-10T09:3{i}:00Z",
                "metadata": {"category": "order_management"}
            }
            db.runs.insert_one(run_data)

            # Event with sensitive data to demonstrate redaction Feature 11
            event_data = {
                "eventId": event_id,
                "runId": run_id,
                "versionId": "version-b",
                "testCaseId": test_id,
                "type": "tool_call",
                "name": "order_details",
                "status": "FAILURE",
                "inputPayload": redact_sensitive_data({
                    "order_id": f"ord_{8000 + i}",
                    "auth_token": "secret_jwt_bearer_token_xyz992819", # Sensitive!
                    "customer_email": "john.doe@enterprise.com"       # Sensitive!
                }),
                "outputPayload": {},
                "error": {
                    "type": "SchemaValidationError",
                    "message": "Missing required parameter 'orderId'. Unexpected argument 'order_id' received by tool 'order_details'."
                },
                "latencyMs": 210.0,
                "tokensUsed": 160,
                "timestamp": f"2026-10-10T09:3{i}:05Z"
            }
            db.events.insert_one(event_data)
        else:
            # General FAQ queries succeed
            run_data = {
                "runId": run_id,
                "versionId": "version-b",
                "projectId": "order-support-service",
                "testCaseId": test_id,
                "status": "PASSED",
                "latencyMs": 410.0 + (i * 12),
                "tokensUsed": 305 + (i * 7),
                "cost": 0.0034,
                "errorMessage": None,
                "startedAt": f"2026-10-10T09:3{i}:00Z",
                "metadata": {"category": "general_faq"}
            }
            db.runs.insert_one(run_data)

    print("Demo data seeded successfully!")
    print(f"Versions created: version-a (100% pass), version-b (30% pass), version-c (fix candidate)")

if __name__ == "__main__":
    seed_demo_data()
