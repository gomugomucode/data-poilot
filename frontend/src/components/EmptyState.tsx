import React from 'react';
import { SearchX, RefreshCw } from 'lucide-react';

interface EmptyStateProps {
  onReset: () => void;
  onRetry?: () => void;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ onReset, onRetry }) => {
  return (
    <section className="w-full max-w-md mx-auto rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-7 text-center shadow-2xs">
      <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--bg)] text-[var(--text-muted)] mb-4">
        <SearchX className="h-5 w-5" />
      </div>

      <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)] mb-1">
        Evaluation Complete
      </div>
      <h3 className="font-display text-lg font-bold text-[var(--text)]">
        No strong discoveries found
      </h3>

      <p className="mt-2 text-xs sm:text-sm text-[var(--text-muted)] leading-relaxed">
        DataPilot investigated this dataset, but no relationships passed its current
        statistical significance and variance thresholds.
      </p>

      <div className="mt-5 flex flex-col sm:flex-row items-center justify-center gap-2.5">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3.5 py-2 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Retry analysis</span>
          </button>
        )}

        <button
          type="button"
          onClick={onReset}
          className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#15171a] px-3.5 py-2 text-xs font-semibold text-white hover:bg-zinc-800 transition-colors cursor-pointer"
        >
          <span>Try another dataset</span>
        </button>
      </div>
    </section>
  );
};
