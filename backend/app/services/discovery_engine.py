import copy
import json
import math
import re
import time
from typing import Any, Optional
import numpy as np
import pandas as pd

from app.models.schemas import (
    DiscoveryFinding,
    DiscoveryResponse,
    DiscoverySummary,
    VisualizationSpec,
)
from app.services.ai_agent import ai_agent
from app.services.dataset_store import dataset_store
from app.services.feedback_store import feedback_store
from app.tools.profiling import _sanitize_val


def _normal_cdf_p_two_tailed(z_stat: float) -> float:
    """Returns two-tailed p-value for a standard-normal z statistic."""
    try:
        z_abs = abs(float(z_stat))
        phi = 0.5 * (1.0 + math.erf(z_abs / math.sqrt(2.0)))
        return max(0.0, min(1.0, float(2.0 * (1.0 - phi))))
    except Exception:
        return 1.0


def _bh_adjust(p_values: list[float], total_tests: Optional[int] = None) -> list[float]:
    """Computes Benjamini-Hochberg FDR adjusted q-values preserving input order."""
    k = len(p_values)
    if k == 0:
        return []
    m = max(k, total_tests or k)
    indexed = sorted(enumerate(p_values), key=lambda pair: pair[1])
    raw_q = [min(1.0, (p * m) / (rank + 1)) for rank, (_, p) in enumerate(indexed)]
    for i in range(k - 2, -1, -1):
        raw_q[i] = min(raw_q[i], raw_q[i + 1])
    result = [1.0] * k
    for (orig_idx, _), q in zip(indexed, raw_q):
        result[orig_idx] = float(q)
    return result


def _calculate_pearson_p_value(r: float, n: int) -> float:
    """Calculates approximate two-tailed p-value for Pearson r using Fisher z-transform."""
    if n < 4 or abs(r) >= 1.0:
        return 0.0 if abs(r) >= 1.0 else 1.0
    try:
        # Fisher transformation: z = 0.5 * ln((1+r)/(1-r))
        z = 0.5 * math.log((1.0 + abs(r)) / (1.0 - abs(r)))
        se = 1.0 / math.sqrt(n - 3)
        return _normal_cdf_p_two_tailed(z / se)
    except Exception:
        return 0.05


