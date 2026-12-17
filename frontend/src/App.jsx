import React, { useState, useEffect, useCallback } from 'react';
import Header from './components/Header';
import Sidebar from './components/Sidebar';
import OverviewBanner from './components/OverviewBanner';
import MetricCards from './components/MetricCards';
import CohortMatrix from './components/CohortMatrix';
import FailurePatterns from './components/FailurePatterns';
import CulpritAttribution from './components/CulpritAttribution';
import EventProgression from './components/EventProgression';
import FixVerification from './components/FixVerification';
import BackendStatusTab from './components/BackendStatusTab';
import TraceModal from './components/TraceModal';
import FlakyTestsPanel from './components/FlakyTestsPanel';
import InvestigationSummary from './components/InvestigationSummary';
import { ArrowRight, ArrowLeft } from 'lucide-react';

import {
  fetchOverview,
  fetchEvents,
  fetchHistory,
  triggerReplay,
  fetchProjects,
  createProject,
  uploadProjectFile,
  fetchProjectFiles,
  createTestCase,
  fetchProjectTestCases,
  executeProject,
  DEMO_DATA,
  LIVE_VERSIONS,
} from './services/api';


const PROJECT_ID = 'orderbot';

function percentRate(rate) {
  if (typeof rate !== 'number' || !Number.isFinite(rate)) return null;
  return rate <= 1 ? rate * 100 : rate;
}

function normalizeEvent(event) {
  const payload = event.payload || {};
  const error = event.error;
  const isFailure =
    String(event.type || '').toLowerCase() === 'error' ||
    String(event.status || '').toUpperCase() === 'FAILURE' ||
    Boolean(error);

  const timestamp = event.timestamp || event.ts || null;
  const description =
    error?.message ||
    payload.message ||
    event.description ||
    `${event.name || payload.tool || event.type || 'Event'} ${isFailure ? 'failed' : 'recorded'}`;

  return {
    ...event,
    id: event.eventId || event.id || event.runId,
    eventId: event.eventId || event.id || null,
    timestamp: timestamp ? new Date(timestamp).toLocaleString() : 'Timestamp unavailable',
    type: String(event.type || 'event').toUpperCase(),
    status: isFailure ? 'failure' : 'success',
    description,
    meta: [event.name, event.latencyMs != null ? `${event.latencyMs} ms` : null, event.status]
      .filter(Boolean)
      .join(' · '),
  };
}

function buildInspectionArtifact(event) {
  if (!event) return null;

  return {
    eventId: event.eventId || event.id,
    runId: event.runId,
    testCaseId: event.testCaseId,
    versionId: event.versionId,
    type: event.type,
    status: event.status,
    timestamp: event.timestamp,
    tool: event.name || event.payload?.tool || null,
    payload: event.inputPayload ?? event.payload ?? null,
    output: event.outputPayload ?? null,
    schema: event.schema ?? event.toolSchema ?? null,
    error: event.error ?? (event.payload?.message ? { message: event.payload.message } : null),
    latencyMs: event.latencyMs,
    tokensUsed: event.tokensUsed,
  };
}

function rateById(rates, versionId) {
  return (rates || []).find((row) => row.versionId === versionId) || {};
}

function buildLiveDashboard(overview, eventsResponse) {
  const rates = overview.rates || [];
  const baseline = rateById(rates, LIVE_VERSIONS.baseline);
  const candidate = rateById(rates, LIVE_VERSIONS.candidate);
  const patch = rateById(rates, LIVE_VERSIONS.patch);
  const findings = overview.findings || [];
  const finding = findings[0] || null;
  const cohort = overview.cohort || {};
  const rawEvents = eventsResponse.data.events || [];
  const normalizedEvents = rawEvents.map(normalizeEvent);
  const failingEvent = rawEvents.find((event) => event.type === 'error') || rawEvents[0] || null;
  const inspectionArtifact = buildInspectionArtifact(failingEvent);
  const baselineRate = percentRate(baseline.passRate);
  const candidateRate = percentRate(candidate.passRate);
  const patchRate = percentRate(patch.passRate);

  return {
    project: {
      projectId: overview.projectId || PROJECT_ID,
      id: overview.projectId || PROJECT_ID,
      name: overview.projectName || 'OrderBot',
      evaluatedAt: 'Loaded from stored runs',
    },
    versions: {
      baseline: LIVE_VERSIONS.baseline,
      candidate: LIVE_VERSIONS.candidate,
      patch: LIVE_VERSIONS.patch,
    },
    metrics: {
      baselineVersion: LIVE_VERSIONS.baseline,
      candidateVersion: LIVE_VERSIONS.candidate,
      patchVersion: LIVE_VERSIONS.patch,
      baselineSuccessRate: baselineRate,
      baselinePassed: baseline.passes ?? 0,
      baselineTotal: baseline.runs ?? 0,
      baselineFails: baseline.failures ?? 0,
      baselineP50: baseline.medianLatencyMs ?? null,
      candidateSuccessRate: candidateRate,
      candidatePassed: candidate.passes ?? 0,
      candidateTotal: candidate.runs ?? 0,
      candidateFails: candidate.failures ?? 0,
      candidateP50: candidate.medianLatencyMs ?? null,
      patchSuccessRate: patchRate,
      patchPassed: patch.passes ?? 0,
      patchTotal: patch.runs ?? 0,
      rateDropPp: baselineRate != null && candidateRate != null ? candidateRate - baselineRate : null,
      newlyRegressedCases: cohort.regressedCases ?? 0,
      totalCases: cohort.totalCases ?? 0,
      persistedFailures: cohort.persistedFailures ?? 0,
      confidence: finding?.confidence || 'unavailable',
    },
    cohort: {
      ...cohort,
      baselinePasses: baseline.passes ?? 0,
      baselineRuns: baseline.runs ?? 0,
      baselinePassRate: baselineRate,
      candidatePasses: candidate.passes ?? 0,
      candidateRuns: candidate.runs ?? 0,
      candidatePassRate: candidateRate,
      baselineP50: baseline.medianLatencyMs ?? null,
      candidateP50: candidate.medianLatencyMs ?? null,
    },
    failurePatterns: overview.patterns || [],
    culpritAttribution: {
      finding: finding
        ? {
            ...finding,
            plainEnglish: {
              headline: `Suspected cause: ${finding.suspectedComponent || 'unknown component'}`,
              summary: finding.reason,
              evidentialEventIds: finding.evidenceRefs || [],
            },
            topCulprit: {
              title: finding.reason,
              confidence: finding.confidence,
              score: finding.score,
              description: finding.reason,
              supportingEventIds: finding.evidenceRefs || [],
              evidenceCount: (finding.evidenceRefs || []).length,
              disclaimer: 'This is a ranked hypothesis from stored run evidence, not a proven root cause.',
            },
            verdict: {
              verdict: finding.status || 'open',
              recommendation: 'Compare the supporting events with the tool schema change before changing the agent.',
            },
          }
        : null,
      evidenceIds: finding?.evidenceRefs || [],
      inspectionArtifact,
    },
    fixVerification: {
      baselineRate,
      candidateRate,
      patchRate,
      baselineRuns: baseline.runs ?? 0,
      candidateRuns: candidate.runs ?? 0,
      patchRuns: patch.runs ?? 0,
      status: finding?.status || 'unavailable',
      reason: finding?.reason || '',
    },
    eventProgression: {
      caseId: failingEvent?.runId || null,
      events: normalizedEvents,
    },
    liveApi: {
      findingCount: findings.length,
      eventCount: rawEvents.length,
      source: overview.source || 'mongodb',
    },
  };
}

