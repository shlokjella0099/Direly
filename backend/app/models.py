from typing import Optional, Any, Dict, List
from datetime import datetime, timezone
from pydantic import BaseModel, Field, field_validator

class EventModel(BaseModel):
    eventId: str = Field(..., description="Unique event identifier")
    runId: str = Field(..., description="Associated run identifier")
    versionId: str = Field(..., description="Agent version identifier")
    testCaseId: str = Field(..., description="Test case or scenario identifier")
    type: str = Field(..., description="Event type: tool_call, llm_output, agent_step, error, assertion")
    status: str = Field(..., description="Status: SUCCESS, FAILURE, ERROR")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO timestamp of event occurrence"
    )
    
    # Optional metadata & payloads
    name: Optional[str] = Field(None, description="Name of tool or step, e.g., 'order_details'")
    inputPayload: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Input parameters passed")
    outputPayload: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Output returned")
    error: Optional[Any] = Field(None, description="Error details or message")
    latencyMs: Optional[float] = Field(0.0, description="Latency in milliseconds")
    tokensUsed: Optional[int] = Field(0, description="Tokens consumed")

    @field_validator("eventId", "runId", "versionId", "testCaseId", "type", "status")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Field cannot be empty")
        return v.strip()

class RunModel(BaseModel):
    runId: str = Field(..., description="Unique run identifier")
    versionId: str = Field(..., description="Agent version identifier")
    projectId: str = Field(default="default-project", description="Project identifier")
    testCaseId: str = Field(..., description="Test case or scenario identifier")
    status: str = Field(..., description="Run status: PASSED, FAILED, ERROR")
    latencyMs: Optional[float] = Field(0.0, description="Execution latency in ms")
    tokensUsed: Optional[int] = Field(0, description="Total tokens consumed")
    cost: Optional[float] = Field(0.0, description="Estimated dollar cost")
    errorMessage: Optional[str] = Field(None, description="Primary failure error message if any")
    startedAt: Optional[str] = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    endedAt: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)

class RunIngestRequest(BaseModel):
    run: RunModel
    events: Optional[List[EventModel]] = Field(default_factory=list)

class VersionModel(BaseModel):
    versionId: str = Field(..., description="Version identifier, e.g., 'v1.0.0' or 'A'")
    projectId: str = Field(default="default-project")
    name: str = Field(..., description="Friendly name, e.g., 'Order Support Agent - Stable'")
    commitSha: Optional[str] = None
    agentConfig: Dict[str, Any] = Field(
        default_factory=dict,
        description="Agent configuration: systemPrompt, toolSchemas, modelName, temperature"
    )
    description: Optional[str] = None
    createdAt: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

class ReplayRequest(BaseModel):
    baseVersionId: str = Field(..., description="Baseline version ID (e.g. Version A)")
    targetVersionId: str = Field(..., description="Regressed version ID (e.g. Version B)")
    fixVersionId: Optional[str] = Field(None, description="Fix candidate version ID (e.g. Version C)")
    testCaseIds: Optional[List[str]] = Field(None, description="Optional specific test cases to replay")
    autoVerify: bool = Field(True, description="Automatically evaluate fix verification verdict")

class ReplayResult(BaseModel):
    replayRunId: str
    targetVersionId: str
    fixVersionId: str
    verdict: str = Field(..., description="FIX_VERIFIED, REGRESSION_PERSISTS, PARTIAL_FIX")
    replayedCasesCount: int
    passedCount: int
    failedCount: int
    passRate: float
    resolvedFailures: List[str]
    remainingFailures: List[str]
    message: str
    replayedAt: str
