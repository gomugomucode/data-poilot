import React from 'react';
import { Compass, ArrowRight } from 'lucide-react';

interface DiscoveryCTAProps {
  onDiscover: (maxFindings: number) => void;
  isDiscovering: boolean;
  maxFindings: number;
  onMaxFindingsChange: (val: number) => void;
}

const FINDING_OPTIONS = [5, 8, 10, 12, 15];

export const DiscoveryCTA: React.FC<DiscoveryCTAProps> = ({
  onDiscover,
  isDiscovering,
  maxFindings,
  onMaxFindingsChange,
}) => {
  return (
    <section
      aria-label="Run dataset discovery"
      className="w-full rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-6 sm:p-8 shadow-2xs"
    >
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
        {/* Left: Action Framing */}
        <div className="space-y-2 max-w-xl">
          <div className="inline-flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] bg-[var(--accent-soft)] px-2.5 py-0.5 rounded-full font-semibold">
            <span>Step 2 • Autonomous Investigation</span>
          </div>

          <h3 className="font-display text-xl sm:text-2xl font-bold text-[var(--text)] tracking-tight">
            Ready to uncover hidden patterns
          </h3>

          <p className="text-xs sm:text-sm text-[var(--text-muted)] leading-relaxed">
            DataPilot will automatically run nine deterministic sweeps—correlations, subgroups,
            time cycles, trends &amp; regime shifts, interactions, data quality, outlier drivers,
            and standalone predictive signals—with no questions required.
          </p>
        </div>

        {/* Right: Count Selector + Primary CTA */}
        <div className="flex flex-col sm:flex-row lg:flex-col items-stretch sm:items-center lg:items-end gap-3.5 shrink-0">
          {/* Segmented Findings Count Selector */}
          <div className="flex flex-col items-start lg:items-end gap-1.5">
            <span className="text-[11px] font-mono text-[var(--text-muted)]">
              Findings depth <span className="text-[var(--text)]">(8–12 recommended)</span>
            </span>
            <div
              role="group"
              aria-label="Number of findings to return"
              className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--bg)] p-1 gap-0.5"
            >
              {FINDING_OPTIONS.map((opt) => {
                const isActive = maxFindings === opt;
                return (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => onMaxFindingsChange(opt)}
                    disabled={isDiscovering}
                    aria-pressed={isActive}
                    className={`px-3 py-1 rounded-md font-mono text-xs font-semibold tabular-nums transition-all cursor-pointer ${
                      isActive
                        ? 'bg-[var(--surface)] text-[var(--text)] shadow-2xs border border-[var(--border)]'
                        : 'text-[var(--text-muted)] hover:text-[var(--text)] border border-transparent'
                    }`}
                  >
                    {opt}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Primary CTA */}
          <button
            type="button"
            onClick={() => onDiscover(maxFindings)}
            disabled={isDiscovering}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-[var(--accent)] px-6 py-3 text-sm font-semibold text-white shadow-xs hover:bg-[#0748cc] active:bg-[#0b3ba3] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer group"
          >
            <Compass className="h-4 w-4 text-white/85" />
            <span>Discover Hidden Patterns</span>
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
          </button>
        </div>
      </div>
    </section>
  );
};
