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
    detail: 'Computing Pearson coefficients and two-tailed Fisher p-values',
  },
  {
    id: 'groups',
    label: 'Subgroup divergence',
    detail: 'Measuring categorical segment deviations vs. population mean',
  },
  {
    id: 'time',
    label: 'Temporal cycles',
    detail: 'Scanning hourly, weekday, and monthly peak/trough spreads',
  },
  {
    id: 'interactions',
    label: 'Factor interactions',
    detail: 'Testing two-way combinations for non-additive effects',
  },
  {
    id: 'quality',
    label: 'Data quality audit',
    detail: 'Flagging missingness, constant columns, duplicates, and 3× IQR outliers',
  },
  {
    id: 'synthesis',
    label: 'Cross-type ranking & AI synthesis',
    detail: 'Validating candidate IDs and writing evidence-backed explanations',
  },
];

export const DiscoveryProgress: React.FC = () => {
  const [currentStageIndex, setCurrentStageIndex] = useState(0);

  useEffect(() => {
    const interval = setInterval(() => {
      setCurrentStageIndex((prev) => {
        if (prev < DISCOVERY_STAGES.length - 1) {
          return prev + 1;
        }
        return prev;
      });
    }, 650);

    return () => clearInterval(interval);
  }, []);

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
            Investigation Running
          </div>
          <h3 className="font-display text-lg font-bold text-[var(--text)] tracking-tight">
            DataPilot is scanning your dataset
          </h3>
        </div>
        <span className="font-mono text-xs font-semibold tabular-nums text-[var(--text-muted)] bg-[var(--bg)] border border-[var(--border)] rounded-md px-2.5 py-1 self-start sm:self-auto">
          Stage {currentStageIndex + 1} / {DISCOVERY_STAGES.length}
        </span>
      </div>

      {/* Linear Progress Bar */}
      <div className="w-full h-1.5 bg-[var(--surface-muted)] rounded-full overflow-hidden my-4">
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

          return (
            <li
              key={stage.id}
              className={`py-2.5 flex items-center gap-3 text-xs transition-opacity duration-200 ${
                isPending ? 'opacity-40' : 'opacity-100'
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
                      <span className="text-[var(--accent)] font-semibold">running…</span>
                    ) : isDone ? (
                      <span className="text-[var(--signal-teal)]">complete</span>
                    ) : (
                      <span className="text-[var(--text-muted)]">queued</span>
                    )}
                  </span>
                </div>
                {isCurrent && (
                  <p className="text-[11px] text-[var(--text-muted)] mt-0.5 truncate">
                    {stage.detail}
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
