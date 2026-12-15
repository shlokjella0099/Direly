import React, { useEffect, useState } from 'react';
import { CheckCircle2, XCircle, ShieldCheck, Play, AlertTriangle } from 'lucide-react';

import { DEFAULT_PROJECT_ID, verifyFix } from '../services/api';

const VERDICTS = {
  resolved: { label: 'FIX VERIFIED', tone: 'text-emerald-300 border-emerald-700 bg-emerald-950/40' },
  remains: { label: 'REGRESSION REMAINS', tone: 'text-rose-300 border-rose-700 bg-rose-950/40' },
  new_regressions: { label: 'FIX INTRODUCES NEW REGRESSIONS', tone: 'text-rose-300 border-rose-700 bg-rose-950/40' },
  inconclusive: { label: 'INCONCLUSIVE', tone: 'text-amber-300 border-amber-700 bg-amber-950/40' },
};

const pct = (value) => (typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : '—');

export default function VerificationGatekeeper({ projectId, versions, isLiveApi }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [running, setRunning] = useState(false);
  // The backend can only execute the bundled demo agent, so other projects cannot be verified here.
  const canExecute = isLiveApi && projectId === DEFAULT_PROJECT_ID;

  useEffect(() => {
    setResult(null);
    setError('');
  }, [projectId]);

  const run = async () => {
    if (running || !canExecute) return;
    setRunning(true);
    setError('');
    const response = await verifyFix({
      projectId,
      badVersionId: versions.candidate,
      fixVersionId: versions.patch,
      baselineVersionId: versions.baseline,
      execute: true,
    });
    if (response.isLive && response.data?.success) {
      setResult(response.data);
    } else {
      setResult(null);
      setError(response.error || 'Verification did not return a result.');
    }
    setRunning(false);
  };

  const verdict = result ? VERDICTS[result.result] || VERDICTS.inconclusive : null;
  const metrics = result?.metrics || {};

  return (
    <section className="rounded-lg border border-[#26334a] bg-[#0e1422] p-4" aria-label="Fix Verification Gatekeeper">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-purple-400" />
            Fix Verification Gatekeeper
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Runs version {versions.patch} through the agent runner, saves every run, then checks it against
            regression {versions.candidate} and baseline {versions.baseline}.
          </p>
        </div>
        <button
          type="button"
          onClick={run}
          disabled={running || !canExecute}
          className="flex items-center gap-2 rounded-md bg-purple-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-purple-500 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5 fill-current" />
          {running ? 'Running verification…' : `Run verification for ${versions.patch}`}
        </button>
      </div>

      {!isLiveApi && (
        <p className="mt-3 text-xs text-amber-300">Switch to Live Backend API to run a real verification.</p>
      )}
      {isLiveApi && projectId !== DEFAULT_PROJECT_ID && (
        <p className="mt-3 text-xs text-amber-300">
          Executed verification is only available for the {DEFAULT_PROJECT_ID} demo agent; project {projectId} is not run here.
        </p>
      )}

      {error && (
        <div role="alert" className="mt-3 rounded-md border border-amber-800/60 bg-amber-950/20 p-3 text-xs text-amber-200">
          {error}
        </div>
      )}

      {result && verdict && (
        <div className="mt-4 space-y-3">
          <div className={`rounded-md border px-3 py-2 ${verdict.tone}`}>
            <p className="text-sm font-bold tracking-wide" data-testid="verification-verdict">{verdict.label}</p>
            <p className="mt-1 text-xs">{result.reason}</p>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {[
              ['Baseline', metrics.baselineVersion],
              ['Regression', metrics.badVersion],
              ['Fix', metrics.fixVersion],
            ].map(([label, row]) => (
              <div key={label} className="rounded-md border border-[#26334a] bg-[#0a1020] p-3">
                <p className="text-[11px] uppercase text-slate-500">{label} · {row?.versionId || '—'}</p>
                <p className="mt-1 font-mono text-lg text-white">{pct(row?.passRate)}</p>
                {row?.totalRuns !== undefined && <p className="text-[11px] text-slate-500">{row.totalRuns} stored runs</p>}
              </div>
            ))}
          </div>

          {Array.isArray(result.criteria) && (
            <ul className="space-y-1.5">
              {result.criteria.map((criterion) => (
                <li key={criterion.name} className="flex items-start gap-2 text-xs">
                  {criterion.passed ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  ) : (
                    <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                  )}
                  <span className="text-slate-300">
                    <span className="font-mono text-slate-200">{criterion.name}</span> — {criterion.detail}
                  </span>
                </li>
              ))}
            </ul>
          )}

          {result.newRegressions?.length > 0 && (
            <div className="flex items-start gap-2 text-xs text-rose-300">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              New regressions: {result.newRegressions.map((r) => r.caseId).join(', ')}
            </div>
          )}

          <p className="text-[11px] text-slate-500">
            Project {result.projectId} · Verification {result.verificationId}
            {result.execution ? ` · ${result.execution.runsInserted} fix runs executed and saved (evaluation ${result.execution.evaluationId})` : ''}
          </p>
        </div>
      )}
    </section>
  );
}
