import { useEffect, useState } from 'react';
import { RefreshCw, Download, Check, Printer } from 'lucide-react';
import type { DiscoveryResponse } from '../api/types';
import { DiscoveryCard } from './DiscoveryCard';
import { EmptyState } from './EmptyState';

interface DiscoveryReportViewProps {
  report: DiscoveryResponse;
  maxFindings: number;
  isDiscovering?: boolean;
  onMaxFindingsChange: (val: number) => void;
  onRunAgain: (count: number) => void;
  onReset: () => void;
}

const DEPTH_OPTIONS = [5, 8, 10, 12, 15];
const REPORT_TIP_STORAGE_KEY = 'datapilot_report_reading_tip_seen_v1';

function hasSeenReportTip() {
  try {
    return Boolean(localStorage.getItem(REPORT_TIP_STORAGE_KEY));
  } catch {
    return false;
  }
}

export const DiscoveryReportView: React.FC<DiscoveryReportViewProps> = ({
  report,
  maxFindings,
  isDiscovering = false,
  onMaxFindingsChange,
  onRunAgain,
  onReset,
}) => {
  const [selectedFilter, setSelectedFilter] = useState<string>('all');
  const [exportToastVisible, setExportToastVisible] = useState(false);
  const [showReportTip, setShowReportTip] = useState(() => !hasSeenReportTip());

  const { filename, executive_summary, summary, findings } = report;

  useEffect(() => {
    if (!showReportTip || findings.length === 0) return;
    try {
      localStorage.setItem(REPORT_TIP_STORAGE_KEY, 'true');
    } catch {
      // The tip remains visible when browser storage is unavailable.
    }
  }, [findings.length, showReportTip]);

  const categories = [
    { id: 'all', label: 'All Findings', count: findings.length },
    {
      id: 'correlation',
      label: 'Relationships',
      count: findings.filter((f) => f.type === 'correlation').length,
    },
    {
      id: 'difference',
      label: 'Differences',
      count: findings.filter(
        (f) => f.type === 'group_difference' || f.type === 'category_numeric'
      ).length,
    },
    {
      id: 'pattern',
      label: 'Patterns & Trends',
      count: findings.filter(
        (f) =>
          f.type === 'time_pattern' ||
          f.type === 'trend_change' ||
          f.type === 'interaction'
      ).length,
    },
    {
      id: 'predictive',
      label: 'Predictive',
      count: findings.filter((f) => f.type === 'predictive_signal').length,
    },
    {
      id: 'quality',
      label: 'Quality & Outliers',
      count: findings.filter(
        (f) =>
          f.type === 'data_quality' ||
          f.type === 'outlier_drivers' ||
          f.type === 'anomaly'
      ).length,
    },
  ];

  const activeCategory = categories.find((c) => c.id === selectedFilter) ?? categories[0];

  const filteredFindings =
    selectedFilter === 'all'
      ? findings
      : findings.filter((f) => {
          if (selectedFilter === 'difference') {
            return f.type === 'group_difference' || f.type === 'category_numeric';
          }
          if (selectedFilter === 'pattern') {
            return (
              f.type === 'time_pattern' ||
              f.type === 'trend_change' ||
              f.type === 'interaction'
            );
          }
          if (selectedFilter === 'predictive') {
            return f.type === 'predictive_signal';
          }
          if (selectedFilter === 'quality') {
            return (
              f.type === 'data_quality' ||
              f.type === 'outlier_drivers' ||
              f.type === 'anomaly'
            );
          }
          return f.type === selectedFilter;
        });

  if (!findings || findings.length === 0) {
    return <EmptyState onReset={onReset} onRetry={() => onRunAgain(maxFindings)} />;
  }

  const handleExportMarkdown = () => {
    const lines: string[] = [
      `# DataPilot Discovery Report — ${filename}`,
      '',
      `- **Dataset:** \`${filename}\` (${Number(summary.rows).toLocaleString()} rows × ${summary.columns} columns)`,
      `- **Requested Depth (\`max_findings\`):** ${maxFindings}`,
      `- **Candidates Examined:** ${summary.candidates_examined}`,
      `- **Findings Returned:** ${summary.findings_returned}`,
      `- **Execution Time:** ${Math.round(summary.execution_time_ms)} ms`,
      '',
      ...(executive_summary ? [`## Executive Summary`, '', executive_summary, ''] : []),
      '---',
      '',
    ];

    findings.forEach((f, idx) => {
      lines.push(`## #${idx + 1} ${f.title}`);
      lines.push(`- **Type:** \`${f.type}\` | **Importance:** ${f.importance} | **Score:** ${f.discovery_score}`);
      if (f.columns?.length) {
        lines.push(`- **Columns:** ${f.columns.map((c) => `\`${c}\``).join(', ')}`);
      }
      if (f.rank_reason) {
        lines.push(`- **Ranking:** ${f.rank_reason}`);
      }
      lines.push('');
      lines.push(`**Interpreted by AI:** ${f.explanation}`);
      if (f.evidence?.description) {
        lines.push('');
        lines.push(`**Calculated by DataPilot:** ${f.evidence.description}`);
      }
      if (f.caution) {
        lines.push('');
        lines.push(`> **Analytical Caution:** ${f.caution}`);
      }
      lines.push('');
    });

    lines.push('---');
    lines.push('');
    lines.push('_Generated by DataPilot – numbers computed in Python, narrative by LLM._');
    lines.push('');

    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const stem = filename.replace(/\.[^/.]+$/, '');
    link.href = url;
    link.download = `${stem}_discovery_report.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);

    setExportToastVisible(true);
    setTimeout(() => setExportToastVisible(false), 2500);
  };

  return (
    <div className="w-full space-y-5">
      {/* Report Header & Compact Metrics Strip */}
      <section
        aria-label="Discovery report summary"
        className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 shadow-2xs"
      >
        <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-4 pb-4 border-b border-[var(--border)]">
          <div className="space-y-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="inline-block text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] bg-[var(--accent-soft)] px-2 py-0.5 rounded font-semibold">
                Discovery Research Brief
              </span>
              {isDiscovering && (
                <span className="no-print inline-flex items-center gap-1.5 rounded-full border border-brand-200 bg-[var(--accent-soft)] px-2.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--accent)] animate-pulse">
                  AI refining explanations…
                </span>
              )}
              {summary.cached && !isDiscovering && (
                <span className="no-print inline-flex items-center rounded-full border border-teal-200 bg-[var(--signal-teal-soft)] px-2 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]">
                  Using cached results
                </span>
              )}
              <span className="font-mono text-xs text-[var(--text-muted)] truncate max-w-xs sm:max-w-md">
                {filename}
              </span>
            </div>
            <h2 className="font-display text-xl sm:text-2xl font-bold text-[var(--text)] tracking-tight">
              Ranked Discovery Findings
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-muted)]">
              Every statistic computed deterministically in Python; interpretations &amp; cautions written strictly against verified IDs.
            </p>
            {executive_summary && (
              <div className="mt-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] border-l-2 border-l-[var(--accent)] px-4 py-3 max-w-3xl">
                <span className="block text-[10px] font-mono uppercase tracking-wider text-[var(--accent)] font-semibold mb-1">
                  Executive Brief
                </span>
                <p className="text-xs sm:text-[13px] text-[var(--text)] leading-relaxed">
                  {executive_summary}
                </p>
              </div>
            )}
          </div>

          {/* Inline Depth + Re-run + Export Controls */}
          <div className="no-print flex flex-wrap items-center gap-2 shrink-0">
            <label htmlFor="report-depth-select" className="text-[11px] font-mono text-[var(--text-muted)]">
              Depth:
            </label>
            <select
              id="report-depth-select"
              value={maxFindings}
              disabled={isDiscovering}
              onChange={(e) => {
                const next = Number(e.target.value);
                onMaxFindingsChange(next);
                onRunAgain(next);
              }}
              className="rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 font-mono text-xs font-semibold text-[var(--text)] cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {DEPTH_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt} findings
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => onRunAgain(maxFindings)}
              disabled={isDiscovering}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5 text-[var(--text-muted)]" />
              <span>Re-run</span>
            </button>

            <button
              type="button"
              onClick={handleExportMarkdown}
              disabled={isDiscovering}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
              title="Download discovery report as Markdown"
            >
              {exportToastVisible ? (
                <>
                  <Check className="h-3.5 w-3.5 text-[var(--signal-teal)]" />
                  <span role="status" className="text-[var(--signal-teal)]">Report downloaded</span>
                </>
              ) : (
                <>
                  <Download className="h-3.5 w-3.5 text-[var(--accent)]" />
                  <span>Export .md</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={() => window.print()}
              disabled={isDiscovering}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
              title="Print or save discovery report as PDF"
            >
              <Printer className="h-3.5 w-3.5 text-[var(--text-muted)]" />
              <span>Print / PDF</span>
            </button>
          </div>
        </div>

        {/* Hairline Metrics Strip */}
        <dl className="grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)] pt-3.5 text-xs">
          <div className="py-1 sm:pr-4">
            <dt className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">Rows</dt>
            <dd className="font-mono text-sm font-semibold text-[var(--text)] tabular-nums mt-0.5">
              {Number(summary.rows).toLocaleString()}
            </dd>
          </div>

          <div className="py-1 sm:px-4">
            <dt className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">Columns</dt>
            <dd className="font-mono text-sm font-semibold text-[var(--text)] tabular-nums mt-0.5">
              {summary.columns}
            </dd>
          </div>

          <div className="py-1 sm:px-4">
            <dt className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">Candidates Tested</dt>
            <dd className="font-mono text-sm font-semibold text-[var(--text)] tabular-nums mt-0.5">
              {summary.candidates_examined}
            </dd>
          </div>

          <div className="py-1 sm:px-4">
            <dt className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">Findings Returned</dt>
            <dd className="font-mono text-sm font-semibold text-[var(--accent)] tabular-nums mt-0.5">
              {summary.findings_returned}
            </dd>
          </div>

          <div className="py-1 sm:pl-4 col-span-2 sm:col-span-1">
            <dt className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">Runtime</dt>
            <dd className="font-mono text-sm font-semibold text-[var(--text-muted)] tabular-nums mt-0.5">
              {Math.round(summary.execution_time_ms).toLocaleString()} ms
            </dd>
          </div>
        </dl>
      </section>

      {showReportTip && (
        <aside
          role="note"
          className="no-print rounded-xl border border-brand-200 bg-[var(--accent-soft)]/45 px-4 py-3 text-xs text-[var(--text)] flex items-start justify-between gap-3"
        >
          <p className="leading-relaxed">
            <strong className="font-semibold">How to read this report:</strong>{' '}
            Start with the chart and highlighted Python metrics, review the analytical caution
            before acting (associations do not prove cause), and check the open{' '}
            <em>Python evidence &amp; ranking</em> drawer for exact formulas and rank rationale.
          </p>
          <button
            type="button"
            onClick={() => setShowReportTip(false)}
            aria-label="Dismiss reading tip"
            className="shrink-0 rounded px-1.5 py-0.5 text-[11px] font-mono text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface)] transition-colors cursor-pointer"
          >
            Dismiss
          </button>
        </aside>
      )}

      {/* Filter Bar */}
      <div
        role="tablist"
        aria-label="Filter findings by category"
        className="no-print flex items-center gap-1.5 overflow-x-auto pb-1 text-xs"
      >
        {categories.map((cat) => {
          const active = selectedFilter === cat.id;
          return (
            <button
              key={cat.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setSelectedFilter(cat.id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap ${
                active
                  ? 'bg-[var(--text)] text-white shadow-2xs'
                  : cat.count === 0
                  ? 'bg-[var(--surface-subtle)] text-[var(--text-muted)]/70 border border-[var(--border)] hover:text-[var(--text)]'
                  : 'bg-[var(--surface)] text-[var(--text-muted)] border border-[var(--border)] hover:text-[var(--text)] hover:bg-[var(--surface-muted)]'
              }`}
            >
              <span>{cat.label}</span>
              <span
                className={`text-[10px] px-1.5 py-0.2 rounded font-mono tabular-nums ${
                  active
                    ? 'bg-white/15 text-white'
                    : 'bg-[var(--bg)] text-[var(--text-muted)]'
                }`}
              >
                {cat.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Discovery Cards or Filter Empty State */}
      {filteredFindings.length === 0 ? (
        <section
          aria-label="No findings in filter"
          className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-6 sm:p-8 text-center space-y-3"
        >
          <p className="font-display text-base font-bold text-[var(--text)]">
            No findings in &ldquo;{activeCategory.label}&rdquo; at depth {maxFindings}
          </p>
          <p className="text-xs text-[var(--text-muted)] max-w-md mx-auto leading-relaxed">
            This category had no signals above statistical thresholds among the top{' '}
            {maxFindings} ranked findings for {filename}.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            <button
              type="button"
              onClick={() => setSelectedFilter('all')}
              className="rounded-lg bg-[var(--text)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-zinc-800 transition-colors cursor-pointer"
            >
              Show all {findings.length} findings
            </button>
            {maxFindings < 15 && !isDiscovering && (
              <button
                type="button"
                onClick={() => {
                  onMaxFindingsChange(15);
                  onRunAgain(15);
                }}
                className="rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3.5 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
              >
                Scan deeper (15 findings)
              </button>
            )}
          </div>
        </section>
      ) : (
        <div className="space-y-4">
          {filteredFindings.map((finding, index) => {
            const overallIndex = findings.findIndex((item) => item.id === finding.id);
            return (
              <DiscoveryCard
                key={finding.id || index}
                finding={finding}
                orderNumber={overallIndex >= 0 ? overallIndex + 1 : index + 1}
                datasetId={report.dataset_id}
                initiallyExpandEvidence={overallIndex >= 0 && overallIndex < 2}
              />
            );
          })}
        </div>
      )}
    </div>
  );
};
