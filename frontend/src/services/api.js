/**
 * DIRELY API service
 * Live API integration for comparison, findings, events, config checks,
 * local replay, persisted evaluation, run history, and backend health.
 */

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

const DEFAULT_PROJECT_ID = 'orderbot';

export const LIVE_VERSIONS = {
  baseline: 'A',
  candidate: 'B',
  patch: 'C',
};

export const DEMO_DATA = {
  project: {
    projectId: 'order_support_agent',
    name: 'Order Support Agent',
    env: 'production-evals',
    totalRuns: 200,
    evaluatedAt: 'Demo data',
  },
  versions: {
    baseline: 'v1.4.0',
    candidate: 'v1.5.0',
    patch: 'v1.5.1-patch',
  },
  runMeta: { runId: '#4102', totalCases: 200, confidence: 'HIGH' },
  metrics: {
    baselineSuccessRate: 96.0,
    baselinePassed: 192,
    baselineTotal: 200,
    baselineFails: 8,
    baselineP50: 840,
    candidateSuccessRate: 72.0,
    candidatePassed: 144,
    candidateTotal: 200,
    candidateFails: 56,
    candidateP50: 1120,
    rateDropPp: -24.0,
    latencyDeltaMs: 280,
    latencyDeltaPct: 33.3,
    newlyRegressedCases: 12,
    newlyRegressedPct: 6.0,
    persistedNoiseFails: 44,
    persistedNoisePct: 22.0,
    totalCases: 200,
    persistedFailures: 44,
  },
  cohort: {
    baseline: 'v1.4.0',
    candidate: 'v1.5.0',
    totalCases: 200,
    regressedCases: 12,
    recoveredCases: 0,
    stableCases: 144,
    baselineOnlyFailures: 8,
    candidateOnlyFailures: 12,
    baselinePasses: 192,
    baselineRuns: 200,
    baselinePassRate: 96.0,
    baselineP50: 840,
    candidatePasses: 144,
    candidateRuns: 200,
    candidatePassRate: 72.0,
    candidateP50: 1120,
  },
  failurePatterns: [
    {
      id: 'fp_schema_mismatch_get_order',
      name: 'Tool schema mismatch',
      type: 'schema_mismatch',
      count: 7,
      severity: 'critical',
      description:
        'The agent sends order_id while the tool schema expects orderId.',
      cases: ['case_ord_8821', 'case_ord_8822', 'case_ord_8823'],
    },
  ],
  culpritAttribution: {
    primaryCulpritTitle:
      "Schema Mismatch in 'order_details' (order_id -> orderId)",
    confidence: 0.95,
    component: 'tools.order_details.schema',
    changeType: 'TOOL_SCHEMA_MISMATCH',
    reason:
      "The tool schema renamed order_id to orderId, but the agent still sends order_id.",
    evidenceCount: 7,
    inspectionArtifact: null,
  },
  eventProgression: { caseId: null, events: [] },
  fixVerification: {
    baseline: {
      version: 'v1.4.0',
      title: 'BASELINE',
      passRate: '96.0%',
      passed: 192,
      total: 200,
      p50: '840ms',
      status: 'Demo data',
    },
    candidate: {
      version: 'v1.5.0',
      title: 'REGRESSED CANDIDATE',
      passRate: '72.0%',
      passed: 144,
      total: 200,
      p50: '1,120ms',
      status: 'Demo data',
    },
    patch: {
      version: 'v1.5.1-patch',
      title: 'PROPOSED PATCH',
      passRate: '96.0%',
      passed: 192,
      total: 200,
      p50: '842ms',
      status: 'Illustrative only — not replay verified',
    },
    summaryMetrics: [
      { id: 'recovered', text: 'Demo: 12 / 12 regressed cases recovered.', type: 'success' },
      { id: 'latency', text: 'Demo: latency overhead eliminated.', type: 'cyan' },
      { id: 'flakiness', text: 'Demo: baseline invariant flakiness preserved.', type: 'slate' },
    ],
  },
};

