/**
 * API 客户端 — 使用 HttpOnly 会话 Cookie，401 时清理本地登录状态。
 * Author: Rahab
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
const AUTH_HINT = "duola_authenticated";

function markLoggedIn() {
  sessionStorage.setItem(AUTH_HINT, "1");
}

export function clearToken() {
  sessionStorage.removeItem(AUTH_HINT);
}

export function isLoggedIn(): boolean {
  return sessionStorage.getItem(AUTH_HINT) === "1";
}

interface ApiResponse<T> {
  code: number;
  data: T;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };

  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    credentials: "include",
    headers: { ...headers, ...options?.headers },
  });

  if (res.status === 401) {
    clearToken();
    if (window.location.pathname !== "/login") {
      window.location.href = "/login";
    }
    throw new Error("认证已过期，请重新登录");
  }

  if (!res.ok) {
    const payload = await res.json().catch(() => null);
    throw new Error(payload?.detail || `请求失败（${res.status}）`);
  }
  const json: ApiResponse<T> = await res.json();
  if (json.code !== 0) throw new Error(`API error`);
  return json.data;
}

export type { ApiResponse };
export { request, BASE_URL };

export async function downloadAuthenticated(path: string, filename: string) {
  const response = await fetch(`${BASE_URL}${path}`, {
    credentials: "include",
  });
  if (response.status === 401) {
    clearToken();
    window.location.href = "/login";
    throw new Error("认证已过期，请重新登录");
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.detail || "文件下载失败");
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}

// ============ 认证 ============

export interface UserInfo {
  id: number;
  nickname: string | null;
  email: string | null;
  role: string;
  daily_report_enabled: boolean;
  weekly_report_enabled: boolean;
  monthly_report_enabled: boolean;
}
export interface UserUpdate {
  nickname?: string;
  email?: string;
  daily_report_enabled?: boolean;
  weekly_report_enabled?: boolean;
  monthly_report_enabled?: boolean;
}
export async function login(token: string) {
  const response = await fetch(`${BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-Auth-Token": token },
  });
  const payload = await response.json();
  if (response.ok && payload.code === 0) markLoggedIn();
  return payload;
}
export async function logout() {
  try {
    await fetch(`${BASE_URL}/api/v1/auth/logout`, {
      method: "POST",
      credentials: "include",
    });
  } finally {
    clearToken();
  }
}
export function fetchMe() {
  return request<UserInfo>("/api/v1/users/me");
}
export function updateMe(updates: UserUpdate) {
  const params = new URLSearchParams();
  Object.entries(updates).forEach(([key, value]) => {
    if (value !== undefined) params.set(key, String(value));
  });
  return request<UserInfo>(`/api/v1/users/update?${params}`, { method: "PUT" });
}

// ============ 仪表盘 ============

export interface DashboardSummary {
  total_posts: number; period_posts: number; xinke_posts: number; xinke_period: number;
  new_alerts: number; high_alerts: number;
  sentiment_distribution: Record<string, number>;
  daily_trend: { date: string; count: number }[];
  last_crawl_time: string | null;
}
export function fetchDashboardSummary(period = "week") {
  return request<DashboardSummary>(`/api/v1/dashboard/summary?period=${period}`);
}

export interface SystemHealth {
  status: "healthy" | "running" | "degraded" | "unknown";
  operational_status: "healthy" | "running" | "degraded" | "unknown";
  last_run_status: string | null;
  last_run_at: string | null;
  last_success_at: string | null;
  data_freshness_seconds: number | null;
  stale_after_seconds: number;
  consecutive_failures: number;
  last_error: string | null;
  circuit: {
    available: boolean;
    failure_count: number | null;
    is_open: boolean;
    retry_at: string | null;
  };
  backup: {
    status: "healthy" | "degraded" | "missing";
    verified: boolean;
    latest_backup_at: string | null;
    age_seconds: number | null;
    size_bytes?: number;
  } | null;
}

export function fetchSystemHealth() {
  return request<SystemHealth>("/api/v1/dashboard/system-health");
}

export interface HotRankingItem {
  rank: number;
  post_id: number | null;
  title: string;
  hot_score: number | null;
  commentsum: number | null;
  risk_level: string;
  is_xinke_relevant: boolean;
}

export interface HotRankingData {
  snapshot_time: string | null;
  items: HotRankingItem[];
}

export function fetchHotRanking() {
  return request<HotRankingData>("/api/v1/dashboard/hot-ranking");
}

// ============ 舆情事件 ============

export interface EventItem {
  id: number;
  title: string;
  summary: string | null;
  status: string;
  handling_status: string;
  risk_level: string;
  college_relevance: number;
  heat_score: number;
  burst_score: number;
  controversy_score: number;
  participant_count: number;
  first_seen_at: string;
  last_activity_at: string;
}

export interface EventDetail extends EventItem {
  members: Array<{
    post_id: number;
    content: string;
    createtime: string;
    similarity: number;
    reason: string;
    sentiment_label: string;
    risk_level: string;
    commentsum: number;
    hot: number;
  }>;
  metrics: Array<{
    snapshot_at: string;
    post_count: number;
    comment_count: number;
    heat_score: number;
    burst_score: number;
    controversy_score: number;
    risk_score: number;
    sentiment_distribution: Record<string, number> | null;
  }>;
  timeline: Array<{
    id: number;
    occurred_at: string;
    node_type: string;
    title: string;
    summary: string | null;
    evidence: { post_ids?: number[] } | null;
  }>;
}

export function fetchEvents(params: Record<string, string | number | boolean>) {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => query.set(key, String(value)));
  return request<{ items: EventItem[]; total: number; page: number; page_size: number }>(
    `/api/v1/events?${query}`,
  );
}

export function fetchEventDetail(eventId: number) {
  return request<EventDetail>(`/api/v1/events/${eventId}`);
}

export interface EventCitation {
  post_id: number;
  url: string;
  occurred_at: string;
  excerpt: string;
  risk_level: string;
  sentiment: string;
  hot: number;
  comment_count: number;
  association_reason: string;
}

export interface EventBriefing {
  event_id: number;
  event_url: string;
  title: string;
  conclusion: string;
  stage: string;
  stage_label: string;
  risk_level: string;
  risk_label: string;
  key_findings: Array<{ label: string; value: string; basis: string }>;
  key_turning_points: Array<{
    occurred_at: string;
    type: string;
    title: string;
    summary: string | null;
    evidence_post_ids: number[];
    evidence_urls: string[];
  }>;
  entities: Array<{
    name: string;
    type: "organization";
    mentions: number;
  }>;
  source_distribution: Array<{
    source: string;
    post_count: number;
    interaction: number;
  }>;
  propagation_path: Array<{
    post_id: number;
    occurred_at: string;
    source: string;
    phase: "origin" | "amplification" | "escalation";
    interaction: number;
    risk_level: string;
  }>;
  citations: EventCitation[];
  generated_by: string;
}

export function fetchEventBriefing(eventId: number) {
  return request<EventBriefing>(`/api/v1/events/${eventId}/briefing`);
}

// ============ 帖子 ============

export interface PostItem {
  id: number; name: string; nickname: string; avatar_url: string | null;
  topic_id: number | null; topic_name: string | null;
  createtime: string | null; hot: number; commentsum: number; zansum: number; sharenum: number;
  images: string[] | null; local_images: string[] | null;
  is_xinke_relevant: boolean; xinke_match_keywords: string[] | null;
  sentiment_label: string; sentiment_score: number | null;
  risk_level: string; risk_summary: string | null; user_level: number; user_gender: number;
}
export interface PostComment {
  id: number;
  user_id: number | null;
  name: string;
  username: string | null;
  zan: number;
  createtime: string | null;
  sentiment_label: string;
  is_post_author: boolean;
  reply_to: {
    user_id: number | null;
    username: string | null;
  } | null;
  replies: PostComment[];
}
export interface PostDetail extends PostItem {
  xinke_match_method: string | null;
  risk_categories: string[] | null;
  comment_count: number;
  comments: PostComment[];
}
export interface PostListData { items: PostItem[]; total: number; page: number; page_size: number; }
export function fetchPosts(params: Record<string, string | number | boolean>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  return request<PostListData>(`/api/v1/posts?${qs}`);
}
export function fetchPostDetail(postId: number) {
  return request<PostDetail>(`/api/v1/posts/${postId}`);
}

// ============ Agent ============

export function fetchAgentChat(
  message: string,
  conversationId?: number,
  eventId?: number,
) {
  const payload = {
    message,
    conversation_id: conversationId,
    event_id: eventId,
  };
  return request<{
    reply: string;
    conversation_id: number;
    event_id: number | null;
    citations: EventCitation[];
  }>(
    "/api/v1/agent/chat",
    { method: "POST", body: JSON.stringify(payload) },
  );
}
export function fetchConversations() {
  return request<{ id: number; title: string; updated_at: string }[]>(
    "/api/v1/agent/conversations"
  );
}
export function fetchAgentSuggestions() {
  return request<{ suggestions: string[] }>("/api/v1/agent/suggestions");
}

// ============ 告警 ============

export function fetchAlerts(params: Record<string, string | number>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  return request<any>(`/api/v1/alerts?${qs}`);
}

export interface EventAlertItem {
  id: number;
  event_id: number;
  event_title: string;
  event_summary: string | null;
  college_relevance: number;
  severity: string;
  risk_score: number;
  status: string;
  owner_user_id: number | null;
  owner_name: string | null;
  evidence_count: number;
  first_triggered_at: string;
  last_updated_at: string;
  last_notified_at: string | null;
}

export function fetchEventAlerts(
  params: Record<string, string | number | boolean>,
) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== "") query.set(key, String(value));
  }
  return request<{
    items: EventAlertItem[];
    total: number;
    page: number;
    page_size: number;
  }>(`/api/v1/event-alerts?${query}`);
}

export function updateEventAlert(
  alertId: number,
  params: { status?: string; owner_user_id?: number; resolution_note?: string },
) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, String(value));
  }
  return request<{ id: number; status: string; owner_user_id: number | null }>(
    `/api/v1/event-alerts/${alertId}?${query}`,
    { method: "PUT" },
  );
}

// ============ 词云 ============

export function fetchWordCloud(days = 7, xinkeOnly = false) {
  return request<{ word: string; count: number; weight: number }[]>(
    `/api/v1/dashboard/word-cloud?days=${days}&xinke_only=${xinkeOnly}`
  );
}

// ============ 报告 ============

export interface ReportDeliverySummary {
  sent: number;
  failed: number;
  pending: number;
  cancelled: number;
}

export interface ReportStats {
  report_type?: string;
  total_posts?: number;
  xinke_posts?: number;
  alert_count?: number;
  event_count?: number;
  attention_event_count?: number;
  [key: string]: unknown;
}

export interface ReportItem {
  id: number;
  title: string;
  report_type: "daily" | "weekly" | "monthly";
  period_key: string | null;
  version: number;
  content_format: string;
  generation_status: string;
  period_start: string;
  period_end: string;
  summary: string;
  generated_at: string;
  email_sent: number;
  event_count: number;
  attention_event_count: number;
  delivery: ReportDeliverySummary;
}
export function fetchReports(reportType = "weekly", page = 1) {
  return request<{ items: ReportItem[]; total: number }>(
    `/api/v1/reports?report_type=${reportType}&page=${page}`
  );
}
export function fetchReportDetail(reportId: number) {
  return request<{
    id: number;
    title: string;
    report_type: "daily" | "weekly" | "monthly";
    period_key: string | null;
    version: number;
    content_format: string;
    generation_status: string;
    period_start: string;
    period_end: string;
    summary: string;
    full_content: string;
    stats: ReportStats;
    generated_at: string;
    delivery: ReportDeliverySummary;
  }>(`/api/v1/reports/${reportId}`);
}
export function generateReport(reportType: string) {
  return request<{ task_id: string; status: "queued" }>(
    `/api/v1/reports/generate?report_type=${reportType}`, { method: "POST" }
  );
}

// ============ 高级搜索 ============

export function advancedSearch(params: Record<string, string | number | boolean>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  return request<any>(`/api/v1/search/advanced?${qs}`, { method: "POST" });
}
export function aiSearch(query: string, page = 1) {
  return request<any>(`/api/v1/search/ai?query=${encodeURIComponent(query)}&page=${page}`, { method: "POST" });
}

// ============ 用户规则 ============

export interface MonitorRule {
  id: number; name: string; description: string | null;
  keywords: string[] | null; semantic_rule: string | null;
  severity: string; is_enabled: boolean;
  created_at: string; updated_at: string;
}
export function fetchMyRules() {
  return request<MonitorRule[]>("/api/v1/rules");
}
export function createRule(params: Record<string, string>) {
  const qs = new URLSearchParams(params);
  return request<{ id: number; name: string }>(`/api/v1/rules?${qs}`, { method: "POST" });
}
export function updateRule(ruleId: number, params: Record<string, string | boolean>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  return request(`/api/v1/rules/${ruleId}?${qs}`, { method: "PUT" });
}
export function deleteRule(ruleId: number) {
  return request(`/api/v1/rules/${ruleId}`, { method: "DELETE" });
}
export function fetchRuleMatches(ruleId: number, page = 1) {
  return request<{ items: any[]; total: number }>(`/api/v1/rules/${ruleId}/matches?page=${page}`);
}
