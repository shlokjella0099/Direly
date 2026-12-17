import React, { useEffect, useMemo, useState } from 'react';
import { fetchInvestigation, LIVE_VERSIONS } from '../services/api';

function versionDate(value) {
  if (!value) return 'Creation time not recorded';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Creation time unavailable' : date.toLocaleString();
}

function EvidenceStatus({ label, count }) {
  if (!count) return null;
  return (
    <p className={`mt-1 text-[11px] ${count.truncated ? 'text-amber-300' : 'text-slate-500'}`}>
      {count.truncated
        ? `Partial ${label}: showing ${count.returned} of ${count.total}; additional records were omitted by the retrieval limit.`
        : `Complete ${label}: ${count.total} matching record(s).`}
    </p>
  );
}

export default function InvestigationSummary({ projectId, versionIds = [] }) {
  const options = useMemo(() => [...new Set(versionIds.filter(Boolean))], [versionIds.join('|')]);
  const [baselineId, setBaselineId] = useState(LIVE_VERSIONS.baseline);
  const [candidateId, setCandidateId] = useState(LIVE_VERSIONS.candidate);
  const [fixId, setFixId] = useState(LIVE_VERSIONS.patch);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (options.length < 2) return;
    const defaultBaseline = options.includes(LIVE_VERSIONS.baseline) ? LIVE_VERSIONS.baseline : options[options.length - 1];
    const defaultCandidate = options.includes(LIVE_VERSIONS.candidate) ? LIVE_VERSIONS.candidate : options[0];
    const defaultFix = options.includes(LIVE_VERSIONS.patch) ? LIVE_VERSIONS.patch : '';
    if (!options.includes(baselineId) || baselineId === candidateId) setBaselineId(defaultBaseline);
    if (!options.includes(candidateId) || candidateId === baselineId) setCandidateId(defaultCandidate);
    if (fixId && !options.includes(fixId)) setFixId(defaultFix);
  }, [options.join('|')]);

  useEffect(() => {
    if (options.length === 1) {
      setSummary(null);
      setError('At least two versions with persisted runs are needed to compare stored investigation evidence.');
      return undefined;
    }
    if (!baselineId || !candidateId || baselineId === candidateId) {
      setSummary(null);
      setError('Choose different baseline and candidate versions.');
      return undefined;
    }
    let active = true;
    setLoading(true);
    setError('');
    fetchInvestigation(projectId, baselineId, candidateId, fixId || undefined).then((response) => {
      if (!active) return;
      if (response.isLive && response.data?.success) {
        setSummary(response.data);
        setError('');
      } else {
        setSummary(null);
        setError(response.error || 'Stored investigation evidence is unavailable.');
      }
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [projectId, baselineId, candidateId, fixId, options.length]);

  const choices = options.length ? options : [LIVE_VERSIONS.baseline, LIVE_VERSIONS.candidate, LIVE_VERSIONS.patch];
  const changedComponents = summary?.versionChanges?.changedComponents || [];

  return (
    <section className="rounded-xl border border-[#26344d] bg-[#111827] p-5 space-y-4">
      <div>
        <h3 className="text-base font-semibold text-white">Investigation summary</h3>
        <p className="mt-1 text-xs text-slate-400">A traceable summary of saved version, run, event, diagnosis, and verification records.</p>
      </div>
      <div className="flex flex-wrap gap-3 text-xs">
        <label className="text-slate-400">Baseline
          <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)} className="ml-2 rounded border border-[#334155] bg-[#0b1220] px-2 py-1 text-slate-200">
            {choices.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
        <label className="text-slate-400">Candidate
          <select value={candidateId} onChange={(event) => setCandidateId(event.target.value)} className="ml-2 rounded border border-[#334155] bg-[#0b1220] px-2 py-1 text-slate-200">
            {choices.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
        <label className="text-slate-400">Fix, if available
          <select value={fixId} onChange={(event) => setFixId(event.target.value)} className="ml-2 rounded border border-[#334155] bg-[#0b1220] px-2 py-1 text-slate-200">
            <option value="">None selected</option>
            {choices.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
      </div>

      {loading && <p className="text-sm text-slate-400">Loading saved investigation records…</p>}
      {!loading && error && <p role="status" className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-sm text-amber-200">Investigation unavailable: {error}</p>}

      {!loading && summary && (
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-3">
            {[['Baseline', summary.baseline], ['Candidate', summary.candidate], ['Fix', summary.fix]].map(([label, version]) => (
              <div key={label} className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
                <p className="text-[11px] uppercase tracking-wide text-slate-500">{label}</p>
                <p className="mt-1 break-all font-mono text-sm text-white">{version?.versionId || 'No fix version selected'}</p>
                {version && <p className="mt-1 text-[11px] text-slate-400">{version.label} · {versionDate(version.createdAt)}</p>}
                {version?.manifestHash && <p className="mt-1 break-all font-mono text-[10px] text-slate-500">Manifest {version.manifestHash}</p>}
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
            <h4 className="text-sm font-medium text-white">Recorded version changes</h4>
            {changedComponents.length ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {changedComponents.map((component) => (
                  <span key={component} className="rounded border border-purple-500/30 bg-purple-500/10 px-2 py-1 text-xs text-purple-200">
                    {component}: {summary.baseline.componentHashes?.[component]?.slice?.(0, 10) || 'unknown'} → {summary.candidate.componentHashes?.[component]?.slice?.(0, 10) || 'unknown'}
                  </span>
                ))}
              </div>
            ) : <p className="mt-2 text-xs text-slate-400">No component changes were recorded between these versions.</p>}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
              <h4 className="text-sm font-medium text-white">Failure fingerprints</h4>
              <EvidenceStatus label="error event results" count={summary.evidenceCounts?.supportingErrorEvents} />
              {summary.fingerprints?.length ? <ul className="mt-2 space-y-2">
                {summary.fingerprints.map((item) => <li key={item.fingerprint} className="text-xs text-slate-300">
                  <span className="font-mono text-amber-200">{item.fingerprint}</span> · {item.pattern} · {item.eventCount} event(s), {item.caseIds?.length || 0} case(s)
                  <p className="mt-1 text-slate-400">{item.message}</p>
                </li>)}
              </ul> : <p className="mt-2 text-xs text-slate-400">{summary.evidenceCounts?.supportingErrorEvents?.total ? 'No fingerprints were stored for the returned error events.' : 'No matching error events exist for the selected failed runs.'}</p>}
            </div>
            <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
              <h4 className="text-sm font-medium text-white">Relevant failed runs and error events</h4>
              <EvidenceStatus label="failed run results" count={summary.evidenceCounts?.failedRuns} />
              {summary.failedRuns?.length ? <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto">
                {summary.failedRuns.map((run) => <li key={run.runId} className="rounded border border-[#26344d] p-2 text-xs text-slate-300">
                  <span className="font-mono">{run.caseId || 'Case unavailable'}</span> · attempt {run.attempt ?? 'unknown'} · {run.errorEvents?.length || 0} error event(s)
                  {run.errorEvents?.map((event) => <p key={event.eventId || `${run.runId}-${event.ts}`} className="mt-1 text-slate-400">{event.message} <span className="font-mono">{event.eventId || 'event ID unavailable'}</span></p>)}
                </li>)}
              </ul> : <p className="mt-2 text-xs text-slate-400">{summary.evidenceCounts?.failedRuns?.total ? 'Failed runs exist, but none were returned in this response.' : 'No matching failed candidate runs exist.'}</p>}
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
              <h4 className="text-sm font-medium text-white">Suspected causes from saved findings</h4>
              <EvidenceStatus label="diagnosis finding results" count={summary.evidenceCounts?.suspectedCauses} />
              {summary.suspectedCauses?.length ? <ul className="mt-2 space-y-3">
                {summary.suspectedCauses.map((cause, index) => <li key={`${cause.suspectedComponent}-${index}`} className="text-xs text-slate-300">
                  <p><strong className="text-white">{cause.suspectedComponent || 'Cause unavailable'}</strong> · {cause.confidence || 'confidence unavailable'} · {cause.status || 'status unavailable'}</p>
                  <p className="mt-1 text-slate-400">{cause.reason}</p>
                  {cause.supportingEvents?.length ? cause.supportingEvents.map((event) => <p key={event.eventId} className="mt-1 text-slate-500">Evidence {event.eventId}: {event.message}</p>) : <p className="mt-1 text-slate-500">Supporting event details are not available for the saved references.</p>}
                </li>)}
              </ul> : <p className="mt-2 text-xs text-slate-400">{summary.evidenceCounts?.suspectedCauses?.total ? 'Matching diagnosis findings exist, but none were returned in this response.' : 'No matching saved diagnosis findings connect these versions.'}</p>}
            </div>
            <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-3">
              <h4 className="text-sm font-medium text-white">Fix verification</h4>
              <EvidenceStatus label="fix verification results" count={summary.evidenceCounts?.fixVerifications} />
              {summary.fixVerifications?.length ? <ul className="mt-2 space-y-2">
                {summary.fixVerifications.map((item) => <li key={item.verificationId || `${item.createdAt}-${item.result}`} className="text-xs text-slate-300">
                  <p><strong className="text-white">{item.result || 'Result unavailable'}</strong> · {item.badVersionId || 'bad version unavailable'} → {item.fixVersionId || 'fix version unavailable'}</p>
                  <p className="mt-1 text-slate-400">{item.reason}</p>
                </li>)}
              </ul> : <p className="mt-2 text-xs text-slate-400">{summary.evidenceCounts?.fixVerifications?.total ? 'Matching verification results exist, but none were returned in this response.' : 'No matching persisted fix verification result exists for these versions.'}</p>}
            </div>
          </div>

          <div className="rounded-lg border border-slate-500/30 bg-slate-500/5 p-3">
            <h4 className="text-sm font-medium text-slate-200">
              {summary.regressionIsolation?.status === 'observed'
                ? `Earliest observed failing version: ${summary.regressionIsolation.earliestObservedFailingVersionId}`
                : 'Regression window not established'}
            </h4>
            <p className="mt-1 text-xs text-slate-400">{summary.regressionIsolation?.reason}</p>
            {summary.regressionIsolation?.status === 'observed' && (
              <p className="mt-1 text-xs text-slate-400">
                Window: {summary.regressionIsolation.suspectedRegressionWindow.after} → {summary.regressionIsolation.suspectedRegressionWindow.by} · {summary.regressionIsolation.supportingFailedRuns?.length || 0} supporting failed run(s).
              </p>
            )}
            <p className="mt-1 text-xs text-slate-500">Historical isolation orders versions by creation time, which may differ from actual execution or deployment order. It uses saved outcomes only; no replay or source-level cause is claimed.</p>
          </div>
        </div>
      )}
    </section>
  );
}