async function getJson(path) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} for ${path}`);
  }
  return response.json();
}

async function postJson(path, payload) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    let message = typeof detail === 'string' ? detail : detail?.message || data.message;
    const persistence = detail && typeof detail === 'object' ? detail.persistence : null;
    if (persistence) {
      const parts = [];
      if (persistence.versionPersisted === false) parts.push('Version snapshot was not saved.');
      if (Number.isFinite(persistence.runsPersisted)) parts.push(`${persistence.runsPersisted} runs saved.`);
      if (Number.isFinite(persistence.eventsInserted)) parts.push(`${persistence.eventsInserted} events saved.`);
      if (persistence.rejectedEvents?.length) parts.push(`${persistence.rejectedEvents.length} events were rejected.`);
      if (persistence.errors?.length) {
        parts.push(persistence.errors.map((item) => `${item.stage || 'Persistence'}: ${item.reason || 'failed'}`).join('; '));
      }
      if (parts.length) message = [message, ...parts].filter(Boolean).join(' ');
    }
    const error = new Error(message || `HTTP ${response.status} for ${path}`);
    error.detail = detail;
    error.persistence = persistence;
    throw error;
  }
  return data;
}


export async function fetchProjects(limit = 100) {
  try {
    const params = new URLSearchParams({ limit: String(limit) });
    const data = await getJson(`/api/projects?${params}`);
    return {
      data: data.projects || [],
      isLive: true,
      error: null,
    };
  } catch (err) {
    console.error(`[DIRELY API] Projects request failed: ${err.message}`);
    return {
      data: [],
      isLive: false,
      error: err.message,
    };
  }
}

export async function createProject(payload) {
  try {
    const data = await postJson('/api/projects', {
      projectId: payload.projectId.trim(),
      name: payload.name.trim(),
      description: (payload.description || '').trim(),
    });

    return {
      data: data.project,
      isLive: true,
      error: null,
    };
  } catch (err) {
    console.error(`[DIRELY API] Project creation failed: ${err.message}`);
    return {
      data: null,
      isLive: false,
      error: err.message,
    };
  }
}


export async function fetchOverview(
  projectId = DEFAULT_PROJECT_ID,
  baseline = LIVE_VERSIONS.baseline,
  candidate = LIVE_VERSIONS.candidate,
  patch = LIVE_VERSIONS.patch,
) {
  try {
    const params = new URLSearchParams({
      project_id: projectId,
      baseline,
      candidate,
      patch,
    });
    const data = await getJson(`/api/overview?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Overview request failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchComparison(
  baseline = LIVE_VERSIONS.baseline,
  candidate = LIVE_VERSIONS.candidate,
  projectId = DEFAULT_PROJECT_ID,
) {
  try {
    const params = new URLSearchParams({
      baseline,
      candidate,
      project_id: projectId,
    });
    const data = await getJson(`/api/compare?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Comparison failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchFindings(
  candidate = LIVE_VERSIONS.candidate,
  projectId = DEFAULT_PROJECT_ID,
) {
  try {
    const params = new URLSearchParams({
      version_id: candidate,
      project_id: projectId,
    });
    const data = await getJson(`/api/findings?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Findings request failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchEvents(versionId = LIVE_VERSIONS.candidate, options = {}) {
  try {
    const params = new URLSearchParams({
      version_id: versionId,
      limit: String(options.limit ?? 100),
    });
    if (options.eventIds?.length) {
      options.eventIds.forEach((id) => params.append('event_ids', id));
    }
    if (options.runId) params.set('run_id', options.runId);

    const data = await getJson(`/api/events?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Event request failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchHistory(
  projectId = DEFAULT_PROJECT_ID,
  versionId,
  limit = 50,
) {
  try {
    const params = new URLSearchParams({
      project_id: projectId,
      limit: String(limit),
    });
    if (versionId) params.set('version_id', versionId);
    const data = await getJson(`/api/history?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] History request failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchFlakyReport(projectId, versionId) {
  try {
    const data = await getJson(
      `/api/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/flaky`,
    );
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchInvestigation(projectId, baselineVersionId, candidateVersionId, fixVersionId) {
  try {
    const params = new URLSearchParams({
      baseline_version_id: baselineVersionId,
      candidate_version_id: candidateVersionId,
    });
    if (fixVersionId) params.set('fix_version_id', fixVersionId);
    const data = await getJson(
      `/api/projects/${encodeURIComponent(projectId)}/investigation?${params}`,
    );
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function evaluateAndSave(
  payload = {
    projectId: DEFAULT_PROJECT_ID,
    versionId: LIVE_VERSIONS.patch,
  },
) {
  try {
    const data = await postJson('/api/evaluate-and-save', payload);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Evaluation save failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function fetchConfigVerification(
  projectId = DEFAULT_PROJECT_ID,
  baseline = LIVE_VERSIONS.baseline,
  regressed = LIVE_VERSIONS.candidate,
  candidate = LIVE_VERSIONS.patch,
) {
  try {
    const params = new URLSearchParams({
      project_id: projectId,
      baseline,
      regressed,
      candidate,
    });
    const data = await getJson(`/api/verify-config?${params}`);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Configuration verification failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

/**
 * Local replay only. This endpoint does not persist records.
 */
export async function triggerReplay(
  payload = {
    projectId: DEFAULT_PROJECT_ID,
    versionId: LIVE_VERSIONS.patch,
    baselineVersionId: LIVE_VERSIONS.baseline,
  },
) {
  try {
    const data = await postJson('/api/replay', payload);
    return { data, isLive: true, source: data.source || 'api', error: null };
  } catch (err) {
    console.error(`[DIRELY API] Replay failed: ${err.message}`);
    return { data: null, isLive: false, source: 'unavailable', error: err.message };
  }
}

export async function checkBackendStatus() {
  try {
    const data = await getJson('/api/health');
    return data?.status === 'ok';
  } catch (err) {
    console.error(`[DIRELY API] Health check failed: ${err.message}`);
    return false;
  }
}

// Project file uploads and listing
export async function uploadProjectFile(projectId, file) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(
    `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/files`,
    { method: 'POST', body: formData },
  );

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Upload failed: HTTP ${response.status}`);
  }
  return data.file;
}

export async function fetchProjectFiles(projectId) {
  return getJson(
    `/api/projects/${encodeURIComponent(projectId)}/files`,
  );
}

// Project test-case creation and listing
export async function createTestCase(projectId, payload) {
  return postJson(
    `/api/projects/${encodeURIComponent(projectId)}/testcases`,
    payload,
  );
}

export async function fetchProjectTestCases(projectId) {
  return getJson(
    `/api/projects/${encodeURIComponent(projectId)}/testcases`,
  );
}

// Execute uploaded project files against selected saved test cases
export async function executeProject(projectId, payload) {
  return postJson(
    `/api/projects/${encodeURIComponent(projectId)}/execute`,
    payload,
  );
}
