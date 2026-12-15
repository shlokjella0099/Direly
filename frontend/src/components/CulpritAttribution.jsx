
import React, { useState } from 'react';
import {
  CheckCircle2,
  Zap,
  RotateCcw,
  Copy,
  Check,
  Search,
} from 'lucide-react';

export default function CulpritAttribution({
  attribution,
  onInspectTrace,
}) {
  const [copied, setCopied] = useState(false);

  const data = attribution || {};
  const finding = data.finding || data;
  const plainEnglish = finding.plainEnglish || data.plainEnglish || {};
  const culprit = finding.topCulprit || data.topCulprit || {};
  const verdict = finding.verdict || data.verdict || {};

  const evidenceIds =
    culprit.supportingEventIds ||
    plainEnglish.evidentialEventIds ||
    data.evidenceIds ||
    [];

  // Live findings store confidence as a label (high/medium/low) and the ranking score separately.
  const numericConfidence = Number(culprit.confidence);
  const hasNumericConfidence = culprit.confidence != null && Number.isFinite(numericConfidence);
  const toPercent = (value) => Math.round(value <= 1 ? value * 100 : value);
  const confidenceDisplay = hasNumericConfidence
    ? `${toPercent(numericConfidence)}%`
    : String(culprit.confidence || 'unknown').toUpperCase();
  const scoreNote = culprit.score != null && Number.isFinite(Number(culprit.score))
    ? `Ranking score ${toPercent(Number(culprit.score))}%`
    : 'Confidence reported by the stored finding';

  const headline =
    plainEnglish.headline ||
    culprit.title ||
    'No stored culprit finding is available';

  const description =
    culprit.description ||
    plainEnglish.summary ||
    'The stored finding does not contain a culprit description.';

  const recommendation =
    verdict.recommendation ||
    plainEnglish.recommendation ||
    'Review the version comparison and supporting events before deciding whether to release.';

  const payload =
    data.inspectionArtifact?.jsonPayload || finding;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(
        JSON.stringify(payload, null, 2)
      );
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (error) {
      console.error('Could not copy finding JSON:', error);
    }
  };

  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-white">
            Culprit Attribution
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Diagnosis based on the stored finding and its evidence.
          </p>
        </div>

        <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs font-semibold text-amber-300">
          {verdict.verdict || 'DIAGNOSTIC'}
        </span>
      </div>

      <div className="rounded-xl border border-[#26344d] bg-[#111827] p-5 space-y-5">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-amber-500/10 p-2">
            <Zap className="h-5 w-5 text-amber-300" />
          </div>

          <div className="min-w-0 flex-1">
            <h3 className="font-semibold text-white">
              {headline}
            </h3>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              {description}
            </p>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-4">
            <p className="text-xs text-slate-400">
              Culprit confidence
            </p>
            <p className="mt-2 text-2xl font-semibold text-white">
              {confidenceDisplay}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {scoreNote}
            </p>
          </div>

          <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-4">
            <p className="text-xs text-slate-400">
              Supporting events
            </p>
            <p className="mt-2 text-2xl font-semibold text-white">
              {culprit.evidenceCount ?? evidenceIds.length}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Event references recorded in the finding
            </p>
          </div>
        </div>

        {verdict.reasons?.length > 0 && (
          <div>
            <h4 className="text-sm font-semibold text-white mb-2">
              Verdict reasons
            </h4>
            <ul className="space-y-2">
              {verdict.reasons.map((reason, index) => (
                <li
                  key={`${index}-${reason}`}
                  className="flex gap-2 text-sm text-slate-300"
                >
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>{reason}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="rounded-lg border border-[#26344d] bg-[#0b1220] p-4">
          <h4 className="text-sm font-semibold text-white">
            Recommendation
          </h4>
          <p className="mt-2 text-sm leading-6 text-slate-300">
            {recommendation}
          </p>
        </div>

        {evidenceIds.length > 0 && (
          <div>
            <h4 className="text-sm font-semibold text-white mb-2">
              Supporting event IDs
            </h4>
            <ul className="space-y-1">
              {evidenceIds.map((eventId, index) => (
                <li
                  key={`${eventId}-${index}`}
                  className="break-all font-mono text-xs text-slate-400"
                >
                  {eventId}
                </li>
              ))}
            </ul>
          </div>
        )}

        {culprit.disclaimer && (
          <p className="text-xs leading-5 text-slate-500">
            {culprit.disclaimer}
          </p>
        )}

        <div className="flex flex-wrap gap-3 border-t border-[#26344d] pt-4">
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-2 rounded-lg border border-[#34435d] px-3 py-2 text-sm text-slate-200 hover:bg-[#1a2337]"
          >
            {copied ? (
              <Check className="h-4 w-4" />
            ) : (
              <Copy className="h-4 w-4" />
            )}
            {copied ? 'Copied JSON' : 'Copy finding JSON'}
          </button>

          <button
            type="button"
            onClick={onInspectTrace}
            className="inline-flex items-center gap-2 rounded-lg bg-purple-600 px-3 py-2 text-sm font-medium text-white hover:bg-purple-500"
          >
            <Search className="h-4 w-4" />
            Inspect Trace
          </button>

          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex items-center gap-2 rounded-lg border border-[#34435d] px-3 py-2 text-sm text-slate-200 hover:bg-[#1a2337]"
          >
            <RotateCcw className="h-4 w-4" />
            Refresh page
          </button>
        </div>
      </div>
    </section>
  );
}
