import React, { useState } from 'react';
import {
  FileSpreadsheet,
  ChevronDown,
  ChevronUp,
  Table,
  CheckCircle2,
  Trash2,
} from 'lucide-react';
import type { DatasetSummary, ProfileReport } from '../api/types';

interface DatasetOverviewProps {
  dataset: DatasetSummary;
  profile: ProfileReport | null;
  isLoadingProfile: boolean;
  onRemoveDataset: () => void;
}

export const DatasetOverview: React.FC<DatasetOverviewProps> = ({
  dataset,
  profile,
  isLoadingProfile,
  onRemoveDataset,
}) => {
  const [showColumnsDrawer, setShowColumnsDrawer] = useState(false);
  const [showSampleDrawer, setShowSampleDrawer] = useState(false);

  const numericCols = profile?.numeric_columns || [];
  const categoricalCols = profile?.categorical_columns || [];
  const datetimeCols = profile?.columns.filter((c) => c.category === 'datetime') || [];
  const duplicateRows = profile?.duplicate_rows;

  return (
    <section
      aria-label="Active dataset summary"
      className="w-full rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-2xs"
    >
      {/* Top Header: Filename & Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3.5 border-b border-[var(--border)]">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg)] text-[var(--accent)]">
            <FileSpreadsheet className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="font-display text-sm sm:text-base font-semibold text-[var(--text)] truncate max-w-[240px] sm:max-w-md">
                {dataset.filename}
              </h2>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-800 border border-emerald-200 shrink-0">
                <CheckCircle2 className="h-2.5 w-2.5" />
                <span>Ready</span>
              </span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {profile && profile.sample_rows && profile.sample_rows.length > 0 && (
            <button
              type="button"
              onClick={() => setShowSampleDrawer(!showSampleDrawer)}
              aria-expanded={showSampleDrawer}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text)] px-2.5 py-1.5 rounded-md hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
            >
              <Table className="h-3.5 w-3.5" />
              <span>{showSampleDrawer ? 'Hide preview' : 'Preview rows'}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setShowColumnsDrawer(!showColumnsDrawer)}
            aria-expanded={showColumnsDrawer}
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text)] px-2.5 py-1.5 rounded-md hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
          >
            <span>{showColumnsDrawer ? 'Hide schema' : 'Inspect schema'}</span>
            {showColumnsDrawer ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>

          <button
            type="button"
            onClick={onRemoveDataset}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-muted)] hover:text-[var(--signal-rose)] hover:border-rose-200 hover:bg-rose-50/50 transition-colors cursor-pointer"
            title="Remove dataset and upload another"
          >
            <Trash2 className="h-3 w-3" />
            <span>Remove</span>
          </button>
        </div>
      </div>

      {/* Hairline-divided Instrument Metrics Strip */}
      <dl className="grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)] pt-3 text-xs">
        <div className="py-1.5 sm:pr-4">
          <dt className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider font-mono">Rows</dt>
          <dd className="text-sm font-semibold text-[var(--text)] font-mono tabular-nums mt-0.5">
            {Number(dataset.row_count).toLocaleString()}
          </dd>
        </div>

        <div className="py-1.5 sm:px-4">
          <dt className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider font-mono">Columns</dt>
          <dd className="text-sm font-semibold text-[var(--text)] font-mono tabular-nums mt-0.5">
            {dataset.column_count}
          </dd>
        </div>

        <div className="py-1.5 sm:px-4">
          <dt className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider font-mono">Feature mix</dt>
          <dd className="text-xs font-medium text-[var(--text)] mt-1 tabular-nums">
            {isLoadingProfile ? (
              <span className="text-[var(--text-muted)] italic">Profiling…</span>
            ) : (
              <span>
                <strong className="font-mono">{numericCols.length}</strong> num ·{' '}
                <strong className="font-mono">{categoricalCols.length}</strong> cat
                {datetimeCols.length > 0 && (
                  <>
                    {' '}· <strong className="font-mono">{datetimeCols.length}</strong> time
                  </>
                )}
              </span>
            )}
          </dd>
        </div>

        <div className="py-1.5 sm:px-4">
          <dt className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider font-mono">Duplicate rows</dt>
          <dd className="text-sm font-semibold text-[var(--text)] font-mono tabular-nums mt-0.5">
            {duplicateRows !== undefined ? duplicateRows.toLocaleString() : '—'}
          </dd>
        </div>

        <div className="py-1.5 sm:pl-4 col-span-2 sm:col-span-1">
          <dt className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider font-mono">Memory</dt>
          <dd className="text-sm font-semibold text-[var(--text)] font-mono tabular-nums mt-0.5">
            {dataset.memory_mb} MB
          </dd>
        </div>
      </dl>

      {/* Columns List Drawer */}
      {showColumnsDrawer && (
        <div className="mt-3.5 pt-3.5 border-t border-[var(--border)]">
          <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-2 font-mono">
            Schema ({dataset.columns.length} columns)
          </h4>
          <div className="flex flex-wrap gap-1.5 max-h-44 overflow-y-auto p-0.5">
            {profile?.columns
              ? profile.columns.map((col) => (
                  <div
                    key={col.name}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-1 text-xs text-[var(--text)]"
                    title={`Type: ${col.dtype} | Nulls: ${col.null_count} (${col.null_percentage}%) | Unique: ${col.unique_count}`}
                  >
                    <span className="font-mono text-[11px] font-medium">{col.name}</span>
                    <span
                      className={`text-[9px] px-1.5 py-0.2 rounded uppercase font-semibold ${
                        col.category === 'numeric'
                          ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                          : col.category === 'categorical'
                          ? 'bg-[var(--surface-muted)] text-[var(--text)]'
                          : col.category === 'datetime'
                          ? 'bg-teal-50 text-[var(--signal-teal)] border border-teal-200'
                          : 'bg-[var(--surface)] text-[var(--text-muted)]'
                      }`}
                    >
                      {col.category}
                    </span>
                    {col.null_percentage > 0 && (
                      <span className="text-[9px] text-[var(--signal-rose)] font-mono tabular-nums">
                        {col.null_percentage}% null
                      </span>
                    )}
                  </div>
                ))
              : dataset.columns.map((colName) => (
                  <span
                    key={colName}
                    className="inline-block rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-1 font-mono text-[11px] text-[var(--text)]"
                  >
                    {colName}
                  </span>
                ))}
          </div>
        </div>
      )}

      {/* Data Sample Preview Drawer */}
      {showSampleDrawer && profile?.sample_rows && (
        <div className="mt-3.5 pt-3.5 border-t border-[var(--border)]">
          <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-2 font-mono">
            Sample Preview (First 5 Rows)
          </h4>
          <div className="overflow-x-auto rounded-lg border border-[var(--border)]">
            <table className="min-w-full divide-y divide-[var(--border)] text-xs">
              <thead className="bg-[var(--surface-muted)]">
                <tr>
                  {dataset.columns.map((c) => (
                    <th
                      key={c}
                      className="px-3 py-2 text-left font-mono font-semibold text-[var(--text)] whitespace-nowrap text-[11px]"
                    >
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] bg-[var(--surface)]">
                {profile.sample_rows.slice(0, 5).map((row, idx) => (
                  <tr key={idx} className="hover:bg-[var(--bg)]/60 font-mono text-[11px] tabular-nums">
                    {dataset.columns.map((c) => (
                      <td
                        key={c}
                        className="px-3 py-1.5 text-[var(--text-muted)] whitespace-nowrap"
                      >
                        {row[c] !== null && row[c] !== undefined
                          ? String(row[c])
                          : 'null'}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
};
