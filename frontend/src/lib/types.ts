/** Public JSON shapes returned by the FastAPI service. Decimal values can be strings. */
export type Cell = string | number | null;
export type Row = Record<string, Cell>;
export interface MetricInfo {
  metric_id: string;
  name: string;
  domain: string;
  description: string;
  unit: string;
}
export interface MetricResult {
  status: 'success' | 'no_data';
  metric_id: string;
  metric_name: string;
  unit: string;
  description: string;
  start_date: string;
  end_date_exclusive: string;
  source_start_date: string;
  source_end_date: string;
  coverage_warning?: string | null;
  sql: string;
}
export interface AnalyticsResponse extends MetricResult {
  value: Cell;
  matched_records: number;
}
export interface AdvancedAnalyticsResponse extends MetricResult {
  columns: string[];
  rows: Row[];
  dimensions: string[];
  row_count: number;
  result_limit: number;
  row_limit_reached?: boolean;
  has_more_rows: boolean;
  execution_time_ms: number;
}
export interface ForecastPoint {
  period: string;
  predicted_value: string | number;
  actual_value?: Cell;
}
export interface ForecastModelScore {
  model: string;
  mae: string | number;
  rmse: string | number;
}
export interface ForecastResult {
  status?: 'success';
  metric_id: string;
  unit: string;
  selected_model: string;
  history_end_exclusive: string;
  history_months: number;
  training_months: number;
  validation_months: number;
  test_months: number;
  horizon_months: number;
  validation_scores: ForecastModelScore[];
  test_score: ForecastModelScore;
  test_predictions: ForecastPoint[];
  forecast: ForecastPoint[];
  warnings: string[];
}
export interface BusinessInsight {
  insight_type: string;
  title: string;
  description: string;
}
export interface BusinessRecommendation {
  category: string;
  priority: 'high' | 'medium' | 'low';
  title: string;
  action: string;
  evidence: string;
}
export interface ChatResponse {
  status: 'success' | 'no_data' | 'clarification' | 'unsupported';
  question: string;
  answer: string;
  selected_agent: 'sales' | 'customer' | 'product' | 'forecast' | 'unsupported';
  routing_reason: string;
  planning_decision?: { status: string; plan?: Record<string, unknown> | null; message?: string | null };
  analytics?: AdvancedAnalyticsResponse | null;
  cache_hit?: boolean;
  cache_age_seconds?: number | null;
  conversation_id?: string | null;
  client_request_id?: string | null;
  message_id?: string | null;
  resolved_question?: string | null;
  insights?: BusinessInsight[];
  recommendations?: BusinessRecommendation[];
  forecast_decision?: Record<string, unknown> | null;
  forecast?: ForecastResult | null;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}
export type Rating = 'up' | 'down' | null;
export interface Message {
  id: string;
  localOnly?: boolean;
  role: 'assistant' | 'user';
  content: string;
  response_payload?: ChatResponse | null;
  analytics_result?: AdvancedAnalyticsResponse | null;
  rating?: Rating;
  created_at: string;
}
export interface Session {
  configured: boolean;
  user: 'user_a' | 'user_b' | null;
}
