import React from 'react';
import { Compass, RotateCcw } from 'lucide-react';
import type { HealthResponse } from '../api/types';

export type WorkflowPhase = 'upload' | 'inspect' | 'discover';

interface HeaderProps {
  health: HealthResponse | null;
  healthLoading: boolean;
  healthWaking?: boolean;
  onRetryHealth?: () => void;
  onReset?: () => void;
  hasActiveDataset: boolean;
  phase?: WorkflowPhase;
}

const STEPS: { id: WorkflowPhase; num: string; label: string }[] = [
  { id: 'upload', num: '01', label: 'Upload' },
  { id: 'inspect', num: '02', label: 'Inspect' },
  { id: 'discover', num: '03', label: 'Discover' },
];

export const Header: React.FC<HeaderProps> = ({
  health,
  healthLoading,
  healthWaking = false,
  onRetryHealth,
  onReset,
  hasActiveDataset,
  phase = 'upload',
}) => {
  const isHealthy = health?.status === 'healthy' || health?.status === 'online';
  const activeIdx = STEPS.findIndex((s) => s.id === phase);

  return (
    <header className="no-print sticky top-0 z-30 w-full border-b border-[var(--border)] bg-[var(--surface)]/95 backdrop-blur-sm">
      <div className="mx-auto flex h-14 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
        {/* Brand Wordmark (returns to home page) */}
        <button
          type="button"
          onClick={() => {
            if (onReset) {
              onReset();
            } else {
              window.location.assign('/');
            }
          }}
          className="flex items-center gap-2.5 min-w-0 text-left rounded-lg pr-2 py-1 hover:opacity-85 transition-opacity cursor-pointer"
          title="Return to DataPilot home"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#15171a] text-white">
            <Compass className="h-4 w-4 text-[#5c8eff]" />
          </div>
          <div className="flex items-baseline gap-2 min-w-0">
            <span className="font-display font-bold tracking-tight text-[var(--text)] text-base">
              DataPilot
            </span>
            <span className="hidden sm:inline text-[var(--border-strong)] text-xs select-none">/</span>
            <span className="hidden sm:inline text-xs text-[var(--text-muted)] truncate">
              Questionless discovery
            </span>
          </div>
        </button>

        {/* Center Navigation: Landing section anchors when idle, workflow progress when active */}
        {hasActiveDataset || phase !== 'upload' ? (
          <nav aria-label="Discovery workflow" className="hidden md:flex items-center gap-1.5 text-xs">
            {STEPS.map((step, idx) => {
              const isCurrent = idx === activeIdx;
              const isDone = idx < activeIdx;
              return (
                <React.Fragment key={step.id}>
                  <div
                    className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-md transition-colors ${
                      isCurrent
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] font-semibold'
                        : isDone
                        ? 'text-[var(--text)] font-medium'
                        : 'text-[var(--text-muted)] opacity-60'
                    }`}
                  >
                    <span className="font-mono text-[10px] tabular-nums">{step.num}</span>
                    <span>{step.label}</span>
                  </div>
                  {idx < STEPS.length - 1 && (
                    <span className="text-[var(--border-strong)] text-xs select-none">›</span>
                  )}
                </React.Fragment>
              );
            })}
          </nav>
        ) : (
          <nav aria-label="Overview sections" className="hidden md:flex items-center gap-1 text-xs">
            {[
              { href: '#what-it-is', label: 'What it is' },
              { href: '#how-to-use', label: 'How it works' },
              { href: '#difference', label: 'Vs. other AI' },
              { href: '#accuracy', label: 'Accuracy' },
            ].map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="px-2.5 py-1 rounded-md font-medium text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors"
              >
                {item.label}
              </a>
            ))}
          </nav>
        )}

        {/* Right side status & action */}
        <div className="flex items-center gap-2.5 text-xs shrink-0">
          {hasActiveDataset && onReset && (
            <button
              type="button"
              onClick={onReset}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
              title="Start over with another dataset"
            >
              <RotateCcw className="h-3 w-3 text-[var(--text-muted)]" />
              <span className="hidden sm:inline">New dataset</span>
              <span className="sm:hidden">Reset</span>
            </button>
          )}

          {/* Backend Status indicator */}
          {healthLoading ? (
            <div
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-[11px]"
              title={
                healthWaking
                  ? 'Waking backend service from sleep (Render free tier can take ~45–60s)'
                  : 'Checking backend API status'
              }
            >
              <span
                className={`h-1.5 w-1.5 rounded-full animate-pulse ${
                  healthWaking ? 'bg-amber-500' : 'bg-zinc-400'
                }`}
              />
              <span className={healthWaking ? 'font-medium text-amber-800' : 'text-[var(--text-muted)]'}>
                {healthWaking ? 'Waking backend…' : 'Connecting'}
              </span>
            </div>
          ) : isHealthy ? (
            <div
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-[11px]"
              title={
                health?.gemini_model
                  ? `Engine: ${health.gemini_model} (${
                      health.gemini_key_configured ? 'AI synthesis active' : 'Deterministic fallback'
                    })`
                  : 'Backend API Ready'
              }
            >
              <span className="h-2 w-2 rounded-full bg-emerald-600" />
              <span className="font-medium text-[var(--text)]">Engine ready</span>
            </div>
          ) : (
            <button
              type="button"
              onClick={onRetryHealth}
              className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-[var(--signal-amber-soft)] px-2.5 py-1 text-[11px] font-medium text-amber-900 hover:bg-amber-100/70 transition-colors cursor-pointer"
              title="Backend did not respond yet — click to retry connection"
            >
              <span className="h-2 w-2 rounded-full bg-amber-600" />
              <span>Offline · Retry</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
};
