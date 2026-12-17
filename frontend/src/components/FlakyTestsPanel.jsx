import React, { useEffect, useMemo, useState } from 'react';
import { fetchFlakyReport, LIVE_VERSIONS } from '../services/api';

const CLASSIFICATIONS = {
  flaky: { label: 'Flaky', tone: 'text-amber-300 border-amber-500/30 bg-amber-500/10' },
  consistently_passing: { label: 'Consistently passing', tone: 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10' },
  consistently_failing: { label: 'Consistently failing', tone: 'text-rose-300 border-rose-500/30 bg-rose-500/10' },
  undetermined: { label: 'Insufficient repeats', tone: 'text-slate-300 border-slate-500/30 bg-slate-500/10' },
};

export default function FlakyTestsPanel({ projectId, versionIds = [] }) {
  const options = useMemo(() => [...new Set(versionIds.filter(Boolean))], [versionIds.join('|')]);
  const [versionId, setVersionId] = useState(LIVE_VERSIONS.candidate);
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (options.length && !options.includes(versionId)) {
      setVersionId(options.includes(LIVE_VERSIONS.candidate) ? LIVE_VERSIONS.candidate : options[0]);
    }
  }, [options.join('|'), versionId]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    fetchFlakyReport(projectId, versionId).then((response) => {
      if (!active) return;
      if (response.isLive && response.data?.success) {
        setReport(response.data);
        setError('');
      } else {
        setReport(null);
        setError(response.error || 'Flaky-test analysis is unavailable.');
      }
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [projectId, versionId]);

  return (
    <section className="rounded-xl border border-[#26344d] bg-[#111827] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-white">Flaky test intelligence</h3>
          <p className="mt-1 text-xs text-slate-400">A case is marked flaky only after repeated runs include both passes and failures.</p>
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-400">
          Version
          <select value={versionId} onChange={(event) => setVersionId(event.target.value)} className="rounded border border-[#334155] bg-[#0b1220] px-2 py-1 text-slate-200">
            {(options.length ? options : [versionId]).map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </label>
      </div>

      {loading && <p className="text-sm text-slate-400">Loading persisted run outcomes…</p>}
      {!loading && error && <p role="status" className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-sm text-amber-200">Flaky analysis unavailable: {error}</p>}
      {!loading && report?.status === 'not_enough_repeats' && (
        <p role="status" className="rounded-lg border border-slate-500/30 bg-slate-500/5 p-3 text-sm text-slate-300">
          Flakiness cannot yet be determined. No case has at least two recorded attempts.
        </p>
      )}
      {!loading && report?.status === 'ok' && (
        <p className="text-xs text-slate-400">
          {report.repeatedCases} case(s) have repeated attempts · {report.flakyCases?.length || 0} flaky · overall flakiness {Math.round((report.flakinessRate || 0) * 100)}%
        </p>
      )}

      {!loading && report?.cases?.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-[#26344d]">
          <table className="w-full min-w-[620px] text-left text-xs">
            <thead className="bg-[#0b1220] text-slate-400">
              <tr><th className="px-3 py-2">Case</th><th className="px-3 py-2">Outcome</th><th className="px-3 py-2">Attempts</th><th className="px-3 py-2">Passes</th><th className="px-3 py-2">Failures</th><th className="px-3 py-2">Pass rate</th></tr>
            </thead>
            <tbody>
              {report.cases.map((item) => {
                const classification = CLASSIFICATIONS[item.classification] || CLASSIFICATIONS.undetermined;
                return (
                  <tr key={item.caseId} className="border-t border-[#26344d] text-slate-300">
                    <td className="px-3 py-2 font-mono">{item.caseId}</td>
                    <td className="px-3 py-2"><span className={`inline-flex rounded-full border px-2 py-1 ${classification.tone}`}>{classification.label}</span></td>
                    <td className="px-3 py-2">{item.attempts}</td>
                    <td className="px-3 py-2">{item.passes}</td>
                    <td className="px-3 py-2">{item.failures}</td>
                    <td className="px-3 py-2">{Math.round((item.passRate || 0) * 100)}%</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!loading && report && !report.cases?.length && report.status !== 'not_enough_repeats' && (
        <p className="text-sm text-slate-400">No persisted test runs are available for this version.</p>
      )}
    </section>
  );
}
