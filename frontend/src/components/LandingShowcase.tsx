import React, { useState } from 'react';
import {
  Sparkles,
  ArrowUp,
  Check,
  X,
  ShieldCheck,
  Sigma,
  GitCompare,
  Clock,
  Layers,
  AlertTriangle,
  BarChart3,
  Activity,
  Target,
} from 'lucide-react';

interface LandingShowcaseProps {
  onLoadSample: () => void;
  onScrollToUpload: () => void;
  isUploading?: boolean;
}

interface SweepSpec {
  id: string;
  code: string;
  label: string;
  badge: string;
  rule: string;
  safeguard: string;
  output: string;
  icon: React.ComponentType<{ className?: string }>;
}

const SWEEPS: SweepSpec[] = [
  {
    id: 'correlation',
    code: 'SWEEP 01',
    label: 'Numerical Correlations',
    badge: 'correlation',
    rule: 'Computes pairwise Pearson coefficients (r) and exact Fisher z-transform two-tailed p-values across numeric features.',
    safeguard: 'Applies Benjamini–Hochberg False Discovery Rate (p_value_adjusted) when >= 10 pairs are tested, suppressing chance noise.',
    output: 'Surfaces an interactive scatter plot, sample count, r, raw p-value, and an FDR-adjusted badge when applicable.',
    icon: Sigma,
  },
  {
    id: 'group_difference',
    code: 'SWEEP 02',
    label: 'Subgroup Divergence',
    badge: 'group_difference',
    rule: 'Finds categorical segments whose target numeric mean deviates >= 20% from the overall population average.',
    safeguard: 'Enforces minimum group sample counts and excludes high-cardinality ID-like labels so small noisy pockets do not dominate.',
    output: 'Presents subgroup vs. population mean bars, sample size, and percentage delta without asserting causation.',
    icon: GitCompare,
  },
  {
    id: 'category_numeric',
    code: 'SWEEP 03',
    label: 'Category Spread',
    badge: 'category_numeric',
    rule: 'Evaluates multi-class factors where outcome spread across top and bottom groups spans >= 0.8 population standard deviations (sigma).',
    safeguard: 'Cross-type score normalization (0.85 raw + 0.15 z-score) prevents single-category sweeps from crowding out the report.',
    output: 'Displays a sorted horizontal bar comparison of category means, spread multiple, and cohort counts.',
    icon: BarChart3,
  },
  {
    id: 'time_pattern',
    code: 'SWEEP 04',
    label: 'Temporal Cycles',
    badge: 'time_pattern',
    rule: 'Extracts Hour of Day, Day of Week, and Month groupings from datetime columns, flagging peak-to-trough swings >= 25%.',
    safeguard: 'Requires minimum observations per time bucket before reporting cyclical peaks or troughs.',
    output: 'Renders a chronological trend line highlighting exact peak and trough segments and percentage spread.',
    icon: Clock,
  },
  {
    id: 'interaction',
    code: 'SWEEP 05',
    label: 'Factor Interactions',
    badge: 'interaction',
    rule: 'Tests pairs of categorical/factor columns for non-additive combined effects using cell-residual variance >= 0.45 sigma.',
    safeguard: 'Captures conditional patterns (e.g., discount lifting order size only on Delivery) missed by single-column averages.',
    output: 'Surfaces the highest-impact cross-factor cell combination alongside population baseline comparisons.',
    icon: Layers,
  },
  {
    id: 'data_quality',
    code: 'SWEEP 06',
    label: 'Data Quality & Anomalies',
    badge: 'data_quality',
    rule: 'Audits high (>= 25%) and moderate (10%–25%) missingness, zero-variance constant columns, exact/near-duplicates, mixed types, and > 3x IQR outliers.',
    safeguard: 'Exact redundant copies are flagged once and stripped from downstream statistical sweeps so they cannot double-count.',
    output: 'Provides actionable column-level remediation context, null rates, outlier bounds, and exact record counts.',
    icon: AlertTriangle,
  },
  {
    id: 'trend_change',
    code: 'SWEEP 07',
    label: 'Trends & Regime Shifts',
    badge: 'trend_change',
    rule: 'Finds sustained chronological rises or falls and abrupt level shifts in numeric outcomes over time.',
    safeguard: 'Requires a strong directional trend or a statistically supported change point, with multiple-testing adjustment when many series are tested.',
    output: 'Shows change across the observed period, trend direction, and any detected shift point.',
    icon: Activity,
  },
  {
    id: 'outlier_drivers',
    code: 'SWEEP 08',
    label: 'Outlier Drivers',
    badge: 'outlier_drivers',
    rule: 'Compares extreme values beyond 3× IQR fences with typical records to identify features that distinguish them.',
    safeguard: 'Requires meaningful concentration or group separation and applies false-discovery control across driver tests.',
    output: 'Reports the number of extreme records, the strongest differentiating feature, and its measured effect.',
    icon: Target,
  },
  {
    id: 'predictive_signal',
    code: 'SWEEP 09',
    label: 'Single-Feature Signals',
    badge: 'predictive_signal',
    rule: 'Checks whether one feature alone has a strong relationship with a numeric or categorical outcome.',
    safeguard: 'Applies minimum signal-strength and significance thresholds; it is not a trained or validated prediction model.',
    output: 'Shows a simple signal-strength measure and distinguishes it from model accuracy.',
    icon: Sparkles,
  },
];