class DiscoveryEngine:
    """Systematically discovers statistically meaningful relationships, differences,

    interactions, anomalies, and data-quality issues without requiring user questions.
    All numerical evidence is computed strictly via Python/Pandas.
    """

    def __init__(self, agent_service=None, feedback=None):
        self.agent_service = agent_service or ai_agent
        self.feedback_store = feedback or feedback_store
        self._candidate_cache: dict[tuple[str, int, int], tuple[int, list[dict[str, Any]]]] = {}
        self._response_cache: dict[tuple[str, int, int, int, int], DiscoveryResponse] = {}

    def invalidate_cache(self) -> None:
        self._candidate_cache.clear()
        self._response_cache.clear()

    def _build_sweep_stages(self, df: pd.DataFrame) -> list[tuple[str, str, Any]]:
        """Computes deduplication/classification once and returns ordered (stage, detail, runner) tuples."""
        duplicate_copies, duplicate_pairs = self._detect_duplicate_columns(df)
        numeric_cols, categorical_cols, datetime_cols = self._classify_columns(df, exclude_cols=duplicate_copies)
        return [
            (
                "correlations",
                "Computing Pearson coefficients and Benjamini-Hochberg FDR p-values",
                lambda: self._discover_correlations(df, numeric_cols),
            ),
            (
                "groups",
                "Measuring categorical subgroup deviations and category extremes",
                lambda: (
                    self._discover_group_differences(df, categorical_cols, numeric_cols)
                    + self._discover_category_numeric_relationships(df, categorical_cols, numeric_cols)
                ),
            ),
            (
                "time",
                "Scanning hourly, weekday, and monthly seasonal patterns",
                lambda: self._discover_time_patterns(df, datetime_cols, numeric_cols) if datetime_cols else [],
            ),
            (
                "trends",
                "Detecting chronological trends and discrete regime change points",
                lambda: self._discover_trend_changes(df, datetime_cols, numeric_cols) if datetime_cols else [],
            ),
            (
                "interactions",
                "Testing factor combinations for non-additive effects",
                lambda: self._discover_interactions(df, categorical_cols, numeric_cols),
            ),
            (
                "quality",
                "Auditing missingness, constants, near-duplicates, mixed types, and outliers",
                lambda: self._discover_data_quality(
                    df,
                    numeric_cols,
                    exclude_cols=duplicate_copies,
                    duplicate_pairs=duplicate_pairs,
                ),
            ),
            (
                "outliers",
                "Identifying features that separate >3x IQR extreme rows",
                lambda: self._discover_outlier_drivers(df, numeric_cols, categorical_cols),
            ),
            (
                "predictive",
                "Evaluating standalone single-feature predictive signals",
                lambda: self._discover_predictive_signals(df, numeric_cols, categorical_cols),
            ),
        ]

    def _run_sweeps(
        self,
        df: pd.DataFrame,
        pool_size: int,
        progress_cb: Optional[Any] = None,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Executes deduplication, column classification, all analytical sweeps, and deterministic ranking."""
        if progress_cb:
            progress_cb("structure", "Dropping exact duplicates, ID keys, and classifying feature roles")

        candidates: list[dict[str, Any]] = []
        for stage, detail, runner in self._build_sweep_stages(df):
            if progress_cb:
                progress_cb(stage, detail)
            candidates.extend(runner())

        candidates_examined = len(candidates)
        ranked_candidates = self._rank_candidates(candidates)

        for c in ranked_candidates[:pool_size]:
            c["visualization"] = self._build_visualization(df, c)

        return candidates_examined, ranked_candidates

    def discover(self, dataset_id: str, max_findings: int = 5) -> DiscoveryResponse:
        """Executes questionless discovery workflow:

        profile -> generate candidate findings -> rank -> LLM synthesis -> validated report.
        """
        start_time = time.perf_counter()
        df = dataset_store.get_dataset(dataset_id)
        if df is None:
            raise KeyError(f"Dataset with ID '{dataset_id}' not found.")

        meta = dataset_store.get_metadata(dataset_id) or {}
        filename = meta.get("filename", "dataset.csv")

        resp_key = (dataset_id, len(df), len(df.columns), max_findings, id(self.agent_service.provider))
        cached_resp = self._response_cache.get(resp_key)
        if cached_resp is not None:
            cached_copy = cached_resp.model_copy(deep=True)
            cached_copy.summary.cached = True
            cached_copy.summary.execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            return cached_copy

        cache_key = (dataset_id, len(df), len(df.columns))
        cached = self._candidate_cache.get(cache_key)
        pool_size = max(25, max_findings)

        if cached is not None:
            candidates_examined, cached_ranked = cached
            ranked_candidates = copy.deepcopy(cached_ranked)
        else:
            candidates_examined, ranked_candidates = self._run_sweeps(df, pool_size)
            if len(self._candidate_cache) >= 32:
                self._candidate_cache.clear()
            self._candidate_cache[cache_key] = (candidates_examined, copy.deepcopy(ranked_candidates))

        top_candidates = ranked_candidates[:pool_size]  # Pool for visualization & reasoning layer
        for c in top_candidates:
            if "visualization" not in c:
                c["visualization"] = self._build_visualization(df, c)

        # 4. LLM Ranking & Explanation with Candidate-ID Validation & Safe Fallback
        final_findings, exec_summary = self._synthesize_with_llm_and_summary(
            filename=filename,
            top_candidates=top_candidates,
            max_findings=max_findings,
            total_rows=len(df),
            total_cols=len(df.columns),
            candidates_examined=candidates_examined,
        )

        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

        response = DiscoveryResponse(
            dataset_id=dataset_id,
            filename=filename,
            executive_summary=exec_summary,
            summary=DiscoverySummary(
                rows=len(df),
                columns=len(df.columns),
                candidates_examined=candidates_examined,
                findings_returned=len(final_findings),
                execution_time_ms=elapsed_ms,
            ),
            findings=final_findings,
        )
        if len(self._response_cache) >= 32:
            self._response_cache.clear()
        self._response_cache[resp_key] = response.model_copy(deep=True)
        return response

    def discover_stream(self, dataset_id: str, max_findings: int = 5):
        """Yields (event_name, payload) pairs for SSE streaming of discovery stages and final report."""
        start_time = time.perf_counter()
        df = dataset_store.get_dataset(dataset_id)
        if df is None:
            raise KeyError(f"Dataset with ID '{dataset_id}' not found.")

        meta = dataset_store.get_metadata(dataset_id) or {}
        filename = meta.get("filename", "dataset.csv")

        resp_key = (dataset_id, len(df), len(df.columns), max_findings, id(self.agent_service.provider))
        cached_resp = self._response_cache.get(resp_key)
        if cached_resp is not None:
            yield ("stage", {"stage": "synthesis", "detail": "Loading cached discovery report"})
            cached_copy = cached_resp.model_copy(deep=True)
            cached_copy.summary.cached = True
            cached_copy.summary.execution_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            yield ("complete", cached_copy.model_dump())
            return

        cache_key = (dataset_id, len(df), len(df.columns))
        cached = self._candidate_cache.get(cache_key)
        pool_size = max(25, max_findings)

        if cached is not None:
            yield ("stage", {"stage": "structure", "detail": "Reusing cached Python statistical sweeps"})
            candidates_examined, cached_ranked = cached
            ranked_candidates = copy.deepcopy(cached_ranked)
        else:
            yield ("stage", {"stage": "structure", "detail": "Dropping exact duplicates, ID keys, and classifying feature roles"})
            candidates: list[dict[str, Any]] = []
            for stage, detail, runner in self._build_sweep_stages(df):
                yield ("stage", {"stage": stage, "detail": detail})
                candidates.extend(runner())

            candidates_examined = len(candidates)
            ranked_candidates = self._rank_candidates(candidates)
            for c in ranked_candidates[:pool_size]:
                c["visualization"] = self._build_visualization(df, c)

            if len(self._candidate_cache) >= 32:
                self._candidate_cache.clear()
            self._candidate_cache[cache_key] = (candidates_examined, copy.deepcopy(ranked_candidates))

        top_candidates = ranked_candidates[:pool_size]
        for c in top_candidates:
            if "visualization" not in c:
                c["visualization"] = self._build_visualization(df, c)

        # Emit deterministic partial findings immediately before LLM synthesis
        partial_target = top_candidates[:min(max_findings, len(top_candidates))]
        partial_findings = self._deterministic_fallback_findings(partial_target)
        partial_summary = self._build_deterministic_executive_summary(
            filename, len(df), len(df.columns), candidates_examined, partial_findings
        )
        partial_response = DiscoveryResponse(
            dataset_id=dataset_id,
            filename=filename,
            executive_summary=partial_summary,
            summary=DiscoverySummary(
                rows=len(df),
                columns=len(df.columns),
                candidates_examined=candidates_examined,
                findings_returned=len(partial_findings),
                execution_time_ms=round((time.perf_counter() - start_time) * 1000, 2),
                cached=False,
            ),
            findings=partial_findings,
        )
        yield ("partial", partial_response.model_dump())

        yield ("stage", {"stage": "synthesis", "detail": "Synthesizing executive summary, explanations, and cautions"})
        final_findings, exec_summary = self._synthesize_with_llm_and_summary(
            filename=filename,
            top_candidates=top_candidates,
            max_findings=max_findings,
            total_rows=len(df),
            total_cols=len(df.columns),
            candidates_examined=candidates_examined,
        )

        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        response = DiscoveryResponse(
            dataset_id=dataset_id,
            filename=filename,
            executive_summary=exec_summary,
            summary=DiscoverySummary(
                rows=len(df),
                columns=len(df.columns),
                candidates_examined=candidates_examined,
                findings_returned=len(final_findings),
                execution_time_ms=elapsed_ms,
            ),
            findings=final_findings,
        )
        if len(self._response_cache) >= 32:
            self._response_cache.clear()
        self._response_cache[resp_key] = response.model_copy(deep=True)
        yield ("complete", response.model_dump())

    # -------------------------------------------------------------------------
    # Column Classification & Pre-Sweep Filtering
    # -------------------------------------------------------------------------
    def _detect_duplicate_columns(self, df: pd.DataFrame) -> tuple[set[str], list[tuple[str, list[str]]]]:
        """Detects exact duplicate columns once so copies are reported in data quality and excluded from sweeps."""
        duplicate_copies: set[str] = set()
        grouped_copies: dict[str, list[str]] = {}
        buckets: dict[tuple[str, int], list[str]] = {}

        for col in df.columns:
            series = df[col]
            try:
                sig = hash(pd.util.hash_pandas_object(series, index=False).to_numpy().tobytes())
            except TypeError:
                sig = hash(tuple(str(v) for v in series.tolist()))
            bucket_key = (str(series.dtype), sig)

            matched_canonical = None
            for existing_col in buckets.get(bucket_key, []):
                if df[existing_col].equals(series):
                    matched_canonical = existing_col
                    break

            if matched_canonical is not None:
                duplicate_copies.add(col)
                grouped_copies.setdefault(matched_canonical, []).append(col)
            else:
                buckets.setdefault(bucket_key, []).append(col)

        duplicate_groups = [(canonical, copies) for canonical, copies in grouped_copies.items()]
        return duplicate_copies, duplicate_groups

    def _is_id_like_column(self, col_name: str) -> bool:
        """Identifies ID-like column names that should be excluded from statistical sweeps."""
        name_lower = str(col_name).strip().lower()
        return bool(
            re.search(
                r"(?:^|[_\-\s])(?:id|uuid|guid)$|^id(?:[_\-\s]|$)|^unnamed:\s*\d+$|^row_?(?:num|no|number|index)$",
                name_lower,
            )
        )

    def _classify_columns(
        self, df: pd.DataFrame, exclude_cols: Optional[set[str]] = None
    ) -> tuple[list[str], list[str], list[str]]:
        """Identifies usable numeric, categorical, and datetime columns."""
        numeric_cols = []
        categorical_cols = []
        datetime_cols = []
        excluded = exclude_cols or set()

        for col in df.columns:
            if col in excluded:
                continue
            series = df[col]
            non_null = series.dropna()
            if len(non_null) == 0:
                continue

            # Skip ID-like columns from numeric/categorical/time sweeps
            if self._is_id_like_column(col):
                continue

            # Check Datetime
            if pd.api.types.is_datetime64_any_dtype(series):
                datetime_cols.append(col)
                continue

            # If string/object, test if it parses cleanly as datetime
            if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                sample = non_null.head(50)
                try:
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        parsed = pd.to_datetime(sample, errors="coerce")
                        if parsed.notna().sum() / len(sample) >= 0.8:
                            # Full parse check
                            full_parsed = pd.to_datetime(non_null, errors="coerce")
                            if full_parsed.notna().sum() / len(non_null) >= 0.7:
                                datetime_cols.append(col)
                                continue
                except Exception:
                    pass


            # Check Numeric
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
                # Ensure non-trivial variance
                if len(non_null) > 1 and float(non_null.std(ddof=1)) > 1e-6:
                    numeric_cols.append(col)
                else:
                    # Constant or zero-variance numeric column
                    pass
                # Low-cardinality integer columns can also serve as categorical groupings (e.g. ratings 1-5, binary flags)
                if pd.api.types.is_integer_dtype(series) and 2 <= series.nunique(dropna=True) <= 8:
                    categorical_cols.append(col)
                continue


            # Check Categorical
            if not pd.api.types.is_numeric_dtype(series):
                n_unique = series.nunique(dropna=True)
                if 2 <= n_unique <= 25:
                    categorical_cols.append(col)

        return numeric_cols, categorical_cols, datetime_cols

    # -------------------------------------------------------------------------
    # 1. Numeric Correlations
    # -------------------------------------------------------------------------
    def _discover_correlations(self, df: pd.DataFrame, numeric_cols: list[str]) -> list[dict[str, Any]]:
        """Identifies strong and moderate pairwise correlations with Benjamini-Hochberg FDR adjustment."""
        candidates: list[dict[str, Any]] = []
        raw_hits: list[dict[str, Any]] = []

        n_cols = len(numeric_cols)
        if n_cols < 2:
            return candidates

        total_pairs_tested = 0
        for i in range(n_cols):
            for j in range(i + 1, n_cols):
                col_a = numeric_cols[i]
                col_b = numeric_cols[j]

                paired = df[[col_a, col_b]].dropna()
                sample_size = len(paired)
                if sample_size < 5:
                    continue

                var_a = paired[col_a].var()
                var_b = paired[col_b].var()
                if var_a <= 1e-6 or var_b <= 1e-6:
                    continue

                r = float(paired[col_a].corr(paired[col_b]))
                if math.isnan(r) or math.isinf(r):
                    continue

                total_pairs_tested += 1
                abs_r = abs(r)
                if abs_r < 0.25:
                    continue  # Ignore weak, negligible correlations

                p_val = _calculate_pearson_p_value(r, sample_size)
                raw_hits.append({
                    "col_a": col_a,
                    "col_b": col_b,
                    "r": r,
                    "abs_r": abs_r,
                    "sample_size": sample_size,
                    "p_val": p_val,
                })

        if not raw_hits:
            return candidates

        # Benjamini-Hochberg FDR adjustment across all tested pairs
        raw_hits.sort(key=lambda h: h["p_val"])
        m = max(total_pairs_tested, len(raw_hits))
        q_vals = [min(1.0, (hit["p_val"] * m) / (rank + 1)) for rank, hit in enumerate(raw_hits)]
        for k in range(len(q_vals) - 2, -1, -1):
            q_vals[k] = min(q_vals[k], q_vals[k + 1])

        cand_idx = 1
        for hit, q_val in zip(raw_hits, q_vals):
            # Enforce FDR <= 0.05 on wide tables (>= 10 tested pairs) to curb false discoveries
            if total_pairs_tested >= 10 and q_val >= 0.05:
                continue

            col_a = hit["col_a"]
            col_b = hit["col_b"]
            r = hit["r"]
            abs_r = hit["abs_r"]
            sample_size = hit["sample_size"]
            p_val = hit["p_val"]

            direction = "Positive" if r > 0 else "Negative"
            if abs_r >= 0.7:
                strength = "Strong"
            elif abs_r >= 0.4:
                strength = "Moderate"
            else:
                strength = "Weak"

            sig_metric = q_val if total_pairs_tested >= 10 else p_val
            score = abs_r * 40.0 + min(20.0, math.sqrt(sample_size)) + (10.0 if sig_metric < 0.01 else 0.0)

            verb = "moves together with" if r > 0 else "moves inversely with"
            candidates.append({
                "id": f"corr_{cand_idx:03d}",
                "type": "correlation",
                "title": f"Strong Relationship: {col_a} ↔ {col_b}" if strength == "Strong" else f"Noticeable Relationship: {col_a} ↔ {col_b}",
                "columns": [col_a, col_b],
                "metric": {
                    "correlation": round(r, 4),
                    "direction": direction,
                    "strength": strength,
                    "sample_size": sample_size,
                    "p_value": round(p_val, 5),
                    "p_value_adjusted": round(q_val, 5),
                },
                "evidence": {
                    "column_a": col_a,
                    "column_b": col_b,
                    "correlation": round(r, 4),
                    "sample_size": sample_size,
                    "p_value": round(p_val, 5),
                    "p_value_adjusted": round(q_val, 5),
                    "direction": direction,
                    "strength": strength,
                    "description": (
                        f"Across {sample_size:,} paired records, {col_a} {verb} {col_b} "
                        f"(r = {r:.2f}, raw p = {p_val:.4f}, FDR-adjusted q = {q_val:.4f})."
                    ),
                },
                "explanation": f"{col_a} shows a statistically significant {strength.lower()} {direction.lower()} association with {col_b} in this dataset.",
                "caution": f"This correlation indicates statistical association in this sample, but does not establish that {col_a} causes changes in {col_b}.",
                "importance": "high" if strength == "Strong" else "medium",
                "discovery_score": round(score, 2),
            })
            cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 2. Group Differences
    # -------------------------------------------------------------------------
    def _discover_group_differences(
        self, df: pd.DataFrame, categorical_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies categories whose subgroups substantially deviate from the overall average."""
        candidates = []
        cand_idx = 1
        min_group_size = max(4, int(len(df) * 0.05)) if len(df) >= 20 else 2

        for cat_col in categorical_cols:
            for num_col in numeric_cols:
                if cat_col == num_col:
                    continue
                sub_df = df[[cat_col, num_col]].dropna()
                if len(sub_df) < 10:
                    continue

                overall_mean = float(sub_df[num_col].mean())
                if abs(overall_mean) < 1e-6:
                    continue

                grouped = sub_df.groupby(cat_col, observed=True)[num_col]
                counts = grouped.count()
                means = grouped.mean()
                medians = grouped.median()

                for group_val, grp_count in counts.items():
                    if grp_count < min_group_size:
                        continue  # Avoid tiny groups

                    grp_mean = float(means[group_val])
                    grp_median = float(medians[group_val])
                    pct_diff = ((grp_mean - overall_mean) / abs(overall_mean)) * 100.0

                    if abs(pct_diff) >= 20.0:  # Meaningful divergence >= 20%
                        direction_word = "higher" if pct_diff > 0 else "lower"
                        score = min(35.0, abs(pct_diff) * 0.4) + min(25.0, math.sqrt(grp_count) * 3.0)


                        candidates.append({
                            "id": f"grp_{cand_idx:03d}",
                            "type": "group_difference",
                            "title": f"Unexpected Group Difference: {cat_col} = '{group_val}'",
                            "columns": [cat_col, num_col],
                            "metric": {
                                "group": str(group_val),
                                "group_mean": round(grp_mean, 2),
                                "overall_mean": round(overall_mean, 2),
                                "percentage_difference": round(pct_diff, 1),
                                "group_size": int(grp_count),
                            },
                            "evidence": {
                                "group_column": cat_col,
                                "group_value": str(group_val),
                                "metric_column": num_col,
                                "group_mean": round(grp_mean, 2),
                                "group_median": round(grp_median, 2),
                                "overall_mean": round(overall_mean, 2),
                                "percentage_difference": round(pct_diff, 1),
                                "group_size": int(grp_count),
                                "total_sample": len(sub_df),
                                "description": (
                                    f"Subgroup '{group_val}' (n = {int(grp_count):,}) has mean {grp_mean:.2f} "
                                    f"versus the overall mean {overall_mean:.2f} (Δ = {pct_diff:+.1f}%)."
                                ),
                            },
                            "explanation": f"Records where {cat_col} is '{group_val}' average {abs(pct_diff):.1f}% {direction_word} {num_col} compared to the overall population mean.",
                            "caution": f"Group variations for '{group_val}' may be influenced by external confounders or subgroup selection factors.",
                            "importance": "high" if abs(pct_diff) >= 40.0 else "medium",
                            "discovery_score": round(score, 2),
                        })
                        cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 3. Category x Numeric Relationships
    # -------------------------------------------------------------------------
    def _discover_category_numeric_relationships(
        self, df: pd.DataFrame, categorical_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies categorical variables that create high outcome variance across categories."""
        candidates = []
        cand_idx = 1

        for cat_col in categorical_cols:
            for num_col in numeric_cols:
                if cat_col == num_col:
                    continue
                sub_df = df[[cat_col, num_col]].dropna()
                total_n = len(sub_df)
                if total_n < 15:
                    continue

                grouped = sub_df.groupby(cat_col, observed=True)[num_col]
                counts = grouped.count()
                valid_groups = [g for g, cnt in counts.items() if cnt >= 3]
                if len(valid_groups) < 2:
                    continue

                group_means = grouped.mean().loc[valid_groups].sort_values(ascending=False)
                group_medians = grouped.median().loc[valid_groups]
                overall_mean = float(sub_df[num_col].mean())
                overall_std = float(sub_df[num_col].std(ddof=1))
                if overall_std < 1e-6:
                    continue

                high_cat = str(group_means.index[0])
                high_mean = float(group_means.iloc[0])
                high_count = int(counts.loc[group_means.index[0]])
                high_share = round((high_count / total_n) * 100.0, 1)
                high_diff_pct = (
                    round(((high_mean - overall_mean) / abs(overall_mean)) * 100.0, 1)
                    if abs(overall_mean) > 1e-9
                    else 0.0
                )

                low_cat = str(group_means.index[-1])
                low_mean = float(group_means.iloc[-1])
                low_count = int(counts.loc[group_means.index[-1]])
                low_share = round((low_count / total_n) * 100.0, 1)
                low_diff_pct = (
                    round(((low_mean - overall_mean) / abs(overall_mean)) * 100.0, 1)
                    if abs(overall_mean) > 1e-9
                    else 0.0
                )

                spread = float(high_mean - low_mean)
                relative_spread = spread / overall_std

                if relative_spread >= 0.8:  # Spread across groups is >= 80% of total standard deviation
                    ordered_groups = list(group_means.index)
                    if len(ordered_groups) > 8:
                        display_groups = ordered_groups[:4] + ordered_groups[-4:]
                    else:
                        display_groups = ordered_groups

                    breakdown = {}
                    for g in display_groups:
                        m_val = float(group_means.loc[g])
                        cnt_val = int(counts.loc[g])
                        breakdown[str(g)] = {
                            "mean": round(m_val, 2),
                            "median": round(float(group_medians.loc[g]), 2),
                            "count": cnt_val,
                            "share_pct": round((cnt_val / total_n) * 100.0, 1),
                            "diff_vs_overall_pct": (
                                round(((m_val - overall_mean) / abs(overall_mean)) * 100.0, 1)
                                if abs(overall_mean) > 1e-9
                                else 0.0
                            ),
                        }

                    score = min(35.0, relative_spread * 15.0) + min(15.0, len(valid_groups) * 3.0)

                    highest_group = {
                        "category": high_cat,
                        "mean": round(high_mean, 2),
                        "count": high_count,
                        "share_pct": high_share,
                        "diff_vs_overall_pct": high_diff_pct,
                    }
                    lowest_group = {
                        "category": low_cat,
                        "mean": round(low_mean, 2),
                        "count": low_count,
                        "share_pct": low_share,
                        "diff_vs_overall_pct": low_diff_pct,
                    }

                    candidates.append({
                        "id": f"catnum_{cand_idx:03d}",
                        "type": "category_numeric",
                        "title": f"Category Extremes: {num_col} highest in '{high_cat}' vs '{low_cat}'",
                        "columns": [cat_col, num_col],
                        "metric": {
                            "spread": round(spread, 2),
                            "relative_spread_ratio": round(relative_spread, 2),
                            "groups_evaluated": len(valid_groups),
                            "overall_mean": round(overall_mean, 2),
                            "highest_category": high_cat,
                            "highest_mean": round(high_mean, 2),
                            "highest_diff_pct": high_diff_pct,
                            "lowest_category": low_cat,
                            "lowest_mean": round(low_mean, 2),
                            "lowest_diff_pct": low_diff_pct,
                        },
                        "evidence": {
                            "category_column": cat_col,
                            "metric_column": num_col,
                            "sample_size": total_n,
                            "overall_mean": round(overall_mean, 2),
                            "highest_group": highest_group,
                            "lowest_group": lowest_group,
                            "group_breakdown": breakdown,
                            "max_difference": round(spread, 2),
                            "standard_deviation": round(overall_std, 2),
                            "description": (
                                f"Across {total_n:,} rows in {len(valid_groups)} categories of {cat_col}, "
                                f"'{high_cat}' averages {high_mean:.2f} (n = {high_count:,}, {high_share:.1f}% of rows, "
                                f"{high_diff_pct:+.1f}% vs overall mean {overall_mean:.2f}) while '{low_cat}' averages "
                                f"{low_mean:.2f} (n = {low_count:,}, {low_share:.1f}% of rows, {low_diff_pct:+.1f}%), "
                                f"a spread of {spread:.2f} ({relative_spread:.2f}× overall σ)."
                            ),
                        },
                        "explanation": (
                            f"{num_col} differs sharply across {cat_col}: '{high_cat}' averages {high_mean:.2f} "
                            f"({high_diff_pct:+.1f}% vs overall average) while '{low_cat}' averages {low_mean:.2f} "
                            f"({low_diff_pct:+.1f}%)."
                        ),
                        "caution": "Categorical distributions may reflect operational segmentation rather than direct structural drivers.",
                        "importance": "high" if relative_spread >= 1.2 else "medium",
                        "discovery_score": round(score, 2),
                    })
                    cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 4. Time Patterns (Cycle, Seasonality, Overall Trend, Actionable Deltas)
    # -------------------------------------------------------------------------
    def _discover_time_patterns(
        self, df: pd.DataFrame, datetime_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies seasonality, peak/trough deltas vs average, and trend direction across time dimensions."""
        candidates = []
        cand_idx = 1

        days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        day_rank = {d.lower(): i for i, d in enumerate(days_order)}
        months_order = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ]
        month_rank = {m.lower(): i for i, m in enumerate(months_order)}

        def _order_segments(segs: list[Any], dim_name: str) -> list[Any]:
            if dim_name == "hour":
                return sorted(segs, key=lambda s: int(s))
            if dim_name == "day_of_week":
                return sorted(segs, key=lambda s: day_rank.get(str(s).lower(), 99))
            if dim_name == "month":
                return sorted(segs, key=lambda s: month_rank.get(str(s).lower(), 99))
            return sorted(segs, key=str)

        for dt_col in datetime_cols:
            parsed = pd.to_datetime(df[dt_col], errors="coerce")
            valid_dt_mask = parsed.notna()
            if valid_dt_mask.sum() < 15:
                continue

            dt_series = parsed[valid_dt_mask]
            temp_df = pd.DataFrame({"_dt": dt_series})

            temporal_dimensions = {}
            if dt_series.dt.hour.nunique() > 2:
                temporal_dimensions["hour"] = dt_series.dt.hour
            if dt_series.dt.day_name().nunique() > 2:
                temporal_dimensions["day_of_week"] = dt_series.dt.day_name()
            if dt_series.dt.month.nunique() > 2:
                temporal_dimensions["month"] = dt_series.dt.month_name()

            for dim_name, dim_series in temporal_dimensions.items():
                temp_df["_dim"] = dim_series
                for num_col in numeric_cols:
                    if num_col == dt_col:
                        continue
                    metric_series = df.loc[valid_dt_mask, num_col].dropna()
                    shared_idx = temp_df.index.intersection(metric_series.index)
                    sample_size = len(shared_idx)
                    if sample_size < 15:
                        continue

                    eval_df = pd.DataFrame({
                        "dim": temp_df.loc[shared_idx, "_dim"],
                        "val": metric_series.loc[shared_idx],
                    })

                    grouped = eval_df.groupby("dim", observed=True)["val"]
                    counts = grouped.count()
                    valid_segs = _order_segments([s for s, c in counts.items() if c >= 3], dim_name)
                    if len(valid_segs) < 2:
                        continue

                    means = grouped.mean().loc[valid_segs]
                    overall_mean = float(eval_df["val"].mean())
                    if abs(overall_mean) < 1e-6:
                        continue

                    ss_total = float(((eval_df["val"] - overall_mean) ** 2).sum())
                    ss_between = float(sum(counts.loc[s] * ((float(means.loc[s]) - overall_mean) ** 2) for s in valid_segs))
                    eta_sq = max(0.0, min(1.0, ss_between / ss_total)) if ss_total > 1e-12 else 0.0

                    spread = float(means.max() - means.min())
                    pct_spread = (spread / abs(overall_mean)) * 100.0
                    is_seasonal = bool(eta_sq >= 0.03 or pct_spread >= 25.0)

                    # Ordered chronological trend within the temporal dimension
                    y_vals = np.array([float(means.loc[s]) for s in valid_segs], dtype=float)
                    trend_direction = "flat"
                    slope_per_step = 0.0
                    trend_r = 0.0
                    if len(y_vals) >= 3 and float(np.std(y_vals)) > 1e-9:
                        x_idx = np.arange(len(y_vals), dtype=float)
                        slope_per_step = float(np.polyfit(x_idx, y_vals, 1)[0])
                        r_val = float(np.corrcoef(x_idx, y_vals)[0, 1])
                        if not math.isnan(r_val):
                            trend_r = r_val
                            if r_val >= 0.45 and slope_per_step > 0:
                                trend_direction = "increasing"
                            elif r_val <= -0.45 and slope_per_step < 0:
                                trend_direction = "decreasing"

                    if pct_spread >= 25.0 or (eta_sq >= 0.08 and pct_spread >= 15.0):
                        peak_key = means.idxmax()
                        low_key = means.idxmin()
                        peak_seg = f"{int(peak_key):02d}:00" if dim_name == "hour" else str(peak_key)
                        low_seg = f"{int(low_key):02d}:00" if dim_name == "hour" else str(low_key)
                        peak_val = float(means.loc[peak_key])
                        low_val = float(means.loc[low_key])
                        peak_count = int(counts.loc[peak_key])
                        low_count = int(counts.loc[low_key])

                        peak_vs_overall = ((peak_val - overall_mean) / abs(overall_mean)) * 100.0
                        trough_vs_overall = ((low_val - overall_mean) / abs(overall_mean)) * 100.0

                        score = min(35.0, pct_spread * 0.4) + min(12.0, eta_sq * 50.0) + 15.0
                        dim_title = dim_name.replace("_", " ").title()

                        candidates.append({
                            "id": f"time_{cand_idx:03d}",
                            "type": "time_pattern",
                            "title": f"{num_col} peaks at {peak_seg} ({peak_vs_overall:+.1f}% vs {dim_title.lower()} average)",
                            "columns": [dt_col, num_col],
                            "metric": {
                                "temporal_unit": dim_name,
                                "peak_segment": peak_seg,
                                "peak_mean": round(peak_val, 2),
                                "peak_vs_overall_pct": round(peak_vs_overall, 1),
                                "trough_segment": low_seg,
                                "trough_mean": round(low_val, 2),
                                "trough_vs_overall_pct": round(trough_vs_overall, 1),
                                "overall_mean": round(overall_mean, 2),
                                "spread_percentage": round(pct_spread, 1),
                                "seasonality_strength": round(eta_sq, 4),
                                "trend_direction": trend_direction,
                            },
                            "evidence": {
                                "datetime_column": dt_col,
                                "metric_column": num_col,
                                "temporal_unit": dim_name,
                                "sample_size": sample_size,
                                "overall_mean": round(overall_mean, 2),
                                "peak": {
                                    "segment": peak_seg,
                                    "mean": round(peak_val, 2),
                                    "count": peak_count,
                                    "vs_overall_pct": round(peak_vs_overall, 1),
                                },
                                "trough": {
                                    "segment": low_seg,
                                    "mean": round(low_val, 2),
                                    "count": low_count,
                                    "vs_overall_pct": round(trough_vs_overall, 1),
                                },
                                "seasonality": {
                                    "eta_squared": round(eta_sq, 4),
                                    "is_seasonal": is_seasonal,
                                    "buckets_evaluated": len(valid_segs),
                                },
                                "trend": {
                                    "direction": trend_direction,
                                    "slope_per_step": round(slope_per_step, 3),
                                    "r": round(trend_r, 3),
                                },
                                "segment_means": {str(k): round(float(means.loc[k]), 2) for k in valid_segs},
                                "segment_counts": {str(k): int(counts.loc[k]) for k in valid_segs},
                                "description": (
                                    f"Across {sample_size:,} records, {num_col} peaks at {peak_seg} "
                                    f"(mean {peak_val:.2f}, {peak_vs_overall:+.1f}% vs overall average {overall_mean:.2f}) "
                                    f"and troughs at {low_seg} (mean {low_val:.2f}, {trough_vs_overall:+.1f}%), "
                                    f"a {pct_spread:.1f}% swing across {dim_name} "
                                    f"(seasonality eta² = {eta_sq:.3f}, ordered trend: {trend_direction})."
                                ),
                            },
                            "explanation": (
                                f"{num_col} peaks at '{peak_seg}' ({peak_vs_overall:+.1f}% relative to the "
                                f"{dim_title.lower()} average of {overall_mean:.2f}) and drops lowest at '{low_seg}' "
                                f"({trough_vs_overall:+.1f}%), with seasonality eta² = {eta_sq:.3f} and an {trend_direction} cycle slope."
                            ),
                            "caution": "Time-based patterns can be sensitive to reporting schedules, holidays, or seasonal artifacts.",
                            "importance": "high" if (pct_spread >= 40.0 or eta_sq >= 0.10) else "medium",
                            "discovery_score": round(score, 2),
                        })
                        cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 5. Possible Interactions
    # -------------------------------------------------------------------------
    def _discover_interactions(
        self, df: pd.DataFrame, categorical_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies pairs of categorical features that exhibit non-additive interactions on numeric outcomes."""
        candidates = []
        cand_idx = 1

        # Use compact categorical columns (2 to 4 unique values)
        compact_cats = [c for c in categorical_cols if 2 <= df[c].nunique(dropna=True) <= 4]
        if len(compact_cats) < 2 or not numeric_cols:
            return candidates

        for i in range(len(compact_cats)):
            for j in range(i + 1, len(compact_cats)):
                c1 = compact_cats[i]
                c2 = compact_cats[j]

                for num_col in numeric_cols:
                    if num_col in (c1, c2):
                        continue
                    sub_df = df[[c1, c2, num_col]].dropna()
                    if len(sub_df) < 20:
                        continue


                    # Compute 2-way cell means
                    grouped = sub_df.groupby([c1, c2], observed=True)[num_col]
                    counts = grouped.count()
                    if (counts < 3).any() or len(counts) < 4:
                        continue  # Cell sizes too small

                    cell_means = grouped.mean()
                    grand_mean = float(sub_df[num_col].mean())
                    overall_std = float(sub_df[num_col].std(ddof=1))
                    if overall_std < 1e-6:
                        continue

                    c1_means = sub_df.groupby(c1, observed=True)[num_col].mean()
                    c2_means = sub_df.groupby(c2, observed=True)[num_col].mean()

                    # Compute additive expectation: E_ij = mean_i + mean_j - grand_mean
                    max_residual = 0.0
                    cell_evidence = {}
                    for (v1, v2), actual_cell in cell_means.items():
                        expected = float(c1_means[v1] + c2_means[v2] - grand_mean)
                        res = abs(float(actual_cell) - expected)
                        cell_evidence[f"{v1} + {v2}"] = {
                            "actual_mean": round(float(actual_cell), 2),
                            "additive_expected": round(expected, 2),
                            "interaction_delta": round(res, 2),
                        }
                        if res > max_residual:
                            max_residual = res

                    interaction_ratio = max_residual / overall_std
                    if interaction_ratio >= 0.45:  # Noticeable interaction deviation
                        score = min(35.0, interaction_ratio * 20.0) + 12.0
                        candidates.append({
                            "id": f"inter_{cand_idx:03d}",
                            "type": "interaction",
                            "title": f"Possible Interaction: {c1} + {c2} on {num_col}",
                            "columns": [c1, c2, num_col],
                            "metric": {
                                "interaction_effect_ratio": round(interaction_ratio, 2),
                                "max_deviation": round(max_residual, 2),
                            },
                            "evidence": {
                                "factors": [c1, c2],
                                "metric_column": num_col,
                                "cells": cell_evidence,
                                "description": (
                                    f"The combined effect of {c1} and {c2} on {num_col} deviates from a simple "
                                    f"additive model (max residual = {max_residual:.2f}, {interaction_ratio:.2f}× overall σ)."
                                ),
                            },
                            "explanation": f"The relationship between {c1} and {num_col} varies depending on {c2}, departing from a simple additive pattern.",
                            "caution": "Interaction effects suggest combined influences, but require domain testing to verify underlying mechanisms.",
                            "importance": "medium",
                            "discovery_score": round(score, 2),
                        })
                        cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 6. Data Quality Discoveries
    # -------------------------------------------------------------------------
    def _discover_data_quality(
        self,
        df: pd.DataFrame,
        numeric_cols: list[str],
        exclude_cols: Optional[set[str]] = None,
        duplicate_pairs: Optional[list[tuple[str, list[str]]]] = None,
    ) -> list[dict[str, Any]]:
        """Flags potential data quality issues: high missingness, constant columns, duplicate variables, outliers."""
        candidates = []
        cand_idx = 1
        total_rows = len(df)
        excluded = exclude_cols or set()

        if total_rows == 0:
            return candidates

        # A. High & Moderate Missingness
        for col in df.columns:
            if col in excluded:
                continue
            null_count = int(df[col].isna().sum())
            null_pct = round((null_count / total_rows) * 100.0, 1)
            if null_pct >= 10.0:
                is_high = null_pct >= 25.0
                score = (60.0 + min(20.0, null_pct * 0.5)) if is_high else (35.0 + null_pct * 0.5)
                severity_label = "High Missingness" if is_high else "Moderate Missingness"

                candidates.append({
                    "id": f"dq_null_{cand_idx:03d}",
                    "type": "data_quality",
                    "title": f"Possible Data Quality Issue: {severity_label} in '{col}'",
                    "columns": [col],
                    "metric": {
                        "missing_percentage": null_pct,
                        "missing_rows": null_count,
                        "total_rows": total_rows,
                        "severity": "high" if null_pct >= 50.0 else ("medium" if is_high else "low"),
                    },
                    "evidence": {
                        "column": col,
                        "missing_count": null_count,
                        "missing_percentage": null_pct,
                        "total_rows": total_rows,
                        "description": (
                            f"Column '{col}' is missing in {null_pct:.1f}% of rows "
                            f"({null_count:,} of {total_rows:,})."
                        ),
                    },
                    "explanation": f"Column '{col}' is missing in {null_pct}% of records ({null_count:,} out of {total_rows:,} rows).",
                    "caution": "Missingness can create survivorship bias or undermine conclusions drawn from this feature.",
                    "importance": "high" if null_pct >= 50.0 else ("medium" if is_high else "low"),
                    "discovery_score": round(score, 2),
                })
                cand_idx += 1

        # B. Constant Columns
        for col in df.columns:
            if col in excluded:
                continue
            non_null = df[col].dropna()
            if len(non_null) > 0 and non_null.nunique() == 1:
                const_val = _sanitize_val(non_null.iloc[0])
                n_non_null = len(non_null)
                non_null_pct = round((n_non_null / total_rows) * 100.0, 1)
                candidates.append({
                    "id": f"dq_const_{cand_idx:03d}",
                    "type": "data_quality",
                    "title": f"Possible Data Quality Issue: Constant Feature '{col}'",
                    "columns": [col],
                    "metric": {
                        "unique_count": 1,
                        "constant_value": str(const_val),
                        "non_null_rows": n_non_null,
                        "non_null_percentage": non_null_pct,
                    },
                    "evidence": {
                        "column": col,
                        "unique_count": 1,
                        "value": const_val,
                        "non_null_rows": n_non_null,
                        "non_null_percentage": non_null_pct,
                        "description": (
                            f"Column '{col}' contains only the constant value '{const_val}' "
                            f"across all {n_non_null:,} non-null rows ({non_null_pct:.1f}% of rows)."
                        ),
                    },
                    "explanation": f"Column '{col}' contains only a single constant value ('{const_val}') across all non-null entries.",
                    "caution": "Constant variables carry zero variance and provide no analytical or discriminatory signal.",
                    "importance": "high",
                    "discovery_score": 75.0,
                })
                cand_idx += 1

        # C. Identical or Redundant Columns
        if duplicate_pairs is None:
            _, duplicate_pairs = self._detect_duplicate_columns(df)
        for canonical, copies in duplicate_pairs:
            cols = [canonical, *copies]
            copy_names = ", ".join(f"'{c}'" for c in copies)
            candidates.append({
                "id": f"dq_dup_{cand_idx:03d}",
                "type": "data_quality",
                "title": f"Possible Data Quality Issue: Identical Columns '{canonical}' & {copy_names}",
                "columns": cols,
                "metric": {
                    "is_exact_duplicate": True,
                    "duplicate_count": len(copies),
                    "total_rows": total_rows,
                },
                "evidence": {
                    "column_1": canonical,
                    "duplicates": copies,
                    "identical": True,
                    "total_rows": total_rows,
                    "description": (
                        f"Columns '{canonical}' and {copy_names} are 100% identical "
                        f"across all {total_rows:,} rows."
                    ),
                },
                "explanation": f"Column '{canonical}' and duplicate column(s) {copy_names} have 100% identical values across all rows, indicating redundant data.",
                "caution": "Duplicate columns add no new information and can skew rankings if not deduplicated.",
                "importance": "high",
                "discovery_score": 72.0,
            })
            cand_idx += 1

        # C2. Near-Duplicate Numeric Columns (same scale + r >= 0.999 or identical after rounding)
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                c1, c2 = numeric_cols[i], numeric_cols[j]
                paired = df[[c1, c2]].dropna()
                if len(paired) < 10:
                    continue
                s1, s2 = paired[c1].astype(float), paired[c2].astype(float)
                if s1.std(ddof=1) <= 1e-6 or s2.std(ddof=1) <= 1e-6:
                    continue
                rounded_match = s1.round(2).equals(s2.round(2))
                r_val = float(s1.corr(s2))
                rel_diff = float((s1 - s2).abs().mean() / max(float(s1.abs().mean()), 1e-6))
                if rounded_match or (not math.isnan(r_val) and abs(r_val) >= 0.999 and rel_diff < 0.02):
                    candidates.append({
                        "id": f"dq_neardup_{cand_idx:03d}",
                        "type": "data_quality",
                        "title": f"Possible Data Quality Issue: Near-Duplicate Columns '{c1}' & '{c2}'",
                        "columns": [c1, c2],
                        "metric": {
                            "is_near_duplicate": True,
                            "correlation": round(r_val, 4),
                            "relative_difference_pct": round(rel_diff * 100.0, 2),
                        },
                        "evidence": {
                            "column_1": c1,
                            "column_2": c2,
                            "correlation": round(r_val, 4),
                            "rounded_match": rounded_match,
                            "description": (
                                f"Columns '{c1}' and '{c2}' are near-duplicates across {len(paired):,} rows "
                                f"(r = {r_val:.4f}, mean relative difference = {rel_diff * 100:.2f}%)."
                            ),
                        },
                        "explanation": f"Columns '{c1}' and '{c2}' carry nearly identical values (differing only slightly by rounding or minor noise).",
                        "caution": "Near-duplicate features can inflate collinearity and distort multivariate models.",
                        "importance": "medium",
                        "discovery_score": 64.0,
                    })
                    cand_idx += 1

        # E. Mixed-Type / Numeric Format Issues in String Columns
        for col in df.columns:
            if col in excluded or pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_datetime64_any_dtype(df[col]):
                continue
            non_null = df[col].dropna()
            if len(non_null) < 10:
                continue
            as_str = non_null.astype(str).str.strip()
            cleaned = as_str.str.replace(r"[,$%\s]", "", regex=True)
            parsed_num = pd.to_numeric(cleaned, errors="coerce")
            num_valid = int(parsed_num.notna().sum())
            bad_mask = parsed_num.isna()
            bad_count = int(bad_mask.sum())
            num_pct = (num_valid / len(non_null)) * 100.0
            if 60.0 <= num_pct < 100.0 and bad_count >= 2:
                bad_samples = [_sanitize_val(v) for v in as_str[bad_mask].head(3)]
                candidates.append({
                    "id": f"dq_mixed_{cand_idx:03d}",
                    "type": "data_quality",
                    "title": f"Possible Data Quality Issue: Mixed Types in '{col}'",
                    "columns": [col],
                    "metric": {
                        "numeric_percentage": round(num_pct, 1),
                        "non_numeric_count": bad_count,
                        "total_non_null": len(non_null),
                    },
                    "evidence": {
                        "column": col,
                        "numeric_percentage": round(num_pct, 1),
                        "non_numeric_count": bad_count,
                        "sample_non_numeric": bad_samples,
                        "description": (
                            f"Column '{col}' is {num_pct:.1f}% numeric-formatted, but contains "
                            f"{bad_count:,} non-numeric values (e.g., {', '.join(repr(s) for s in bad_samples)})."
                        ),
                    },
                    "explanation": f"Column '{col}' mixes numeric values with {bad_count:,} text tokens, preventing automatic numeric analysis.",
                    "caution": "Non-numeric placeholders (such as 'N/A' or 'TBD') should be cleaned before quantitative modeling.",
                    "importance": "medium",
                    "discovery_score": 63.0,
                })
                cand_idx += 1


        # D. Extreme Statistical Outliers
        for num_col in numeric_cols:
            series = df[num_col].dropna()
            if len(series) >= 10:
                q25 = float(series.quantile(0.25))
                q75 = float(series.quantile(0.75))
                iqr = q75 - q25
                if iqr > 1e-6:
                    upper = q75 + 3.0 * iqr  # Strict 3x IQR extreme outlier check
                    lower = q25 - 3.0 * iqr
                    outliers = series[(series < lower) | (series > upper)]
                    outlier_count = len(outliers)
                    outlier_pct = round((outlier_count / len(series)) * 100.0, 1)

                    if outlier_pct >= 2.0:
                        score = 50.0 + min(25.0, outlier_pct * 3.0)
                        candidates.append({
                            "id": f"dq_outlier_{cand_idx:03d}",
                            "type": "data_quality",
                            "title": f"Potential Outliers: Extreme Values in '{num_col}'",
                            "columns": [num_col],
                            "metric": {
                                "outlier_count": outlier_count,
                                "outlier_percentage": outlier_pct,
                                "threshold_multiplier": 3.0,
                            },
                            "evidence": {
                                "column": num_col,
                                "extreme_outliers": outlier_count,
                                "percentage": outlier_pct,
                                "iqr_bounds": {"lower": round(lower, 2), "upper": round(upper, 2)},
                                "sample_extreme_values": [_sanitize_val(v) for v in outliers.head(3)],
                                "description": (
                                    f"{outlier_count:,} values ({outlier_pct:.1f}%) in '{num_col}' "
                                    f"fall outside the 3× IQR bounds [{lower:.2f}, {upper:.2f}]."
                                ),
                            },
                            "explanation": f"Detected {outlier_count} extreme outlier observations ({outlier_pct}% of values) in '{num_col}' falling outside extreme IQR thresholds.",
                            "caution": "Extreme records may represent data entry anomalies, measurement artifacts, or valid high-impact events.",
                            "importance": "medium",
                            "discovery_score": round(score, 2),
                        })
                        cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 7. Trend & Change-Point Analysis
    # -------------------------------------------------------------------------
    def _bucket_time_series(self, dt_series: pd.Series) -> tuple[str, pd.Series]:
        """Selects an adaptive chronological period granularity yielding ~6-30 buckets."""
        for gran, freq in (("month", "M"), ("week", "W"), ("day", "D")):
            try:
                periods = dt_series.dt.to_period(freq)
                n_uniq = int(periods.nunique())
                if 6 <= n_uniq <= 36:
                    labels = periods.apply(lambda p: p.start_time.strftime("%Y-%m") if gran == "month" else p.start_time.strftime("%Y-%m-%d"))
                    return gran, labels
            except Exception:
                continue

        # Adaptive equal-time quantile bins when timestamps span hours or many years
        dt_min = dt_series.min()
        elapsed = (dt_series - dt_min).dt.total_seconds()
        total_span = float(elapsed.max())
        if total_span <= 0:
            return "period", pd.Series(dtype=str)

        n_bins = min(14, max(6, len(dt_series) // 15))
        edges = np.linspace(0.0, total_span, n_bins + 1)
        bin_idx = np.clip(np.digitize(elapsed.to_numpy(), edges[:-1], right=False) - 1, 0, n_bins - 1)
        bin_starts = [
            (dt_min + pd.Timedelta(seconds=float(edges[b]))).strftime("%Y-%m-%d")
            for b in range(n_bins)
        ]
        # Disambiguate repeated calendar dates within sub-day ranges
        if len(set(bin_starts)) < len(bin_starts):
            bin_starts = [
                (dt_min + pd.Timedelta(seconds=float(edges[b]))).strftime("%Y-%m-%d %H:%M")
                for b in range(n_bins)
            ]
        labels = pd.Series([bin_starts[b] for b in bin_idx], index=dt_series.index)
        return "period", labels

    def _discover_trend_changes(
        self, df: pd.DataFrame, datetime_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Detects directional linear trends and discrete level shifts (change points) over time."""
        candidates: list[dict[str, Any]] = []
        raw_hits: list[dict[str, Any]] = []
        total_series_tested = 0

        if not datetime_cols or not numeric_cols:
            return candidates

        for dt_col in datetime_cols:
            parsed = pd.to_datetime(df[dt_col], errors="coerce")
            valid_dt_mask = parsed.notna()
            if int(valid_dt_mask.sum()) < 20:
                continue

            dt_valid = parsed[valid_dt_mask]
            if dt_valid.min() == dt_valid.max():
                continue

            granularity, period_labels = self._bucket_time_series(dt_valid)
            if period_labels.empty:
                continue

            for num_col in numeric_cols:
                if num_col == dt_col:
                    continue
                val_series = pd.to_numeric(df.loc[valid_dt_mask, num_col], errors="coerce")
                aligned = pd.DataFrame({"period": period_labels, "dt": dt_valid, "val": val_series}).dropna()
                sample_size = len(aligned)
                if sample_size < 20:
                    continue

                grouped = aligned.groupby("period", sort=True)["val"]
                counts = grouped.count()
                valid_periods = [p for p, cnt in counts.items() if cnt >= 3]
                if len(valid_periods) < 6:
                    continue

                valid_periods.sort()
                means = np.array([float(grouped.mean().loc[p]) for p in valid_periods], dtype=float)
                period_counts = [int(counts.loc[p]) for p in valid_periods]
                overall_mean = float(aligned["val"].mean())
                overall_std = float(aligned["val"].std(ddof=1))
                if overall_std < 1e-9:
                    continue

                total_series_tested += 1
                k = len(means)
                x_idx = np.arange(k, dtype=float)
                slope = float(np.polyfit(x_idx, means, 1)[0])
                trend_r = float(np.corrcoef(x_idx, means)[0, 1]) if float(np.std(means)) > 1e-9 else 0.0
                if math.isnan(trend_r):
                    trend_r = 0.0
                trend_p = _calculate_pearson_p_value(trend_r, k)

                total_delta = slope * (k - 1)
                pct_change = (
                    (total_delta / abs(overall_mean)) * 100.0
                    if abs(overall_mean) > 1e-9
                    else 0.0
                )
                delta_sigma = abs(total_delta) / overall_std

                # Single change-point scan across interior split indices
                ss_total = float(np.sum((means - float(np.mean(means))) ** 2))
                best_split: Optional[dict[str, Any]] = None
                if ss_total > 1e-12 and k >= 6:
                    for split_idx in range(2, k - 1):
                        before_m = means[:split_idx]
                        after_m = means[split_idx:]
                        ss_within = float(
                            np.sum((before_m - float(np.mean(before_m))) ** 2)
                            + np.sum((after_m - float(np.mean(after_m))) ** 2)
                        )
                        r2_step = 1.0 - (ss_within / ss_total)
                        if best_split is None or r2_step > best_split["r2_step"]:
                            b_mean = float(np.mean(before_m))
                            a_mean = float(np.mean(after_m))
                            shift_abs = a_mean - b_mean
                            shift_pct = (
                                (shift_abs / abs(b_mean)) * 100.0
                                if abs(b_mean) > 1e-9
                                else 0.0
                            )
                            best_split = {
                                "split_idx": split_idx,
                                "at_period": str(valid_periods[split_idx]),
                                "before_mean": b_mean,
                                "after_mean": a_mean,
                                "shift_abs": shift_abs,
                                "shift_pct": shift_pct,
                                "before_periods": split_idx,
                                "after_periods": k - split_idx,
                                "r2_step": r2_step,
                            }

                has_cp = False
                p_shift = 1.0
                if best_split is not None and best_split["r2_step"] >= 0.45 and abs(best_split["shift_pct"]) >= 15.0:
                    split_p = best_split["at_period"]
                    before_vals = aligned.loc[aligned["period"] < split_p, "val"].to_numpy(dtype=float)
                    after_vals = aligned.loc[aligned["period"] >= split_p, "val"].to_numpy(dtype=float)
                    if len(before_vals) >= 6 and len(after_vals) >= 6:
                        se_diff = math.sqrt(
                            float(np.var(before_vals, ddof=1)) / len(before_vals)
                            + float(np.var(after_vals, ddof=1)) / len(after_vals)
                        )
                        if se_diff > 1e-9:
                            p_shift = _normal_cdf_p_two_tailed((float(np.mean(after_vals)) - float(np.mean(before_vals))) / se_diff)
                    if p_shift < 0.01:
                        has_cp = True

                has_trend = abs(trend_r) >= 0.60 and trend_p < 0.05 and (abs(pct_change) >= 12.0 or delta_sigma >= 0.35)
                if not (has_trend or has_cp):
                    continue

                if has_trend:
                    slope_direction = "increasing" if slope > 0 else "decreasing"
                else:
                    slope_direction = "shift_only"

                effective_p = min(trend_p, p_shift) if has_cp and has_trend else (trend_p if has_trend else p_shift)
                raw_hits.append({
                    "dt_col": dt_col,
                    "num_col": num_col,
                    "granularity": granularity,
                    "sample_size": sample_size,
                    "valid_periods": valid_periods,
                    "means": means,
                    "period_counts": period_counts,
                    "slope": slope,
                    "total_delta": total_delta,
                    "pct_change": pct_change,
                    "delta_sigma": delta_sigma,
                    "trend_r": trend_r,
                    "trend_p": trend_p,
                    "has_cp": has_cp,
                    "best_split": best_split,
                    "p_shift": p_shift,
                    "slope_direction": slope_direction,
                    "effective_p": effective_p,
                })

        if not raw_hits:
            return candidates

        q_vals = _bh_adjust([h["effective_p"] for h in raw_hits], total_tests=total_series_tested)
        cand_idx = 1
        for hit, q_val in zip(raw_hits, q_vals):
            if total_series_tested >= 10 and q_val >= 0.05:
                continue

            dt_col = hit["dt_col"]
            num_col = hit["num_col"]
            gran = hit["granularity"]
            periods = hit["valid_periods"]
            means = hit["means"]
            counts = hit["period_counts"]
            has_cp = hit["has_cp"]
            cp = hit["best_split"]
            slope_dir = hit["slope_direction"]
            trend_r = hit["trend_r"]
            pct_change = hit["pct_change"]
            effective_p = hit["effective_p"]

            series_points = [
                {"period": str(p), "mean": round(float(m), 2), "count": int(c)}
                for p, m, c in zip(periods, means, counts)
            ]

            cp_payload: dict[str, Any] = {"detected": False}
            if has_cp and cp is not None:
                cp_payload = {
                    "detected": True,
                    "at_period": cp["at_period"],
                    "before_mean": round(cp["before_mean"], 2),
                    "after_mean": round(cp["after_mean"], 2),
                    "shift_abs": round(cp["shift_abs"], 2),
                    "shift_pct": round(cp["shift_pct"], 1),
                    "before_periods": cp["before_periods"],
                    "after_periods": cp["after_periods"],
                    "variance_explained_r2": round(cp["r2_step"], 3),
                }

            trend_strength = abs(trend_r) * 28.0
            shift_strength = min(20.0, abs(cp["shift_pct"]) * 0.3) if (has_cp and cp is not None) else 0.0
            score = min(55.0, trend_strength + shift_strength + (8.0 if effective_p < 0.01 else 0.0))

            cp_text = (
                f" with a regime shift at {cp['at_period']} ({cp['shift_pct']:+.1f}% from "
                f"{cp['before_mean']:.2f} to {cp['after_mean']:.2f})"
                if has_cp and cp is not None
                else ""
            )

            candidates.append({
                "id": f"trend_{cand_idx:03d}",
                "type": "trend_change",
                "title": (
                    f"{'Regime Shift & ' if has_cp else ''}Trend: {num_col} over {dt_col} "
                    f"({pct_change:+.1f}% span)"
                ),
                "columns": [dt_col, num_col],
                "metric": {
                    "slope_direction": slope_dir,
                    "slope_per_period": round(hit["slope"], 3),
                    "pct_change_over_span": round(pct_change, 1),
                    "trend_r": round(trend_r, 3),
                    "p_value": round(effective_p, 5),
                    "p_value_adjusted": round(q_val, 5),
                    "has_change_point": has_cp,
                    "change_point_period": cp["at_period"] if (has_cp and cp is not None) else None,
                    "shift_pct": round(cp["shift_pct"], 1) if (has_cp and cp is not None) else None,
                },
                "evidence": {
                    "datetime_column": dt_col,
                    "metric_column": num_col,
                    "sample_size": hit["sample_size"],
                    "period_granularity": gran,
                    "periods_evaluated": len(periods),
                    "start_period": str(periods[0]),
                    "end_period": str(periods[-1]),
                    "start_period_mean": round(float(means[0]), 2),
                    "end_period_mean": round(float(means[-1]), 2),
                    "slope_per_period": round(hit["slope"], 3),
                    "total_trend_delta": round(hit["total_delta"], 2),
                    "pct_change_over_span": round(pct_change, 1),
                    "trend_r": round(trend_r, 3),
                    "p_value": round(effective_p, 5),
                    "p_value_adjusted": round(q_val, 5),
                    "change_point": cp_payload,
                    "series_points": series_points,
                    "description": (
                        f"Across {len(periods)} {gran} periods ({hit['sample_size']:,} rows), "
                        f"{num_col} changes by {hit['slope']:+.2f} per {gran} ({pct_change:+.1f}% end-to-end, "
                        f"r = {trend_r:.2f}, p = {effective_p:.4f}){cp_text}."
                    ),
                },
                "explanation": (
                    f"{num_col} exhibits a {slope_dir.replace('_', ' ')} trajectory across {gran}ly periods of "
                    f"{dt_col} ({pct_change:+.1f}% over the observed window){cp_text}."
                ),
                "caution": "Chronological trends or shifts may reflect external seasonality, pricing changes, or sampling mix rather than persistent trajectory.",
                "importance": "high" if (abs(trend_r) >= 0.75 or (has_cp and cp and abs(cp["shift_pct"]) >= 30.0)) else "medium",
                "discovery_score": round(score, 2),
            })
            cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 8. Outlier Drivers (Explaining Extreme >3x IQR Rows Deterministically)
    # -------------------------------------------------------------------------
    def _discover_outlier_drivers(
        self, df: pd.DataFrame, numeric_cols: list[str], categorical_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies features that distinguish >3x IQR extreme rows from normal rows."""
        candidates: list[dict[str, Any]] = []
        raw_driver_tests: list[dict[str, Any]] = []

        if len(df) < 30 or not numeric_cols:
            return candidates

        for target_col in numeric_cols:
            series = pd.to_numeric(df[target_col], errors="coerce").dropna()
            if len(series) < 30:
                continue

            q1 = float(series.quantile(0.25))
            q3 = float(series.quantile(0.75))
            iqr = q3 - q1
            if iqr <= 1e-6:
                continue

            lower_fence = q1 - 3.0 * iqr
            upper_fence = q3 + 3.0 * iqr
            numeric_all = pd.to_numeric(df[target_col], errors="coerce")
            outlier_mask = (numeric_all < lower_fence) | (numeric_all > upper_fence)
            non_outlier_mask = numeric_all.notna() & (~outlier_mask)

            outlier_count = int(outlier_mask.sum())
            non_outlier_count = int(non_outlier_mask.sum())
            total_valid = outlier_count + non_outlier_count
            if outlier_count < 5 or total_valid == 0 or (outlier_count / total_valid) > 0.15:
                continue

            # Test categorical drivers (concentration lift in outlier set)
            for cat_col in categorical_cols:
                if cat_col == target_col:
                    continue
                out_cats = df.loc[outlier_mask, cat_col].dropna()
                non_cats = df.loc[non_outlier_mask, cat_col].dropna()
                n_out = len(out_cats)
                n_non = len(non_cats)
                if n_out < 5 or n_non < 15:
                    continue

                out_counts = out_cats.value_counts()
                non_counts = non_cats.value_counts()
                for seg, cnt_out in out_counts.items():
                    if int(cnt_out) < 3:
                        continue
                    cnt_non = int(non_counts.get(seg, 0))
                    p_out = float(cnt_out) / n_out
                    p_non = float(cnt_non) / n_non
                    diff = p_out - p_non
                    enrichment = p_out / max(p_non, 1.0 / (n_non + 1))
                    if p_out < 0.25 or enrichment < 1.75 or diff < 0.15:
                        continue

                    p_pool = (float(cnt_out) + cnt_non) / (n_out + n_non)
                    se = math.sqrt(max(1e-12, p_pool * (1.0 - p_pool) * (1.0 / n_out + 1.0 / n_non)))
                    p_val = _normal_cdf_p_two_tailed(diff / se)
                    if p_val >= 0.01:
                        continue

                    raw_driver_tests.append({
                        "target_col": target_col,
                        "lower_fence": lower_fence,
                        "upper_fence": upper_fence,
                        "outlier_count": outlier_count,
                        "non_outlier_count": non_outlier_count,
                        "driver_col": cat_col,
                        "driver_kind": "categorical",
                        "driver_value": str(seg),
                        "outlier_val": round(p_out * 100.0, 1),
                        "non_outlier_val": round(p_non * 100.0, 1),
                        "effect_ratio": enrichment,
                        "p_value": p_val,
                        "strength_score": min(40.0, enrichment * 10.0) + min(20.0, diff * 30.0),
                    })

            # Test numeric drivers (Welch separation between outlier and non-outlier sets)
            for num_col in numeric_cols:
                if num_col == target_col:
                    continue
                pair_valid = df[[target_col, num_col]].dropna()
                if len(pair_valid) >= 20:
                    r_check = float(pair_valid[target_col].corr(pair_valid[num_col]))
                    if not math.isnan(r_check) and abs(r_check) >= 0.995:
                        continue

                out_vals = pd.to_numeric(df.loc[outlier_mask, num_col], errors="coerce").dropna().to_numpy(dtype=float)
                non_vals = pd.to_numeric(df.loc[non_outlier_mask, num_col], errors="coerce").dropna().to_numpy(dtype=float)
                if len(out_vals) < 5 or len(non_vals) < 15:
                    continue

                out_mean = float(np.mean(out_vals))
                non_mean = float(np.mean(non_vals))
                non_std = float(np.std(non_vals, ddof=1))
                out_var = float(np.var(out_vals, ddof=1))
                if non_std < 1e-6:
                    continue

                cohens_d = abs(out_mean - non_mean) / non_std
                se = math.sqrt(max(1e-12, out_var / len(out_vals) + (non_std ** 2) / len(non_vals)))
                p_val = _normal_cdf_p_two_tailed((out_mean - non_mean) / se)
                if cohens_d < 0.75 or p_val >= 0.01:
                    continue

                raw_driver_tests.append({
                    "target_col": target_col,
                    "lower_fence": lower_fence,
                    "upper_fence": upper_fence,
                    "outlier_count": outlier_count,
                    "non_outlier_count": non_outlier_count,
                    "driver_col": num_col,
                    "driver_kind": "numeric",
                    "driver_value": None,
                    "outlier_val": round(out_mean, 2),
                    "non_outlier_val": round(non_mean, 2),
                    "effect_ratio": cohens_d,
                    "p_value": p_val,
                    "strength_score": min(45.0, cohens_d * 18.0) + (10.0 if p_val < 0.001 else 0.0),
                })

        if not raw_driver_tests:
            return candidates

        q_vals = _bh_adjust([t["p_value"] for t in raw_driver_tests])
        by_target: dict[str, list[dict[str, Any]]] = {}
        for test, q_val in zip(raw_driver_tests, q_vals):
            if len(raw_driver_tests) >= 10 and q_val >= 0.05:
                continue
            test["p_value_adjusted"] = q_val
            by_target.setdefault(test["target_col"], []).append(test)

        cand_idx = 1
        for target_col, tests in by_target.items():
            tests.sort(key=lambda t: t["strength_score"], reverse=True)
            top = tests[0]
            secondary = []
            seen_sec = {top["driver_col"]}
            for t in tests[1:]:
                if t["driver_col"] in seen_sec:
                    continue
                seen_sec.add(t["driver_col"])
                secondary.append({
                    "column": t["driver_col"],
                    "kind": t["driver_kind"],
                    "focal_segment": t["driver_value"],
                    "outlier_value": t["outlier_val"],
                    "non_outlier_value": t["non_outlier_val"],
                    "effect_ratio": round(t["effect_ratio"], 2),
                    "p_value": round(t["p_value"], 5),
                })
                if len(secondary) >= 2:
                    break

            driver_col = top["driver_col"]
            if top["driver_kind"] == "categorical":
                title = f"Outlier Driver: {driver_col}='{top['driver_value']}' concentrates {target_col} extremes"
                comp_groups = [
                    {"group": f"Non-Outliers ({top['driver_value']})", "value": top["non_outlier_val"]},
                    {"group": f"Outliers ({top['driver_value']})", "value": top["outlier_val"]},
                ]
                desc = (
                    f"Among {top['outlier_count']:,} extreme (> 3× IQR) rows in {target_col}, "
                    f"{top['outlier_val']:.1f}% occur in {driver_col} = '{top['driver_value']}' "
                    f"versus {top['non_outlier_val']:.1f}% of the {top['non_outlier_count']:,} normal rows "
                    f"({top['effect_ratio']:.2f}× concentration, p = {top['p_value']:.4f})."
                )
            else:
                title = f"Outlier Driver: '{driver_col}' separates extreme {target_col} rows"
                comp_groups = [
                    {"group": f"Non-Outliers (mean {driver_col})", "value": top["non_outlier_val"]},
                    {"group": f"Outliers (mean {driver_col})", "value": top["outlier_val"]},
                ]
                desc = (
                    f"Across {top['outlier_count']:,} extreme (> 3× IQR) rows in {target_col}, "
                    f"{driver_col} averages {top['outlier_val']:.2f} compared to {top['non_outlier_val']:.2f} "
                    f"in {top['non_outlier_count']:,} normal rows (Cohen's d = {top['effect_ratio']:.2f}, p = {top['p_value']:.4f})."
                )

            candidates.append({
                "id": f"odrv_{cand_idx:03d}",
                "type": "outlier_drivers",
                "title": title,
                "columns": [target_col, driver_col],
                "metric": {
                    "target_column": target_col,
                    "driver_column": driver_col,
                    "driver_kind": top["driver_kind"],
                    "outlier_count": top["outlier_count"],
                    "non_outlier_count": top["non_outlier_count"],
                    "driver_value": top["driver_value"],
                    "outlier_share_pct": top["outlier_val"],
                    "non_outlier_share_pct": top["non_outlier_val"],
                    "effect_ratio": round(top["effect_ratio"], 2),
                    "p_value": round(top["p_value"], 5),
                    "p_value_adjusted": round(top["p_value_adjusted"], 5),
                },
                "evidence": {
                    "target_column": target_col,
                    "iqr_upper_fence": round(top["upper_fence"], 2),
                    "iqr_lower_fence": round(top["lower_fence"], 2),
                    "outlier_count": top["outlier_count"],
                    "non_outlier_count": top["non_outlier_count"],
                    "top_driver": {
                        "column": driver_col,
                        "kind": top["driver_kind"],
                        "focal_segment": top["driver_value"],
                        "outlier_value": top["outlier_val"],
                        "non_outlier_value": top["non_outlier_val"],
                        "effect_ratio": round(top["effect_ratio"], 2),
                        "p_value": round(top["p_value"], 5),
                    },
                    "secondary_drivers": secondary,
                    "comparison_groups": comp_groups,
                    "description": desc,
                },
                "explanation": f"Extreme > 3× IQR values in {target_col} are strongly associated with differences in {driver_col}.",
                "caution": "Association between extreme records and this feature does not prove causation; outliers may reflect shared operational edge cases.",
                "importance": "high" if top["strength_score"] >= 35.0 else "medium",
                "discovery_score": round(min(50.0, top["strength_score"]), 2),
            })
            cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 9. Simple Predictive Signal Discovery (Bivariate Power, NOT a Full Model)
    # -------------------------------------------------------------------------
    def _discover_predictive_signals(
        self, df: pd.DataFrame, numeric_cols: list[str], categorical_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies single predictors showing strong bivariate predictive power over target columns."""
        candidates: list[dict[str, Any]] = []
        raw_signals: list[dict[str, Any]] = []
        total_pairs_tested = 0

        # A. Numeric targets (explained by numeric R² or categorical ANOVA eta²)
        for target_col in numeric_cols:
            t_series = pd.to_numeric(df[target_col], errors="coerce").dropna()
            if len(t_series) < 20 or float(t_series.std(ddof=1)) < 1e-6 or t_series.nunique() <= 2:
                continue

            for pred_col in numeric_cols:
                if pred_col == target_col:
                    continue
                pair = df[[pred_col, target_col]].apply(pd.to_numeric, errors="coerce").dropna()
                n = len(pair)
                if n < 20 or float(pair[pred_col].var()) <= 1e-6 or float(pair[target_col].var()) <= 1e-6:
                    continue
                r = float(pair[pred_col].corr(pair[target_col]))
                if math.isnan(r) or math.isinf(r):
                    continue
                total_pairs_tested += 1
                abs_r = abs(r)
                r2 = abs_r ** 2
                if r2 < 0.20 or abs_r >= 0.995:
                    continue
                p_val = _calculate_pearson_p_value(r, n)
                if p_val >= 0.01:
                    continue

                raw_signals.append({
                    "target_col": target_col,
                    "target_kind": "numeric",
                    "predictor_col": pred_col,
                    "predictor_kind": "numeric",
                    "signal_metric": "r_squared",
                    "strength": r2,
                    "pearson_r": r,
                    "accuracy_lift_pct": None,
                    "sample_size": n,
                    "p_value": p_val,
                })

            for pred_col in categorical_cols:
                if pred_col == target_col:
                    continue
                sub = df[[pred_col, target_col]].dropna()
                sub[target_col] = pd.to_numeric(sub[target_col], errors="coerce")
                sub = sub.dropna()
                n = len(sub)
                if n < 20:
                    continue
                grouped = sub.groupby(pred_col, observed=True)[target_col]
                counts = grouped.count()
                valid = [g for g, c in counts.items() if c >= 3]
                if len(valid) < 2:
                    continue
                filtered = sub[sub[pred_col].isin(valid)]
                n_f = len(filtered)
                overall_mean = float(filtered[target_col].mean())
                ss_total = float(((filtered[target_col] - overall_mean) ** 2).sum())
                if ss_total <= 1e-12:
                    continue
                total_pairs_tested += 1
                g_means = filtered.groupby(pred_col, observed=True)[target_col].mean()
                g_counts = filtered.groupby(pred_col, observed=True)[target_col].count()
                ss_between = float(sum(g_counts.loc[g] * ((g_means.loc[g] - overall_mean) ** 2) for g in g_means.index))
                eta_sq = max(0.0, min(1.0, ss_between / ss_total))
                if eta_sq < 0.20:
                    continue

                k_grp = len(g_means)
                ss_within = max(1e-12, ss_total - ss_between)
                f_stat = (ss_between / max(1, k_grp - 1)) / (ss_within / max(1, n_f - k_grp))
                # Wilson-Hilferty / normal z check on F
                if f_stat < 5.0:
                    continue
                z_approx = math.sqrt(max(0.0, f_stat))
                p_val = _normal_cdf_p_two_tailed(z_approx)
                if p_val >= 0.01:
                    continue

                raw_signals.append({
                    "target_col": target_col,
                    "target_kind": "numeric",
                    "predictor_col": pred_col,
                    "predictor_kind": "categorical",
                    "signal_metric": "eta_squared",
                    "strength": eta_sq,
                    "pearson_r": None,
                    "accuracy_lift_pct": None,
                    "sample_size": n_f,
                    "p_value": p_val,
                })

        # B. Low-cardinality categorical targets (predictable via categorical Cramér's V or numeric separation)
        for target_col in categorical_cols:
            t_nonnull = df[target_col].dropna()
            vc = t_nonnull.value_counts()
            if len(t_nonnull) < 25 or not (2 <= len(vc) <= 6) or int(vc.min()) < 5:
                continue
            baseline_acc = float(vc.iloc[0]) / len(t_nonnull)
            if baseline_acc > 0.90:
                continue

            for pred_col in categorical_cols:
                if pred_col == target_col:
                    continue
                sub = df[[pred_col, target_col]].dropna()
                n = len(sub)
                if n < 25:
                    continue
                ct = pd.crosstab(sub[pred_col], sub[target_col])
                if ct.shape[0] < 2 or ct.shape[1] < 2 or ct.shape[0] > 20:
                    continue
                total_pairs_tested += 1
                obs = ct.to_numpy(dtype=float)
                row_sums = obs.sum(axis=1, keepdims=True)
                col_sums = obs.sum(axis=0, keepdims=True)
                exp = (row_sums @ col_sums) / n
                if (exp <= 0).any():
                    continue
                chi2 = float(np.sum(((obs - exp) ** 2) / exp))
                min_dim = min(ct.shape[0] - 1, ct.shape[1] - 1)
                v_sq = min(1.0, chi2 / (n * max(1, min_dim)))
                rule_acc = float(obs.max(axis=1).sum()) / n
                base_sub = float(obs.sum(axis=0).max()) / n
                lift_pct = (rule_acc - base_sub) * 100.0
                if v_sq < 0.15 or lift_pct < 5.0:
                    continue
                df_chi = max(1, (ct.shape[0] - 1) * (ct.shape[1] - 1))
                z_chi = math.sqrt(2.0 * chi2) - math.sqrt(max(0.0, 2.0 * df_chi - 1.0))
                p_val = _normal_cdf_p_two_tailed(z_chi) if z_chi > 0 else 1.0
                if p_val >= 0.01:
                    continue

                raw_signals.append({
                    "target_col": target_col,
                    "target_kind": "categorical",
                    "predictor_col": pred_col,
                    "predictor_kind": "categorical",
                    "signal_metric": "cramers_v_squared",
                    "strength": v_sq,
                    "pearson_r": None,
                    "accuracy_lift_pct": round(lift_pct, 1),
                    "baseline_acc_pct": round(base_sub * 100.0, 1),
                    "rule_acc_pct": round(rule_acc * 100.0, 1),
                    "sample_size": n,
                    "p_value": p_val,
                })

        if not raw_signals:
            return candidates

        q_vals = _bh_adjust([s["p_value"] for s in raw_signals], total_tests=total_pairs_tested)
        valid_signals: list[dict[str, Any]] = []
        for sig, q_val in zip(raw_signals, q_vals):
            if total_pairs_tested >= 10 and q_val >= 0.05:
                continue
            sig["p_value_adjusted"] = q_val
            valid_signals.append(sig)

        if not valid_signals:
            return candidates

        # Group by target column, avoiding symmetric A->B / B->A duplicate pairs
        valid_signals.sort(key=lambda s: s["strength"], reverse=True)
        seen_unordered: set[frozenset] = set()
        by_target: dict[str, list[dict[str, Any]]] = {}
        for sig in valid_signals:
            pair_key = frozenset((sig["target_col"], sig["predictor_col"]))
            if pair_key in seen_unordered:
                continue
            seen_unordered.add(pair_key)
            by_target.setdefault(sig["target_col"], []).append(sig)

        cand_idx = 1
        for target_col, preds in list(by_target.items())[:5]:
            top = preds[0]
            pred_col = top["predictor_col"]
            strength = top["strength"]
            metric_name = top["signal_metric"]
            pct_var = round(strength * 100.0, 1)

            top_predictors = [
                {
                    "column": p["predictor_col"],
                    "kind": p["predictor_kind"],
                    "metric": p["signal_metric"],
                    "strength": round(p["strength"], 4),
                    "p_value": round(p["p_value"], 5),
                }
                for p in preds[:3]
            ]

            score = min(42.0, strength * 42.0) + (8.0 if top["p_value"] < 0.001 else 0.0)
            if metric_name == "cramers_v_squared":
                desc = (
                    f"Across {top['sample_size']:,} rows, {pred_col} alone separates classes of '{target_col}' "
                    f"(Cramér's V² = {strength:.3f}, simple accuracy lift +{top['accuracy_lift_pct']:.1f} pp over "
                    f"{top['baseline_acc_pct']:.1f}% majority baseline, p = {top['p_value']:.4f}). "
                    "Note: this is a single-variable signal, not a full trained model."
                )
            elif metric_name == "eta_squared":
                desc = (
                    f"Across {top['sample_size']:,} rows, categorical feature '{pred_col}' alone accounts for "
                    f"{pct_var:.1f}% of variance in '{target_col}' (ANOVA eta² = {strength:.3f}, p = {top['p_value']:.4f}). "
                    "Note: this is a single-variable signal, not a full trained model."
                )
            else:
                desc = (
                    f"Across {top['sample_size']:,} rows, '{pred_col}' alone accounts for "
                    f"{pct_var:.1f}% of linear variance in '{target_col}' (R² = {strength:.3f}, "
                    f"r = {top['pearson_r']:.2f}, p = {top['p_value']:.4f}). "
                    "Note: this is a single-variable signal, not a full trained model."
                )

            candidates.append({
                "id": f"pred_{cand_idx:03d}",
                "type": "predictive_signal",
                "title": f"Simple Predictive Signal: '{pred_col}' predicts '{target_col}' ({metric_name} = {strength:.2f})",
                "columns": [target_col, pred_col],
                "metric": {
                    "target_column": target_col,
                    "target_kind": top["target_kind"],
                    "predictor_column": pred_col,
                    "predictor_kind": top["predictor_kind"],
                    "signal_metric": metric_name,
                    "signal_strength": round(strength, 4),
                    "accuracy_lift_pct": top["accuracy_lift_pct"],
                    "p_value": round(top["p_value"], 5),
                    "p_value_adjusted": round(top["p_value_adjusted"], 5),
                    "is_simple_signal_only": True,
                },
                "evidence": {
                    "target_column": target_col,
                    "target_kind": top["target_kind"],
                    "predictor_column": pred_col,
                    "predictor_kind": top["predictor_kind"],
                    "sample_size": top["sample_size"],
                    "signal_metric": metric_name,
                    "variance_explained_pct": pct_var,
                    "pearson_r": round(top["pearson_r"], 4) if top["pearson_r"] is not None else None,
                    "p_value": round(top["p_value"], 5),
                    "p_value_adjusted": round(top["p_value_adjusted"], 5),
                    "is_simple_bivariate_signal": True,
                    "top_predictors": top_predictors,
                    "description": desc,
                },
                "explanation": (
                    f"'{pred_col}' carries a strong standalone signal for predicting '{target_col}' "
                    f"({pct_var:.1f}% {metric_name} strength), though multivariable validation is still needed."
                ),
                "caution": "Simple bivariate predictive signal only—not a cross-validated multivariable model; check for target leakage or confounders before forecasting.",
                "importance": "high" if strength >= 0.40 else "medium",
                "discovery_score": round(score, 2),
            })
            cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # Deterministic Candidate Ranking & Redundancy Filter
    # -------------------------------------------------------------------------
    def _rank_candidates(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Ranks candidate findings deterministically using discovery score and category diversity interleaving."""
        if not candidates:
            return []

        # Sort initially by raw discovery score descending
        sorted_cand = sorted(candidates, key=lambda c: c.get("discovery_score", 0.0), reverse=True)

        # Apply redundancy penalty if exact same column pair already included
        seen_pairs: set[frozenset] = set()
        adjusted: list[dict[str, Any]] = []
        for item in sorted_cand:
            cols = item.get("columns", [])
            pair_key = frozenset(cols[:2]) if len(cols) >= 2 else frozenset(cols)
            score = item.get("discovery_score", 0.0)
            if pair_key in seen_pairs:
                score *= 0.65
            item["discovery_score"] = round(score, 2)
            seen_pairs.add(pair_key)
            adjusted.append(item)

        # Group by category type
        by_type: dict[str, list[dict[str, Any]]] = {}
        for item in adjusted:
            t = item.get("type", "other")
            by_type.setdefault(t, []).append(item)

        # Sort each type's candidates by score and compute cross-type normalized rank scores
        norm_scores: dict[str, float] = {}
        for t, items in by_type.items():
            items.sort(key=lambda c: c.get("discovery_score", 0.0), reverse=True)
            scores = [float(c.get("discovery_score", 0.0)) for c in items]
            if len(scores) >= 2:
                mean_s = float(np.mean(scores))
                std_s = float(np.std(scores, ddof=0))
            else:
                mean_s = 0.0
                std_s = 0.0

            for c in items:
                raw_s = float(c.get("discovery_score", 0.0))
                bias = self.feedback_store.get_bias(c.get("type", ""), c.get("columns", []))
                if std_s > 1e-6:
                    z_clamped = max(-2.0, min(2.0, (raw_s - mean_s) / std_s))
                    base_norm = 0.85 * raw_s + 0.15 * (50.0 + 15.0 * z_clamped)
                else:
                    base_norm = raw_s
                norm_scores[c["id"]] = round(base_norm + bias, 4)

        # Interleave across discovery types in priority order
        priority_order = [
            "correlation",
            "data_quality",
            "group_difference",
            "time_pattern",
            "interaction",
            "category_numeric",
            "trend_change",
            "outlier_drivers",
            "predictive_signal",
        ]

        ranked: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Pass 1: Guarantee at least one top candidate per finding type that has candidates
        for cat_type in priority_order:
            cat_list = by_type.get(cat_type, [])
            if cat_list:
                cand = cat_list[0]
                if cand["id"] not in seen_ids:
                    label = cat_type.replace("_", " ")
                    suffix = "" if label.endswith("signal") else " signal"
                    cand["rank_reason"] = f"Top {label}{suffix} (guaranteed category diversity)"
                    ranked.append(cand)
                    seen_ids.add(cand["id"])

        # Pass 2: Fill remainder ordered by cross-type normalized rank score
        adjusted.sort(
            key=lambda c: (norm_scores.get(c["id"], 0.0), c.get("discovery_score", 0.0)),
            reverse=True,
        )
        for item in adjusted:
            if item["id"] not in seen_ids:
                item["rank_reason"] = (
                    f"Ranked by cross-type normalized score ({norm_scores.get(item['id'], 0.0):.1f})"
                )
                ranked.append(item)
                seen_ids.add(item["id"])

        return ranked


    # -------------------------------------------------------------------------
    # LLM Ranking & Explanation Synthesis Layer
    # -------------------------------------------------------------------------
    def _build_deterministic_executive_summary(
        self,
        filename: str,
        total_rows: int,
        total_cols: int,
        candidates_examined: int,
        findings: list[DiscoveryFinding],
    ) -> str:
        """Builds a concise fallback executive summary strictly from verified findings."""
        if not findings:
            return (
                f"DataPilot scanned {total_rows:,} rows across {total_cols} columns in '{filename}', "
                f"evaluating {candidates_examined} candidate signals without detecting patterns exceeding threshold."
            )
        types_present = sorted({f.type.replace("_", " ") for f in findings})
        lead = findings[0]
        dq_count = sum(1 for f in findings if f.type == "data_quality")
        dq_note = (
            f" Data-quality audits also flagged {dq_count} validity consideration(s) to review before modeling."
            if dq_count
            else ""
        )
        return (
            f"DataPilot evaluated {candidates_examined} statistical candidates across {total_rows:,} rows and "
            f"{total_cols} columns in '{filename}', surfacing {len(findings)} findings spanning "
            f"{', '.join(types_present)}. The top signal is '{lead.title}', supported by deterministic Python evidence.{dq_note}"
        )

    def _synthesize_with_llm(
        self,
        filename: str,
        top_candidates: list[dict[str, Any]],
        max_findings: int,
        total_rows: int,
        total_cols: int,
    ) -> list[DiscoveryFinding]:
        findings, _ = self._synthesize_with_llm_and_summary(
            filename=filename,
            top_candidates=top_candidates,
            max_findings=max_findings,
            total_rows=total_rows,
            total_cols=total_cols,
            candidates_examined=len(top_candidates),
        )
        return findings

    def _synthesize_with_llm_and_summary(
        self,
        filename: str,
        top_candidates: list[dict[str, Any]],
        max_findings: int,
        total_rows: int,
        total_cols: int,
        candidates_examined: int,
    ) -> tuple[list[DiscoveryFinding], str]:
        """Sends deterministically ranked candidates to LLM to select, rank, and explain findings.

        Validates all candidate IDs and backfills any shortfall from the deterministic ranking
        so the LLM never shrinks the requested findings list.
        """
        if not top_candidates or max_findings <= 0:
            return [], self._build_deterministic_executive_summary(
                filename, total_rows, total_cols, candidates_examined, []
            )

        requested_count = min(max_findings, len(top_candidates))
        candidate_map = {c["id"]: c for c in top_candidates}

        # Prepare payload for LLM prompt
        prompt_candidates = []
        for c in top_candidates:
            prompt_candidates.append({
                "candidate_id": c["id"],
                "type": c["type"],
                "columns": c["columns"],
                "metric": c["metric"],
                "calculated_evidence": c["evidence"].get("description") or c["explanation"],
            })

        system_instruction = (
            "You are DataPilot's Discovery Reasoning Layer.\n"
            "You receive pre-calculated statistical candidates. Your only jobs are: (1) select, (2) rank, (3) rewrite titles/explanations/cautions, (4) write a 2-sentence executive_summary.\n\n"
            "STRICT RULES (never break):\n"
            "1. Output valid JSON ONLY. No markdown, no commentary, no code fences.\n"
            "2. Use ONLY candidate_id values from the provided list. Never invent IDs.\n"
            "3. Never invent, recalculate, or change any numbers. Python is the single source of truth.\n"
            "4. Never claim causation. Allowed language: 'is associated with', 'moves together with', "
            "'differs across', 'shows higher/lower', 'exhibits a pattern'.\n"
            "5. Return EXACTLY the requested number of findings when enough valid candidates exist. "
            "Only return fewer if there are genuinely fewer high-quality candidates than requested.\n"
            "6. Prefer diversity across types. When quality is similar, include different types "
            "(correlation, group_difference, category_numeric, time_pattern, trend_change, "
            "interaction, data_quality, outlier_drivers, predictive_signal) "
            "rather than many of the same type.\n"
            "7. For predictive_signal findings, always state explicitly that it is a simple single-feature "
            "signal, not a full multivariable predictive model.\n\n"
            "SELECTION PRIORITY (highest -> lowest):\n"
            "A. Large, statistically clear effects that a domain user would act on "
            "(strong correlations, large % group differences, high relative spread, clear time peaks/troughs).\n"
            "B. Data-quality issues that threaten analysis validity "
            "(high missingness, exact/near-duplicate columns, mixed types, constant columns, extreme outliers). "
            "Do NOT drop a data_quality extreme-outlier finding just because an outlier_drivers finding exists for the same column.\n"
            "C. Non-obvious structure (interactions, category x numeric divergence) even if scores are moderate.\n"
            "D. Avoid near-duplicates: do not pick two findings that use the exact same column pair "
            "unless they measure genuinely different phenomena.\n\n"
            "WRITING RULES:\n"
            "- executive_summary: 2-3 sentences summarizing the main takeaways and key data-quality caveats without inventing stats.\n"
            "- title: short, specific, human-readable (name the columns and the direction/effect).\n"
            "- explanation: 1-2 sentences. State what the numbers show in plain language. No jargon overload.\n"
            "- caution: 1 sentence. Name the main risk (causation, selection bias, small groups, seasonality, redundancy).\n"
            "- importance: only 'high', 'medium', or 'low'.\n\n"
            "OUTPUT FORMAT (exact):\n"
            "{\n"
            '  "executive_summary": "Two-sentence overview of the main relationships and data quality issues.",\n'
            '  "selected_findings": [\n'
            "    {\n"
            '      "candidate_id": "corr_001",\n'
            '      "title": "Strong positive link between customer_age and purchase_amount",\n'
            '      "importance": "high",\n'
            '      "explanation": "Across the paired records, higher customer_age is associated with higher purchase_amount.",\n'
            '      "caution": "Association does not mean age causes higher spending; other factors may drive both."\n'
            "    }\n"
            "  ]\n"
            "}"
        )

        user_prompt = (
            f"Dataset: '{filename}' ({total_rows:,} rows x {total_cols} columns)\n"
            f"Target: return EXACTLY {requested_count} findings (or fewer only if fewer strong candidates exist).\n\n"
            "Candidates (already ranked deterministically; you may re-order for insight + diversity):\n"
            f"{json.dumps(prompt_candidates, indent=2)}\n\n"
            "Instructions for this run:\n"
            f"- Select exactly {requested_count} candidate_ids when possible.\n"
            "- Cover as many different types as quality allows.\n"
            "- Prefer actionable or validity-threatening findings over weak / redundant ones.\n"
            "- Rewrite title, explanation, and caution for clarity; keep numbers unchanged.\n"
        )

        llm_findings: list[DiscoveryFinding] = []
        llm_summary: Optional[str] = None
        try:
            raw_text = self.agent_service.provider.generate_text(
                prompt=user_prompt,
                system_instruction=system_instruction,
            )
            llm_findings, llm_summary = self._parse_llm_payload(raw_text, candidate_map, requested_count)
        except Exception:
            llm_findings = []
            llm_summary = None

        # Backfill any shortfall from deterministic ranking so the list never shrinks below requested_count
        llm_count = len(llm_findings)
        if llm_count < requested_count:
            used_ids = {f.id for f in llm_findings}
            missing_candidates = [c for c in top_candidates if c["id"] not in used_ids]
            needed = requested_count - llm_count
            backfilled = self._deterministic_fallback_findings(missing_candidates[:needed])
            if llm_count > 0:
                for bf in backfilled:
                    bf.rank_reason = f"Deterministic back-fill after LLM returned {llm_count} of {requested_count}"
            llm_findings.extend(backfilled)

        final_findings = llm_findings[:requested_count]
        exec_summary = (
            llm_summary.strip()
            if isinstance(llm_summary, str) and len(llm_summary.strip()) > 20
            else self._build_deterministic_executive_summary(
                filename, total_rows, total_cols, candidates_examined, final_findings
            )
        )
        return final_findings, exec_summary

    def _parse_and_validate_llm_response(
        self, raw_text: str, candidate_map: dict[str, dict[str, Any]], max_findings: int
    ) -> list[DiscoveryFinding]:
        findings, _ = self._parse_llm_payload(raw_text, candidate_map, max_findings)
        return findings

    def _parse_llm_payload(
        self, raw_text: str, candidate_map: dict[str, dict[str, Any]], max_findings: int
    ) -> tuple[list[DiscoveryFinding], Optional[str]]:
        """Parses LLM JSON and validates candidate IDs against candidate_map."""
        if not raw_text or not raw_text.strip():
            return [], None

        # Clean potential markdown fences ```json ... ```
        cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text.strip())
        cleaned = re.sub(r"\s*```$", "", cleaned)

        try:
            data = json.loads(cleaned)
        except Exception:
            # Attempt to extract JSON substring
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group(0))
                except Exception:
                    return [], None
            else:
                return [], None

        exec_summary = data.get("executive_summary")
        if not isinstance(exec_summary, str):
            exec_summary = None

        selected = data.get("selected_findings", [])
        if not isinstance(selected, list):
            return [], exec_summary

        validated: list[DiscoveryFinding] = []
        seen_ids = set()

        for item in selected:
            if not isinstance(item, dict):
                continue
            cand_id = item.get("candidate_id")
            # Strict candidate-ID validation: MUST exist in candidate_map
            if not cand_id or cand_id not in candidate_map or cand_id in seen_ids:
                continue

            orig = candidate_map[cand_id]
            seen_ids.add(cand_id)

            title = item.get("title") or orig["title"]
            importance = str(item.get("importance", orig["importance"])).lower()
            if importance not in ("high", "medium", "low"):
                importance = orig["importance"]
            explanation = item.get("explanation") or orig["explanation"]
            caution = item.get("caution") or orig.get("caution")

            viz_data = orig.get("visualization")
            viz_obj = VisualizationSpec(**viz_data) if viz_data else None

            validated.append(
                DiscoveryFinding(
                    id=cand_id,
                    type=orig["type"],
                    title=title,
                    columns=orig["columns"],
                    metric=orig["metric"],
                    evidence=orig["evidence"],
                    visualization=viz_obj,
                    explanation=explanation,
                    caution=caution,
                    importance=importance,
                    discovery_score=orig.get("discovery_score", 0.0),
                    rank_reason=orig.get("rank_reason"),
                )
            )

            if len(validated) >= max_findings:
                break

        return validated, exec_summary

    def _deterministic_fallback_findings(self, top_candidates: list[dict[str, Any]]) -> list[DiscoveryFinding]:
        """Generates deterministic validated findings directly from calculated statistical evidence."""
        findings = []
        for c in top_candidates:
            viz_data = c.get("visualization")
            viz_obj = VisualizationSpec(**viz_data) if viz_data else None
            findings.append(
                DiscoveryFinding(
                    id=c["id"],
                    type=c["type"],
                    title=c["title"],
                    columns=c["columns"],
                    metric=c["metric"],
                    evidence=c["evidence"],
                    visualization=viz_obj,
                    explanation=c["explanation"],
                    caution=c.get("caution"),
                    importance=c.get("importance", "medium"),
                    discovery_score=c.get("discovery_score", 0.0),
                    rank_reason=c.get("rank_reason"),
                )
            )
        return findings

    # -------------------------------------------------------------------------
    # Visualization Specification Builder
    # -------------------------------------------------------------------------
    def _build_scatter_spec(
        self, df: pd.DataFrame, col_x: str, col_y: str, title: Optional[str] = None
    ) -> Optional[dict[str, Any]]:
        """Builds a bounded deterministic scatter specification for two numeric columns."""
        if col_x not in df.columns or col_y not in df.columns:
            return None

        paired = df[[col_x, col_y]].dropna()
        n = len(paired)
        if n < 2:
            return None

        if n > 500:
            indices = np.linspace(0, n - 1, 400).astype(int)
            sampled = paired.iloc[indices]
        else:
            sampled = paired

        chart_data = []
        for _, row in sampled.iterrows():
            val_x = row[col_x]
            val_y = row[col_y]
            chart_data.append({
                col_x: round(float(val_x), 4) if isinstance(val_x, (float, np.floating)) else int(val_x),
                col_y: round(float(val_y), 4) if isinstance(val_y, (float, np.floating)) else int(val_y),
            })

        return {
            "chart_type": "scatter",
            "title": title or f"{col_x.replace('_', ' ').title()} vs {col_y.replace('_', ' ').title()}",
            "x_label": col_x.replace("_", " ").title(),
            "y_label": col_y.replace("_", " ").title(),
            "x_key": col_x,
            "y_key": col_y,
            "data": chart_data,
        }

    def _build_visualization(self, df: pd.DataFrame, candidate: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Constructs bounded, deterministic visualization specification based on discovery category."""
        c_type = candidate.get("type")
        cols = candidate.get("columns", [])

        try:
            # 1. Numeric Correlation -> Scatter Plot
            if c_type == "correlation" and len(cols) >= 2:
                return self._build_scatter_spec(df, cols[0], cols[1])

            # 2. Group Difference -> Bar Chart
            elif c_type == "group_difference" and len(cols) >= 2:
                grp_col, metric_col = cols[0], cols[1]
                if grp_col not in df.columns or metric_col not in df.columns:
                    return None

                sub_df = df[[grp_col, metric_col]].dropna()
                if len(sub_df) == 0:
                    return None

                grouped_means = sub_df.groupby(grp_col, observed=True)[metric_col].mean()
                if len(grouped_means) < 2:
                    return None

                # Keep up to 10 categories, ensuring the focal group from the finding is preserved
                focal_group = candidate.get("metric", {}).get("group")
                if len(grouped_means) > 10:
                    top_groups = list(sub_df[grp_col].value_counts().head(10).index)
                    if focal_group and focal_group not in top_groups and focal_group in grouped_means.index:
                        top_groups[-1] = focal_group
                    grouped_means = grouped_means.loc[[g for g in top_groups if g in grouped_means.index]]

                chart_data = []
                for grp_val, mean_val in grouped_means.items():
                    chart_data.append({
                        grp_col: str(grp_val),
                        metric_col: round(float(mean_val), 2),
                    })

                title = f"Average {metric_col.replace('_', ' ').title()} by {grp_col.replace('_', ' ').title()}"
                return {
                    "chart_type": "bar",
                    "title": title,
                    "x_label": grp_col.replace("_", " ").title(),
                    "y_label": f"Average {metric_col.replace('_', ' ').title()}",
                    "x_key": grp_col,
                    "y_key": metric_col,
                    "data": chart_data,
                }

            # 3. Category x Numeric -> Bar Chart
            elif c_type == "category_numeric" and len(cols) >= 2:
                cat_col, num_col = cols[0], cols[1]
                if cat_col not in df.columns or num_col not in df.columns:
                    return None

                sub_df = df[[cat_col, num_col]].dropna()
                if len(sub_df) == 0:
                    return None

                grouped_means = sub_df.groupby(cat_col, observed=True)[num_col].mean()
                if len(grouped_means) < 2:
                    return None

                if len(grouped_means) > 10:
                    top_cats = list(sub_df[cat_col].value_counts().head(10).index)
                    grouped_means = grouped_means.loc[[c for c in top_cats if c in grouped_means.index]]

                chart_data = []
                for cat_val, mean_val in grouped_means.items():
                    chart_data.append({
                        cat_col: str(cat_val),
                        num_col: round(float(mean_val), 2),
                    })

                title = f"Average {num_col.replace('_', ' ').title()} by {cat_col.replace('_', ' ').title()}"
                return {
                    "chart_type": "bar",
                    "title": title,
                    "x_label": cat_col.replace("_", " ").title(),
                    "y_label": f"Average {num_col.replace('_', ' ').title()}",
                    "x_key": cat_col,
                    "y_key": num_col,
                    "data": chart_data,
                }

            # 4. Time Pattern -> Line Chart
            elif c_type == "time_pattern" and len(cols) >= 2:
                dt_col, num_col = cols[0], cols[1]
                temp_unit = candidate.get("metric", {}).get("temporal_unit", "time")

                segment_means = candidate.get("evidence", {}).get("segment_means")
                if not segment_means:
                    parsed = pd.to_datetime(df[dt_col], errors="coerce")
                    valid_mask = parsed.notna() & df[num_col].notna()
                    if valid_mask.sum() < 5:
                        return None

                    if temp_unit == "hour":
                        segs = parsed[valid_mask].dt.hour
                    elif temp_unit == "day_of_week":
                        segs = parsed[valid_mask].dt.day_name()
                    elif temp_unit == "month":
                        segs = parsed[valid_mask].dt.month_name()
                    else:
                        segs = parsed[valid_mask].dt.date.astype(str)

                    eval_df = pd.DataFrame({"seg": segs, "val": df.loc[valid_mask, num_col]})
                    segment_means = {str(k): round(float(v), 2) for k, v in eval_df.groupby("seg", observed=True)["val"].mean().items()}

                # Chronological sorting of segments
                sorted_segments = list(segment_means.keys())
                if temp_unit == "hour":
                    try:
                        sorted_segments = sorted(sorted_segments, key=lambda x: int(x))
                    except Exception:
                        sorted_segments = sorted(sorted_segments)
                elif temp_unit == "day_of_week":
                    days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                    day_rank = {d.lower(): i for i, d in enumerate(days_order)}
                    sorted_segments = sorted(sorted_segments, key=lambda x: day_rank.get(str(x).lower(), 99))
                elif temp_unit == "month":
                    month_order = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
                    month_rank = {m.lower(): i for i, m in enumerate(month_order)}
                    sorted_segments = sorted(sorted_segments, key=lambda x: month_rank.get(str(x).lower(), 99))
                else:
                    sorted_segments = sorted(sorted_segments)

                chart_data = []
                for seg in sorted_segments:
                    val = segment_means.get(seg)
                    if val is not None:
                        chart_data.append({
                            temp_unit: str(seg),
                            num_col: round(float(val), 2),
                        })

                if len(chart_data) < 2:
                    return None

                title = f"Average {num_col.replace('_', ' ').title()} by {temp_unit.replace('_', ' ').title()}"
                return {
                    "chart_type": "line",
                    "title": title,
                    "x_label": temp_unit.replace("_", " ").title(),
                    "y_label": f"Average {num_col.replace('_', ' ').title()}",
                    "x_key": temp_unit,
                    "y_key": num_col,
                    "data": chart_data,
                }

            # 5. Possible Interaction -> Bar Chart
            elif c_type == "interaction" and len(cols) >= 3:
                c1, c2, num_col = cols[0], cols[1], cols[2]
                cells = candidate.get("evidence", {}).get("cells", {})
                if not cells:
                    return None

                chart_data = []
                for cell_combo, cell_stats in list(cells.items())[:8]:
                    chart_data.append({
                        "combination": cell_combo,
                        num_col: cell_stats.get("actual_mean", 0.0),
                    })

                if len(chart_data) < 2:
                    return None

                title = f"Average {num_col.replace('_', ' ').title()} across {c1} & {c2}"
                return {
                    "chart_type": "bar",
                    "title": title,
                    "x_label": f"{c1} + {c2}",
                    "y_label": f"Average {num_col.replace('_', ' ').title()}",
                    "x_key": "combination",
                    "y_key": num_col,
                    "data": chart_data,
                }

            # 6. Data Quality -> No chart (return None)
            elif c_type == "data_quality":
                return None

            # 7. Trend & Change Point -> Line Chart over Chronological Periods
            elif c_type == "trend_change" and len(cols) >= 2:
                dt_col, num_col = cols[0], cols[1]
                series_points = candidate.get("evidence", {}).get("series_points", [])
                if len(series_points) < 2:
                    return None
                chart_data = [
                    {"period": str(pt["period"]), num_col: round(float(pt["mean"]), 2)}
                    for pt in series_points
                ]
                return {
                    "chart_type": "line",
                    "title": f"{num_col.replace('_', ' ').title()} Trend across {dt_col.replace('_', ' ').title()}",
                    "x_label": "Period",
                    "y_label": f"Average {num_col.replace('_', ' ').title()}",
                    "x_key": "period",
                    "y_key": num_col,
                    "data": chart_data,
                }

            # 8. Outlier Drivers -> Bar Chart comparing Outlier vs Non-Outlier Sets
            elif c_type == "outlier_drivers" and len(cols) >= 2:
                target_col, driver_col = cols[0], cols[1]
                driver_kind = candidate.get("metric", {}).get("driver_kind", "categorical")
                comp_groups = candidate.get("evidence", {}).get("comparison_groups", [])
                if len(comp_groups) < 2:
                    return None
                y_key = "driver_share_pct" if driver_kind == "categorical" else driver_col
                y_label = (
                    f"{driver_col.replace('_', ' ').title()} Share (%)"
                    if driver_kind == "categorical"
                    else f"Mean {driver_col.replace('_', ' ').title()}"
                )
                chart_data = [
                    {"segment": str(g["group"]), y_key: round(float(g["value"]), 2)}
                    for g in comp_groups
                ]
                return {
                    "chart_type": "bar",
                    "title": f"{driver_col.replace('_', ' ').title()} in Outliers vs Normal {target_col.replace('_', ' ').title()}",
                    "x_label": "Row Group",
                    "y_label": y_label,
                    "x_key": "segment",
                    "y_key": y_key,
                    "data": chart_data,
                }

            # 9. Simple Predictive Signal -> Scatter (num->num) or Bar (cat->num / cat->cat)
            elif c_type == "predictive_signal" and len(cols) >= 2:
                target_col, pred_col = cols[0], cols[1]
                metric = candidate.get("metric", {})
                t_kind = metric.get("target_kind", "numeric")
                p_kind = metric.get("predictor_kind", "numeric")
                if target_col not in df.columns or pred_col not in df.columns:
                    return None

                if t_kind == "numeric" and p_kind == "numeric":
                    return self._build_scatter_spec(
                        df,
                        pred_col,
                        target_col,
                        title=f"Predictive Signal: {pred_col.replace('_', ' ').title()} -> {target_col.replace('_', ' ').title()}",
                    )
                if t_kind == "numeric" and p_kind == "categorical":
                    sub_df = df[[pred_col, target_col]].dropna()
                    grouped = sub_df.groupby(pred_col, observed=True)[target_col].mean()
                    if len(grouped) < 2:
                        return None
                    if len(grouped) > 10:
                        top_cats = list(sub_df[pred_col].value_counts().head(10).index)
                        grouped = grouped.loc[[c for c in top_cats if c in grouped.index]]
                    chart_data = [{pred_col: str(k), target_col: round(float(v), 2)} for k, v in grouped.items()]
                    return {
                        "chart_type": "bar",
                        "title": f"Predicted Mean {target_col.replace('_', ' ').title()} by {pred_col.replace('_', ' ').title()}",
                        "x_label": pred_col.replace("_", " ").title(),
                        "y_label": f"Average {target_col.replace('_', ' ').title()}",
                        "x_key": pred_col,
                        "y_key": target_col,
                        "data": chart_data,
                    }
                if t_kind == "categorical" and p_kind == "categorical":
                    sub_df = df[[pred_col, target_col]].dropna()
                    vc = sub_df[target_col].value_counts()
                    if vc.empty:
                        return None
                    focal_class = vc.index[0]
                    rates = (
                        sub_df.assign(_hit=(sub_df[target_col] == focal_class).astype(float) * 100.0)
                        .groupby(pred_col, observed=True)["_hit"]
                        .mean()
                    )
                    if len(rates) < 2:
                        return None
                    if len(rates) > 10:
                        top_cats = list(sub_df[pred_col].value_counts().head(10).index)
                        rates = rates.loc[[c for c in top_cats if c in rates.index]]
                    y_key = "target_rate_pct"
                    chart_data = [{pred_col: str(k), y_key: round(float(v), 1)} for k, v in rates.items()]
                    return {
                        "chart_type": "bar",
                        "title": f"Rate of '{focal_class}' in {target_col} by {pred_col}",
                        "x_label": pred_col.replace("_", " ").title(),
                        "y_label": f"'{focal_class}' Rate (%)",
                        "x_key": pred_col,
                        "y_key": y_key,
                        "data": chart_data,
                    }
                return None

            return None
        except Exception:
            return None


discovery_engine = DiscoveryEngine()
