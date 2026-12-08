import { useState } from 'react';
import { RefreshCw, Download } from 'lucide-react';
import type { DiscoveryResponse } from '../api/types';
import { DiscoveryCard } from './DiscoveryCard';
import { EmptyState } from './EmptyState';

interface DiscoveryReportViewProps {
  report: DiscoveryResponse;
  maxFindings: number;
  onMaxFindingsChange: (val: number) => void;
  onRunAgain: (count: number) => void;
  onReset: () => void;
}

const DEPTH_OPTIONS = [5, 8, 10, 12, 15];

export const DiscoveryReportView: React.FC<DiscoveryReportViewProps> = ({
  report,
  maxFindings,
  onMaxFindingsChange,
  onRunAgain,
  onReset,
}) => {
  const [selectedFilter, setSelectedFilter] = useState<string>('all');

  const { filename, summary, findings } = report;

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
      label: 'Patterns',
      count: findings.filter(
        (f) => f.type === 'time_pattern' || f.type === 'interaction'
      ).length,
    },
    {
      id: 'quality',
      label: 'Quality & Anomalies',
      count: findings.filter(
        (f) => f.type === 'data_quality' || f.type === 'anomaly'
      ).length,
    },
  ].filter((c) => c.id === 'all' || c.count > 0);

  const filteredFindings =
    selectedFilter === 'all'
      ? findings
      : findings.filter((f) => {
          if (selectedFilter === 'difference') {
            return f.type === 'group_difference' || f.type === 'category_numeric';
          }
          if (selectedFilter === 'pattern') {
            return f.type === 'time_pattern' || f.type === 'interaction';
          }
          if (selectedFilter === 'quality') {
            return f.type === 'data_quality' || f.type === 'anomaly';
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
      `- **Rows:** ${Number(summary.rows).toLocaleString()}`,
      `- **Columns:** ${summary.columns}`,
      `- **Candidates Examined:** ${summary.candidates_examined}`,
      `- **Findings Returned:** ${summary.findings_returned}`,
      `- **Execution Time:** ${Math.round(summary.execution_time_ms)} ms`,
      '',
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
                Discovery Report
              </span>
              <span className="font-mono text-xs text-[var(--text-muted)] truncate max-w-xs sm:max-w-md">
                {filename}
              </span>
            </div>
            <h2 className="font-display text-xl sm:text-2xl font-bold text-[var(--text)] tracking-tight">
              Automated Investigation Summary
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-muted)]">
              Ranked statistical findings verified in Python and synthesized with analytical cautions.
            </p>
          </div>

          {/* Inline Depth + Re-run Controls */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <label htmlFor="report-depth-select" className="text-[11px] font-mono text-[var(--text-muted)]">
              Depth:
            </label>
            <select
              id="report-depth-select"
              value={maxFindings}
              onChange={(e) => {
                const next = Number(e.target.value);
                onMaxFindingsChange(next);
                onRunAgain(next);
              }}
              className="rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 font-mono text-xs font-semibold text-[var(--text)] cursor-pointer"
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
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5 text-[var(--text-muted)]" />
              <span>Re-run</span>
            </button>

            <button
              type="button"
              onClick={handleExportMarkdown}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
              title="Download discovery report as Markdown"
            >
              <Download className="h-3.5 w-3.5 text-[var(--accent)]" />
              <span>Export .md</span>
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

      {/* Filter Bar */}
      {categories.length > 2 && (
        <div
          role="tablist"
          aria-label="Filter findings by category"
          className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs"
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
                    ? 'bg-[#15171a] text-white'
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
      )}

      {/* Discovery Cards */}
      <div className="space-y-4">
        {filteredFindings.map((finding, index) => (
          <DiscoveryCard
            key={finding.id || index}
            finding={finding}
            orderNumber={index + 1}
          />
        ))}
      </div>
    </div>
  );
};