const WORKFLOW_STEPS = [
  {
    num: '01',
    title: 'Upload or load sample',
    detail:
      'Drop any .csv, .xlsx, or .xls table up to 50 MB, or launch the built-in 160-row retail sample with zero setup.',
    artifact: 'Private UUID session',
  },
  {
    num: '02',
    title: 'Inspect schema & depth',
    detail:
      'Review detected numeric, categorical, and datetime columns, preview sample rows, and pick report depth (5 to 15 findings).',
    artifact: 'Profile & type mix',
  },
  {
    num: '03',
    title: 'Stream 9 Python sweeps',
    detail:
      'Watch real-time Server-Sent Events progress across all 9 deterministic sweeps, followed by ID-checked AI synthesis.',
    artifact: 'Verified candidates',
  },
  {
    num: '04',
    title: 'Audit, investigate & export',
    detail:
      'Review the evidence first; optionally explore a finding further, give feedback, and export Markdown or Print / PDF.',
    artifact: '.md & PDF report',
  },
];

const COMPARISON_ROWS = [
  {
    dimension: 'Cold-start workflow',
    generic: 'Blank prompt box — you have to guess what questions to ask first.',
    datapilot: 'Autonomous 9-sweep scan investigates the whole table before you type a word.',
  },
  {
    dimension: 'Where numbers come from',
    generic: 'LLM estimates percentages or runs fragile one-off code with no FDR control.',
    datapilot: '100% computed deterministically in Python (Pandas/NumPy) with Fisher z & BH FDR.',
  },
  {
    dimension: 'Hallucination control',
    generic: 'Freeform narrative can misquote metrics, cherry-pick noise, or imply causation.',
    datapilot: 'Candidate-ID validation + deterministic back-fill + explicit non-causation cautions.',
  },
  {
    dimension: 'Auditability & transparency',
    generic: 'Opaque prose paragraph mixing assumptions with summary numbers.',
    datapilot: 'Side-by-side "Interpreted by AI" vs. "Calculated by DataPilot", rank_reason & raw JSON.',
  },
  {
    dimension: 'Actionability & feedback',
    generic: 'Static chat response that forgets what helped.',
    datapilot: 'Multi-turn card investigator, Useful / Not useful ranking bias, .md & Print/PDF export.',
  },
];

const BENCHMARK_ROWS = [
  { depth: 'Depth 15', seed42: '10 / 10 (100%)', seed7: '10 / 10 (100%)', fp: '0 (0%)', highlight: true },
  { depth: 'Depth 8 (Default)', seed42: '7 / 10 (70%)', seed7: '8 / 10 (80%)', fp: '0 (0%)', highlight: false },
  { depth: 'Depth 5', seed42: '5 / 10 (50% max)', seed7: '5 / 10 (50% max)', fp: '0 (0%)', highlight: false },
];

