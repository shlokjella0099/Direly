import React from 'react';
import { AlertTriangle, Clock, ShieldAlert } from 'lucide-react';

export default function OverviewBanner({ metrics, project }) {
  return (
    <div className="space-y-4">
      {/* Title & Anomaly Found Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-bold tracking-tight text-white font-sans">
              Agent Regression Overview
            </h1>
            <span className="px-2 py-0.5 text-[10px] font-bold font-mono tracking-wider bg-rose-950/70 border border-rose-600/50 text-rose-300 rounded uppercase">
              ANOMALY FOUND
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Compare evaluation outcomes, identify failure patterns, and trace regressions to likely component changes.
          </p>
        </div>

        <div className="flex items-center gap-1.5 text-xs text-slate-400">
          <Clock className="w-3.5 h-3.5 text-slate-500" />
          <span>{project?.evaluatedAt || 'Waiting for stored runs'}</span>
        </div>
      </div>

      {/* Regression Detected Alert Banner */}
      <div className="bg-[#1c1611]/80 border border-amber-600/40 rounded-lg p-3.5 flex flex-col md:flex-row items-start md:items-center justify-between gap-3 shadow-lg shadow-amber-950/20">
        <div className="flex items-start md:items-center gap-3">
          <div className="p-1.5 rounded-md bg-amber-500/10 border border-amber-500/30 text-amber-400 shrink-0 mt-0.5 md:mt-0">
            <AlertTriangle className="w-4 h-4" />
          </div>
          <div className="text-xs text-slate-300">
            <span className="font-bold text-amber-400 uppercase tracking-wide mr-2">
              REGRESSION DETECTED
            </span>
            <span className="text-slate-400 font-mono">
              • Baseline: <span className="text-emerald-400">{metrics?.baselineVersion || 'A'}</span> → Candidate: <span className="text-amber-400">{metrics?.candidateVersion || 'B'}</span> —{' '}
            </span>
            <span>Pass rate moved by </span>
            <span className="font-bold text-amber-300 font-mono">
              {typeof metrics?.rateDropPp === 'number' ? `${metrics.rateDropPp.toFixed(1)} percentage points` : 'an unknown amount'}
            </span>
            <span> across {metrics?.baselineTotal ?? 0} runs and {metrics?.totalCases ?? 0} cases.</span>
          </div>
        </div>

        <div className="shrink-0 flex items-center">
          <span className="px-2.5 py-1 text-[11px] font-bold font-mono tracking-wider bg-amber-950/60 border border-amber-500/50 text-amber-300 rounded shadow-sm">
            CONFIDENCE: {String(metrics?.confidence || 'unavailable').toUpperCase()}
          </span>
        </div>
      </div>
    </div>
  );
}
