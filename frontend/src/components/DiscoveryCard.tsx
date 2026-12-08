import React, { useState } from 'react';
import {
  TrendingUp,
  GitCompare,
  Clock,
  Layers,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Copy,
  Check,
  Sparkles,
  Send,
  Wrench,
  ThumbsUp,
  ThumbsDown,
  RefreshCw,
  ShieldCheck,
  Activity,
  Target,
} from 'lucide-react';
import type { ChatResponse, DiscoveryFinding } from '../api/types';
import { investigateFinding, submitFindingFeedback } from '../api/discovery';
import { DiscoveryChart } from './DiscoveryChart';

const FEEDBACK_STORAGE_KEY = 'datapilot_finding_feedback_v1';

function readStoredVote(signature: string): 'up' | 'down' | null {
  try {
    const raw = localStorage.getItem(FEEDBACK_STORAGE_KEY);
    if (!raw) return null;
    const map = JSON.parse(raw);
    return map[signature] === 'up' || map[signature] === 'down' ? map[signature] : null;
  } catch {
    return null;
  }
}

function writeStoredVote(signature: string, vote: 'up' | 'down' | null) {
  try {
    const raw = localStorage.getItem(FEEDBACK_STORAGE_KEY);
    const map = raw ? JSON.parse(raw) : {};
    if (vote === null) {
      delete map[signature];
    } else {
      map[signature] = vote;
    }
    localStorage.setItem(FEEDBACK_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage quota errors
  }
}

interface InvestigateEntry {
  question: string;
  response?: ChatResponse;
  error?: string;
}

interface DiscoveryCardProps {
  finding: DiscoveryFinding;
  orderNumber: number;
  datasetId?: string;
  initiallyExpandEvidence?: boolean;
}

export const DiscoveryCard: React.FC<DiscoveryCardProps> = ({
  finding,
  orderNumber,
  datasetId,
  initiallyExpandEvidence = false,
}) => {
  const [isEvidenceExpanded, setIsEvidenceExpanded] = useState(initiallyExpandEvidence);
  const [showRawJson, setShowRawJson] = useState(false);
  const [hasCopied, setHasCopied] = useState(false);

  const [isInvestigateOpen, setIsInvestigateOpen] = useState(false);
  const [investigatePrompt, setInvestigatePrompt] = useState('');
  const [isInvestigating, setIsInvestigating] = useState(false);
  const [investigateHistory, setInvestigateHistory] = useState<InvestigateEntry[]>([]);

  const {
    id,
    type,
    title,
    columns,
    metric,
    evidence,
    explanation,
    caution,
    importance,
    discovery_score,
    rank_reason,
  } = finding;

  const feedbackSignature = `${type}::${[...(columns || [])].sort().join('|')}`;
  const [vote, setVote] = useState<'up' | 'down' | null>(() => readStoredVote(feedbackSignature));

  const getTypeBadge = (cat: string) => {
    switch (cat) {
      case 'correlation':
        return {
          label: 'Correlation',
          icon: TrendingUp,
          badge: 'bg-[var(--accent-soft)] text-[var(--accent)] border-brand-200',
        };
      case 'group_difference':
        return {
          label: 'Group difference',
          icon: GitCompare,
          badge: 'bg-teal-50 text-[var(--signal-teal)] border-teal-200',
        };
      case 'category_numeric':
        return {
          label: 'Category × Numeric',
          icon: GitCompare,
          badge: 'bg-teal-50 text-[var(--signal-teal)] border-teal-200',
        };
      case 'time_pattern':
        return {
          label: 'Time pattern',
          icon: Clock,
          badge: 'bg-[var(--accent-soft)] text-[var(--accent)] border-brand-200',
        };
      case 'trend_change':
        return {
          label: 'Trend & Shift',
          icon: Activity,
          badge: 'bg-sky-50 text-sky-900 border-sky-200',
        };
      case 'interaction':
        return {
          label: 'Interaction',
          icon: Layers,
          badge: 'bg-sky-50 text-sky-800 border-sky-200',
        };
      case 'data_quality':
      case 'anomaly':
        return {
          label: 'Data quality',
          icon: AlertTriangle,
          badge: 'bg-amber-50 text-[var(--signal-amber)] border-amber-200',
        };
      case 'outlier_drivers':
        return {
          label: 'Outlier Drivers',
          icon: Target,
          badge: 'bg-rose-50 text-[var(--signal-rose)] border-rose-200',
        };
      case 'predictive_signal':
        return {
          label: 'Predictive Signal',
          icon: Sparkles,
          badge: 'bg-emerald-50 text-emerald-800 border-emerald-200',
        };
      default:
        return {
          label: cat.replace('_', ' '),
          icon: TrendingUp,
          badge: 'bg-[var(--bg)] text-[var(--text)] border-[var(--border)]',
        };
    }
  };

  const typeConfig = getTypeBadge(type);
  const TypeIcon = typeConfig.icon;
  const scoreMatch = rank_reason?.match(/\(([^)]+)\)$/);
  const readableRankReason = rank_reason
    ? rank_reason.startsWith('Top ') && rank_reason.endsWith('(guaranteed category diversity)')
      ? `Included to ensure the report covers ${type.replace(/_/g, ' ')} findings.`
      : rank_reason.startsWith('Ranked by cross-type normalized score')
      ? `Ranked across all finding types using a normalized score of ${scoreMatch?.[1] ?? '—'}.`
      : rank_reason.startsWith('Deterministic back-fill')
      ? 'Added by the deterministic ranking system to meet the requested report depth.'
      : rank_reason
    : null;

  const pythonEvidenceText =
    evidence?.description ||
    (type === 'correlation'
      ? `Pearson correlation computed across ${
          metric?.sample_size
            ? Number(metric.sample_size).toLocaleString()
            : 'all'
        } valid pairs (r = ${metric?.correlation}, p-value = ${
          metric?.p_value ?? '<0.001'
        }).`
      : type === 'group_difference'
      ? `Subgroup '${metric?.group}' (n = ${
          metric?.group_size
            ? Number(metric.group_size).toLocaleString()
            : 'N/A'
        }) displays mean ${metric?.group_mean} versus population mean ${
          metric?.overall_mean
        } (delta = ${metric?.percentage_difference}%).`
      : type === 'trend_change'
      ? `Chronological analysis shows ${metric?.pct_change_over_span ?? 'significant'}% change over observed periods (r = ${metric?.trend_r ?? '—'}).`
      : type === 'outlier_drivers'
      ? `Across ${metric?.outlier_count ?? 'extreme'} rows (>3× IQR), ${metric?.driver_column} shows strong separation (effect = ${metric?.effect_ratio ?? '—'}).`
      : type === 'predictive_signal'
      ? `Standalone single-feature signal (${metric?.signal_metric ?? 'strength'} = ${metric?.signal_strength ?? '—'}); not a trained multivariable model.`
      : `Deterministic mathematical evaluation computed across features: ${(
          columns || []
        ).join(', ')}.`);

  const METRIC_LABELS: Record<string, string> = {
    slope_direction: 'Trajectory',
    slope_per_period: 'Slope per period',
    pct_change_over_span: 'Span change (%)',
    trend_r: 'Trend r',
    p_value: 'Raw p-value',
    p_value_adjusted: 'FDR q-value',
    has_change_point: 'Change point detected',
    change_point_period: 'Change-point period',
    shift_pct: 'Level shift (%)',
    target_column: 'Target column',
    target_kind: 'Target type',
    driver_column: 'Driver column',
    driver_kind: 'Driver type',
    driver_value: 'Focal category',
    outlier_count: 'Extreme rows (>3× IQR)',
    non_outlier_count: 'Typical rows',
    outlier_share_pct: 'Extreme group metric',
    non_outlier_share_pct: 'Typical group metric',
    effect_ratio: 'Separation ratio / d',
    predictor_column: 'Predictor column',
    predictor_kind: 'Predictor type',
    signal_metric: 'Signal metric',
    signal_strength: 'Explanatory power',
    accuracy_lift_pct: 'Rule lift (pp)',
    is_simple_signal_only: 'Single-feature screening only',
    discovery_score: 'Discovery score',
    rank_reason: 'Rank rationale',
  };

  const formatMetricLabel = (key: string) =>
    METRIC_LABELS[key] || key.replace(/_/g, ' ');

  const technicalEntries = Object.entries({
    ...metric,
    discovery_score: discovery_score ? `${discovery_score} / 100` : undefined,
    rank_reason: readableRankReason || rank_reason || undefined,
  }).filter(([, v]) => v !== undefined && v !== null && typeof v !== 'object');

  const rawJsonPayload = JSON.stringify(
    {
      finding_id: id,
      type,
      title,
      columns,
      metric,
      statistical_evidence: evidence,
      discovery_score,
      rank_reason,
    },
    null,
    2
  );

  const handleCopyJson = () => {
    navigator.clipboard.writeText(rawJsonPayload);
    setHasCopied(true);
    setTimeout(() => setHasCopied(false), 2000);
  };

  const defaultFollowupQuestion = `Investigate "${title}" (${pythonEvidenceText}) on columns ${(columns || []).join(', ')}. What deeper subgroup breakdown, distribution statistics, or potential confounders stand out?`;

  const quickChips =
    type === 'trend_change'
      ? [
          `Compare metrics before and after ${metric?.change_point_period || 'the midpoint'}`,
          `Check whether subgroup mix shifted over time in ${columns?.[1] || 'this metric'}`,
          `Inspect potential outliers driving this ${metric?.slope_direction || 'time'} trend`,
        ]
      : type === 'outlier_drivers'
      ? [
          `Profile the extreme rows in ${metric?.target_column || columns?.[0] || 'this target'}`,
          `Compare distribution stats across levels of ${metric?.driver_column || columns?.[1] || 'the driver'}`,
          `Check secondary drivers distinguishing extreme cases from typical records`,
        ]
      : type === 'predictive_signal'
      ? [
          `Check for confounders linking ${metric?.predictor_column || columns?.[1]} and ${metric?.target_column || columns?.[0]}`,
          `Compare secondary predictors or subgroup effects for ${metric?.target_column || columns?.[0]}`,
          `Inspect variance and potential leakage in ${metric?.predictor_column || columns?.[1]}`,
        ]
      : [
          `Compare subgroup averages across ${(columns || []).join(' and ')}`,
          `Check outliers and distribution stats for ${(columns || [])[0] || 'key columns'}`,
          `Evaluate distribution breakdown and data-quality caveats for "${title}"`,
        ];

  const runInvestigation = async (questionText: string) => {
    const trimmed = questionText.trim();
    if (!datasetId || !trimmed || isInvestigating) return;
    setIsInvestigating(true);
    try {
      const res = await investigateFinding(datasetId, trimmed);
      setInvestigateHistory((prev) => [...prev, { question: trimmed, response: res }]);
      setInvestigatePrompt('');
    } catch (err: any) {
      setInvestigateHistory((prev) => [
        ...prev,
        {
          question: trimmed,
          error: err?.message || 'Unable to run follow-up investigation. Check API key or server status.',
        },
      ]);
    } finally {
      setIsInvestigating(false);
    }
  };

  const handleToggleInvestigate = () => {
    const next = !isInvestigateOpen;
    setIsInvestigateOpen(next);
    if (next && investigateHistory.length === 0 && !isInvestigating && datasetId) {
      void runInvestigation(defaultFollowupQuestion);
    }
  };

  const handleVote = (nextVote: 'up' | 'down') => {
    const prevVote = vote;
    const resolved = prevVote === nextVote ? null : nextVote;
    setVote(resolved);
    writeStoredVote(feedbackSignature, resolved);
    void submitFindingFeedback({
      finding_id: id,
      finding_type: type,
      columns: columns || [],
      vote: resolved ?? 'clear',
      previous_vote: prevVote,
    }).catch(() => {
      // keep local preference even if offline
    });
  };

  return (
    <article className="w-full rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 shadow-2xs hover:border-[var(--border-strong)] transition-colors">
      {/* Top Meta Line: Rank + Type + Columns */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-mono text-xs font-bold tabular-nums text-[var(--text-muted)]">
            #{String(orderNumber).padStart(2, '0')}
          </span>

          <span
            className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-semibold border ${typeConfig.badge}`}
          >
            <TypeIcon className="h-3 w-3" />
            <span>{typeConfig.label}</span>
          </span>

          {importance === 'high' && (
            <span className="text-[10px] font-mono uppercase tracking-wider font-semibold text-[var(--text-muted)] bg-[var(--bg)] border border-[var(--border)] rounded px-1.5 py-0.5">
              High priority
            </span>
          )}
        </div>

        {columns && columns.length > 0 && (
          <div className="flex flex-wrap items-center gap-1 font-mono text-[11px] text-[var(--text-muted)]">
            {columns.map((c, i) => (
              <React.Fragment key={c}>
                <span className="bg-[var(--bg)] border border-[var(--border)] rounded px-1.5 py-0.5 text-[var(--text)]">
                  {c}
                </span>
                {i < columns.length - 1 && <span aria-hidden="true">×</span>}
              </React.Fragment>
            ))}
          </div>
        )}
      </div>

      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1 rounded-full border border-teal-200 bg-[var(--signal-teal-soft)] px-2.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]">
          <ShieldCheck className="h-3 w-3" aria-hidden="true" />
          <span>Python-computed · Deterministic</span>
        </span>
        <span className="text-[10px] font-mono text-[var(--text-muted)] tabular-nums">
          ID: {id}
        </span>
      </div>

      {/* Finding Title */}
      <h3 className="font-display text-base sm:text-lg font-bold text-[var(--text)] tracking-tight leading-snug">
        {title}
      </h3>

      {/* Left-accented Key Metric Strip */}
      <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1.5 my-3 py-2.5 px-3.5 bg-[var(--surface-subtle)] border-l-2 border-l-[var(--accent)] rounded-r-lg text-xs">
        {type === 'correlation' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Pearson r:</span>{' '}
              <strong className="text-[var(--text)] font-mono font-bold text-sm tabular-nums">
                {metric.correlation}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Direction:</span>{' '}
              <span className="text-[var(--text)] font-semibold">
                {metric.direction || 'Positive'}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Strength:</span>{' '}
              <span className="text-[var(--text)] font-semibold">
                {metric.strength || 'Strong'}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Sample:</span>{' '}
              <span className="text-[var(--text)] font-mono tabular-nums">
                {metric.sample_size
                  ? Number(metric.sample_size).toLocaleString()
                  : '—'}
              </span>
            </div>
            {metric.p_value_adjusted !== undefined && (
              <div className="inline-flex items-center gap-1.5">
                {Math.abs(Number(metric.p_value_adjusted) - Number(metric.p_value ?? 0)) >= 0.0001 && (
                  <span className="font-mono text-[10px] text-[var(--text)] tabular-nums">
                    q = {metric.p_value_adjusted}
                  </span>
                )}
                <span
                  className="inline-flex items-center rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]"
                  title={`Benjamini-Hochberg FDR-adjusted p-value: ${metric.p_value_adjusted} (raw p: ${metric.p_value})`}
                >
                  FDR-adjusted
                </span>
              </div>
            )}
          </>
        )}

        {type === 'group_difference' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Subgroup:</span>{' '}
              <strong className="text-[var(--text)] font-semibold">
                {metric.group}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Difference:</span>{' '}
              <strong className="text-[var(--signal-teal)] font-mono font-bold text-sm tabular-nums">
                {metric.percentage_difference > 0 ? '+' : ''}
                {metric.percentage_difference}%
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Group Avg:</span>{' '}
              <span className="text-[var(--text)] font-mono tabular-nums">
                {metric.group_mean}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Overall Avg:</span>{' '}
              <span className="text-[var(--text)] font-mono tabular-nums">
                {metric.overall_mean}
              </span>
            </div>
          </>
        )}

        {type === 'time_pattern' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Unit:</span>{' '}
              <strong className="text-[var(--text)] font-semibold capitalize">
                {metric.temporal_unit || 'Time'}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Peak:</span>{' '}
              <strong className="text-[var(--signal-teal)] font-mono font-semibold tabular-nums">
                {metric.peak_segment} ({metric.peak_mean}
                {metric.peak_vs_overall_pct !== undefined
                  ? `, ${Number(metric.peak_vs_overall_pct) > 0 ? '+' : ''}${metric.peak_vs_overall_pct}% vs avg`
                  : ''}
                )
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Trough:</span>{' '}
              <span className="text-[var(--text)] font-mono tabular-nums">
                {metric.trough_segment} ({metric.trough_mean})
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Spread:</span>{' '}
              <strong className="text-[var(--accent)] font-mono font-bold tabular-nums">
                +{metric.spread_percentage}%
              </strong>
            </div>
            {metric.seasonality_strength !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Seasonality (η²):</span>{' '}
                <span className="text-[var(--text)] font-mono font-semibold tabular-nums">
                  {metric.seasonality_strength}
                </span>
              </div>
            )}
          </>
        )}

        {type === 'interaction' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Factors:</span>{' '}
              <strong className="text-[var(--text)] font-semibold">
                {(columns || []).slice(0, 2).join(' × ')}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Effect Ratio:</span>{' '}
              <strong className="text-[var(--accent)] font-mono font-bold tabular-nums">
                {metric.interaction_effect_ratio}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Max Deviation:</span>{' '}
              <span className="text-[var(--text)] font-mono tabular-nums">
                {metric.max_deviation}
              </span>
            </div>
          </>
        )}

        {type === 'data_quality' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Audit signal:</span>{' '}
              <strong className="text-[var(--signal-amber)] font-semibold">
                {metric.missing_percentage !== undefined
                  ? `${metric.missing_percentage}% Missing`
                  : metric.is_exact_duplicate
                  ? '100% Identical Columns'
                  : metric.is_near_duplicate
                  ? 'Near-Duplicate Columns'
                  : metric.non_numeric_count !== undefined
                  ? 'Mixed Data Types'
                  : metric.unique_count === 1
                  ? 'Constant Column'
                  : 'Extreme Outliers (3× IQR)'}
              </strong>
            </div>

            {metric.missing_rows !== undefined && metric.total_rows !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Affected:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  {Number(metric.missing_rows).toLocaleString()} /{' '}
                  {Number(metric.total_rows).toLocaleString()} rows
                </span>
              </div>
            )}

            {metric.constant_value !== undefined && (
              <>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Value:</span>{' '}
                  <span className="text-[var(--text)] font-mono font-semibold">
                    &lsquo;{metric.constant_value}&rsquo;
                  </span>
                </div>
                {metric.non_null_percentage !== undefined && (
                  <div>
                    <span className="text-[var(--text-muted)] text-[11px]">Non-null:</span>{' '}
                    <span className="text-[var(--text)] font-mono tabular-nums">
                      {metric.non_null_percentage}%
                    </span>
                  </div>
                )}
              </>
            )}

            {metric.is_exact_duplicate && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Copies:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  {metric.duplicate_count ?? 1}
                  {metric.total_rows ? ` (${Number(metric.total_rows).toLocaleString()} rows)` : ''}
                </span>
              </div>
            )}

            {metric.is_near_duplicate && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Similarity:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  r = {metric.correlation} (Δ {metric.relative_difference_pct}%)
                </span>
              </div>
            )}

            {metric.non_numeric_count !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Non-numeric:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  {Number(metric.non_numeric_count).toLocaleString()} ({metric.numeric_percentage}% numeric)
                </span>
              </div>
            )}

            {metric.outlier_count !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Count:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  {Number(metric.outlier_count).toLocaleString()} ({metric.outlier_percentage}%)
                </span>
              </div>
            )}
          </>
        )}

        {type === 'category_numeric' && (
          <>
            {metric.highest_category !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Highest:</span>{' '}
                <strong className="text-[var(--signal-teal)] font-semibold tabular-nums">
                  {metric.highest_category} ({metric.highest_mean}
                  {metric.highest_diff_pct !== undefined
                    ? `, ${Number(metric.highest_diff_pct) > 0 ? '+' : ''}${metric.highest_diff_pct}%`
                    : ''}
                  )
                </strong>
              </div>
            )}
            {metric.lowest_category !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Lowest:</span>{' '}
                <span className="text-[var(--text)] font-mono tabular-nums">
                  {metric.lowest_category} ({metric.lowest_mean}
                  {metric.lowest_diff_pct !== undefined ? `, ${metric.lowest_diff_pct}%` : ''})
                </span>
              </div>
            )}
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Max Spread:</span>{' '}
              <strong className="text-[var(--text)] font-mono font-bold tabular-nums">
                {metric.spread}
              </strong>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Relative Spread:</span>{' '}
              <span className="text-[var(--text)] font-mono font-semibold tabular-nums">
                {metric.relative_spread_ratio}σ
              </span>
            </div>
          </>
        )}

        {type === 'trend_change' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Trend:</span>{' '}
              <strong className="text-[var(--text)] font-semibold capitalize">
                {metric.slope_direction === 'shift_only'
                  ? 'Level shift'
                  : metric.slope_direction || 'Change over time'}
              </strong>
            </div>
            {metric.slope_per_period !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Slope:</span>{' '}
                <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                  {Number(metric.slope_per_period) > 0 ? '+' : ''}
                  {metric.slope_per_period} / period
                </strong>
              </div>
            )}
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Span change:</span>{' '}
              <strong className="text-[var(--accent)] font-mono font-bold tabular-nums">
                {Number(metric.pct_change_over_span) > 0 ? '+' : ''}
                {metric.pct_change_over_span ?? '—'}%
              </strong>
            </div>
            {metric.has_change_point && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Regime shift:</span>{' '}
                <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                  {metric.change_point_period} ({Number(metric.shift_pct) > 0 ? '+' : ''}
                  {metric.shift_pct}%)
                </strong>
              </div>
            )}
            {metric.p_value_adjusted !== undefined && (
              <div className="inline-flex items-center gap-1.5">
                <span className="font-mono text-[10px] text-[var(--text)] tabular-nums">
                  q = {metric.p_value_adjusted}
                </span>
                <span
                  className="inline-flex items-center rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]"
                  title={`Benjamini-Hochberg FDR-adjusted p-value: ${metric.p_value_adjusted} (raw p: ${metric.p_value})`}
                >
                  FDR-adjusted
                </span>
              </div>
            )}
          </>
        )}

        {type === 'outlier_drivers' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Extreme rows:</span>{' '}
              <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                {metric.outlier_count !== undefined && metric.outlier_count !== null
                  ? Number(metric.outlier_count).toLocaleString()
                  : '—'}
              </strong>
            </div>
            {metric.driver_kind === 'categorical' ? (
              <>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Driver:</span>{' '}
                  <strong className="text-[var(--text)] font-semibold">
                    {metric.driver_column ?? '—'} = {metric.driver_value ?? '—'}
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Share (extreme vs usual):</span>{' '}
                  <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                    {metric.outlier_share_pct ?? '—'}% vs {metric.non_outlier_share_pct ?? '—'}%
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Concentration:</span>{' '}
                  <strong className="text-[var(--signal-rose)] font-mono font-bold tabular-nums">
                    {metric.effect_ratio}×
                  </strong>
                </div>
              </>
            ) : (
              <>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Driver:</span>{' '}
                  <strong className="text-[var(--text)] font-semibold">
                    {metric.driver_column ?? '—'}
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Mean (extreme vs usual):</span>{' '}
                  <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                    {metric.outlier_share_pct ?? '—'} vs {metric.non_outlier_share_pct ?? '—'}
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)] text-[11px]">Separation (Cohen&apos;s d):</span>{' '}
                  <strong className="text-[var(--signal-rose)] font-mono font-bold tabular-nums">
                    {metric.effect_ratio ?? '—'}
                  </strong>
                </div>
              </>
            )}
            {metric.p_value_adjusted !== undefined && (
              <span
                className="inline-flex items-center rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]"
                title={`Benjamini-Hochberg FDR-adjusted p-value: ${metric.p_value_adjusted} (raw p: ${metric.p_value})`}
              >
                FDR-adjusted
              </span>
            )}
          </>
        )}

        {type === 'predictive_signal' && (
          <>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Signal strength:</span>{' '}
              <strong className="text-[var(--signal-teal)] font-mono font-bold text-sm tabular-nums">
                {typeof metric.signal_strength === 'number'
                  ? `${(metric.signal_strength * 100).toLocaleString(undefined, {
                      maximumFractionDigits: 1,
                    })}%`
                  : '—'}
              </strong>
              <span className="ml-1 text-[10px] font-mono text-[var(--text-muted)]">
                {metric.signal_metric === 'r_squared'
                  ? '(R²)'
                  : metric.signal_metric === 'eta_squared'
                  ? '(η²)'
                  : metric.signal_metric === 'cramers_v_squared'
                  ? '(Cramér’s V²)'
                  : ''}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] text-[11px]">Predictor → Outcome:</span>{' '}
              <strong className="text-[var(--text)] font-semibold">
                {metric.predictor_column ?? columns?.[1] ?? '—'} →{' '}
                {metric.target_column ?? columns?.[0] ?? '—'}
              </strong>
            </div>
            {metric.accuracy_lift_pct !== null && metric.accuracy_lift_pct !== undefined && (
              <div>
                <span className="text-[var(--text-muted)] text-[11px]">Rule lift:</span>{' '}
                <strong className="text-[var(--text)] font-mono font-semibold tabular-nums">
                  +{metric.accuracy_lift_pct} pp
                </strong>
              </div>
            )}
            {metric.p_value_adjusted !== undefined && (
              <span
                className="inline-flex items-center rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-[var(--signal-teal)]"
                title={`Benjamini-Hochberg FDR-adjusted p-value: ${metric.p_value_adjusted} (raw p: ${metric.p_value})`}
              >
                FDR-adjusted
              </span>
            )}
            <span className="inline-flex items-center rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-emerald-800">
              Single-feature screening · Not a full model
            </span>
          </>
        )}
      </div>

      {/* Deterministic Chart */}
      <DiscoveryChart spec={finding.visualization} />

      {/* Trust Split: AI Narrative vs Python Proof (hairline columns, no card soup) */}
      <div className="mt-4 pt-4 border-t border-[var(--border)] grid grid-cols-1 md:grid-cols-2 gap-4 md:gap-6 text-xs">
        {/* Left: AI Explanation + Caution */}
        <div className="space-y-2.5">
          <div>
            <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--accent)] font-semibold mb-1">
              Interpreted by AI
            </div>
            <p className="text-[var(--text)] leading-relaxed text-[13px]">
              {explanation}
            </p>
          </div>

          {caution && (
            <div className="border-l-2 border-l-[var(--signal-amber)] pl-3 py-0.5">
              <span className="text-[10px] font-mono uppercase tracking-wider font-semibold text-[var(--signal-amber)] block">
                Analytical Caution
              </span>
              <p className="text-[var(--text-muted)] text-[11px] leading-relaxed mt-0.5">
                {caution}
              </p>
            </div>
          )}
        </div>

        {/* Right: Python Evidence + Rank Reason */}
        <div className="md:border-l md:border-[var(--border)] md:pl-6 space-y-2">
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)] font-semibold">
            Calculated by DataPilot (Python / Pandas)
          </div>
          <p className="text-[var(--text-muted)] font-mono text-[11px] leading-relaxed tabular-nums">
            {pythonEvidenceText}
          </p>
          {rank_reason && (
            <p className="text-[11px] text-[var(--text-muted)] pt-1">
              <span className="font-mono uppercase text-[9px] tracking-wider text-[var(--text-muted)] mr-1.5">
                Why it ranks here:
              </span>
              <span>{readableRankReason}</span>
            </p>
          )}
        </div>
      </div>

      {/* Action Footer: Technical Evidence, Feedback & Investigate Further */}
      <div className="no-print pt-3 border-t border-[var(--border)] mt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setIsEvidenceExpanded(!isEvidenceExpanded)}
              aria-expanded={isEvidenceExpanded}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
            >
              {isEvidenceExpanded ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
              <span>
                {isEvidenceExpanded ? 'Hide Python evidence' : 'Python evidence & ranking'}
              </span>
            </button>

            {/* Useful / Not useful feedback */}
            <div className="inline-flex items-center gap-1 border-l border-[var(--border)] pl-3">
              <button
                type="button"
                onClick={() => handleVote('up')}
                aria-pressed={vote === 'up'}
                title="Mark finding as useful"
                className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium border transition-colors cursor-pointer ${
                  vote === 'up'
                    ? 'bg-[var(--signal-teal-soft)] border-teal-200 text-[var(--signal-teal)]'
                    : 'border-transparent text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-subtle)]'
                }`}
              >
                <ThumbsUp className="h-3 w-3" />
                <span className="hidden sm:inline">Useful</span>
              </button>
              <button
                type="button"
                onClick={() => handleVote('down')}
                aria-pressed={vote === 'down'}
                title="Mark finding as not useful"
                className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium border transition-colors cursor-pointer ${
                  vote === 'down'
                    ? 'bg-[var(--signal-rose-soft)] border-rose-200 text-[var(--signal-rose)]'
                    : 'border-transparent text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-subtle)]'
                }`}
              >
                <ThumbsDown className="h-3 w-3" />
              </button>
            </div>
          </div>

          {datasetId && (
            <button
              type="button"
              onClick={handleToggleInvestigate}
              aria-expanded={isInvestigateOpen}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] transition-colors cursor-pointer"
            >
              <Sparkles className="h-3 w-3" />
              <span>{isInvestigateOpen ? 'Close follow-up' : 'Optional deeper check'}</span>
            </button>
          )}
        </div>

        {isInvestigateOpen && datasetId && (
          <div className="mt-3 rounded-xl border border-brand-200 bg-[var(--accent-soft)]/30 p-3.5 text-xs space-y-3">
            <p className="text-[11px] text-[var(--text-muted)]">
              The report is complete without this step. Ask a follow-up only if you want to explore further.
            </p>
            {/* Multi-turn conversation thread */}
            {investigateHistory.map((entry, hIdx) => (
              <div key={hIdx} className="space-y-2">
                <div className="text-[11px] font-medium text-[var(--text-muted)] bg-[var(--surface)]/75 border border-[var(--border)] rounded-lg px-3 py-1.5">
                  <span className="font-mono uppercase text-[9px] text-[var(--accent)] mr-1.5">
                    Deep check:
                  </span>
                  {entry.question}
                </div>

                {entry.error && (
                  <div role="alert" className="flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-800">
                    <span>{entry.error}</span>
                    <button
                      type="button"
                      onClick={() => void runInvestigation(entry.question)}
                      className="inline-flex items-center gap-1 font-semibold underline cursor-pointer shrink-0"
                    >
                      <RefreshCw className="h-3 w-3" />
                      Retry
                    </button>
                  </div>
                )}

                {entry.response && (
                  <div className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3">
                    {entry.response.tool_trace && entry.response.tool_trace.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pb-2 border-b border-[var(--border)]">
                        <span className="inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
                          <Wrench className="h-3 w-3" />
                          Tools run:
                        </span>
                        {entry.response.tool_trace.map((t, idx) => (
                          <span
                            key={`${t.tool_name}-${idx}`}
                            className="rounded bg-[var(--bg)] border border-[var(--border)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text)]"
                          >
                            {t.tool_name}
                          </span>
                        ))}
                      </div>
                    )}
                    <p className="text-xs text-[var(--text)] leading-relaxed whitespace-pre-line">
                      {entry.response.answer}
                    </p>
                  </div>
                )}
              </div>
            ))}

            {isInvestigating && (
              <div className="flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[11px] font-mono text-[var(--text-muted)]">
                <span className="h-3 w-3 border-2 border-[var(--accent)] border-t-transparent rounded-full animate-spin" />
                <span>Running Python analytical tools on this finding…</span>
              </div>
            )}

            {/* Quick follow-up chips */}
            {!isInvestigating && (
              <div className="flex flex-wrap gap-1.5">
                {quickChips.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => void runInvestigation(chip)}
                    className="rounded-md border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text)] hover:border-[var(--border-strong)] transition-colors cursor-pointer"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}

            {/* Follow-up input */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void runInvestigation(investigatePrompt);
              }}
              className="flex flex-col sm:flex-row gap-2"
            >
              <label htmlFor={`investigate-${id}`} className="sr-only">
                Optional follow-up for {title}
              </label>
              <input
                id={`investigate-${id}`}
                type="text"
                value={investigatePrompt}
                placeholder="Optional: compare a subgroup or check a possible confounder…"
                onChange={(e) => setInvestigatePrompt(e.target.value)}
                disabled={isInvestigating}
                className="flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs text-[var(--text)] placeholder:text-[var(--text-muted)]"
              />
              <button
                type="submit"
                disabled={isInvestigating || !investigatePrompt.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#0748cc] disabled:opacity-50 cursor-pointer shrink-0"
              >
                <Send className="h-3 w-3" />
                <span>{isInvestigating ? 'Analyzing…' : 'Run check'}</span>
              </button>
            </form>
          </div>
        )}

        {isEvidenceExpanded && (
          <div className="mt-3 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2.5 border-b border-[var(--border)] text-[var(--text-muted)] text-[11px] font-mono">
              <span>Candidate ID: {id}</span>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setShowRawJson(!showRawJson)}
                  className="hover:text-[var(--text)] underline underline-offset-2 cursor-pointer"
                >
                  {showRawJson ? 'Structured view' : 'Raw JSON'}
                </button>
                <button
                  type="button"
                  onClick={handleCopyJson}
                  className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                  title="Copy JSON payload"
                >
                  {hasCopied ? (
                    <Check className="h-3 w-3 text-[var(--signal-teal)]" />
                  ) : (
                    <Copy className="h-3 w-3" />
                  )}
                  <span>{hasCopied ? 'Copied' : 'Copy'}</span>
                </button>
              </div>
            </div>

            {showRawJson ? (
              <pre className="overflow-x-auto text-[11px] text-[var(--text)] bg-[var(--surface)] p-3 rounded-lg border border-[var(--border)] font-mono max-h-52 leading-relaxed">
                {rawJsonPayload}
              </pre>
            ) : (
              <div className="space-y-3">
                {/* Structured Nested Evidence Highlights */}
                {evidence?.change_point?.detected && (
                  <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 font-mono text-[11px] flex flex-wrap gap-x-5 gap-y-1">
                    <span className="text-[var(--text-muted)]">
                      Regime shift at{' '}
                      <strong className="text-[var(--text)]">{evidence.change_point.at_period}</strong>:
                    </span>
                    <span className="text-[var(--text)] tabular-nums">
                      Before mean {evidence.change_point.before_mean} ({evidence.change_point.before_periods} periods) → After mean{' '}
                      {evidence.change_point.after_mean} ({evidence.change_point.after_periods} periods)
                    </span>
                    <span className="text-[var(--accent)] font-semibold tabular-nums">
                      Step R² = {evidence.change_point.variance_explained_r2}
                    </span>
                  </div>
                )}

                {Array.isArray(evidence?.secondary_drivers) && evidence.secondary_drivers.length > 0 && (
                  <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[11px] font-mono space-y-1">
                    <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      Secondary Separating Columns
                    </div>
                    {evidence.secondary_drivers.map((drv: Record<string, any>, idx: number) => (
                      <div key={idx} className="flex flex-wrap justify-between gap-2 text-[var(--text)]">
                        <span>
                          {drv.column}
                          {drv.focal_segment ? ` = ${drv.focal_segment}` : ''} ({drv.kind})
                        </span>
                        <span className="tabular-nums text-[var(--text-muted)]">
                          extreme: {drv.outlier_value} vs usual: {drv.non_outlier_value} (effect {drv.effect_ratio})
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {Array.isArray(evidence?.top_predictors) && evidence.top_predictors.length > 0 && (
                  <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[11px] font-mono space-y-1">
                    <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      Top Competing Single Predictors
                    </div>
                    {evidence.top_predictors.map((pred: Record<string, any>, idx: number) => (
                      <div key={idx} className="flex flex-wrap justify-between gap-2 text-[var(--text)]">
                        <span>
                          {pred.column} ({pred.kind})
                        </span>
                        <span className="tabular-nums text-[var(--text-muted)]">
                          {pred.metric} = {pred.strength} · p = {pred.p_value}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {evidence?.iqr_lower_fence !== undefined && evidence?.iqr_upper_fence !== undefined && (
                  <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[11px] font-mono flex flex-wrap justify-between gap-2">
                    <span className="text-[var(--text-muted)]">3× IQR outlier bounds:</span>
                    <span className="text-[var(--text)] font-semibold tabular-nums">
                      [{evidence.iqr_lower_fence}, {evidence.iqr_upper_fence}]
                    </span>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5 text-[11px] font-mono">
                  {technicalEntries.map(([k, v]) => (
                    <div
                      key={k}
                      className="flex justify-between gap-3 py-1 border-b border-[var(--border)]/70"
                    >
                      <span className="text-[var(--text-muted)] shrink-0" title={k}>
                        {formatMetricLabel(k)}:
                      </span>
                      <span className="text-[var(--text)] font-semibold text-right break-words tabular-nums">
                        {String(v)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
};
