import React from 'react';
import { Info } from 'lucide-react';

const pct = (part, total) => (total ? (part / total) * 100 : 0);
const fmtPct = (value) => `${value.toFixed(1)}%`;
const fmtMs = (value) => (typeof value === 'number' ? `${Math.round(value).toLocaleString()}ms` : '—');

export default function CohortMatrix({ cohort = {} }) {
  const total = cohort.totalCases ?? 0;
  const regressed = cohort.regressedCases ?? 0;
  const recovered = cohort.recoveredCases ?? 0;
  const stable = cohort.stableCases ?? 0;
  const persisted = cohort.persistedFailures ?? Math.max(total - stable - regressed - recovered, 0);
  const passingCandidate = stable + recovered;

  const segments = [
    { label: 'Passing on candidate', count: passingCandidate, bar: 'bg-emerald-400/90', dot: 'bg-emerald-400' },
    { label: 'Newly regressed', count: regressed, bar: 'bg-rose-500', dot: 'bg-rose-500' },
    { label: 'Failing on both', count: persisted, bar: 'bg-slate-600/70', dot: 'bg-slate-500' },
  ];

  const runSummary = (label, version, passes, runs, rate, p50) =>
    runs ? (
      <span className="text-slate-400">
        {label} {version}: <span className="font-semibold text-slate-200">{passes}/{runs} runs passed ({fmtPct(rate ?? pct(passes, runs))})</span> • P50: {fmtMs(p50)}
      </span>
    ) : null;

  return (
    <div className="bg-[#0e1422] border border-[#1e283d] rounded-lg p-3.5 space-y-3">
      <div className="text-[11px] font-mono text-slate-300 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-bold text-white uppercase tracking-wider font-sans">Cohort Comparison Matrix</span>
        <span className="text-slate-600">|</span>
        {runSummary('Baseline', cohort.baseline, cohort.baselinePasses, cohort.baselineRuns, cohort.baselinePassRate, cohort.baselineP50)}
        {runSummary('Candidate', cohort.candidate, cohort.candidatePasses, cohort.candidateRuns, cohort.candidatePassRate, cohort.candidateP50)}
        <span className="text-slate-500">
          {total} cases: {regressed} newly regressed • {persisted} failing on both • {recovered} recovered
        </span>
      </div>

      <div className="w-full h-3 rounded-full bg-[#172033] overflow-hidden flex shadow-inner">
        {segments.map((segment) => (
          <div
            key={segment.label}
            className={`h-full ${segment.bar} transition-all duration-500`}
            style={{ width: `${pct(segment.count, total)}%` }}
            title={`${segment.label}: ${segment.count} cases (${fmtPct(pct(segment.count, total))})`}
          />
        ))}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between text-[11px] text-slate-400 gap-2 pt-1">
        <div className="flex items-center gap-4 flex-wrap">
          {segments.map((segment) => (
            <div key={segment.label} className="flex items-center gap-1.5">
              <span className={`w-2 h-2 rounded-full ${segment.dot}`}></span>
              <span className="text-slate-300">
                {segment.label} ({segment.count}, {fmtPct(pct(segment.count, total))})
              </span>
            </div>
          ))}
        </div>
        <div className="flex items-center gap-1.5 text-slate-400 text-[11px]">
          <Info className="w-3.5 h-3.5 shrink-0" />
          <span>A case counts as failing if any of its attempts failed.</span>
        </div>
      </div>
    </div>
  );
}
