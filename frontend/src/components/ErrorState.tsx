import React from 'react';
import { AlertCircle, RefreshCw, ArrowLeft } from 'lucide-react';

interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  onReset: () => void;
}

export const ErrorState: React.FC<ErrorStateProps> = ({
  title = 'Analysis unavailable',
  message,
  onRetry,
  onReset,
}) => {
  return (
    <section
      role="alert"
      className="w-full max-w-md mx-auto rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-6 sm:p-7 text-center shadow-2xs"
    >
      <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-rose-50 text-[var(--signal-rose)] border border-rose-200 mb-4">
        <AlertCircle className="h-5 w-5" />
      </div>

      <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--signal-rose)] font-semibold mb-1">
        Service Notice
      </div>
      <h3 className="font-display text-lg font-bold text-[var(--text)]">{title}</h3>

      <p className="mt-2 text-xs sm:text-sm text-[var(--text-muted)] leading-relaxed">
        {message}
      </p>

      <div className="mt-5 flex flex-col sm:flex-row items-center justify-center gap-2.5">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0748cc] transition-colors cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Retry</span>
          </button>
        )}

        <button
          type="button"
          onClick={onReset}
          className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-4 py-2 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Upload another dataset</span>
        </button>
      </div>
    </section>
  );
};
