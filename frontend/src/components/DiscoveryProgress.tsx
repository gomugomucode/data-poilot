import React, { useEffect, useState } from 'react';
import { Check } from 'lucide-react';

interface Stage {
  id: string;
  label: string;
  detail: string;
}

const DISCOVERY_STAGES: Stage[] = [
  {
    id: 'structure',
    label: 'Deduplication & schema typing',
    detail: 'Dropping exact duplicates, ID keys, and classifying feature roles',
  },
  {
    id: 'correlations',
    label: 'Numerical relationships',
    detail: 'Computing Pearson coefficients and Benjamini-Hochberg FDR p-values',
  },
  {
    id: 'groups',
    label: 'Subgroup & category divergence',
    detail: 'Measuring segment deviations and category × numeric outcome spreads',
  },
  {
    id: 'time',
    label: 'Temporal cycles',
    detail: 'Scanning hourly, weekday, and monthly peak/trough swings and seasonality',
  },
  {
    id: 'trends',
    label: 'Trends & regime shifts',
    detail: 'Detecting chronological slopes and discrete change points over time',
  },
  {
    id: 'interactions',
    label: 'Factor interactions',
    detail: 'Testing two-way combinations for non-additive effects',
  },
  {
    id: 'quality',
    label: 'Data quality audit',
    detail: 'Auditing missingness, constants, near-duplicates, mixed types, and 3× IQR outliers',
  },
  {
    id: 'outliers',
    label: 'Outlier drivers',
    detail: 'Identifying features that separate >3× IQR extreme rows from normal records',
  },
  {
    id: 'predictive',
    label: 'Predictive signals',
    detail: 'Evaluating standalone single-feature explanatory power (screening only)',
  },
  {
    id: 'synthesis',
    label: 'Cross-type ranking & AI synthesis',
    detail: 'Python sweeps complete — AI is writing executive summary & explanations',
  },
];

interface DiscoveryProgressProps {
  activeStageId?: string | null;
  stageDetail?: string | null;
}

export const DiscoveryProgress: React.FC<DiscoveryProgressProps> = ({
  activeStageId,
  stageDetail,
}) => {
  const [fallbackIndex, setFallbackIndex] = useState(0);
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => {
      setElapsedSec((Date.now() - start) / 1000);
    }, 200);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (activeStageId) return;
    const interval = setInterval(() => {
      setFallbackIndex((prev) =>
        prev < DISCOVERY_STAGES.length - 1 ? prev + 1 : prev
      );
    }, 450);

    return () => clearInterval(interval);
  }, [activeStageId]);

  const streamedIdx = activeStageId
    ? DISCOVERY_STAGES.findIndex((s) => s.id === activeStageId)
    : -1;
  const currentStageIndex = streamedIdx >= 0 ? streamedIdx : fallbackIndex;
  const pct = Math.round(((currentStageIndex + 1) / DISCOVERY_STAGES.length) * 100);

  return (
    <section
      role="status"
      aria-live="polite"
      aria-label="Discovery progress"
      className="w-full max-w-2xl mx-auto rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-6 sm:p-7 shadow-2xs"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pb-4 border-b border-[var(--border)]">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] font-semibold mb-1">
            9 Deterministic Sweeps + AI Synthesis
          </div>
          <h3 className="font-display text-lg font-bold text-[var(--text)] tracking-tight">
            Building your discovery brief
          </h3>
        </div>
        <div className="flex items-center gap-2 self-start sm:self-auto">
          <span className="font-mono text-xs tabular-nums text-[var(--text-muted)]">
            {elapsedSec.toFixed(1)}s
          </span>
          <span className="font-mono text-xs font-semibold tabular-nums text-[var(--text-muted)] bg-[var(--bg)] border border-[var(--border)] rounded-md px-2.5 py-1">
            Stage {currentStageIndex + 1} / {DISCOVERY_STAGES.length}
          </span>
        </div>
      </div>

      {/* Linear Progress Bar */}
      <div
        role="progressbar"
        aria-label="Discovery progress"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        className="w-full h-1.5 bg-[var(--surface-muted)] rounded-full overflow-hidden my-4"
      >
        <div
          className="h-full bg-[var(--accent)] transition-all duration-300 ease-out rounded-full"
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Stage Checklist */}
      <ol className="divide-y divide-[var(--border)]">
        {DISCOVERY_STAGES.map((stage, idx) => {
          const isDone = idx < currentStageIndex;
          const isCurrent = idx === currentStageIndex;
          const isPending = idx > currentStageIndex;
          const activeDetail =
            isCurrent && stageDetail ? stageDetail : stage.detail;

          return (
            <li
              key={stage.id}
              className={`py-2 px-2.5 rounded-lg flex items-center gap-3 text-xs transition-all duration-200 ${
                isCurrent
                  ? 'bg-[var(--accent-soft)]/50'
                  : isPending
                  ? 'opacity-40'
                  : 'opacity-100'
              }`}
            >
              <div className="shrink-0">
                {isDone ? (
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-teal-50 text-[var(--signal-teal)] border border-teal-200">
                    <Check className="h-3 w-3 stroke-[2.5]" />
                  </span>
                ) : isCurrent ? (
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[var(--accent-soft)] border border-brand-200">
                    <span className="h-2 w-2 rounded-full bg-[var(--accent)] animate-pulse" />
                  </span>
                ) : (
                  <span className="flex h-5 w-5 items-center justify-center rounded-full border border-[var(--border)] text-[10px] font-mono text-[var(--text-muted)]">
                    {idx + 1}
                  </span>
                )}
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-baseline justify-between gap-2">
                  <span
                    className={`font-medium ${
                      isCurrent
                        ? 'text-[var(--text)] font-semibold'
                        : isDone
                        ? 'text-[var(--text)]'
                        : 'text-[var(--text-muted)]'
                    }`}
                  >
                    {stage.label}
                  </span>

                  <span className="font-mono text-[10px] shrink-0">
                    {isCurrent ? (
                      <span className="text-[var(--accent)] font-semibold">
                        {stage.id === 'synthesis' ? 'synthesizing…' : 'running…'}
                      </span>
                    ) : isDone ? (
                      <span className="text-[var(--signal-teal)]">complete</span>
                    ) : (
                      <span className="text-[var(--text-muted)]">queued</span>
                    )}
                  </span>
                </div>
                {isCurrent && (
                  <p className="text-[11px] text-[var(--text-muted)] mt-0.5 truncate">
                    {activeDetail}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
};