export const LandingShowcase: React.FC<LandingShowcaseProps> = ({
  onLoadSample,
  onScrollToUpload,
  isUploading = false,
}) => {
  const [activeSweepId, setActiveSweepId] = useState<string>(SWEEPS[0].id);
  const activeSweep = SWEEPS.find((s) => s.id === activeSweepId) ?? SWEEPS[0];
  const ActiveIcon = activeSweep.icon;

  return (
    <div className="mt-10 sm:mt-14 space-y-12 sm:space-y-16 pb-8">
      {/* Verified Proof Telemetry Band */}
      <section aria-label="Verified accuracy and math metrics">
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] shadow-2xs overflow-hidden">
          <dl className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-[var(--border)]">
            <div className="p-5 sm:p-6">
              <dt className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)]">
                Signal Recall @ 15
              </dt>
              <dd className="mt-2 font-display text-2xl sm:text-3xl font-bold text-[var(--text)] tabular-nums">
                100%
              </dd>
              <p className="mt-1 text-xs text-[var(--text-muted)] leading-snug">
                10 / 10 planted signals recovered across Seed 42 &amp; Holdout Seed 7
              </p>
            </div>

            <div className="p-5 sm:p-6 border-l lg:border-l-0 border-[var(--border)]">
              <dt className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)]">
                False Positives
              </dt>
              <dd className="mt-2 font-display text-2xl sm:text-3xl font-bold text-[var(--signal-teal)] tabular-nums">
                0%
              </dd>
              <p className="mt-1 text-xs text-[var(--text-muted)] leading-snug">
                Pure-noise decoy columns rejected at depths 5, 8, and 15
              </p>
            </div>

            <div className="p-5 sm:p-6">
              <dt className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)]">
                Python Math Coverage
              </dt>
              <dd className="mt-2 font-display text-2xl sm:text-3xl font-bold text-[var(--accent)] tabular-nums">
                100%
              </dd>
              <p className="mt-1 text-xs text-[var(--text-muted)] leading-snug">
                All statistics computed deterministically — zero LLM arithmetic
              </p>
            </div>

            <div className="p-5 sm:p-6 border-l lg:border-l-0 border-[var(--border)]">
              <dt className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)]">
                CI Verification Gate
              </dt>
              <dd className="mt-2 font-display text-2xl sm:text-3xl font-bold text-[var(--text)] tabular-nums">
                70 tests
              </dd>
              <p className="mt-1 text-xs text-[var(--text-muted)] leading-snug">
                Automated pytest suite + multi-seed benchmark enforced on every push
              </p>
            </div>
          </dl>
        </div>
      </section>

      {/* Section 01: What DataPilot Is & Interactive 9-Sweep Engine */}
      <section id="what-it-is" className="scroll-mt-20 space-y-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left: Editorial Concept + Trust Split Diagram */}
          <div className="lg:col-span-5 space-y-5">
            <div className="space-y-2">
              <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] font-semibold">
                01 / What DataPilot Is
              </div>
              <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[var(--text)] leading-tight">
                Questionless discovery with a hard boundary between math and prose.
              </h2>
            </div>

            <p className="text-sm text-[var(--text-muted)] leading-relaxed">
              Standard AI data tools stall at the cold-start problem: if you don&apos;t know which
              columns interact or which segments drift, you don&apos;t know what prompt to write.
              DataPilot reverses the loop—scanning your table autonomously first, then asking AI
              only to translate verified numbers.
            </p>

            {/* Trust Architecture Split Preview */}
            <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
              <div className="px-4 py-2.5 border-b border-[var(--border)] flex items-center justify-between bg-[var(--bg)]/60">
                <span className="text-[10px] font-mono uppercase tracking-widest text-[var(--text-muted)]">
                  Core Architecture Contract
                </span>
                <span className="inline-flex items-center gap-1 text-[10px] font-mono text-[var(--signal-teal)] font-semibold">
                  <ShieldCheck className="h-3 w-3" />
                  <span>ID-Validated</span>
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)] text-xs">
                <div className="p-4 space-y-1.5">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                    Calculated by DataPilot
                  </div>
                  <p className="font-semibold text-[var(--text)]">Python / Pandas / NumPy</p>
                  <p className="text-[11px] text-[var(--text-muted)] leading-relaxed">
                    Computes exact <code className="font-mono">r</code>, Fisher{' '}
                    <code className="font-mono">z</code> <code className="font-mono">p</code>-values,
                    BH FDR, <code className="font-mono">IQR</code> outliers, and group spreads.
                  </p>
                </div>

                <div className="p-4 space-y-1.5 bg-[var(--accent-soft)]/35">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--accent)]">
                    Interpreted by AI
                  </div>
                  <p className="font-semibold text-[var(--text)]">Gemini / Gemma Layer</p>
                  <p className="text-[11px] text-[var(--text-muted)] leading-relaxed">
                    Writes crisp headlines, plain-language takeaways, and non-causation cautions—never
                    editing the underlying numbers.
                  </p>
                </div>
              </div>
            </div>
          </div>

          {/* Right: Interactive 9-Sweep Inspector */}
          <div className="lg:col-span-7 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 shadow-2xs space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border)]">
              <div>
                <h3 className="font-display text-base font-bold text-[var(--text)]">
                  Nine Deterministic Analytical Sweeps
                </h3>
                <p className="text-xs text-[var(--text-muted)]">
                  Select any sweep below to inspect its exact statistical threshold and safeguard.
                </p>
              </div>
              <span className="self-start sm:self-center rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-0.5 text-[10px] font-mono text-[var(--text-muted)]">
                Pre-filters duplicates &amp; IDs
              </span>
            </div>

            {/* Interactive Tab List */}
            <div
              role="tablist"
              aria-label="Statistical discovery sweeps"
              className="grid grid-cols-2 sm:grid-cols-3 gap-2"
            >
              {SWEEPS.map((sweep) => {
                const Icon = sweep.icon;
                const isSelected = sweep.id === activeSweep.id;
                return (
                  <button
                    key={sweep.id}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    onClick={() => setActiveSweepId(sweep.id)}
                    className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-all cursor-pointer ${
                      isSelected
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)] font-semibold shadow-2xs'
                        : 'border-[var(--border)] bg-[var(--bg)]/50 text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-muted)]/60'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">{sweep.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Active Sweep Detail Sheet */}
            <div
              role="tabpanel"
              aria-label={activeSweep.label}
              className="rounded-xl border border-[var(--border)] bg-[var(--bg)]/50 p-4 sm:p-5 space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--accent)]">
                    <ActiveIcon className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
                      {activeSweep.code}
                    </div>
                    <h4 className="font-display text-sm sm:text-base font-bold text-[var(--text)]">
                      {activeSweep.label}
                    </h4>
                  </div>
                </div>
                <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--text)]">
                  type: &quot;{activeSweep.badge}&quot;
                </span>
              </div>

              <dl className="divide-y divide-[var(--border)] border-t border-[var(--border)] text-xs">
                <div className="py-2.5 grid grid-cols-1 sm:grid-cols-12 gap-1 sm:gap-4">
                  <dt className="sm:col-span-4 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)] pt-0.5">
                    Detection Rule
                  </dt>
                  <dd className="sm:col-span-8 text-[var(--text)] leading-relaxed">
                    {activeSweep.rule}
                  </dd>
                </div>
                <div className="py-2.5 grid grid-cols-1 sm:grid-cols-12 gap-1 sm:gap-4">
                  <dt className="sm:col-span-4 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)] pt-0.5">
                    Noise Safeguard
                  </dt>
                  <dd className="sm:col-span-8 text-[var(--text)] leading-relaxed">
                    {activeSweep.safeguard}
                  </dd>
                </div>
                <div className="pt-2.5 grid grid-cols-1 sm:grid-cols-12 gap-1 sm:gap-4">
                  <dt className="sm:col-span-4 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)] pt-0.5">
                    Report Output
                  </dt>
                  <dd className="sm:col-span-8 text-[var(--text-muted)] leading-relaxed">
                    {activeSweep.output}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </div>
      </section>

      {/* Section 02: How It Is Used */}
      <section id="how-to-use" className="scroll-mt-20 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] font-semibold">
              02 / How It Is Used
            </div>
            <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[var(--text)]">
              Four steps from raw spreadsheet to exportable evidence.
            </h2>
          </div>
          <p className="text-xs text-[var(--text-muted)] max-w-sm">
            Switching depth later (e.g., 8 to 15) reuses cached deterministic sweeps for near-instant
            updates.
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] shadow-2xs overflow-hidden">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)]">
            {WORKFLOW_STEPS.map((item) => (
              <div key={item.num} className="p-5 sm:p-6 flex flex-col justify-between gap-4">
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-[var(--accent)] tabular-nums">
                      STEP {item.num}
                    </span>
                    <span className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
                      {item.artifact}
                    </span>
                  </div>
                  <h3 className="font-display text-base font-bold text-[var(--text)]">
                    {item.title}
                  </h3>
                  <p className="text-xs text-[var(--text-muted)] leading-relaxed">{item.detail}</p>
                </div>
              </div>
            ))}
          </div>

          <div className="border-t border-[var(--border)] bg-[var(--bg)]/70 px-5 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <p className="text-xs text-[var(--text-muted)]">
              Want to inspect a full report without preparing a CSV first?
            </p>
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={onScrollToUpload}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer"
              >
                <ArrowUp className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Upload your file</span>
              </button>
              <button
                type="button"
                onClick={onLoadSample}
                disabled={isUploading}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#0748cc] transition-colors cursor-pointer disabled:opacity-50"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>Try 160-row sample now</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Section 03: How It Is Different from Other AI Tools */}
      <section id="difference" className="scroll-mt-20 space-y-5">
        <div className="space-y-1.5 max-w-2xl">
          <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] font-semibold">
            03 / How DataPilot Differs From Other AI Tools
          </div>
          <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[var(--text)]">
            Engineered as an analytical instrument, not a chat wrapper.
          </h2>
          <p className="text-sm text-[var(--text-muted)]">
            Typical &quot;Chat with CSV&quot; assistants let an LLM improvise both code and conclusions.
            DataPilot enforces strict separation of statistical computation and narrative synthesis.
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] shadow-2xs overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[640px]">
            <thead>
              <tr className="border-b border-[var(--border)] bg-[var(--bg)]/70 text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
                <th scope="col" className="py-3.5 px-5 font-semibold w-1/4">
                  Capability
                </th>
                <th scope="col" className="py-3.5 px-5 font-semibold w-[37.5%]">
                  Generic &quot;Chat with CSV&quot; Tools
                </th>
                <th scope="col" className="py-3.5 px-5 font-semibold w-[37.5%] text-[var(--accent)] bg-[var(--accent-soft)]/45">
                  DataPilot
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] text-xs">
              {COMPARISON_ROWS.map((row) => (
                <tr key={row.dimension} className="align-top">
                  <th
                    scope="row"
                    className="py-4 px-5 font-display font-semibold text-[var(--text)] text-xs sm:text-sm"
                  >
                    {row.dimension}
                  </th>
                  <td className="py-4 px-5 text-[var(--text-muted)] leading-relaxed">
                    <div className="flex items-start gap-2">
                      <X className="h-3.5 w-3.5 text-[var(--signal-rose)] shrink-0 mt-0.5" />
                      <span>{row.generic}</span>
                    </div>
                  </td>
                  <td className="py-4 px-5 text-[var(--text)] font-medium leading-relaxed bg-[var(--accent-soft)]/25">
                    <div className="flex items-start gap-2">
                      <Check className="h-3.5 w-3.5 text-[var(--signal-teal)] shrink-0 mt-0.5" />
                      <span>{row.datapilot}</span>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Section 04: Accuracy & Benchmark Verification */}
      <section id="accuracy" className="scroll-mt-20 space-y-5">
        <div className="space-y-1.5 max-w-2xl">
          <div className="text-[10px] font-mono uppercase tracking-widest text-[var(--accent)] font-semibold">
            04 / Verified Accuracy &amp; Benchmark
          </div>
          <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[var(--text)]">
            Measured against planted signals and pure-noise decoy columns.
          </h2>
          <p className="text-sm text-[var(--text-muted)]">
            Every change must pass a 6,000-row planted-signal benchmark (<code className="font-mono text-xs">P1–P6</code> statistical patterns + <code className="font-mono text-xs">Q1–Q4</code> quality anomalies) containing 3 zero-signal decoy columns across both training Seed 42 and unseen Holdout Seed 7.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Benchmark Table */}
          <div className="lg:col-span-7 rounded-2xl border border-[var(--border)] bg-[var(--surface)] shadow-2xs overflow-x-auto">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between bg-[var(--bg)]/60">
              <span className="font-display text-sm font-bold text-[var(--text)]">
                Planted-Signal Benchmark Results
              </span>
              <span className="font-mono text-[10px] text-[var(--text-muted)]">
                6,000 rows • 10 signals • 3 decoys
              </span>
            </div>
            <table className="w-full text-left border-collapse min-w-[480px]">
              <thead>
                <tr className="border-b border-[var(--border)] text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
                  <th scope="col" className="py-3 px-5">Requested Depth</th>
                  <th scope="col" className="py-3 px-4">Seed 42 Recall</th>
                  <th scope="col" className="py-3 px-4">Holdout Seed 7</th>
                  <th scope="col" className="py-3 px-5">Decoy False Positives</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] text-xs tabular-nums">
                {BENCHMARK_ROWS.map((row) => (
                  <tr
                    key={row.depth}
                    className={row.highlight ? 'bg-emerald-50/45 font-semibold' : ''}
                  >
                    <td className="py-3.5 px-5 font-mono text-[var(--text)]">{row.depth}</td>
                    <td className="py-3.5 px-4 font-mono text-[var(--text)]">{row.seed42}</td>
                    <td className="py-3.5 px-4 font-mono text-[var(--text)]">{row.seed7}</td>
                    <td className="py-3.5 px-5 font-mono text-[var(--signal-teal)] font-semibold">
                      {row.fp}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Statistical Safeguards Ledger */}
          <div className="lg:col-span-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 shadow-2xs space-y-3">
            <h3 className="font-display text-sm font-bold text-[var(--text)]">
              How Accuracy Is Enforced
            </h3>
            <dl className="divide-y divide-[var(--border)] text-xs">
              <div className="py-2.5">
                <dt className="font-semibold text-[var(--text)]">
                  Benjamini–Hochberg FDR Adjustment
                </dt>
                <dd className="mt-0.5 text-[var(--text-muted)] leading-relaxed">
                  Filters correlation pairs at <code className="font-mono">q &lt; 0.05</code> whenever 10+ pairs are tested, preventing spurious spikes on wide datasets.
                </dd>
              </div>
              <div className="py-2.5">
                <dt className="font-semibold text-[var(--text)]">
                  Duplicate &amp; ID Exclusion
                </dt>
                <dd className="mt-0.5 text-[var(--text-muted)] leading-relaxed">
                  Strips surrogate keys (<code className="font-mono">*_id</code>,{' '}
                  <code className="font-mono">*uuid</code>) and exact redundant copies before sweeps run.
                </dd>
              </div>
              <div className="py-2.5">
                <dt className="font-semibold text-[var(--text)]">
                  Candidate-ID Guardrail &amp; Back-fill
                </dt>
                <dd className="mt-0.5 text-[var(--text-muted)] leading-relaxed">
                  Unknown IDs from the LLM are rejected and shortfalls or API outages fall back seamlessly to Python-ranked findings.
                </dd>
              </div>
              <div className="pt-2.5">
                <dt className="font-semibold text-[var(--text)]">
                  Unseen Holdout Validation in CI
                </dt>
                <dd className="mt-0.5 text-[var(--text-muted)] leading-relaxed">
                  GitHub Actions blocks merges if decoy false positives exceed 0 or Seed 42 / Seed 7 recall @ 15 drops below 100%.
                </dd>
              </div>
            </dl>
          </div>
        </div>
      </section>
    </div>
  );
};
