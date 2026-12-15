import React, { useEffect, useState } from 'react';
import { Network, Shuffle } from 'lucide-react';

import { fetchBlastRadius, fetchFlaky } from '../services/api';

export default function RegressionImpact({ projectId, versions, target, isLiveApi }) {
  const [blast, setBlast] = useState(null);
  const [flaky, setFlaky] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isLiveApi) return undefined;
    let cancelled = false;
    Promise.all([
      target ? fetchBlastRadius(target, versions.candidate, projectId) : Promise.resolve({ data: null, error: null }),
      fetchFlaky(versions.baseline, projectId),
    ]).then(([blastResponse, flakyResponse]) => {
      if (cancelled) return;
      setBlast(blastResponse.data);
      setFlaky(flakyResponse.data);
      setError(blastResponse.error || flakyResponse.error || '');
    });
    return () => {
      cancelled = true;
    };
  }, [isLiveApi, projectId, target, versions.baseline, versions.candidate]);

  if (!isLiveApi) return null;

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <section className="rounded-lg border border-[#26334a] bg-[#0e1422] p-4" aria-label="Blast radius">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Network className="h-4 w-4 text-cyan-400" />
          Blast radius · {target || 'no failing tool identified'}
        </div>
        {!target && <p className="mt-2 text-xs text-slate-400">The top failure pattern names no tool, so there is no blast radius to compute.</p>}
        {error && <p className="mt-2 text-xs text-amber-300">{error}</p>}
        {blast?.status === 'no_dependency_map' && <p className="mt-2 text-xs text-slate-400">{blast.reason}</p>}
        {blast?.status === 'ok' && (
          <>
            <p className="mt-2 text-xs text-slate-300">
              {blast.affectedCases?.length ?? 0} of {blast.totalCases} cases failed in {blast.versionId} (
              {((blast.impactRate || 0) * 100).toFixed(0)}% impact).
            </p>
            <ul className="mt-2 space-y-1 text-xs">
              {(blast.observed || []).map((row) => (
                <li key={row.name} className="text-slate-400">
                  <span className="font-mono text-slate-200">{row.name}</span> — {row.evidence}
                  {row.failedCases.length > 0 && ` (${row.failedCases.length} cases)`}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-[11px] text-slate-500">{blast.limits}</p>
          </>
        )}
      </section>

      <section className="rounded-lg border border-[#26334a] bg-[#0e1422] p-4" aria-label="Flaky failures">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Shuffle className="h-4 w-4 text-amber-400" />
          Flaky cases · {versions.baseline}
        </div>
        {flaky?.status === 'not_enough_repeats' && <p className="mt-2 text-xs text-slate-400">{flaky.reason}</p>}
        {flaky?.status === 'ok' && (
          <>
            <p className="mt-2 text-xs text-slate-300">
              {flaky.flakyCases.length} of {flaky.repeatedCases} repeated cases alternate between pass and fail (
              {(flaky.flakinessRate * 100).toFixed(0)}%).
            </p>
            <ul className="mt-2 space-y-1 font-mono text-xs text-slate-400">
              {flaky.flakyCases.map((c) => (
                <li key={c.caseId}>
                  {c.caseId}: {c.passes} pass / {c.failures} fail
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
