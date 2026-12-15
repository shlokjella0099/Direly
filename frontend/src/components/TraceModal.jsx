
import React from 'react';
import { X, Code, AlertTriangle, Database, CheckCircle2 } from 'lucide-react';

function pretty(value) {
  if (value === undefined || value === null) {
    return 'Not available';
  }

  if (typeof value === 'string') {
    return value;
  }

  return JSON.stringify(value, null, 2);
}

function firstAvailable(...values) {
  return values.find(
    (value) => value !== undefined && value !== null && value !== '',
  );
}

export default function TraceModal({
  isOpen,
  onClose,
  artifact,
  eventProgression,
}) {
  if (!isOpen) return null;

  const events = Array.isArray(eventProgression?.events)
    ? eventProgression.events
    : [];

  const artifactEvents = Array.isArray(artifact?.events)
    ? artifact.events
    : [];

  const traceEvents = artifactEvents.length ? artifactEvents : events;

  const traceId = firstAvailable(
    artifact?.eventId,
    artifact?.event_id,
    artifact?.traceId,
    artifact?.trace_id,
    traceEvents[0]?.eventId,
    traceEvents[0]?.event_id,
    traceEvents[0]?.id,
  );

  const payload = firstAvailable(
    artifact?.payload,
    artifact?.input,
    artifact?.request,
    traceEvents[0]?.payload,
    traceEvents[0]?.input,
    traceEvents[0]?.request,
  );

  const schema = firstAvailable(
    artifact?.schema,
    artifact?.toolSchema,
    artifact?.targetSchema,
    traceEvents[0]?.schema,
    traceEvents[0]?.toolSchema,
  );

  const error = firstAvailable(
    artifact?.error,
    artifact?.errorMessage,
    artifact?.message,
    traceEvents.find((event) => event.error || event.errorMessage)?.error,
    traceEvents.find((event) => event.error || event.errorMessage)?.errorMessage,
  );

  const hasTraceData =
    Boolean(artifact && Object.keys(artifact).length > 0) ||
    traceEvents.length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-[#0e1422] border border-[#22304c] rounded-xl w-full max-w-3xl overflow-hidden shadow-2xl flex flex-col max-h-[85vh]">
        <div className="px-5 py-4 border-b border-[#1c273e] flex items-center justify-between bg-[#121929]">
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded bg-purple-950 border border-purple-500/40 text-purple-300">
              <Code className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white font-mono">
                Trace Inspector
              </h3>
              <p className="text-[11px] text-slate-400">
                Execution evidence supplied by the application
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            aria-label="Close trace inspector"
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-[#1c263c]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4 text-xs font-mono">
          <div
            className={`p-3 rounded-lg border ${
              hasTraceData
                ? 'bg-[#101918] border-emerald-900/40'
                : 'bg-[#181615] border-amber-900/40'
            }`}
          >
            <div className="flex items-center gap-2 font-sans font-semibold mb-1">
              {hasTraceData ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-amber-400" />
              )}

              <span className="text-slate-200">
                {hasTraceData
                  ? 'Trace data supplied'
                  : 'No execution trace data available'}
              </span>
            </div>

            <p className="text-slate-400 leading-relaxed">
              {hasTraceData
                ? 'The sections below show fields supplied to the inspector. Their database origin has not been independently verified.'
                : 'The current API response does not provide a trace artifact or event list to inspect. No example payload or fabricated stack trace is shown.'}
            </p>
          </div>

          <div className="p-3 bg-[#080b12] border border-[#1b2538] rounded-lg space-y-3">
            <div className="text-[11px] text-slate-400 font-sans font-semibold uppercase tracking-wider">
              Trace metadata
            </div>

            <div>
              <div className="text-slate-500 mb-1">Trace / Event ID</div>
              <div className="text-slate-200 break-all">
                {pretty(traceId)}
              </div>
            </div>

            <div>
              <div className="text-slate-500 mb-1">Payload</div>
              <pre className="text-slate-200 whitespace-pre-wrap break-words">
                {pretty(payload)}
              </pre>
            </div>

            <div>
              <div className="text-slate-500 mb-1">Target schema</div>
              <pre className="text-slate-200 whitespace-pre-wrap break-words">
                {pretty(schema)}
              </pre>
            </div>

            <div>
              <div className="text-slate-500 mb-1">Error details</div>
              <pre className="text-slate-200 whitespace-pre-wrap break-words">
                {pretty(error)}
              </pre>
            </div>
          </div>

          <div className="p-3 bg-[#080b12] border border-[#1b2538] rounded-lg">
            <div className="flex items-center gap-2 text-slate-400 font-sans font-semibold uppercase tracking-wider mb-2">
              <Database className="w-3.5 h-3.5" />
              Available event records
            </div>

            {traceEvents.length ? (
              <pre className="text-slate-300 whitespace-pre-wrap break-words">
                {pretty(traceEvents)}
              </pre>
            ) : (
              <p className="text-slate-400">
                No event records were passed to this modal.
              </p>
            )}
          </div>
        </div>

        <div className="px-5 py-3 border-t border-[#1c273e] bg-[#101624] flex items-center justify-between text-xs font-sans">
          <span className="text-slate-400">
            {hasTraceData
              ? 'Inspect the supplied data before drawing conclusions.'
              : 'Live trace retrieval has not been connected.'}
          </span>

          <button
            onClick={onClose}
            className="px-4 py-1.5 bg-[#1e283d] hover:bg-[#283652] text-slate-200 rounded font-medium"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
