import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  Play,
  RefreshCw,
  Database,
  ShieldAlert,
  Lock,
} from 'lucide-react';

import { fetchConfigVerification } from '../services/api';

export default function FixVerification({
  onTriggerReplay,
  isReplaying,
}) {
  const [configResult, setConfigResult] = useState(null);
  const [isCheckingConfig, setIsCheckingConfig] = useState(false);
  const [configError, setConfigError] = useState(null);
  const [replayNotification, setReplayNotification] = useState(null);

  const loadConfiguration = async () => {
    setIsCheckingConfig(true);
    setConfigError(null);

    try {
      const response = await fetchConfigVerification();

      if (response.isLive && response.data?.success) {
        setConfigResult(response.data);
      } else {
        setConfigError(
          response.error || 'Could not load stored Atlas configuration.',
        );
      }
    } catch (error) {
      setConfigError(
        error?.message || 'Could not load stored Atlas configuration.',
      );
    } finally {
      setIsCheckingConfig(false);
    }
  };

  useEffect(() => {
    loadConfiguration();
  }, []);

  const checks = configResult?.configurationChecks || {};
  const versions = configResult?.versions || {};

  const baselineCheck = checks[versions.baseline || 'version-a'];
  const regressedCheck = checks[versions.regressed || 'version-b'];
  const candidateCheck = checks[versions.candidate || 'version-c'];

  const handleReplay = async () => {
    if (!onTriggerReplay || isReplaying) {
      return;
    }

    setReplayNotification(
      'Starting the repository local replay. This does not execute the agent configuration stored in Atlas.',
    );

    try {
      await onTriggerReplay();

      setReplayNotification(
        'Replay request finished. Review the Replay Results panel for the actual response and local evaluation metrics. These results do not verify runtime behavior in Atlas.',
      );
    } catch (error) {
      setReplayNotification(
        `Replay failed: ${error?.message || 'Unknown error'}`,
      );
    }
  };

  const ConfigStatus = ({ label, check }) => (
    <div className="rounded-md border border-[#26334a] bg-[#0a1020] p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-slate-200">
          {label}
        </span>

        {check ? (
          check.aligned ? (
            <span className="flex items-center gap-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-4 w-4" />
              Aligned
            </span>
          ) : (
            <span className="flex items-center gap-1 text-xs text-amber-400">
              <AlertTriangle className="h-4 w-4" />
              Mismatch
            </span>
          )
        ) : (
          <span className="text-xs text-slate-500">Unavailable</span>
        )}
      </div>

      {check && (
        <>
          <p className="mt-2 break-words font-mono text-xs text-slate-300">
            Prompt: {check.promptParameter || 'Not detected'}
          </p>

          <p className="mt-1 break-words font-mono text-xs text-slate-400">
            Schema: {check.schemaProperties?.join(', ') || 'Not available'}
          </p>

          <p className="mt-2 text-xs leading-relaxed text-slate-400">
            {check.message || 'No additional configuration details available.'}
          </p>
        </>
      )}
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 className="text-base font-bold tracking-tight text-white">
            Fix Verification &amp; Replay
          </h2>

          <span className="rounded border border-[#334155] bg-[#111827] px-2 py-0.5 font-mono text-[10px] font-semibold text-slate-300">
            Configuration Check
          </span>
        </div>

        <p className="text-xs text-slate-400">
          Configuration alignment and runtime replay are separate checks.
        </p>
      </div>

      <section className="rounded-lg border border-[#26334a] bg-[#0e1422] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Database className="h-4 w-4 text-cyan-400" />
              Live Atlas Configuration
            </div>

            <p className="mt-1 text-xs text-slate-400">
              Reads the stored prompt and tool schema. Does not run the agent
              or write to Atlas.
            </p>
          </div>

          <button
            type="button"
            onClick={loadConfiguration}
            disabled={isCheckingConfig}
            className="flex items-center gap-2 rounded-md border border-[#334155] bg-[#141b2a] px-3 py-2 text-xs font-medium text-slate-200 hover:bg-[#1c263c] disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                isCheckingConfig ? 'animate-spin' : ''
              }`}
            />
            Refresh configuration
          </button>
        </div>

        {isCheckingConfig && (
          <p className="mt-3 text-xs text-cyan-300">
            Loading stored configuration from Atlas...
          </p>
        )}

        {configError && (
          <div className="mt-3 rounded-md border border-amber-800/60 bg-amber-950/20 p-3 text-xs text-amber-200">
            {configError}
          </div>
        )}

        {configResult && (
          <>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
              <ConfigStatus
                label="Version A · Baseline"
                check={baselineCheck}
              />

              <ConfigStatus
                label="Version B · Regression"
                check={regressedCheck}
              />

              <ConfigStatus
                label="Version C · Candidate fix"
                check={candidateCheck}
              />
            </div>

            <div className="mt-3 rounded-md border border-[#26334a] bg-[#0a1020] p-3">
              {candidateCheck?.aligned ? (
                <div className="flex items-start gap-2 text-xs text-emerald-300">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    Version C's stored prompt and schema are aligned. Runtime
                    behavior has not been verified by this configuration check.
                  </span>
                </div>
              ) : (
                <div className="flex items-start gap-2 text-xs text-amber-300">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    Version C's configuration is not confirmed aligned. Review
                    the details above before treating it as a fix.
                  </span>
                </div>
              )}

              <p className="mt-2 text-[11px] text-slate-500">
                Source: {configResult.source || 'API'} · Runtime replay performed:{' '}
                {configResult.runtimeReplayPerformed ? 'Yes' : 'No'} · Database
                writes: {configResult.databaseWrites ? 'Yes' : 'No'}
              </p>
            </div>
          </>
        )}
      </section>

      <section className="rounded-lg border border-[#26334a] bg-[#0e1422] p-4">
        <div className="flex items-start gap-3">
          <Lock className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" />

          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-white">
              Runtime verification status
            </h3>

            <p className="text-xs leading-relaxed text-slate-400">
              Runtime pass rates, latency improvements, recovered outcomes, and
              regression counts are not supplied by the Atlas configuration
              check. We will display replay measurements in the Replay Results
              panel only when the local replay returns them.
            </p>

            <p className="text-xs leading-relaxed text-slate-400">
              The local runner uses repository manifests. Its results do not
              establish that the agent configuration stored in Atlas has passed
              runtime tests.
            </p>
          </div>
        </div>
      </section>

      {replayNotification && (
        <div
          role="status"
          className="rounded-md border border-purple-500/50 bg-purple-950/60 p-3 text-xs leading-relaxed text-purple-200"
        >
          {replayNotification}
        </div>
      )}

      <div className="flex flex-col gap-3 pt-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleReplay}
            disabled={isReplaying || !onTriggerReplay}
            className="flex items-center gap-2 rounded-md bg-purple-600 px-3.5 py-2 text-xs font-semibold text-white shadow-md transition-colors hover:bg-purple-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5 fill-current" />
            <span>
              {isReplaying ? 'Running Local Replay…' : 'Run Local Replay'}
            </span>
          </button>
        </div>

        <p className="text-[11px] italic text-slate-500">
          Replay results appear in the shared Replay Results panel above. This
          action does not execute the agent configuration stored in Atlas or
          persist replay results to the database.
        </p>
      </div>
    </div>
  );
}