function formatPercent(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'N/A';
  return `${(value * 100).toFixed(2)}%`;
}

function formatDelta(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'N/A';
  const percentagePoints = value * 100;
  const sign = percentagePoints > 0 ? '+' : '';
  return `${sign}${percentagePoints.toFixed(2)} percentage points`;
}

function RunHistoryPanel({ runs, loading, error, onRefresh, lastUpdated, projectId }) {
  const formatDate = (value) => {
    if (!value) return 'Timestamp unavailable';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
  };

  const passedCount = runs.filter((run) =>
    ['pass', 'passed', 'success'].includes(String(run.status).toLowerCase()),
  ).length;

  const failedCount = runs.filter((run) =>
    ['fail', 'failed', 'failure'].includes(String(run.status).toLowerCase()),
  ).length;

  return (
    <section className="rounded-xl border border-emerald-500/30 bg-[#111827] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold text-slate-100">
              MongoDB Run History
            </h2>
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-xs text-emerald-300">
              Live database
            </span>
          </div>
          <p className="mt-2 text-sm text-slate-400">
            Persisted evaluation runs for {projectId}
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-lg border border-[#334155] bg-[#0b1220] px-3 py-2 text-sm text-slate-200 hover:border-emerald-500/50 disabled:opacity-60"
        >
          {loading ? 'Refreshing…' : '↻ Refresh history'}
        </button>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg bg-[#0b1220] p-4">
          <p className="text-xs text-slate-400">Runs returned</p>
          <p className="mt-1 text-2xl font-semibold text-emerald-300">{runs.length}</p>
        </div>
        <div className="rounded-lg bg-[#0b1220] p-4">
          <p className="text-xs text-slate-400">Passed in this view</p>
          <p className="mt-1 text-2xl font-semibold text-emerald-300">{passedCount}</p>
        </div>
        <div className="rounded-lg bg-[#0b1220] p-4">
          <p className="text-xs text-slate-400">Failed in this view</p>
          <p className="mt-1 text-2xl font-semibold text-red-300">{failedCount}</p>
        </div>
      </div>

      {loading && runs.length === 0 && (
        <p className="mt-4 text-sm text-slate-300">Loading saved records from MongoDB…</p>
      )}

      {error && (
        <p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
          Could not load MongoDB history: {error}
        </p>
      )}

      {!error && !loading && runs.length === 0 && (
        <p className="mt-4 text-sm text-slate-400">
          No saved runs were returned. Try refreshing the history.
        </p>
      )}

      {runs.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-lg border border-[#26344d]">
          <table className="w-full min-w-[700px] text-left text-sm">
            <thead className="bg-[#0b1220] text-xs uppercase tracking-wide text-slate-400">
              <tr>
                <th className="px-3 py-3">Run ID</th>
                <th className="px-3 py-3">Version</th>
                <th className="px-3 py-3">Case</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3">Latency</th>
                <th className="px-3 py-3">Started at</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#26344d]">
              {runs.map((run, index) => {
                const status = String(run.status || 'unknown').toLowerCase();
                const passed = ['pass', 'passed', 'success'].includes(status);

                return (
                  <tr
                    key={run.runId || run._id || `${run.caseId}-${index}`}
                    className="hover:bg-white/[0.02]"
                  >
                    <td className="max-w-[230px] break-all px-3 py-3 font-mono text-xs text-slate-300">
                      {run.runId || run._id || '—'}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-slate-300">
                      {run.versionId || '—'}
                    </td>
                    <td className="px-3 py-3 text-slate-300">
                      {run.caseId || run.testCaseId || '—'}
                    </td>
                    <td className="px-3 py-3">
                      <span className={`rounded-full px-2 py-1 text-xs ${
                        passed
                          ? 'bg-emerald-500/10 text-emerald-300'
                          : 'bg-red-500/10 text-red-300'
                      }`}>
                        {run.status || 'unknown'}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-slate-300">
                      {run.latencyMs != null ? `${run.latencyMs} ms` : '—'}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-xs text-slate-400">
                      {formatDate(run.startedAt || run.timestamp || run.ts)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div className="mt-3 flex flex-wrap justify-between gap-2 text-xs text-slate-500">
        <span>Source: MongoDB via DIRELY backend API</span>
        <span>{lastUpdated ? `Updated ${formatDate(lastUpdated)}` : 'Not refreshed yet'}</span>
      </div>
    </section>
  );
}

function ReplayResultPanel({ result }) {
  if (!result) return null;

  return (
    <section className="mb-5 rounded-xl border border-[#26344d] bg-[#111827] p-5">
      <h2 className="text-base font-semibold text-slate-100">Replay Results</h2>
      <p className="mt-1 text-xs text-slate-400">Local runner · No Atlas records written</p>

      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg bg-[#0b1220] p-3">
          <p className="text-xs text-slate-400">Candidate pass rate</p>
          <p className="mt-2 text-xl font-semibold text-emerald-300">{formatPercent(result.passRate)}</p>
        </div>
        <div className="rounded-lg bg-[#0b1220] p-3">
          <p className="text-xs text-slate-400">Baseline pass rate</p>
          <p className="mt-2 text-xl font-semibold text-slate-100">{formatPercent(result.baselinePassRate)}</p>
        </div>
        <div className="rounded-lg bg-[#0b1220] p-3">
          <p className="text-xs text-slate-400">Pass-rate change</p>
          <p className="mt-2 text-sm font-semibold text-slate-100">{formatDelta(result.passRateDelta)}</p>
        </div>
        <div className="rounded-lg bg-[#0b1220] p-3">
          <p className="text-xs text-slate-400">Replay runs</p>
          <p className="mt-2 text-xl font-semibold text-slate-100">{result.runs ?? 'N/A'}</p>
        </div>
      </div>

      <div className="mt-4 space-y-2 text-xs text-slate-400">
        <p>Changed outcomes: {result.changed?.length ?? 0}</p>
        <p className="text-amber-300">
          These measurements come from local repository manifests. They do not verify the configuration stored in Atlas.
        </p>
      </div>
    </section>
  );
}

// Re-uploading a file keeps the old GridFS copy; staging rejects duplicate
// names, so only the newest upload of each filename is executed.
function latestFileIds(files) {
  const newest = new Map();
  for (const file of files) {
    const current = newest.get(file.filename);
    if (!current || String(file.uploadedAt) > String(current.uploadedAt)) {
      newest.set(file.filename, file);
    }
  }
  return [...newest.values()].map((file) => file.id);
}

export default function App() {
  const [activeSection, setActiveSection] = useState('overview');

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(PROJECT_ID);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [projectsError, setProjectsError] = useState('');
  const [projectName, setProjectName] = useState('');
  const [newProjectId, setNewProjectId] = useState('');
  const [projectDescription, setProjectDescription] = useState('');
  const [projectMessage, setProjectMessage] = useState('');
  const [projectSaving, setProjectSaving] = useState(false);

  const [selectedFile, setSelectedFile] = useState(null);
  const [projectFiles, setProjectFiles] = useState([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [fileUploading, setFileUploading] = useState(false);
  const [fileMessage, setFileMessage] = useState('');

  const [testCases, setTestCases] = useState([]);
  const [testCasesLoading, setTestCasesLoading] = useState(false);
  const [testCaseSaving, setTestCaseSaving] = useState(false);
  const [testCaseName, setTestCaseName] = useState('');
  const [testCaseInput, setTestCaseInput] = useState('{"message": "Hello"}');
  const [testCaseExpected, setTestCaseExpected] = useState('{"response": "Hello"}');
  const [testCaseMessage, setTestCaseMessage] = useState('');
  const [executionLoading, setExecutionLoading] = useState(false);
  const [executionResult, setExecutionResult] = useState(null);
  const [executionError, setExecutionError] = useState('');

  const [data, setData] = useState(DEMO_DATA);
  const [isLiveApi, setIsLiveApi] = useState(true);
  const showingStoredData = isLiveApi && data !== DEMO_DATA;
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isReplaying, setIsReplaying] = useState(false);
  const [liveError, setLiveError] = useState('');
  const [eventsError, setEventsError] = useState('');
  const [replayMessage, setReplayMessage] = useState('');
  const [replayResult, setReplayResult] = useState(null);
  const [selectedPatternId, setSelectedPatternId] = useState('fp_schema_mismatch_get_order');
  const [selectedCaseId, setSelectedCaseId] = useState('case_ord_8821');
  const [isTraceModalOpen, setIsTraceModalOpen] = useState(false);

  const [historyRuns, setHistoryRuns] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [historyUpdatedAt, setHistoryUpdatedAt] = useState(null);

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    setProjectsError('');

    try {
      const response = await fetchProjects();

      if (!response.isLive) {
        throw new Error(response.error || 'Could not load projects.');
      }

      const loadedProjects = response.data || [];
      setProjects(loadedProjects);

      if (
        loadedProjects.length > 0 &&
        !loadedProjects.some((project) => (project.projectId || project._id) === selectedProjectId)
      ) {
        setSelectedProjectId(loadedProjects[0].projectId || loadedProjects[0]._id);
      }
    } catch (error) {
      setProjectsError(error.message || 'Could not load projects.');
    } finally {
      setProjectsLoading(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const handleCreateProject = async (event) => {
    event.preventDefault();
    if (projectSaving) return;

    setProjectSaving(true);
    setProjectMessage('');
    setProjectsError('');

    try {
      const response = await createProject({
        projectId: newProjectId,
        name: projectName,
        description: projectDescription,
      });

      if (!response.isLive || !response.data) {
        throw new Error(response.error || 'Could not create project.');
      }

      setProjects((current) => [
        response.data,
        ...current.filter((project) => (project.projectId || project._id) !== (response.data.projectId || response.data._id)),
      ]);
      setSelectedProjectId(response.data.projectId || response.data._id);
      setProjectName('');
      setNewProjectId('');
      setProjectDescription('');
      setProjectMessage(`Project "${response.data.name}" created successfully.`);
    } catch (error) {
      setProjectsError(error.message || 'Could not create project.');
    } finally {
      setProjectSaving(false);
    }
  };


  const loadProjectFiles = useCallback(async () => {
    if (!selectedProjectId) return;
    setFilesLoading(true);
    try {
      const response = await fetchProjectFiles(selectedProjectId);
      setProjectFiles(response.files || []);
      setFileMessage('');
    } catch (error) {
      setFileMessage(error.message || 'Could not load project files.');
    } finally {
      setFilesLoading(false);
    }
  }, [selectedProjectId]);

  const loadProjectTestCases = useCallback(async () => {
    if (!selectedProjectId) return;
    setTestCasesLoading(true);
    try {
      const response = await fetchProjectTestCases(selectedProjectId);
      setTestCases(response.testcases || []);
      setTestCaseMessage('');
    } catch (error) {
      setTestCaseMessage(error.message || 'Could not load test cases.');
    } finally {
      setTestCasesLoading(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    loadProjectFiles();
    loadProjectTestCases();
  }, [loadProjectFiles, loadProjectTestCases]);

  const handleUploadProjectFile = async (event) => {
    event.preventDefault();
    if (!selectedFile || fileUploading) return;
    setFileUploading(true);
    setFileMessage('');
    try {
      const uploaded = await uploadProjectFile(selectedProjectId, selectedFile);
      setProjectFiles((current) => [uploaded, ...current]);
      setSelectedFile(null);
      event.target.reset();
      setFileMessage(`Uploaded ${uploaded.filename} successfully.`);
    } catch (error) {
      setFileMessage(error.message || 'File upload failed.');
    } finally {
      setFileUploading(false);
    }
  };

  const handleCreateTestCase = async (event) => {
    event.preventDefault();
    if (testCaseSaving) return;
    setTestCaseSaving(true);
    setTestCaseMessage('');
    try {
      const input = JSON.parse(testCaseInput);
      const expectedOutput = JSON.parse(testCaseExpected);
      const response = await createTestCase(selectedProjectId, {
        name: testCaseName,
        input,
        expectedOutput,
      });
      setTestCases((current) => [
        response.testcase,
        ...current,
      ]);
      setTestCaseName('');
      setTestCaseMessage('Test case saved successfully.');
    } catch (error) {
      setTestCaseMessage(
        error instanceof SyntaxError
          ? 'Input and expected output must be valid JSON.'
          : error.message || 'Could not save test case.',
      );
    } finally {
      setTestCaseSaving(false);
    }
  };

  const handleExecuteProject = async () => {
    if (executionLoading) return;

    if (!projectFiles.some((file) => file.filename === 'main.py')) {
      setExecutionError('Upload a main.py file before running tests.');
      return;
    }

    if (projectFiles.length === 0 || testCases.length === 0) {
      setExecutionError('Upload project files and save at least one test case first.');
      return;
    }

    setExecutionLoading(true);
    setExecutionError('');
    setExecutionResult(null);

    try {
      const result = await executeProject(selectedProjectId, {
        fileIds: latestFileIds(projectFiles),
        testcaseIds: testCases.map((testCase) => testCase._id),
      });
      setExecutionResult(result);
      await loadHistory();
    } catch (error) {
      setExecutionError(error.message || 'Project execution failed.');
    } finally {
      setExecutionLoading(false);
    }
  };

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError('');

    try {
      const [baseline, candidate, patch, allRuns] = await Promise.all([
        fetchHistory(selectedProjectId, LIVE_VERSIONS.baseline, 8),
        fetchHistory(selectedProjectId, LIVE_VERSIONS.candidate, 8),
        fetchHistory(selectedProjectId, LIVE_VERSIONS.patch, 8),
        fetchHistory(selectedProjectId, undefined, 200),
      ]);
      const versionResponses = [baseline, candidate, patch];
      const failedResponses = [...versionResponses, allRuns].filter(
        (item) => !item.isLive || !item.data?.success,
      );
      const builtInRuns = versionResponses.flatMap((item) =>
        item.isLive && item.data?.success ? item.data.runs || [] : [],
      );
      const customRuns = allRuns.isLive && allRuns.data?.success
        ? (allRuns.data.runs || []).filter((run) => String(run.versionId || '').startsWith('custom-'))
        : [];
      const uniqueRuns = new Map();
      for (const run of [...builtInRuns, ...customRuns]) {
        const key = run.runId || run._id || [
          run.projectId,
          run.versionId,
          run.caseId,
          run.attempt,
          run.startedAt,
        ].join(':');
        uniqueRuns.set(key, run);
      }
      const combinedRuns = [...uniqueRuns.values()].sort((left, right) => {
        const leftTime = Date.parse(left.recordedAt || left.startedAt || '') || 0;
        const rightTime = Date.parse(right.recordedAt || right.startedAt || '') || 0;
        return rightTime - leftTime;
      });
      setHistoryRuns(combinedRuns);
      setHistoryError(
        failedResponses.length
          ? `Some history requests failed: ${failedResponses.map((item) => item.error || 'history unavailable').join('; ')}`
          : '',
      );
      setHistoryUpdatedAt(new Date().toISOString());
    } catch (error) {
      setHistoryError(error.message || 'Could not load saved history.');
    } finally {
      setHistoryLoading(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const loadData = useCallback(async () => {
    if (!isLiveApi) {
      setData(DEMO_DATA);
      setLiveError('');
      setEventsError('');
      return;
    }

    setIsRefreshing(true);
    setLiveError('');
    setEventsError('');

    try {
      const [overview, eventsResponse] = await Promise.all([
        fetchOverview(
          selectedProjectId,
          LIVE_VERSIONS.baseline,
          LIVE_VERSIONS.candidate,
          LIVE_VERSIONS.patch,
        ),
        fetchEvents(LIVE_VERSIONS.candidate, { limit: 100 }),
      ]);

      if (!overview.isLive || !overview.data?.success) {
        throw new Error(overview.error || 'Could not load the stored overview.');
      }

      const nextData = buildLiveDashboard(
        overview.data,
        eventsResponse.isLive
          ? eventsResponse
          : { data: { events: [], source: 'unavailable' } },
      );
      setData(nextData);
      const firstPattern = nextData.failurePatterns[0];
      if (firstPattern) {
        setSelectedPatternId(firstPattern.id);
        setSelectedCaseId(firstPattern.affectedCases?.[0] || '');
      }

      if (!eventsResponse.isLive) {
        setEventsError(eventsResponse.error || 'Could not load stored execution events.');
      }
    } catch (error) {
      console.error('[DIRELY] Live dashboard loading failed:', error);
      setLiveError(error.message || 'Could not load live data.');
    } finally {
      setIsRefreshing(false);
    }
  }, [isLiveApi, selectedProjectId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleToggleApiMode = () => setIsLiveApi((current) => !current);

  const handleReplay = async () => {
    if (isReplaying) return;

    setIsReplaying(true);
    setReplayMessage('');
    setReplayResult(null);

    try {
      const response = await triggerReplay({
        projectId: selectedProjectId,
        versionId: LIVE_VERSIONS.patch,
        baselineVersionId: LIVE_VERSIONS.baseline,
      });

      if (!response.isLive || !response.data) {
        setReplayMessage(response.error || 'Replay is unavailable.');
        return;
      }

      const payload = response.data;

      if (!payload.success || !payload.result) {
        setReplayMessage('The API response did not contain a confirmed replay result.');
        return;
      }

      setReplayResult(payload.result);
      setReplayMessage(`Local replay completed: ${payload.result.runs} runs evaluated. No Atlas records were written.`);
    } catch (error) {
      setReplayMessage(error.message || 'Replay request failed.');
    } finally {
      setIsReplaying(false);
    }
  };

  const inspectionArtifact = data.culpritAttribution?.inspectionArtifact || null;

  return (
    <div className="min-h-screen bg-[#090c13] text-slate-100 flex flex-col font-sans">
      <Header
        onRefresh={() => {
          loadData();
          loadHistory();
        }}
        onReplay={handleReplay}
        isRefreshing={isRefreshing || historyLoading}
        isReplaying={isReplaying}
        projectName={data.project?.name}
        baselineLabel={data.versions?.baseline}
        candidateLabel={data.versions?.candidate}
        runLabel={showingStoredData ? 'Stored runs' : `Run ${data.runMeta?.runId || ''}`.trim()}
        caseSummary={`${(showingStoredData ? data.cohort?.totalCases : data.runMeta?.totalCases) ?? 0} cases`}
      />

      <div className="flex-1 flex overflow-hidden">
        <Sidebar
          activeSection={activeSection}
          onSelectSection={setActiveSection}
          isLiveApi={isLiveApi}
          onToggleApiMode={handleToggleApiMode}
          projectName={showingStoredData ? data.project?.name || 'OrderBot' : 'Demo sandbox'}
          runSummary={showingStoredData ? `${data.metrics?.baselineTotal || 0} stored runs in ${LIVE_VERSIONS.baseline}` : 'Sample numbers'}
        />

        <main className="flex-1 overflow-y-auto px-6 py-6 max-w-6xl">

          <section className="mb-6 rounded-xl border border-[#26344d] bg-[#111827] p-5">
            <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-slate-100">Project Management</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Select an existing project or register a new one.
                </p>
              </div>
              <button
                type="button"
                onClick={loadProjects}
                disabled={projectsLoading}
                className="rounded-lg border border-[#334155] px-3 py-2 text-sm text-slate-200 hover:border-emerald-500/50 disabled:opacity-60"
              >
                {projectsLoading ? 'Loading…' : 'Refresh projects'}
              </button>
            </div>

            <div className="mb-5 max-w-xl">
              <label htmlFor="project-select" className="mb-2 block text-sm text-slate-300">
                Active project
              </label>
              <select
                id="project-select"
                value={selectedProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
                className="w-full rounded-lg border border-[#334155] bg-[#0b1220] px-3 py-2.5 text-sm text-slate-100"
              >
                {projects.map((project) => (
                  <option
                    key={project.projectId || project._id}
                    value={project.projectId || project._id}
                  >
                    {project.name} ({project.projectId || project._id})
                  </option>
                ))}
              </select>
              <p className="mt-2 text-xs text-slate-500">
                Analysis uses the selected project with versions {LIVE_VERSIONS.baseline}, {LIVE_VERSIONS.candidate}, and {LIVE_VERSIONS.patch}.
              </p>
            </div>

            <form onSubmit={handleCreateProject} className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div>
                <label htmlFor="new-project-id" className="mb-1.5 block text-sm text-slate-300">
                  Project ID
                </label>
                <input
                  id="new-project-id"
                  required
                  minLength={1}
                  maxLength={100}
                  value={newProjectId}
                  onChange={(event) => setNewProjectId(event.target.value)}
                  placeholder="e.g. customer-support-agent"
                  className="w-full rounded-lg border border-[#334155] bg-[#0b1220] px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label htmlFor="new-project-name" className="mb-1.5 block text-sm text-slate-300">
                  Project name
                </label>
                <input
                  id="new-project-name"
                  required
                  minLength={1}
                  maxLength={200}
                  value={projectName}
                  onChange={(event) => setProjectName(event.target.value)}
                  placeholder="e.g. Customer Support Agent"
                  className="w-full rounded-lg border border-[#334155] bg-[#0b1220] px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-emerald-500"
                />
              </div>

              <div className="md:col-span-2">
                <label htmlFor="new-project-description" className="mb-1.5 block text-sm text-slate-300">
                  Description (optional)
                </label>
                <textarea
                  id="new-project-description"
                  maxLength={2000}
                  rows={2}
                  value={projectDescription}
                  onChange={(event) => setProjectDescription(event.target.value)}
                  placeholder="What does this project evaluate?"
                  className="w-full rounded-lg border border-[#334155] bg-[#0b1220] px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-emerald-500"
                />
              </div>

              <div className="md:col-span-2">
                <button
                  type="submit"
                  disabled={projectSaving}
                  className="rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-60"
                >
                  {projectSaving ? 'Creating project…' : 'Create project'}
                </button>
              </div>
            </form>

            {projectsError && (
              <p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
                {projectsError}
              </p>
            )}
            {projectMessage && (
              <p role="status" className="mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm text-emerald-300">
                {projectMessage}
              </p>
            )}
          
            <div className="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-2">
              <section className="rounded-xl border border-[#26344d] bg-[#0b1220] p-5">
                <h3 className="text-base font-semibold text-slate-100">Project Files</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Upload source code, configuration, documentation, or ZIP files. Maximum size: 10 MB.
                </p>
                <form onSubmit={handleUploadProjectFile} className="mt-4 space-y-3">
                  <input
                    type="file"
                    required
                    accept=".py,.js,.ts,.jsx,.tsx,.json,.yaml,.yml,.txt,.md,.toml,.ini,.zip"
                    onChange={(event) => setSelectedFile(event.target.files?.[0] || null)}
                    className="block w-full text-sm text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-700 file:px-3 file:py-2 file:text-slate-100"
                  />
                  <button
                    type="submit"
                    disabled={!selectedFile || fileUploading}
                    className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    {fileUploading ? 'Uploading…' : 'Upload file'}
                  </button>
                </form>
                {fileMessage && <p role="status" className="mt-3 text-sm text-slate-300">{fileMessage}</p>}
                <div className="mt-5 border-t border-[#26344d] pt-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h4 className="text-sm font-medium text-slate-200">Uploaded files</h4>
                    <button type="button" onClick={loadProjectFiles} disabled={filesLoading} className="text-xs text-emerald-400 disabled:opacity-50">
                      {filesLoading ? 'Loading…' : 'Refresh'}
                    </button>
                  </div>
                  {projectFiles.length === 0 ? (
                    <p className="text-sm text-slate-500">{filesLoading ? 'Loading files…' : 'No files uploaded for this project yet.'}</p>
                  ) : (
                    <ul className="space-y-2">
                      {projectFiles.map((file) => (
                        <li key={file.id} className="flex items-center justify-between gap-3 rounded-lg bg-slate-800/60 p-3">
                          <span className="min-w-0 truncate text-sm text-slate-200">{file.filename}</span>
                          <span className="shrink-0 text-xs text-slate-400">{file.size < 1024 ? `${file.size} bytes` : `${(file.size / 1024).toFixed(1)} KB`}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>

              <section className="rounded-xl border border-[#26344d] bg-[#0b1220] p-5">
                <h3 className="text-base font-semibold text-slate-100">Test Cases</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Define inputs and expected outputs for this project using JSON.
                </p>
                <form onSubmit={handleCreateTestCase} className="mt-4 space-y-3">
                  <div>
                    <label htmlFor="test-case-name" className="mb-1 block text-xs text-slate-300">Test-case name</label>
                    <input
                      id="test-case-name"
                      required
                      maxLength={200}
                      value={testCaseName}
                      onChange={(event) => setTestCaseName(event.target.value)}
                      placeholder="e.g. Greeting test"
                      className="w-full rounded-lg border border-[#334155] bg-[#111827] px-3 py-2 text-sm text-slate-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="test-case-input" className="mb-1 block text-xs text-slate-300">Input JSON</label>
                    <textarea
                      id="test-case-input"
                      required
                      rows={3}
                      value={testCaseInput}
                      onChange={(event) => setTestCaseInput(event.target.value)}
                      className="w-full rounded-lg border border-[#334155] bg-[#111827] px-3 py-2 font-mono text-xs text-slate-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="test-case-expected" className="mb-1 block text-xs text-slate-300">Expected output JSON</label>
                    <textarea
                      id="test-case-expected"
                      required
                      rows={3}
                      value={testCaseExpected}
                      onChange={(event) => setTestCaseExpected(event.target.value)}
                      className="w-full rounded-lg border border-[#334155] bg-[#111827] px-3 py-2 font-mono text-xs text-slate-100"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={testCaseSaving || !testCaseName.trim()}
                    className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    {testCaseSaving ? 'Saving…' : 'Save test case'}
                  </button>
                </form>
                {testCaseMessage && <p role="status" className="mt-3 text-sm text-slate-300">{testCaseMessage}</p>}
                <div className="mt-5 border-t border-[#26344d] pt-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h4 className="text-sm font-medium text-slate-200">Saved test cases</h4>
                    <button type="button" onClick={loadProjectTestCases} disabled={testCasesLoading} className="text-xs text-emerald-400 disabled:opacity-50">
                      {testCasesLoading ? 'Loading…' : 'Refresh'}
                    </button>
                  </div>
                  {testCases.length === 0 ? (
                    <p className="text-sm text-slate-500">{testCasesLoading ? 'Loading test cases…' : 'No test cases created yet.'}</p>
                  ) : (
                    <ul className="space-y-2">
                      {testCases.map((testCase) => (
                        <li key={testCase._id} className="rounded-lg bg-slate-800/60 p-3">
                          <p className="text-sm font-medium text-slate-200">{testCase.name}</p>
                          <p className="mt-1 text-xs text-slate-400">ID: {testCase._id}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>
            </div>

            <section className="mt-5 rounded-xl border border-emerald-500/30 bg-[#0b1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-base font-semibold text-slate-100">Custom Project Execution</h3>
                  <p className="mt-1 text-sm text-slate-400">
                    Run all uploaded project files against all saved test cases in an isolated Docker container.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleExecuteProject}
                  disabled={executionLoading || projectFiles.length === 0 || testCases.length === 0}
                  className="rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {executionLoading ? 'Running tests…' : 'Run Tests'}
                </button>
              </div>

              {executionError && (
                <p role="alert" className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
                  {executionError}
                </p>
              )}

              {executionResult && (
                <div className="mt-5 space-y-4">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div className="rounded-lg bg-slate-800/60 p-3">
                      <p className="text-xs text-slate-400">Pass rate</p>
                      <p className="mt-1 text-xl font-semibold text-emerald-300">{executionResult.passRate}%</p>
                    </div>
                    <div className="rounded-lg bg-slate-800/60 p-3">
                      <p className="text-xs text-slate-400">Total</p>
                      <p className="mt-1 text-xl font-semibold text-slate-100">{executionResult.total}</p>
                    </div>
                    <div className="rounded-lg bg-slate-800/60 p-3">
                      <p className="text-xs text-slate-400">Passed</p>
                      <p className="mt-1 text-xl font-semibold text-emerald-300">{executionResult.passed}</p>
                    </div>
                    <div className="rounded-lg bg-slate-800/60 p-3">
                      <p className="text-xs text-slate-400">Failed</p>
                      <p className="mt-1 text-xl font-semibold text-red-300">{executionResult.failed}</p>
                    </div>
                  </div>

                  <div className={`rounded-lg border p-3 text-sm ${
                    executionResult.persistence?.complete
                      ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-200'
                      : 'border-amber-500/30 bg-amber-500/5 text-amber-200'
                  }`}>
                    <p className="font-medium">
                      Custom version: <span className="font-mono">{executionResult.versionId || 'Unavailable'}</span>
                    </p>
                    <p className="mt-1">
                      Evidence {executionResult.persistence?.complete ? 'persisted' : 'incomplete'} ·{' '}
                      {executionResult.persistence?.runsPersisted ?? 0} runs ·{' '}
                      {executionResult.persistence?.eventsInserted ?? 0} events
                      {executionResult.persistence?.duplicateEvents ? ` · ${executionResult.persistence.duplicateEvents} duplicate events` : ''}
                    </p>
                    {executionResult.persistence?.rejectedEvents?.length > 0 && (
                      <p className="mt-1">{executionResult.persistence.rejectedEvents.length} evidence event(s) were rejected.</p>
                    )}
                    {executionResult.persistence?.errors?.map((error, index) => (
                      <p key={`${error.runId}-${error.stage}-${index}`} className="mt-1">
                        {error.stage} persistence failed for run {error.runId}: {error.reason}
                      </p>
                    ))}
                    <button
                      type="button"
                      onClick={() => { setActiveSection('history'); loadHistory(); }}
                      className="mt-2 underline underline-offset-2"
                    >
                      View custom executions in run history
                    </button>
                  </div>

                  <div className="space-y-2">
                    {executionResult.results.map((result) => (
                      <div key={result.testcaseId} className="rounded-lg bg-slate-800/60 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-medium text-slate-100">{result.name}</p>
                          <span className={`rounded-full px-2 py-1 text-xs ${
                            result.passed
                              ? 'bg-emerald-500/10 text-emerald-300'
                              : 'bg-red-500/10 text-red-300'
                          }`}>
                            {result.passed ? 'PASSED' : 'FAILED'}
                          </span>
                        </div>
                        <p className="mt-2 text-xs text-slate-400">
                          Latency: {result.latencyMs != null ? `${result.latencyMs} ms` : 'Unavailable'}
                        </p>
                        {result.error && (
                          <p className="mt-2 text-xs text-red-300">{result.error}</p>
                        )}
                        {result.stderr && (
                          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap text-xs text-amber-300">{result.stderr}</pre>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            </section>

          {activeSection === 'overview' && (
            <div className="space-y-6 animate-fadeIn">
              <OverviewBanner metrics={data.metrics} project={data.project} />
              <MetricCards metrics={data.metrics} />
              <CohortMatrix cohort={data.cohort} />

              <div className="pt-4 flex justify-end">
                <button
                  onClick={() => setActiveSection('failures')}
                  className="px-4 py-2.5 bg-purple-600 hover:bg-purple-500 text-white rounded-lg text-xs font-semibold flex items-center gap-2"
                >
                  <span>Step 2: Inspect Failure Patterns</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          )}

          {activeSection === 'failures' && (
            <div className="space-y-6 animate-fadeIn">
              <FailurePatterns
                patterns={data.failurePatterns}
                selectedPatternId={selectedPatternId}
                onSelectPattern={setSelectedPatternId}
                selectedCaseId={selectedCaseId}
                onSelectCase={setSelectedCaseId}
              />

              <div className="pt-4 flex items-center justify-between">
                <button
                  onClick={() => setActiveSection('overview')}
                  className="px-4 py-2 bg-[#131a29] border border-[#222e44] text-slate-300 rounded-lg text-xs"
                >
                  <ArrowLeft className="w-4 h-4 inline mr-2" />
                  Back to Overview
                </button>
                <button
                  onClick={() => setActiveSection('diagnosis')}
                  className="px-4 py-2.5 bg-purple-600 text-white rounded-lg text-xs"
                >
                  Step 3: See Likely Culprit <ArrowRight className="w-4 h-4 inline ml-2" />
                </button>
              </div>
            </div>
          )}

          {activeSection === 'diagnosis' && (
            <div className="space-y-6 animate-fadeIn">
              {isLiveApi && (
                <FlakyTestsPanel
                  projectId={selectedProjectId}
                  versionIds={historyRuns.map((run) => run.versionId).filter(Boolean)}
                />
              )}
              {isLiveApi && (
                <InvestigationSummary
                  projectId={selectedProjectId}
                  versionIds={historyRuns.map((run) => run.versionId).filter(Boolean)}
                />
              )}
              <CulpritAttribution
                attribution={data.culpritAttribution}
                onInspectTrace={() => setIsTraceModalOpen(true)}
              />
              <EventProgression
                eventProgression={data.eventProgression}
                selectedCaseId={isLiveApi ? data.eventProgression?.caseId || selectedCaseId : selectedCaseId}
              />
              <div className="pt-4 flex items-center justify-between">
                <button
                  onClick={() => setActiveSection('failures')}
                  className="px-4 py-2 bg-[#131a29] border border-[#222e44] text-slate-300 rounded-lg text-xs"
                >
                  <ArrowLeft className="w-4 h-4 inline mr-2" />
                  Back to Failure Patterns
                </button>
                <button
                  onClick={() => setActiveSection('verification')}
                  className="px-4 py-2.5 bg-purple-600 text-white rounded-lg text-xs"
                >
                  Step 4: Verify Fix with Replay <ArrowRight className="w-4 h-4 inline ml-2" />
                </button>
              </div>
            </div>
          )}

          {activeSection === 'verification' && (
            <div className="space-y-6 animate-fadeIn">
              <FixVerification
                stored={data.fixVerification}
                projectId={selectedProjectId}
                versions={LIVE_VERSIONS}
                onTriggerReplay={handleReplay}
                isReplaying={isReplaying}
              />
              <div className="pt-4 flex justify-start">
                <button
                  onClick={() => setActiveSection('diagnosis')}
                  className="px-4 py-2 bg-[#131a29] border border-[#222e44] text-slate-300 rounded-lg text-xs"
                >
                  <ArrowLeft className="w-4 h-4 inline mr-2" />
                  Back to Diagnosis
                </button>
              </div>
            </div>
          )}

          {activeSection === 'backend' && (
            <BackendStatusTab
              isLiveApi={isLiveApi}
              onToggleApiMode={handleToggleApiMode}
            />
          )}

          {activeSection === 'history' && (
            <RunHistoryPanel
              runs={historyRuns}
              loading={historyLoading}
              error={historyError}
              onRefresh={loadHistory}
              lastUpdated={historyUpdatedAt}
              projectId={selectedProjectId}
            />
          )}

          {isLiveApi && activeSection !== 'history' && (
            <div className="mt-6 rounded-lg border border-[#26344d] bg-[#111827] px-4 py-3 text-sm">
              {isRefreshing ? (
                <p className="text-slate-300">Loading live API data…</p>
              ) : liveError ? (
                <p className="text-amber-300">Live data unavailable: {liveError}</p>
              ) : (
                <div className="space-y-1">
                  <p className="text-emerald-300">Live comparison and stored findings loaded.</p>
                  <p className="text-slate-400">
                    Project: {selectedProjectId} · Versions: {LIVE_VERSIONS.baseline} → {LIVE_VERSIONS.candidate}
                  </p>
                  <p className="text-slate-400">Stored findings: {data.liveApi?.findingCount ?? 0}</p>
                  <p className="text-slate-400">Stored events loaded for version {LIVE_VERSIONS.candidate}: {data.liveApi?.eventCount ?? 0}</p>
                  {eventsError && <p className="text-amber-300">Event data unavailable: {eventsError}</p>}
                </div>
              )}
            </div>
          )}

          {replayMessage && (
            <div role="status" className="mt-5 rounded-lg border border-[#26344d] bg-[#111827] px-4 py-3 text-sm text-slate-300">
              {replayMessage}
            </div>
          )}

          <ReplayResultPanel result={replayResult} />
        </main>
      </div>

      <TraceModal
        isOpen={isTraceModalOpen}
        onClose={() => setIsTraceModalOpen(false)}
        artifact={inspectionArtifact}
        eventProgression={data.eventProgression}
      />
    </div>
  );
}
