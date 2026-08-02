/**
 * API 客户端 — 自动携带 X-Auth-Token，401 时跳转登录。
 * Author: Rahab
 */

const BASE_URL = "http://localhost:8000";

function getToken(): string | null {
  return localStorage.getItem("duola_token");
}

export function setToken(token: string) {
  localStorage.setItem("duola_token", token);
}

export function clearToken() {
  localStorage.removeItem("duola_token");
}

export function isLoggedIn(): boolean {
  return !!getToken();
}

interface ApiResponse<T> {
  code: number;
  data: T;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["X-Auth-Token"] = token;

  const res = await fetch(`${BASE_URL}${path}`, { headers, ...options });

  if (res.status === 401) {
    clearToken();
    if (window.location.pathname !== "/login") {
      window.location.href = "/login";
    }
    throw new Error("认证已过期，请重新登录");
  }

  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const json: ApiResponse<T> = await res.json();
  if (json.code !== 0) throw new Error(`API error`);
  return json.data;
}

export type { ApiResponse };
export { request, BASE_URL };

// ============ 认证 ============

export interface UserInfo {
  id: number; nickname: string; email: string; role: string;
}
export function login(token: string) {
  return fetch(`${BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Auth-Token": token },
  }).then(r => r.json());
}
export function fetchMe() {
  return request<UserInfo>("/api/v1/users/me");
}
export function updateMe(nickname?: string, email?: string) {
  const params = new URLSearchParams();
  if (nickname) params.set("nickname", nickname);
  if (email) params.set("email", email);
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
export interface PostListData { items: PostItem[]; total: number; page: number; page_size: number; }
export function fetchPosts(params: Record<string, string | number | boolean>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  return request<PostListData>(`/api/v1/posts?${qs}`);
}
export function fetchPostDetail(postId: number) {
  return request<any>(`/api/v1/posts/${postId}`);
}

// ============ Agent ============

export function fetchAgentChat(message: string, conversationId?: number) {
  const qs = new URLSearchParams({ message });
  if (conversationId) qs.set("conversation_id", String(conversationId));
  return request<{ reply: string; conversation_id: number }>(
    `/api/v1/agent/chat?${qs}`, { method: "POST" }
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

// ============ 词云 ============

export function fetchWordCloud(days = 7, xinkeOnly = false) {
  return request<{ word: string; count: number; weight: number }[]>(
    `/api/v1/dashboard/word-cloud?days=${days}&xinke_only=${xinkeOnly}`
  );
}

// ============ 报告 ============

export interface ReportItem {
  id: number; title: string; report_type: string;
  period_start: string; period_end: string;
  summary: string; generated_at: string; email_sent: number;
}
export function fetchReports(reportType = "weekly", page = 1) {
  return request<{ items: ReportItem[]; total: number }>(
    `/api/v1/reports?report_type=${reportType}&page=${page}`
  );
}
export function fetchReportDetail(reportId: number) {
  return request<{
    id: number; title: string; summary: string; full_content: string;
    stats: any; generated_at: string;
  }>(`/api/v1/reports/${reportId}`);
}
export function generateReport(reportType: string) {
  return request<{ id: number; title: string }>(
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
