import React from 'react';
import { CheckCircle2, TrendingDown, AlertCircle, HelpCircle } from 'lucide-react';

function formatRate(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(1) : '—';
}

function formatMs(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `${Math.round(value)}ms` : '—';
}

export default function MetricCards({ metrics }) {
  const m = metrics || {};
  const drop = typeof m.rateDropPp === 'number' ? `${m.rateDropPp.toFixed(1)} pp` : '—';

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
      {/* Card 1: Baseline Success Rate */}
      <div className="bg-[#0e1422] border border-[#1e283d] rounded-lg p-3.5 flex flex-col justify-between hover:border-[#2b3a57] transition-all">
        <div>
          <div className="flex items-center justify-between text-[11px] mb-2">
            <span className="font-semibold text-slate-400 tracking-wider uppercase font-mono">
              Baseline Success Rate
            </span>
            <span className="px-1.5 py-0.5 text-[10px] font-mono font-medium bg-emerald-950/50 border border-emerald-500/30 text-emerald-300 rounded">
              {m.baselineVersion || 'Baseline'}
            </span>
          </div>

          <div className="flex items-baseline gap-2 mt-1">
            <span className="text-2xl font-bold font-mono text-emerald-400">
              {formatRate(m.baselineSuccessRate)}%
            </span>
            <span className="text-xs font-mono text-slate-400">
              {m.baselinePassed} / {m.baselineTotal} passed
            </span>
          </div>
        </div>

        <div className="mt-3 pt-2.5 border-t border-[#1a2336] flex items-center justify-between text-[11px] text-slate-400">
          <span>{m.baselineFails ?? 0} failed runs on this version</span>
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
        </div>
      </div>

      {/* Card 2: Candidate Success Rate */}
      <div className="bg-[#0e1422] border border-[#1e283d] rounded-lg p-3.5 flex flex-col justify-between hover:border-[#2b3a57] transition-all">
        <div>
          <div className="flex items-center justify-between text-[11px] mb-2">
            <span className="font-semibold text-slate-400 tracking-wider uppercase font-mono">
              Candidate Success Rate
            </span>
            <span className="px-1.5 py-0.5 text-[10px] font-mono font-medium bg-amber-950/50 border border-amber-500/30 text-amber-300 rounded">
              {drop}
            </span>
          </div>

          <div className="flex items-baseline gap-2 mt-1">
            <span className="text-2xl font-bold font-mono text-amber-400">
              {formatRate(m.candidateSuccessRate)}%
            </span>
            <span className="text-xs font-mono text-slate-400">
              {m.candidatePassed} / {m.candidateTotal} passed
            </span>
          </div>
        </div>

        <div className="mt-3 pt-2.5 border-t border-[#1a2336] flex items-center justify-between text-[11px] text-slate-400">
          <span>{m.candidateFails ?? 0} failed runs on {m.candidateVersion || 'the candidate'}</span>
          <TrendingDown className="w-3.5 h-3.5 text-amber-400" />
        </div>
      </div>

      {/* Card 3: Newly Regressed Cases */}
      <div className="bg-[#0e1422] border border-[#1e283d] rounded-lg p-3.5 flex flex-col justify-between hover:border-[#2b3a57] transition-all">
        <div>
          <div className="flex items-center justify-between text-[11px] mb-2">
            <span className="font-semibold text-slate-400 tracking-wider uppercase font-mono">
              Newly Regressed Cases
            </span>
            <span className="px-1.5 py-0.5 text-[10px] font-mono font-medium bg-rose-950/50 border border-rose-500/30 text-rose-300 rounded">
              {m.totalCases || 0} cases
            </span>
          </div>

          <div className="flex items-baseline gap-1.5 mt-1">
            <span className="text-2xl font-bold font-mono text-rose-400">
              {m.newlyRegressedCases ?? 0}
            </span>
            <span className="text-xs font-mono text-slate-400">
              / {m.totalCases ?? 0} cases
            </span>
          </div>
        </div>

        <div className="mt-3 pt-2.5 border-t border-[#1a2336] flex items-center justify-between text-[11px] text-slate-400">
          <span>Cases that passed on {m.baselineVersion || 'baseline'} and failed on {m.candidateVersion || 'candidate'}</span>
          <AlertCircle className="w-3.5 h-3.5 text-rose-400" />
        </div>
      </div>

      {/* Card 4: Median Latency (P50) */}
      <div className="bg-[#0e1422] border border-[#1e283d] rounded-lg p-3.5 flex flex-col justify-between hover:border-[#2b3a57] transition-all">
        <div>
          <div className="flex items-center justify-between text-[11px] mb-2">
            <span className="font-semibold text-slate-400 tracking-wider uppercase font-mono">
              Median Latency (P50)
            </span>
            <span className="px-1.5 py-0.5 text-[10px] font-mono font-medium bg-cyan-950/50 border border-cyan-500/30 text-cyan-300 rounded">
              {typeof m.baselineP50 === 'number' && typeof m.candidateP50 === 'number'
                ? `${Math.round(m.candidateP50 - m.baselineP50)}ms`
                : '—'}
            </span>
          </div>

          <div className="flex items-baseline gap-2 mt-1">
            <span className="text-lg font-bold font-mono text-white">
              {formatMs(m.baselineP50)} → {formatMs(m.candidateP50)}
            </span>
          </div>
        </div>

        <div className="mt-3 pt-2.5 border-t border-[#1a2336] flex items-center justify-between text-[11px] text-slate-400">
          <span className="truncate pr-1">Median latency from stored runs</span>
          <HelpCircle className="w-3.5 h-3.5 text-slate-500 shrink-0" />
        </div>
      </div>
    </div>
  );
}
