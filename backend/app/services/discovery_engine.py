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


def _calculate_pearson_p_value(r: float, n: int) -> float:
    """Calculates approximate two-tailed p-value for Pearson r using Fisher z-transform."""
    if n < 4 or abs(r) >= 1.0:
        return 0.0 if abs(r) >= 1.0 else 1.0
    try:
        # Fisher transformation: z = 0.5 * ln((1+r)/(1-r))
        z = 0.5 * math.log((1.0 + abs(r)) / (1.0 - abs(r)))
        se = 1.0 / math.sqrt(n - 3)
        z_stat = z / se
        # Standard normal CDF approximation via math.erf
        phi = 0.5 * (1.0 + math.erf(z_stat / math.sqrt(2.0)))
        p_val = 2.0 * (1.0 - phi)
        return max(0.0, min(1.0, float(p_val)))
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

    def _run_sweeps(
        self,
        df: pd.DataFrame,
        pool_size: int,
        progress_cb: Optional[Any] = None,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Executes deduplication, column classification, 6 sweeps, and deterministic ranking."""
        if progress_cb:
            progress_cb("structure", "Dropping exact duplicates, ID keys, and classifying feature roles")
        duplicate_copies, duplicate_pairs = self._detect_duplicate_columns(df)
        numeric_cols, categorical_cols, datetime_cols = self._classify_columns(df, exclude_cols=duplicate_copies)

        candidates: list[dict[str, Any]] = []

        if progress_cb:
            progress_cb("correlations", "Computing Pearson coefficients and Benjamini-Hochberg FDR p-values")
        candidates.extend(self._discover_correlations(df, numeric_cols))

        if progress_cb:
            progress_cb("groups", "Measuring categorical subgroup deviations vs. population mean")
        candidates.extend(self._discover_group_differences(df, categorical_cols, numeric_cols))
        candidates.extend(self._discover_category_numeric_relationships(df, categorical_cols, numeric_cols))

        if progress_cb:
            progress_cb("time", "Scanning hourly, weekday, and monthly cyclical patterns")
        if datetime_cols:
            candidates.extend(self._discover_time_patterns(df, datetime_cols, numeric_cols))

        if progress_cb:
            progress_cb("interactions", "Testing factor combinations for non-additive effects")
        candidates.extend(self._discover_interactions(df, categorical_cols, numeric_cols))

        if progress_cb:
            progress_cb("quality", "Auditing missingness, constants, near-duplicates, mixed types, and outliers")
        candidates.extend(
            self._discover_data_quality(
                df,
                numeric_cols,
                exclude_cols=duplicate_copies,
                duplicate_pairs=duplicate_pairs,
            )
        )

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
            stage_events: list[tuple[str, dict[str, str]]] = []
            # Run sweeps step-by-step via helper so events stream in real time
            yield ("stage", {"stage": "structure", "detail": "Dropping exact duplicates, ID keys, and classifying feature roles"})
            duplicate_copies, duplicate_pairs = self._detect_duplicate_columns(df)
            numeric_cols, categorical_cols, datetime_cols = self._classify_columns(df, exclude_cols=duplicate_copies)

            candidates: list[dict[str, Any]] = []
            yield ("stage", {"stage": "correlations", "detail": "Computing Pearson coefficients and Benjamini-Hochberg FDR p-values"})
            candidates.extend(self._discover_correlations(df, numeric_cols))

            yield ("stage", {"stage": "groups", "detail": "Measuring categorical subgroup deviations vs. population mean"})
            candidates.extend(self._discover_group_differences(df, categorical_cols, numeric_cols))
            candidates.extend(self._discover_category_numeric_relationships(df, categorical_cols, numeric_cols))

            yield ("stage", {"stage": "time", "detail": "Scanning hourly, weekday, and monthly cyclical patterns"})
            if datetime_cols:
                candidates.extend(self._discover_time_patterns(df, datetime_cols, numeric_cols))

            yield ("stage", {"stage": "interactions", "detail": "Testing factor combinations for non-additive effects"})
            candidates.extend(self._discover_interactions(df, categorical_cols, numeric_cols))

            yield ("stage", {"stage": "quality", "detail": "Auditing missingness, constants, near-duplicates, mixed types, and outliers"})
            candidates.extend(
                self._discover_data_quality(
                    df,
                    numeric_cols,
                    exclude_cols=duplicate_copies,
                    duplicate_pairs=duplicate_pairs,
                )
            )

            candidates_examined = len(candidates)
            ranked_candidates = self._rank_candidates(candidates)
            for c in ranked_candidates[:pool_size]:
                c["visualization"] = self._build_visualization(df, c)

            if len(self._candidate_cache) >= 32:
                self._candidate_cache.clear()
            self._candidate_cache[cache_key] = (candidates_examined, copy.deepcopy(ranked_candidates))
            _ = stage_events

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
                if len(sub_df) < 15:
                    continue


                grouped = sub_df.groupby(cat_col, observed=True)[num_col]
                valid_groups = [g for g, cnt in grouped.count().items() if cnt >= 3]
                if len(valid_groups) < 2:
                    continue

                group_means = grouped.mean().loc[valid_groups]
                overall_std = float(sub_df[num_col].std(ddof=1))
                if overall_std < 1e-6:
                    continue

                spread = float(group_means.max() - group_means.min())
                relative_spread = (spread / overall_std)

                if relative_spread >= 0.8:  # Spread across groups is >= 80% of total standard deviation
                    breakdown = {
                        str(g): {
                            "mean": round(float(grouped.mean().loc[g]), 2),
                            "count": int(grouped.count().loc[g]),
                        }
                        for g in valid_groups[:6]
                    }

                    score = min(35.0, relative_spread * 15.0) + min(15.0, len(valid_groups) * 3.0)

                    candidates.append({
                        "id": f"catnum_{cand_idx:03d}",
                        "type": "category_numeric",
                        "title": f"Outcome Divergence: {num_col} by {cat_col}",
                        "columns": [cat_col, num_col],
                        "metric": {
                            "spread": round(spread, 2),
                            "relative_spread_ratio": round(relative_spread, 2),
                            "groups_evaluated": len(valid_groups),
                        },
                        "evidence": {
                            "category_column": cat_col,
                            "metric_column": num_col,
                            "group_breakdown": breakdown,
                            "max_difference": round(spread, 2),
                            "standard_deviation": round(overall_std, 2),
                            "description": (
                                f"Average {num_col} ranges from {float(group_means.min()):.2f} to "
                                f"{float(group_means.max()):.2f} across {len(valid_groups)} categories of "
                                f"{cat_col} (spread = {spread:.2f}, {relative_spread:.2f}× overall σ)."
                            ),
                        },
                        "explanation": f"Average {num_col} shifts considerably across categories of {cat_col}, showing a maximum group difference of {spread:.2f}.",
                        "caution": "Categorical distributions may reflect operational segmentation rather than direct structural drivers.",
                        "importance": "high" if relative_spread >= 1.2 else "medium",
                        "discovery_score": round(score, 2),
                    })
                    cand_idx += 1

        return candidates

    # -------------------------------------------------------------------------
    # 4. Time Patterns
    # -------------------------------------------------------------------------
    def _discover_time_patterns(
        self, df: pd.DataFrame, datetime_cols: list[str], numeric_cols: list[str]
    ) -> list[dict[str, Any]]:
        """Identifies cyclical patterns across hour of day, day of week, or month."""
        candidates = []
        cand_idx = 1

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
                    if len(shared_idx) < 15:
                        continue

                    eval_df = pd.DataFrame({
                        "dim": temp_df.loc[shared_idx, "_dim"],
                        "val": metric_series.loc[shared_idx],
                    })

                    grouped = eval_df.groupby("dim", observed=True)["val"]
                    counts = grouped.count()
                    valid_segs = [s for s, c in counts.items() if c >= 3]
                    if len(valid_segs) < 2:
                        continue

                    means = grouped.mean().loc[valid_segs]
                    overall_mean = float(eval_df["val"].mean())
                    if abs(overall_mean) < 1e-6:
                        continue

                    spread = float(means.max() - means.min())
                    pct_spread = (spread / abs(overall_mean)) * 100.0

                    if pct_spread >= 25.0:  # Noticeable cycle deviation >= 25%
                        peak_seg = str(means.idxmax())
                        peak_val = float(means.max())
                        low_seg = str(means.idxmin())
                        low_val = float(means.min())

                        score = min(35.0, pct_spread * 0.4) + 15.0

                        candidates.append({
                            "id": f"time_{cand_idx:03d}",
                            "type": "time_pattern",
                            "title": f"Cyclical Time Pattern: {num_col} by {dim_name.replace('_', ' ').title()}",
                            "columns": [dt_col, num_col],
                            "metric": {
                                "temporal_unit": dim_name,
                                "peak_segment": peak_seg,
                                "peak_mean": round(peak_val, 2),
                                "trough_segment": low_seg,
                                "trough_mean": round(low_val, 2),
                                "spread_percentage": round(pct_spread, 1),
                            },
                            "evidence": {
                                "datetime_column": dt_col,
                                "temporal_unit": dim_name,
                                "peak": {"segment": peak_seg, "mean": round(peak_val, 2)},
                                "trough": {"segment": low_seg, "mean": round(low_val, 2)},
                                "segment_means": {str(k): round(float(v), 2) for k, v in means.items()},
                                "description": (
                                    f"{num_col} peaks at {peak_seg} (mean {peak_val:.2f}) and troughs at "
                                    f"{low_seg} (mean {low_val:.2f}), a {pct_spread:.1f}% cyclical swing across {dim_name}."
                                ),
                            },
                            "explanation": f"{num_col} exhibits cyclical differences across {dim_name.replace('_', ' ')}, peaking at '{peak_seg}' ({peak_val:.2f}) and dipping at '{low_seg}' ({low_val:.2f}).",
                            "caution": "Time-based patterns can be sensitive to reporting schedules, holidays, or seasonal artifacts.",
                            "importance": "medium",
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
        ]

        ranked: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Pass 1: Guarantee at least one top candidate per finding type that has candidates
        for cat_type in priority_order:
            cat_list = by_type.get(cat_type, [])
            if cat_list:
                cand = cat_list[0]
                if cand["id"] not in seen_ids:
                    cand["rank_reason"] = f"Top {cat_type.replace('_', ' ')} signal (guaranteed category diversity)"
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
            "(correlation, group_difference, category_numeric, time_pattern, interaction, data_quality) "
            "rather than many of the same type.\n\n"
            "SELECTION PRIORITY (highest -> lowest):\n"
            "A. Large, statistically clear effects that a domain user would act on "
            "(strong correlations, large % group differences, high relative spread, clear time peaks/troughs).\n"
            "B. Data-quality issues that threaten analysis validity "
            "(high missingness, exact/near-duplicate columns, mixed types, constant columns, extreme outliers).\n"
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
    def _build_visualization(self, df: pd.DataFrame, candidate: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Constructs bounded, deterministic visualization specification based on discovery category."""
        c_type = candidate.get("type")
        cols = candidate.get("columns", [])

        try:
            # 1. Numeric Correlation -> Scatter Plot
            if c_type == "correlation" and len(cols) >= 2:
                col_a, col_b = cols[0], cols[1]
                if col_a not in df.columns or col_b not in df.columns:
                    return None

                paired = df[[col_a, col_b]].dropna()
                n = len(paired)
                if n < 2:
                    return None

                # Bounded deterministic sampling:
                # If n <= 500: use all relevant points
                # If n > 500: deterministically sample down to ~400 points
                if n > 500:
                    indices = np.linspace(0, n - 1, 400).astype(int)
                    sampled = paired.iloc[indices]
                else:
                    sampled = paired

                chart_data = []
                for _, row in sampled.iterrows():
                    val_a = row[col_a]
                    val_b = row[col_b]
                    chart_data.append({
                        col_a: round(float(val_a), 4) if isinstance(val_a, (float, np.floating)) else int(val_a),
                        col_b: round(float(val_b), 4) if isinstance(val_b, (float, np.floating)) else int(val_b),
                    })

                title = f"{col_a.replace('_', ' ').title()} vs {col_b.replace('_', ' ').title()}"
                return {
                    "chart_type": "scatter",
                    "title": title,
                    "x_label": col_a.replace("_", " ").title(),
                    "y_label": col_b.replace("_", " ").title(),
                    "x_key": col_a,
                    "y_key": col_b,
                    "data": chart_data,
                }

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

            return None
        except Exception:
            return None


discovery_engine = DiscoveryEngine()
