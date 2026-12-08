export type DiscoveryCategory =
  | 'correlation'
  | 'group_difference'
  | 'category_numeric'
  | 'time_pattern'
  | 'trend_change'
  | 'interaction'
  | 'data_quality'
  | 'outlier_drivers'
  | 'predictive_signal'
  | string;

export type ImportanceLevel = 'high' | 'medium' | 'low' | string;

export interface ColumnProfile {
  name: string;
  dtype: string;
  category: 'numeric' | 'categorical' | 'datetime' | 'boolean' | 'other' | string;
  null_count: number;
  null_percentage: number;
  unique_count: number;
  sample_values: unknown[];
}

export interface ProfileReport {
  dataset_id: string;
  filename: string;
  row_count: number;
  column_count: number;
  memory_mb: number;
  duplicate_rows: number;
  columns: ColumnProfile[];
  numeric_columns: string[];
  categorical_columns: string[];
  sample_rows: Record<string, unknown>[];
}

export interface DatasetSummary {
  dataset_id: string;
  filename: string;
  row_count: number;
  column_count: number;
  columns: string[];
  memory_mb: number;
  created_at: string;
}

export interface VisualizationSpec {
  chart_type: 'scatter' | 'bar' | 'line';
  title: string;
  x_label: string;
  y_label: string;
  x_key: string;
  y_key: string;
  data: Record<string, any>[];
}

export interface DiscoveryFinding {
  id: string;
  type: DiscoveryCategory;
  title: string;
  columns: string[];
  metric: Record<string, any>;
  evidence: Record<string, any>;
  visualization?: VisualizationSpec | null;
  explanation: string;
  caution?: string | null;
  importance: ImportanceLevel;
  discovery_score: number;
  rank_reason?: string | null;
}

export interface DiscoverySummary {
  rows: number;
  columns: number;
  candidates_examined: number;
  findings_returned: number;
  execution_time_ms: number;
  cached?: boolean;
}

export interface ToolTraceItem {
  tool_name: string;
  parameters: Record<string, any>;
  success: boolean;
  summary?: string | null;
  data?: unknown;
}

export interface ChatResponse {
  dataset_id: string;
  question: string;
  answer: string;
  tool_trace: ToolTraceItem[];
  suggested_charts: Record<string, any>[];
}

export interface FindingFeedbackResponse {
  signature: string;
  up: number;
  down: number;
  bias: number;
}

export interface DiscoveryRequest {
  dataset_id: string;
  max_findings?: number;
}

export interface DiscoveryResponse {
  dataset_id: string;
  filename: string;
  executive_summary?: string | null;
  summary: DiscoverySummary;
  findings: DiscoveryFinding[];
}

export interface HealthResponse {
  status: string;
  gemini_model?: string;
  gemini_key_configured?: boolean;
  app?: string;
  version?: string;
}

export interface ApiErrorResponse {
  detail?: string | Array<{ msg?: string; loc?: string[] }>;
  message?: string;
}
